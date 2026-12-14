from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=("../.env", ".env"), env_file_encoding="utf-8", extra="ignore"
    )

    app_password: str = Field(min_length=1)
    secret_key: str = Field(min_length=16)
    # Encrypts third-party logins (JKU). Unset = the Connections feature is off.
    credentials_key: str | None = Field(default=None, min_length=32)
    # Contact for Web Push (VAPID "sub" claim), e.g. mailto:you@example.com.
    push_contact: str = "mailto:drift@localhost"

    anthropic_api_key: str | None = None
    anthropic_model: str = "claude-sonnet-5-5"

    data_dir: Path = Path("./data")
    static_dir: Path | None = None

    cookie_secure: bool = True
    cookie_name: str = "lp_session"
    session_ttl_days: int = 30
    max_upload_mb: int = 50
    extract_chunk_pages: int = 8
    log_level: str = "info"
    # LearnHarness (planning/teaching service). Public URL the browser opens, e.g.
    # https://lh.example.com; empty = integration off. LEARNHARNESS_API_URL overrides the address
    # Drift's server uses (e.g. http://127.0.0.1:3100 locally); defaults to the public URL.
    # Drift's own public origin (e.g. https://study.example.com). Needed when Traefik reaches the
    # LearnHarness gate over the internal network, where the request does not carry it.
    public_url: str | None = None
    learnharness_url: str | None = None
    learnharness_api_url: str | None = None
    # Where Drift's uploads folder is mounted inside the LearnHarness container (e.g. /drift-docs).
    # Set: sessions name the subject's PDFs by path so LearnHarness can read them. Empty: titles only.
    learnharness_docs_dir: str | None = None
    # Periodic background tasks (sync, maintenance). Off in tests.
    scheduler_enabled: bool = True

    @field_validator(
        "credentials_key",
        "learnharness_url",
        "learnharness_api_url",
        "learnharness_docs_dir",
        "public_url",
        mode="before",
    )
    @classmethod
    def _blank_is_unset(cls, value: str | None) -> str | None:
        return value or None

    @field_validator("data_dir", mode="after")
    @classmethod
    def _ensure_dirs(cls, value: Path) -> Path:
        value.mkdir(parents=True, exist_ok=True)
        (value / "uploads").mkdir(exist_ok=True)
        return value

    @property
    def database_url(self) -> str:
        return f"sqlite:///{(self.data_dir / 'app.db').as_posix()}"

    @property
    def uploads_dir(self) -> Path:
        return self.data_dir / "uploads"


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
