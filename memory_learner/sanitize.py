import re


SECRET_FIELD_RE = re.compile(
    r"(?i)\b([A-Z0-9_]*(?:API[_-]?KEY|TOKEN|SECRET|PASSWORD|PASS|PWD|COOKIE|PRIVATE[_-]?KEY)[A-Z0-9_]*)\s*[:=]\s*([^\s,;]+)"
)
BEARER_RE = re.compile(r"(?i)\b(Authorization\s*:\s*Bearer\s+|Bearer\s+)([A-Za-z0-9._~+/\-]+=*)")


def redact_sensitive(value):
    if not isinstance(value, str):
        return value
    redacted = SECRET_FIELD_RE.sub(lambda match: f"{match.group(1)}=REDACTED", value)
    redacted = BEARER_RE.sub(lambda match: f"{match.group(1)}REDACTED", redacted)
    return redacted


def sensitivity_reasons(value):
    if not isinstance(value, str):
        return []
    reasons = []
    if SECRET_FIELD_RE.search(value):
        reasons.append("secret-like field")
    if BEARER_RE.search(value):
        reasons.append("bearer token")
    return reasons
