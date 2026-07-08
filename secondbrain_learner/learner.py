import json
import re
from difflib import SequenceMatcher
from datetime import datetime
from pathlib import Path

from .llm import LlmClient
from .mcp_client import McpClient
from .reports import render_markdown_report, report_to_json
from .sanitize import redact_sensitive, sensitivity_reasons

SIMILARITY_THRESHOLD = 0.9


class MemoryLearner:
    def __init__(self, config, mcp=None, llm=None):
        self.config = config
        self.mcp = mcp or McpClient(config.mcp_url, config.mcp_bearer_token)
        self.llm = llm or LlmClient(config.openai_base_url, config.openai_api_key, config.openai_model)
        self._loaded_remote_document_ids = set()

    def run_once(self):
        self.config.ensure_dirs()
        summaries = self._load_summaries()
        candidates = _candidate_memories_from_summaries(summaries)
        errors = []
        if summaries:
            try:
                candidates.extend(self.llm.distill(_redact_summary_values(summaries)))
            except Exception as exc:
                errors.append(str(exc))
        report = self._route_candidates(summaries, candidates, errors)
        self._write_outputs(report)
        if not self.config.dry_run and not report["errors"]:
            self._mark_remote_documents_processed()
        return report

    def _load_summaries(self):
        summaries = []
        summaries.extend(self._load_local_inbox())
        summaries.extend(self._load_remote_summaries())
        return summaries[: self.config.max_summaries]

    def _load_local_inbox(self):
        inbox = self.config.data_dir / "inbox"
        loaded = []
        for path in sorted(inbox.glob("*.json")):
            loaded.append(json.loads(path.read_text(encoding="utf-8-sig")))
        for path in sorted(inbox.glob("*.jsonl")):
            for line in path.read_text(encoding="utf-8-sig").splitlines():
                if line.strip():
                    loaded.append(json.loads(line))
        return loaded

    def _load_remote_summaries(self):
        try:
            result = self.mcp.recall("session_summary.v1 user-approved session summary", scope=None)
        except Exception:
            return []
        remote = []
        processed_documents = self._processed_remote_document_ids()
        seen_documents = set()
        for item in result.get("results", []) if isinstance(result, dict) else []:
            document_id = item.get("documentId") or item.get("id")
            if document_id and document_id in processed_documents:
                continue
            for chunk in item.get("chunks", []) or []:
                content = chunk.get("content", "")
                parsed = _parse_json_object(content)
                if parsed and parsed.get("schema") == "session_summary.v1":
                    remote.append(parsed)
                    if document_id:
                        self._loaded_remote_document_ids.add(document_id)
                    break
            else:
                if document_id and document_id not in seen_documents:
                    seen_documents.add(document_id)
                    parsed = self._load_remote_summary_document(document_id)
                    if parsed:
                        remote.append(parsed)
                        self._loaded_remote_document_ids.add(document_id)
        return remote

    def _load_remote_summary_document(self, document_id):
        try:
            document = self.mcp.document_get(document_id)
        except Exception:
            return None
        if not isinstance(document, dict):
            return None
        for key in ("content", "raw", "summary"):
            parsed = _parse_json_object(document.get(key))
            if parsed and parsed.get("schema") == "session_summary.v1":
                return parsed
        return None

    def _processed_remote_document_ids(self):
        path = self.config.data_dir / "state" / "processed_remote_documents.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            return set()
        if not isinstance(data, list):
            return set()
        return {str(item) for item in data}

    def _mark_remote_documents_processed(self):
        if not self._loaded_remote_document_ids:
            return
        path = self.config.data_dir / "state" / "processed_remote_documents.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        processed = self._processed_remote_document_ids()
        processed.update(self._loaded_remote_document_ids)
        path.write_text(json.dumps(sorted(processed), ensure_ascii=False, indent=2), encoding="utf-8")

    def _route_candidates(self, summaries, candidates, errors):
        today = datetime.now().strftime("%Y-%m-%d")
        report = {
            "date": today,
            "window_hours": self.config.window_hours,
            "input_count": len(summaries),
            "dry_run": self.config.dry_run,
            "errors": errors,
            "warnings": [],
            "saved": [],
            "review": [],
            "rejected": [],
            "deduped": [],
            "startup_digest": [],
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
                self.mcp.save(_format_memory(normalized), normalized["scope"])
            report["saved"].append(normalized)
            routed.append(normalized)
            if normalized["scope"] in {"global:user-preferences", "global:agent-rules", "global:learning-digest"}:
                report["startup_digest"].append(content)
        return report

    def _similar_existing_memory(self, candidate):
        try:
            result = self.mcp.recall(candidate["content"], scope=candidate["scope"])
        except Exception as exc:
            return None, f"existing-memory recall failed for scope {candidate['scope']}: {exc}"
        for text in _memory_texts_from_search_result(result):
            if _is_similar_text(candidate["content"], text):
                return text, None
        return None, None

    def _write_outputs(self, report):
        date = report["date"]
        reports_dir = self.config.data_dir / "reports"
        review_dir = self.config.data_dir / "review"
        reports_dir.mkdir(parents=True, exist_ok=True)
        review_dir.mkdir(parents=True, exist_ok=True)
        (reports_dir / f"{date}.md").write_text(render_markdown_report(report), encoding="utf-8")
        (reports_dir / f"{date}.json").write_text(report_to_json(report), encoding="utf-8")
        (review_dir / f"{date}.json").write_text(
            json.dumps({"review": report["review"], "rejected": report["rejected"]}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )


def _normalize_candidate(candidate):
    return {
        "type": str(candidate.get("type", "memory")),
        "scope": str(candidate.get("scope", "global:learning-digest")),
        "content": str(candidate.get("content", "")).strip(),
        "confidence": float(candidate.get("confidence", 0)),
    }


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
