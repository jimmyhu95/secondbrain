import re


SECRET_FIELD_RE = re.compile(
    r"(?i)\b([A-Z0-9_]*(?:API[_-]?KEY|TOKEN|SECRET|PASSWORD|PASS|PWD|COOKIE|PRIVATE[_-]?KEY)[A-Z0-9_]*)\s*[:=]\s*([^\s,;]+)"
)
BEARER_RE = re.compile(r"(?i)\b(Authorization\s*:\s*Bearer\s+|Bearer\s+)([A-Za-z0-9._~+/\-]+=*)")
RAW_API_KEY_RE = re.compile(r"\b(?:AIzaSy[A-Za-z0-9_-]{20,}|sk-[A-Za-z0-9_-]{20,})\b")


def redact_sensitive(value):
    if not isinstance(value, str):
        return value
    redacted = SECRET_FIELD_RE.sub(lambda match: f"{match.group(1)}=REDACTED", value)
    redacted = BEARER_RE.sub(lambda match: f"{match.group(1)}REDACTED", redacted)
    redacted = RAW_API_KEY_RE.sub("REDACTED_API_KEY", redacted)
    return redacted


def sensitivity_reasons(value):
    if not isinstance(value, str):
        return []
    reasons = []
    if SECRET_FIELD_RE.search(value):
        reasons.append("secret-like field")
    if BEARER_RE.search(value):
        reasons.append("bearer token")
    if RAW_API_KEY_RE.search(value):
        reasons.append("raw api key")
    return reasons
