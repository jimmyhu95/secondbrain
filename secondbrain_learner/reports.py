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
    lines = [
        f"# Daily Learning Report - {safe_report.get('date', 'unknown')}",
        "",
        "## Overview",
        "",
        f"- Window hours: {safe_report.get('window_hours', 24)}",
        f"- Input summaries: {safe_report.get('input_count', 0)}",
        f"- Saved memories: {len(safe_report.get('saved', []))}",
        f"- Review items: {len(safe_report.get('review', []))}",
        f"- Rejected items: {len(safe_report.get('rejected', []))}",
        f"- Deduped items: {len(safe_report.get('deduped', []))}",
        f"- Warnings: {len(safe_report.get('warnings', []))}",
        "",
        "## Saved Memories",
        "",
    ]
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
