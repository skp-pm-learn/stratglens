from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# Project root (two levels up from this file: app/config.py -> app/ -> repo root)
ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"


class Settings(BaseSettings):
    """Application settings.

    All values can be overridden via environment variables prefixed with
    ``STRATGLENS_`` or an ``.env`` file. Secrets (API keys) have empty defaults
    so the app imports and runs offline; features that need them fail loudly
    only when actually exercised.
    """

    # --- Meta ---
    app_name: str = "stratglens-api"
    debug: bool = False

    # --- LLM / Claude Agent SDK ---
    anthropic_api_key: str = ""
    # Orchestrator / synthesis model (most capable).
    orchestrator_model: str = "claude-opus-5-5"
    # Research subagents + LLM-as-judge (cheaper/faster).
    worker_model: str = "claude-sonnet-5-5"
    judge_model: str = "claude-sonnet-5-5"

    # --- Observability (Langfuse) ---
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_host: str = "https://cloud.langfuse.com"
    langfuse_enabled: bool = False

    # --- Persistence ---
    database_url: str = f"sqlite+aiosqlite:///{(DATA_DIR / 'stratglens.db').as_posix()}"
    # Synchronous URL (same file) for migrations / table creation / sync tooling.
    sync_database_url: str = f"sqlite:///{(DATA_DIR / 'stratglens.db').as_posix()}"
    vector_dir: str = (DATA_DIR / "chroma").as_posix()

    # --- Harness safety caps (enforced by guardrail hooks) ---
    max_tool_calls_per_run: int = 60
    max_fetches_per_run: int = 40
    max_usd_per_run: float = 5.0
    # Domains the WebFetch tool may read ([] = allow all public hosts).
    fetch_allowed_domains: list[str] = []
    fetch_blocked_domains: list[str] = []

    # --- Claude Code OpenTelemetry (Layer A: native CLI telemetry) ---
    # When enabled, the harness passes OTel env vars to the Claude Code CLI
    # subprocess the Agent SDK drives, so it emits token/cost/tool metrics +
    # events. Export them to any OTel backend (console for local debugging,
    # otlp for a collector / Grafana / Honeycomb / Datadog, etc.).
    otel_enabled: bool = False
    otel_metrics_exporter: str = "otlp"  # otlp | console | prometheus
    otel_logs_exporter: str = "otlp"  # otlp | console
    otel_exporter_otlp_endpoint: str = "http://localhost:4317"
    otel_exporter_otlp_protocol: str = "grpc"  # grpc | http/protobuf
    otel_metric_export_interval_ms: int = 10000

    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="STRATGLENS_",
        extra="ignore",
    )


settings = Settings()
