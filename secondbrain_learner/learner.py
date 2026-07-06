import json
from datetime import datetime
from pathlib import Path

from .llm import LlmClient
from .mcp_client import McpClient
from .reports import render_markdown_report, report_to_json
from .sanitize import redact_sensitive, sensitivity_reasons


class MemoryLearner:
    def __init__(self, config, mcp=None, llm=None):
        self.config = config
        self.mcp = mcp or McpClient(config.mcp_url, config.mcp_bearer_token)
        self.llm = llm or LlmClient(config.openai_base_url, config.openai_api_key, config.openai_model)

    def run_once(self):
        self.config.ensure_dirs()
        summaries = self._load_summaries()
        candidates = _candidate_memories_from_summaries(summaries)
        errors = []
        if summaries:
            try:
                candidates.extend(self.llm.distill(summaries))
            except Exception as exc:
                errors.append(str(exc))
        report = self._route_candidates(summaries, candidates, errors)
        self._write_outputs(report)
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
        for item in result.get("results", []) if isinstance(result, dict) else []:
            for chunk in item.get("chunks", []) or []:
                content = chunk.get("content", "")
                parsed = _parse_json_object(content)
                if parsed and parsed.get("schema") == "session_summary.v1":
                    remote.append(parsed)
        return remote

    def _route_candidates(self, summaries, candidates, errors):
        today = datetime.now().strftime("%Y-%m-%d")
        report = {
            "date": today,
            "window_hours": self.config.window_hours,
            "input_count": len(summaries),
            "dry_run": self.config.dry_run,
            "errors": errors,
            "saved": [],
            "review": [],
            "rejected": [],
            "startup_digest": [],
        }
        seen = set()
        for candidate in candidates:
            normalized = _normalize_candidate(candidate)
            content = normalized["content"]
            key = (normalized["scope"], content.lower())
            if key in seen:
                continue
            seen.add(key)
            reasons = sensitivity_reasons(content)
            if reasons:
                report["rejected"].append({"reason": ", ".join(reasons), "content": redact_sensitive(content)})
                continue
            if normalized["confidence"] < self.config.review_confidence:
                report["review"].append({"reason": "low confidence", **normalized})
                continue
            if normalized["confidence"] < self.config.auto_save_confidence:
                report["review"].append({"reason": "needs review", **normalized})
                continue
            if not self.config.dry_run:
                self.mcp.save(_format_memory(normalized), normalized["scope"])
            report["saved"].append(normalized)
            if normalized["scope"] in {"global:user-preferences", "global:agent-rules", "global:learning-digest"}:
                report["startup_digest"].append(content)
        return report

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


def _candidate_memories_from_summaries(summaries):
    candidates = []
    for summary in summaries:
        if not isinstance(summary, dict):
            continue
        for candidate in summary.get("candidate_memories", []) or []:
            if isinstance(candidate, dict):
                candidates.append(candidate)
    return candidates
