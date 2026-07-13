import hashlib
import json
import re
from difflib import SequenceMatcher
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .llm import LlmClient
from .mcp_client import McpClient
from .memory_state import LearningState
from .reports import render_markdown_report, report_to_json
from .sanitize import redact_sensitive, sensitivity_reasons

SIMILARITY_THRESHOLD = 0.9
DEFAULT_REPORT_TIMEZONE = "Asia/Shanghai"
SESSION_SUMMARY_SCHEMA = "session_summary.v1"
_DOCUMENT_GET_ERROR = object()


class MemoryLearner:
    def __init__(self, config, mcp=None, llm=None):
        self.config = config
        self.mcp = mcp or McpClient(config.mcp_url, config.mcp_bearer_token)
        self.llm = llm or LlmClient(config.openai_base_url, config.openai_api_key, config.openai_model)
        self.state = LearningState(config.data_dir)
        self._loaded_remote_document_ids = set()
        self._loaded_local_inbox_ids = set()
        self._inputs = []
        self._mcp_stats = {"recall_calls": 0, "document_list_calls": 0, "document_get_calls": 0, "save_calls": 0, "errors": 0}
        self._reset_discovery_state()

    def run_once(self):
        self.config.ensure_dirs()
        self._reset_run_state()
        summaries = self._load_summaries()
        candidates = _candidate_memories_from_summaries(summaries)
        errors = []
        llm_info = {"called": False, "input_count": len(summaries), "candidate_count": 0}
        if summaries:
            try:
                llm_info["called"] = True
                llm_candidates = self.llm.distill(_redact_summary_values(summaries))
                llm_info["candidate_count"] = len(llm_candidates)
                candidates.extend(llm_candidates)
            except Exception as exc:
                llm_info["error"] = str(exc)
                errors.append(str(exc))
        report = self._route_candidates(summaries, candidates, errors, llm_info)
        self._finalize_discovery(report)
        self._write_outputs(report)
        if not self.config.dry_run and not report["errors"]:
            self._mark_local_inbox_processed()
            self._mark_remote_documents_processed()
        return report

    def _reset_run_state(self):
        self._loaded_remote_document_ids = set()
        self._loaded_local_inbox_ids = set()
        self._inputs = []
        self._mcp_stats = {"recall_calls": 0, "document_list_calls": 0, "document_get_calls": 0, "save_calls": 0, "errors": 0}
        self._reset_discovery_state()

    def _reset_discovery_state(self):
        self._discovery = {
            "recall_candidates": 0,
            "listed_documents": 0,
            "session_summaries_found": 0,
            "session_summaries_processed": 0,
            "session_summaries_pending": 0,
            "session_summaries_unparsed": 0,
        }
        self._document_list_complete = True
        self._remote_document_cache = {}
        self._found_session_document_ids = set()
        self._processed_session_document_ids = set()
        self._pending_session_document_ids = set()
        self._unparsed_session_document_ids = set()

    def _load_summaries(self):
        summaries = []
        summaries.extend(self._load_local_inbox())
        summaries.extend(self._load_remote_summaries())
        return summaries[: self.config.max_summaries]

    def _load_local_inbox(self):
        inbox = self.config.data_dir / "inbox"
        loaded = []
        processed = self._processed_local_inbox_ids()
        for path in sorted(inbox.glob("*.json")):
            raw = path.read_bytes()
            inbox_id = _local_inbox_id(path, raw)
            if inbox_id in processed:
                continue
            summary = json.loads(raw.decode("utf-8-sig"))
            loaded.append(summary)
            self._loaded_local_inbox_ids.add(inbox_id)
            self._inputs.append(_input_record("local", path.name, summary))
        for path in sorted(inbox.glob("*.jsonl")):
            for index, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), start=1):
                if line.strip():
                    inbox_id = _local_inbox_id(path, line.encode("utf-8"), index)
                    if inbox_id in processed:
                        continue
                    summary = json.loads(line)
                    loaded.append(summary)
                    self._loaded_local_inbox_ids.add(inbox_id)
                    self._inputs.append(_input_record("local", f"{path.name}:{index}", summary))
        return loaded

    def _load_remote_summaries(self):
        try:
            result = self._mcp_recall("session_summary.v1 user-approved session summary", scope=None)
        except Exception:
            result = {}
        remote = []
        processed_documents = self._processed_remote_document_ids()
        results = result.get("results", []) if isinstance(result, dict) else []
        self._discovery["recall_candidates"] = len(results)
        for item in results:
            document_id = item.get("documentId") or item.get("id")
            if document_id and document_id in processed_documents:
                continue
            parsed_summary = None
            for chunk in item.get("chunks", []) or []:
                content = chunk.get("content", "")
                parsed = _parse_json_object(content)
                if parsed and parsed.get("schema") == SESSION_SUMMARY_SCHEMA:
                    parsed_summary = parsed
                    break
            if parsed_summary and document_id:
                self._record_remote_summary(remote, document_id, parsed_summary)
                self._found_session_document_ids.add(document_id)
                self._pending_session_document_ids.add(document_id)
                continue
            if document_id:
                parsed, classification = self._inspect_remote_document(document_id, item)
                if classification == "session_summary":
                    self._record_remote_summary(remote, document_id, parsed)
                    self._found_session_document_ids.add(document_id)
                    self._pending_session_document_ids.add(document_id)
        remote.extend(self._load_remote_summaries_from_document_list(processed_documents))
        return remote

    def _load_remote_summaries_from_document_list(self, processed_documents):
        remote = []
        page = 1
        limit = 25
        listed_document_ids = set()
        while True:
            try:
                listing = self._mcp_document_list(limit=limit, page=page)
            except Exception:
                self._document_list_complete = False
                return remote
            memories = _document_list_items(listing)
            for item in memories:
                document_id = item.get("id") or item.get("documentId")
                if not document_id or document_id in listed_document_ids:
                    continue
                listed_document_ids.add(document_id)
                self._discovery["listed_documents"] += 1
                parsed, classification = self._inspect_remote_document(document_id, item)
                if classification == "session_summary":
                    self._found_session_document_ids.add(document_id)
                    if document_id in processed_documents:
                        self._processed_session_document_ids.add(document_id)
                        continue
                    self._pending_session_document_ids.add(document_id)
                    if len(remote) < self.config.max_summaries:
                        self._record_remote_summary(remote, document_id, parsed)
                elif classification == "unparsed_summary":
                    self._unparsed_session_document_ids.add(document_id)
            if not memories:
                break
            pagination = listing.get("pagination", {}) if isinstance(listing, dict) else {}
            total_pages = int(pagination.get("totalPages") or page)
            if page >= total_pages:
                break
            page += 1
        return remote

    def _record_remote_summary(self, remote, document_id, summary):
        if document_id in self._loaded_remote_document_ids:
            return
        remote.append(summary)
        self._loaded_remote_document_ids.add(document_id)
        self._inputs.append(_input_record("remote", document_id, summary))

    def _load_remote_summary_document(self, document_id):
        summary, _ = self._inspect_remote_document(document_id)
        return summary

    def _inspect_remote_document(self, document_id, listing_item=None):
        document = self._get_remote_document(document_id)
        if document is _DOCUMENT_GET_ERROR:
            if _has_session_summary_evidence(listing_item):
                return None, "unparsed_summary"
            return None, "get_error"
        if not isinstance(document, dict):
            if _has_session_summary_evidence(listing_item):
                return None, "unparsed_summary"
            return None, "unclassified"
        saw_other_schema = False
        for key in ("content", "raw", "summary"):
            parsed = _parse_json_object(document.get(key))
            if parsed and parsed.get("schema") == SESSION_SUMMARY_SCHEMA:
                return parsed, "session_summary"
            if parsed and parsed.get("schema"):
                saw_other_schema = True
        if saw_other_schema:
            return None, "other_schema"
        if _has_session_summary_evidence(listing_item) or _has_session_summary_evidence(document):
            return None, "unparsed_summary"
        return None, "unclassified"

    def _get_remote_document(self, document_id):
        if document_id in self._remote_document_cache:
            return self._remote_document_cache[document_id]
        try:
            document = self._mcp_document_get(document_id)
        except Exception:
            document = _DOCUMENT_GET_ERROR
        self._remote_document_cache[document_id] = document
        return document

    def _processed_remote_document_ids(self):
        path = self.config.data_dir / "state" / "processed_remote_documents.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            return set()
        if not isinstance(data, list):
            return set()
        return {str(item) for item in data}

    def _processed_local_inbox_ids(self):
        path = self.config.data_dir / "state" / "processed_local_inbox.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            return set()
        if not isinstance(data, list):
            return set()
        return {str(item) for item in data}

    def _mark_local_inbox_processed(self):
        if not self._loaded_local_inbox_ids:
            return
        path = self.config.data_dir / "state" / "processed_local_inbox.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        processed = self._processed_local_inbox_ids()
        processed.update(self._loaded_local_inbox_ids)
        path.write_text(json.dumps(sorted(processed), ensure_ascii=False, indent=2), encoding="utf-8")

    def _mark_remote_documents_processed(self):
        if not self._loaded_remote_document_ids:
            return
        path = self.config.data_dir / "state" / "processed_remote_documents.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        processed = self._processed_remote_document_ids()
        processed.update(self._loaded_remote_document_ids)
        path.write_text(json.dumps(sorted(processed), ensure_ascii=False, indent=2), encoding="utf-8")

    def _route_candidates(self, summaries, candidates, errors, llm_info):
        today = _report_date(self.config)
        report = {
            "date": today,
            "window_hours": self.config.window_hours,
            "input_count": len(summaries),
            "dry_run": self.config.dry_run,
            "inputs": self._inputs,
            "mcp_stats": self._mcp_stats,
            "llm": llm_info,
            "errors": errors,
            "warnings": [],
            "saved": [],
            "review": [],
            "rejected": [],
            "deduped": [],
            "startup_digest": [],
            "state": {"updated_blocks": [], "timeline_events": [], "conflicts": []},
        }
        seen = set()
        routed = []
        for candidate in sorted(candidates, key=_candidate_sort_confidence, reverse=True):
            normalized = _normalize_candidate(candidate)
            content = normalized["content"]
            key = (normalized["scope"], content.lower())
            if key in seen:
                report["deduped"].append({"reason": "exact duplicate in batch", **normalized})
                continue
            seen.add(key)
            reasons = sensitivity_reasons(content)
            if reasons:
                report["rejected"].append({"reason": ", ".join(reasons), "content": redact_sensitive(content)})
                continue
            duplicate = _similar_candidate(normalized, routed)
            if duplicate:
                report["deduped"].append(
                    {
                        "reason": "near duplicate in batch",
                        "duplicate_of": duplicate["content"],
                        **normalized,
                    }
                )
                continue
            if normalized["confidence"] < self.config.review_confidence:
                report["review"].append({"reason": "low confidence", **normalized})
                routed.append(normalized)
                continue
            if normalized["confidence"] < self.config.auto_save_confidence:
                report["review"].append({"reason": "needs review", **normalized})
                routed.append(normalized)
                continue
            conflict = self.state.conflict_reason(normalized)
            if conflict:
                conflict_item = {"reason": f"memory conflict: {conflict}", **normalized}
                report["review"].append(conflict_item)
                report["state"]["conflicts"].append(conflict_item)
                routed.append(normalized)
                continue
            existing, warning = self._similar_existing_memory(normalized)
            if warning:
                report["warnings"].append(warning)
            if existing:
                report["deduped"].append(
                    {
                        "reason": "similar existing memory",
                        "duplicate_of": existing,
                        **normalized,
                    }
                )
                routed.append(normalized)
                continue
            if not self.config.dry_run:
                self._mcp_save(_format_memory(normalized), normalized["scope"])
            report["saved"].append(normalized)
            routed.append(normalized)
            if normalized["scope"] in {"global:user-preferences", "global:agent-rules", "global:learning-digest"}:
                report["startup_digest"].append(content)
        if report["saved"] and not self.config.dry_run:
            report["state"].update(self.state.apply_saved_memories(report["saved"], inputs=self._inputs))
        return report

    def _finalize_discovery(self, report):
        self._discovery["session_summaries_found"] = len(self._found_session_document_ids)
        self._discovery["session_summaries_processed"] = len(self._processed_session_document_ids)
        self._discovery["session_summaries_pending"] = len(self._pending_session_document_ids)
        self._discovery["session_summaries_unparsed"] = len(self._unparsed_session_document_ids)
        report["discovery"] = dict(self._discovery)
        if report["errors"] or not self._document_list_complete:
            report["run_status"] = "error"
        elif report["discovery"]["session_summaries_unparsed"]:
            report["run_status"] = "warning"
        elif report["input_count"]:
            report["run_status"] = "learned"
        else:
            report["run_status"] = "idle"

    def _similar_existing_memory(self, candidate):
        try:
            result = self._mcp_recall(candidate["content"], scope=candidate["scope"])
        except Exception as exc:
            return None, f"existing-memory recall failed for scope {candidate['scope']}: {exc}"
        for text in _memory_texts_from_search_result(result):
            if _is_similar_text(candidate["content"], text):
                return text, None
        return None, None

    def _mcp_recall(self, query, scope=None):
        self._mcp_stats["recall_calls"] += 1
        try:
            return self.mcp.recall(query, scope=scope)
        except Exception:
            self._mcp_stats["errors"] += 1
            raise

    def _mcp_document_get(self, document_id):
        self._mcp_stats["document_get_calls"] += 1
        try:
            return self.mcp.document_get(document_id)
        except Exception:
            self._mcp_stats["errors"] += 1
            raise

    def _mcp_document_list(self, limit=None, page=None):
        self._mcp_stats["document_list_calls"] += 1
        try:
            return self.mcp.document_list(limit=limit, page=page)
        except Exception:
            self._mcp_stats["errors"] += 1
            raise

    def _mcp_save(self, content, scope):
        self._mcp_stats["save_calls"] += 1
        try:
            return self.mcp.save(content, scope)
        except Exception:
            self._mcp_stats["errors"] += 1
            raise

    def _write_outputs(self, report):
        date = report["date"]
        reports_dir = self.config.data_dir / "reports"
        review_dir = self.config.data_dir / "review"
        alerts_dir = self.config.data_dir / "alerts"
        alerts = self._build_alerts(report)
        report["alerts"] = alerts
        reports_dir.mkdir(parents=True, exist_ok=True)
        review_dir.mkdir(parents=True, exist_ok=True)
        alerts_dir.mkdir(parents=True, exist_ok=True)
        (reports_dir / f"{date}.md").write_text(render_markdown_report(report), encoding="utf-8")
        (reports_dir / f"{date}.json").write_text(report_to_json(report), encoding="utf-8")
        (review_dir / f"{date}.json").write_text(
            json.dumps({"review": report["review"], "rejected": report["rejected"]}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        alert_path = alerts_dir / f"{date}.json"
        if alerts:
            alert_path.write_text(
                json.dumps({"date": date, "alerts": alerts}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        else:
            alert_path.unlink(missing_ok=True)

    def _build_alerts(self, report):
        alerts = []
        if report["errors"]:
            alerts.append({"severity": "error", "code": "learner_errors", "message": "; ".join(report["errors"])})
        if report["warnings"]:
            alerts.append({"severity": "warning", "code": "learner_warnings", "message": "; ".join(report["warnings"])})
        if report["mcp_stats"]["errors"]:
            alerts.append({"severity": "warning", "code": "mcp_errors", "message": f"{report['mcp_stats']['errors']} MCP calls failed"})
        unparsed = report.get("discovery", {}).get("session_summaries_unparsed", 0)
        if unparsed:
            alerts.append(
                {
                    "severity": "warning",
                    "code": "summary_candidates_unparsed",
                    "message": f"{unparsed} remote session summary documents could not be parsed",
                }
            )
        return alerts


def _normalize_candidate(candidate):
    return {
        "type": str(candidate.get("type", "memory")),
        "scope": str(candidate.get("scope", "global:learning-digest")),
        "content": str(candidate.get("content", "")).strip(),
        "confidence": float(candidate.get("confidence", 0)),
    }


def _local_inbox_id(path, raw, line_number=None):
    digest = hashlib.sha256(raw).hexdigest()
    suffix = f":{line_number}" if line_number is not None else ""
    return f"{path.name}{suffix}:{digest}"


def _input_record(source, identifier, summary):
    record = {"source": source, "id": str(identifier)}
    if isinstance(summary, dict):
        session_id = summary.get("session_id")
        if session_id:
            record["session_id"] = str(session_id)
        scopes = summary.get("scopes")
        if isinstance(scopes, list):
            record["scopes"] = [str(scope) for scope in scopes]
    return record


def _candidate_sort_confidence(candidate):
    try:
        return float(candidate.get("confidence", 0))
    except (TypeError, ValueError):
        return 0.0


def _format_memory(candidate):
    payload = {
        "schema": "learned_memory.v1",
        "type": candidate["type"],
        "scope": candidate["scope"],
        "content": candidate["content"],
        "confidence": candidate["confidence"],
        "status": "active",
        "observed_at": datetime.now().isoformat(timespec="seconds"),
    }
    return json.dumps(payload, ensure_ascii=False)


def _report_date(config):
    return datetime.now(_report_timezone(config)).strftime("%Y-%m-%d")


def _report_timezone(config):
    name = getattr(config, "report_timezone", DEFAULT_REPORT_TIMEZONE) or DEFAULT_REPORT_TIMEZONE
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError:
        if name == DEFAULT_REPORT_TIMEZONE:
            return timezone(timedelta(hours=8), DEFAULT_REPORT_TIMEZONE)
        raise


def _parse_json_object(value):
    if not isinstance(value, str):
        return None
    text = value.strip()
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end < start:
        return None
    try:
        return json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return None


def _has_session_summary_evidence(value):
    if isinstance(value, dict):
        if value.get("schema") == SESSION_SUMMARY_SCHEMA:
            return True
        return any(
            _has_session_summary_evidence(value.get(key))
            for key in ("title", "type", "metadata", "content", "raw", "summary")
        )
    if isinstance(value, str):
        normalized = value.lower().replace("-", " ").replace("_", " ")
        return SESSION_SUMMARY_SCHEMA in value.lower() or "session summary" in normalized
    return False


def _document_list_items(listing):
    if not isinstance(listing, dict):
        return []
    for key in ("memories", "documents", "results"):
        value = listing.get(key)
        if isinstance(value, list):
            return [item for item in value if isinstance(item, dict)]
    return []


def _similar_candidate(candidate, routed):
    for existing in routed:
        if candidate["scope"] == existing["scope"] and _is_similar_text(candidate["content"], existing["content"]):
            return existing
    return None


def _is_similar_text(left, right):
    left_key = _similarity_key(left)
    right_key = _similarity_key(right)
    if not left_key or not right_key:
        return False
    return SequenceMatcher(None, left_key, right_key).ratio() >= SIMILARITY_THRESHOLD


def _similarity_key(value):
    if not isinstance(value, str):
        return ""
    return re.sub(r"[\W_]+", "", value.lower())


def _memory_texts_from_search_result(result):
    if not isinstance(result, dict):
        return []
    texts = []
    for item in result.get("results", []) or []:
        texts.extend(_memory_texts_from_item(item))
    return texts


def _memory_texts_from_item(item):
    if not isinstance(item, dict):
        return []
    texts = []
    for key in ("content", "summary", "title"):
        text = _text_if_memory(item.get(key))
        if text:
            texts.append(text)
    for chunk in item.get("chunks", []) or []:
        if isinstance(chunk, dict):
            text = _text_if_memory(chunk.get("content"))
            if text:
                texts.append(text)
    return texts


def _text_if_memory(value):
    if not isinstance(value, str):
        return ""
    parsed = _parse_json_object(value)
    if isinstance(parsed, dict):
        if parsed.get("schema") == "session_summary.v1":
            return ""
        return str(parsed.get("content", "")).strip()
    return value.strip()


def _redact_summary_values(value):
    if isinstance(value, str):
        return redact_sensitive(value)
    if isinstance(value, list):
        return [_redact_summary_values(item) for item in value]
    if isinstance(value, dict):
        return {key: _redact_summary_values(item) for key, item in value.items()}
    return value


def _candidate_memories_from_summaries(summaries):
    candidates = []
    for summary in summaries:
        if not isinstance(summary, dict):
            continue
        for candidate in summary.get("candidate_memories", []) or []:
            if isinstance(candidate, dict):
                candidates.append(candidate)
    return candidates
