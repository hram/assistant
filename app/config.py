from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # App
    APP_NAME: str = "Personal AI Assistant"
    DEBUG: bool = False

    # Database
    DB_PATH: str = "data/assistant.db"
    SQLITE_FAST_PRAGMAS: bool = False

    # LLM
    LLM_PROVIDER: str = "claude-cli"
    CLAUDE_CLI_PATH: str = "/home/user/.local/bin/claude"
    CODEX_CLI_PATH: str = "codex"
    CODEX_MODEL: str = ""
    CODEX_SANDBOX: str = "read-only"
    CODEX_TIMEOUT_SECONDS: int = 90
    AUTO_MEMORY_EXTRACTION: bool = False

    # Worker
    CELERY_BROKER_URL: str = "redis://localhost:6379/0"
    WORKER_TICK_MINUTES: int = 15
    SCHEDULER_TICK_HOURS: int = 1

    # Integrations
    RUNNING_PORTAL_URL: str = ""
    HOME_ASSISTANT_URL: str = ""
    HOME_ASSISTANT_TOKEN: str = ""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")


settings = Settings()
