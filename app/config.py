"""Application settings, read from environment variables (.env supported).

Every setting has a safe default so the app runs with no .env at all
(offline AI mode, export-only sending, local SQLite file).
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def _list(value: str) -> list[str]:
    return [v.strip().lower() for v in value.split(",") if v.strip()]


# The app itself uses these statuses (scoring, dashboard, unsubscribe...), so they always exist.
BUILT_IN_STATUSES = ["new", "contacted", "replied", "qualified", "won", "lost", "unsubscribed"]


def _statuses(value: str) -> list[str]:
    """Statuses from .env in the order typed, plus any built-in ones that were left out."""
    return list(dict.fromkeys(_list(value) + BUILT_IN_STATUSES))


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return default


@dataclass
class Settings:
    database_url: str = field(
        default_factory=lambda: os.getenv(
            "DATABASE_URL", f"sqlite:///{BASE_DIR / 'data' / 'leads.db'}"
        )
    )

    # --- Your business (used by scoring and message generation) ---
    business_name: str = field(default_factory=lambda: os.getenv("BUSINESS_NAME", "AutomateCo (demo)"))
    business_offer: str = field(
        default_factory=lambda: os.getenv(
            "BUSINESS_OFFER",
            "workflow automation that removes repetitive manual work such as data entry, "
            "reporting and follow-up emails",
        )
    )
    sender_name: str = field(default_factory=lambda: os.getenv("SENDER_NAME", "Sales Team"))
    sender_email: str = field(default_factory=lambda: os.getenv("SENDER_EMAIL", "sales@automateco.example"))
    target_industries: list[str] = field(
        default_factory=lambda: _list(
            os.getenv("TARGET_INDUSTRIES", "e-commerce,logistics,healthcare,real estate,education,retail")
        )
    )
    ideal_min_employees: int = field(default_factory=lambda: _int("IDEAL_MIN_EMPLOYEES", 11))
    ideal_max_employees: int = field(default_factory=lambda: _int("IDEAL_MAX_EMPLOYEES", 500))
    followup_days: int = field(default_factory=lambda: _int("FOLLOWUP_DAYS", 3))

    # --- Lead pipeline and sending limit ---
    lead_statuses: list[str] = field(default_factory=lambda: _statuses(os.getenv("LEAD_STATUSES", "")))
    daily_send_limit: int = field(default_factory=lambda: _int("DAILY_SEND_LIMIT", 50))

    # --- AI provider: "offline" (default), "gemini", "groq" or "ollama" ---
    ai_provider: str = field(default_factory=lambda: os.getenv("AI_PROVIDER", "offline").lower())
    gemini_api_key: str = field(default_factory=lambda: os.getenv("GEMINI_API_KEY", ""))
    gemini_model: str = field(default_factory=lambda: os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite"))
    groq_api_key: str = field(default_factory=lambda: os.getenv("GROQ_API_KEY", ""))
    groq_model: str = field(default_factory=lambda: os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"))
    ollama_url: str = field(default_factory=lambda: os.getenv("OLLAMA_URL", "http://localhost:11434"))
    ollama_model: str = field(default_factory=lambda: os.getenv("OLLAMA_MODEL", "llama3.2"))
    ai_timeout_seconds: int = field(default_factory=lambda: _int("AI_TIMEOUT_SECONDS", 30))

    # --- Optional SMTP sending (only approved messages can ever be sent) ---
    smtp_host: str = field(default_factory=lambda: os.getenv("SMTP_HOST", ""))
    smtp_port: int = field(default_factory=lambda: _int("SMTP_PORT", 587))
    smtp_username: str = field(default_factory=lambda: os.getenv("SMTP_USERNAME", ""))
    smtp_password: str = field(default_factory=lambda: os.getenv("SMTP_PASSWORD", ""))
    smtp_use_tls: bool = field(default_factory=lambda: os.getenv("SMTP_USE_TLS", "true").lower() == "true")

    # --- Optional login (HTTP Basic). Leave empty for local single-user use. ---
    app_username: str = field(default_factory=lambda: os.getenv("APP_USERNAME", ""))
    app_password: str = field(default_factory=lambda: os.getenv("APP_PASSWORD", ""))

    max_upload_mb: int = field(default_factory=lambda: _int("MAX_UPLOAD_MB", 5))

    @property
    def smtp_enabled(self) -> bool:
        return bool(self.smtp_host and self.smtp_username and self.smtp_password)


settings = Settings()
