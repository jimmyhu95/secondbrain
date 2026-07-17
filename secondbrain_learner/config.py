import os
from dataclasses import dataclass
from pathlib import Path


def _bool_env(name, default=False):
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class LearnerConfig:
    mcp_url: str
    mcp_bearer_token: str
    openai_base_url: str
    openai_api_key: str
    openai_model: str
    data_dir: Path
    window_hours: int
    max_summaries: int
    auto_save_confidence: float
    review_confidence: float
    dry_run: bool
    delete_enabled: bool
    report_timezone: str = "Asia/Shanghai"
    full_audit_days: int = 7

    @classmethod
    def from_env(cls):
        return cls(
            mcp_url=os.getenv("MCP_URL", "http://127.0.0.1:8788/").rstrip("/") + "/",
            mcp_bearer_token=os.getenv("MCP_BEARER_TOKEN", ""),
            openai_base_url=os.getenv("OPENAI_BASE_URL", "").rstrip("/"),
            openai_api_key=os.getenv("OPENAI_API_KEY", ""),
            openai_model=os.getenv("OPENAI_MODEL", "gpt-5.5"),
            data_dir=Path(os.getenv("LEARNER_DATA_DIR", "/data/learning")),
            window_hours=int(os.getenv("LEARNER_WINDOW_HOURS", "24")),
            max_summaries=int(os.getenv("LEARNER_MAX_SUMMARIES", "50")),
            auto_save_confidence=float(os.getenv("LEARNER_AUTO_SAVE_CONFIDENCE", "0.85")),
            review_confidence=float(os.getenv("LEARNER_REVIEW_CONFIDENCE", "0.60")),
            dry_run=_bool_env("LEARNER_DRY_RUN", False),
            delete_enabled=_bool_env("LEARNER_DELETE_ENABLED", False),
            report_timezone=os.getenv("LEARNER_REPORT_TIMEZONE", os.getenv("TZ", "Asia/Shanghai")),
            full_audit_days=int(os.getenv("LEARNER_FULL_AUDIT_DAYS", "7")),
        )

    def ensure_dirs(self):
        for name in ("inbox", "state", "reports", "review", "logs"):
            (self.data_dir / name).mkdir(parents=True, exist_ok=True)
