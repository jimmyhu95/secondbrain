import json

from .sanitize import redact_sensitive


def _safe(value):
    if isinstance(value, str):
        return redact_sensitive(value)
    if isinstance(value, list):
        return [_safe(item) for item in value]
    if isinstance(value, dict):
        return {key: _safe(item) for key, item in value.items()}
    return value


def report_to_json(report):
    return json.dumps(_safe(report), ensure_ascii=False, indent=2, sort_keys=True)


def render_markdown_report(report):
    safe_report = _safe(report)
    recall_eval = safe_report.get("recall_eval", {})
    lines = [
        f"# Daily Learning Report - {safe_report.get('date', 'unknown')}",
        "",
        "## Overview",
        "",
        f"- Run status: {safe_report.get('run_status', 'unknown')}",
        f"- Recall evaluation: {recall_eval.get('passed', 0)}/{recall_eval.get('total', 0)}",
        f"- Window hours: {safe_report.get('window_hours', 24)}",
        f"- Input summaries: {safe_report.get('input_count', 0)}",
        f"- Saved memories: {len(safe_report.get('saved', []))}",
        f"- Review items: {len(safe_report.get('review', []))}",
        f"- Rejected items: {len(safe_report.get('rejected', []))}",
        f"- Deduped items: {len(safe_report.get('deduped', []))}",
        f"- Warnings: {len(safe_report.get('warnings', []))}",
        "",
        "## Inputs",
        "",
    ]
    inputs = safe_report.get("inputs", [])
    if inputs:
        for item in inputs:
            lines.append(f"- {item.get('source', 'unknown')}: `{item.get('id', 'unknown')}` session=`{item.get('session_id', 'unknown')}`")
    else:
        lines.append("- None")
    discovery = safe_report.get("discovery", {})
    lines.extend(
        [
            "",
            "## Discovery",
            "",
            f"- Recall candidates: {discovery.get('recall_candidates', 0)}",
            f"- Listed documents: {discovery.get('listed_documents', 0)}",
            f"- Scan mode: {discovery.get('scan_mode', 'unknown')}",
            f"- Unchanged document gets skipped: {discovery.get('document_gets_skipped_unchanged', 0)}",
            f"- Pending document gets deferred by budget: {discovery.get('document_gets_deferred_budget', 0)}",
            f"- Session summaries found: {discovery.get('session_summaries_found', 0)}",
            f"- Session summaries processed: {discovery.get('session_summaries_processed', 0)}",
            f"- Session summaries pending: {discovery.get('session_summaries_pending', 0)}",
            f"- Session summaries unparsed: {discovery.get('session_summaries_unparsed', 0)}",
            f"- Markdown session ingests normalized: {discovery.get('session_ingests_normalized', 0)}",
        ]
    )
    stats = safe_report.get("mcp_stats", {})
    llm = safe_report.get("llm", {})
    lines.extend(
        [
            "",
            "## Runtime Stats",
            "",
            f"- MCP recall calls: {stats.get('recall_calls', 0)}",
            f"- MCP document get calls: {stats.get('document_get_calls', 0)}",
            f"- MCP save calls: {stats.get('save_calls', 0)}",
            f"- MCP errors: {stats.get('errors', 0)}",
            f"- LLM called: {llm.get('called', False)}",
            f"- LLM input summaries: {llm.get('input_count', 0)}",
            f"- LLM candidate memories: {llm.get('candidate_count', 0)}",
            "",
        ]
    )
    state = safe_report.get("state", {})
    lines.extend(["## Memory State", ""])
    updated_blocks = state.get("updated_blocks", [])
    timeline_events = state.get("timeline_events", [])
    conflicts = state.get("conflicts", [])
    lines.append(f"- Updated blocks: {len(updated_blocks)}")
    lines.append(f"- Timeline events: {len(timeline_events)}")
    lines.append(f"- Conflicts: {len(conflicts)}")
    if updated_blocks:
        for item in updated_blocks:
            lines.append(f"- Block `{item.get('scope', 'unknown')}` version {item.get('version', 'unknown')}: {item.get('content', '')}")
    if conflicts:
        for item in conflicts:
            lines.append(f"- Conflict `{item.get('scope', 'unknown')}`: {item.get('reason', 'conflict')} - {item.get('content', '')}")
    lines.append("")
    profile = safe_report.get("profile", {})
    lines.extend(["## Compiled User Profile", ""])
    lines.append(f"- Compiled: {profile.get('compiled', False)}")
    if profile.get("compiled"):
        lines.append(f"- User facts: {profile.get('user_fact_count', 0)}")
        lines.append(f"- Preferences: {profile.get('preference_count', 0)}")
        lines.append(f"- Agent rules: {profile.get('agent_rule_count', 0)}")
        lines.append(f"- Projects: {profile.get('project_count', 0)}")
        lines.append(f"- Recent changes: {profile.get('recent_change_count', 0)}")
    elif profile.get("reason"):
        lines.append(f"- Reason: {profile.get('reason')}")
    lines.append("")
    lines.extend(
        [
        "## Saved Memories",
        "",
        ]
    )
    saved = safe_report.get("saved", [])
    if saved:
        for item in saved:
            lines.extend(
                [
                    f"- Scope: `{item.get('scope', 'unknown')}`",
                    f"  Type: `{item.get('type', 'memory')}`",
                    f"  Confidence: `{item.get('confidence', 0)}`",
                    f"  Content: {item.get('content', '')}",
                ]
            )
    else:
        lines.append("- None")
    lines.extend(["", "## Review Queue", ""])
    review = safe_report.get("review", [])
    if review:
        for item in review:
            lines.append(f"- {item.get('reason', 'review')}: {item.get('content', '')}")
    else:
        lines.append("- None")
    lines.extend(["", "## Rejected", ""])
    rejected = safe_report.get("rejected", [])
    if rejected:
        for item in rejected:
            lines.append(f"- {item.get('reason', 'rejected')}: {item.get('content', '')}")
    else:
        lines.append("- None")
    lines.extend(["", "## Deduped", ""])
    deduped = safe_report.get("deduped", [])
    if deduped:
        for item in deduped:
            lines.append(f"- {item.get('reason', 'duplicate')}: `{item.get('scope', 'unknown')}` - {item.get('content', '')}")
    else:
        lines.append("- None")
    lines.extend(["", "## Warnings", ""])
    warnings = safe_report.get("warnings", [])
    if warnings:
        for warning in warnings:
            lines.append(f"- {warning}")
    else:
        lines.append("- None")
    lines.extend(["", "## Agent Startup Digest", ""])
    digest = safe_report.get("startup_digest", [])
    if digest:
        for line in digest:
            lines.append(f"- {line}")
    else:
        lines.append("- No startup digest generated.")
    return "\n".join(lines) + "\n"
