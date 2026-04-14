from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv


load_dotenv()


_PLACEHOLDER_VALUES = {
    "",
    "<required>",
    "<user>",
    "<password>",
    "<host>",
    "<port>",
    "<database>",
    "change-me",
    "changeme",
    "replace-me",
}


def _is_placeholder(value: str) -> bool:
    normalized = value.strip()
    if normalized.lower() in _PLACEHOLDER_VALUES:
        return True
    return normalized.startswith("<") and normalized.endswith(">")


def _require_setting(name: str, value: str) -> str:
    if _is_placeholder(value):
        raise RuntimeError(
            f"{name} is required. Copy .env.example to .env and replace the placeholder before running this command."
        )
    return value


@dataclass(frozen=True)
class Settings:
    app_env: str = os.getenv("APP_ENV", "development")
    log_level: str = os.getenv("LOG_LEVEL", "INFO")
    log_format: str = os.getenv("LOG_FORMAT", "auto")
    log_service_name: str = os.getenv("LOG_SERVICE_NAME", "leilao-scraper")
    database_url: str = os.getenv("DATABASE_URL", "")
    rabbitmq_url: str = os.getenv("RABBITMQ_URL", "")
    rabbitmq_exchange: str = os.getenv("RABBITMQ_EXCHANGE", "auction.items")
    rabbitmq_dlx_exchange: str = os.getenv("RABBITMQ_DLX_EXCHANGE", "auction.items.dlx")
    rabbitmq_discovered_queue: str = os.getenv(
        "RABBITMQ_DISCOVERED_QUEUE", "auction.items.discovered"
    )
    rabbitmq_discovered_dlq: str = os.getenv(
        "RABBITMQ_DISCOVERED_DLQ", "auction.items.discovered.dlq"
    )
    rabbitmq_route_queue: str = os.getenv("RABBITMQ_ROUTE_QUEUE", "auction.items.route")
    rabbitmq_route_dlq: str = os.getenv("RABBITMQ_ROUTE_DLQ", "auction.items.route.dlq")
    rabbitmq_update_queue: str = os.getenv("RABBITMQ_UPDATE_QUEUE", "auction.items.update")
    rabbitmq_update_dlq: str = os.getenv("RABBITMQ_UPDATE_DLQ", "auction.items.update.dlq")
    rabbitmq_insert_queue: str = os.getenv("RABBITMQ_INSERT_QUEUE", "auction.items.insert")
    rabbitmq_insert_dlq: str = os.getenv("RABBITMQ_INSERT_DLQ", "auction.items.insert.dlq")
    rabbitmq_persist_queue: str = os.getenv("RABBITMQ_PERSIST_QUEUE", "auction.items.persist")
    rabbitmq_persist_dlq: str = os.getenv(
        "RABBITMQ_PERSIST_DLQ", "auction.items.persist.dlq"
    )
    rabbitmq_classify_queue: str = os.getenv(
        "RABBITMQ_CLASSIFY_QUEUE", "auction.items.classify"
    )
    rabbitmq_classify_dlq: str = os.getenv(
        "RABBITMQ_CLASSIFY_DLQ", "auction.items.classify.dlq"
    )
    rabbitmq_max_retries: int = int(os.getenv("RABBITMQ_MAX_RETRIES", "3"))
    scraper_default_max_pages: int = int(os.getenv("SCRAPER_DEFAULT_MAX_PAGES", "4"))
    scraper_detail_timeout: float = float(os.getenv("SCRAPER_DETAIL_TIMEOUT", "20"))
    scraper_source: str = os.getenv("SCRAPER_SOURCE", "leiloesbr")
    scraper_page_delay_min: float = float(os.getenv("SCRAPER_PAGE_DELAY_MIN", "3"))
    scraper_page_delay_max: float = float(os.getenv("SCRAPER_PAGE_DELAY_MAX", "7"))
    scraper_categoria_delay_min: float = float(os.getenv("SCRAPER_CATEGORIA_DELAY_MIN", "5"))
    scraper_categoria_delay_max: float = float(os.getenv("SCRAPER_CATEGORIA_DELAY_MAX", "10"))
    scraper_max_concurrency: int = int(os.getenv("SCRAPER_MAX_CONCURRENCY", "1"))
    scraper_http_max_retries: int = int(os.getenv("SCRAPER_HTTP_MAX_RETRIES", "4"))
    scraper_circuit_window_seconds: int = int(os.getenv("SCRAPER_CIRCUIT_WINDOW_SECONDS", "60"))
    scraper_circuit_max_errors: int = int(os.getenv("SCRAPER_CIRCUIT_MAX_ERRORS", "3"))
    scraper_circuit_cooldown_seconds: int = int(os.getenv("SCRAPER_CIRCUIT_COOLDOWN_SECONDS", "300"))
    loki_url: str = os.getenv("LOKI_URL", "")
    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "")
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    gemini_timeout_seconds: float = float(os.getenv("GEMINI_TIMEOUT_SECONDS", "20"))
    classifier_primary_rate_limit_cooldown_count: int = int(
        os.getenv("CLASSIFIER_PRIMARY_RATE_LIMIT_COOLDOWN_COUNT", "20")
    )
    claude_command: str = os.getenv("CLAUDE_COMMAND", "claude")
    claude_model: str = os.getenv("CLAUDE_MODEL", "claude-haiku-4-5-20251001")
    classifier_call_interval_seconds: float = float(
        os.getenv("CLASSIFIER_CALL_INTERVAL_SECONDS", "20")
    )
    heartbeat_max_age_pipeline_seconds: int = int(
        os.getenv("HEARTBEAT_MAX_AGE_PIPELINE_SECONDS", "900")
    )
    heartbeat_max_age_worker_seconds: int = int(
        os.getenv("HEARTBEAT_MAX_AGE_WORKER_SECONDS", "300")
    )
    heartbeat_max_age_api_seconds: int = int(
        os.getenv("HEARTBEAT_MAX_AGE_API_SECONDS", "300")
    )

    def require_database_url(self) -> str:
        return _require_setting("DATABASE_URL", self.database_url)

    def require_rabbitmq_url(self) -> str:
        return _require_setting("RABBITMQ_URL", self.rabbitmq_url)

    def require_gemini_api_key(self) -> str:
        return _require_setting("GEMINI_API_KEY", self.gemini_api_key)


def get_settings() -> Settings:
    return Settings()
