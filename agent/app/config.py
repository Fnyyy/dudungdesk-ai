from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

AGENT_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(AGENT_DIR / ".env"), env_file_encoding="utf-8", extra="ignore"
    )

    host: str = "127.0.0.1"
    port: int = 8765
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    dudung_pin_hash: str = ""
    dudung_pin: str = ""
    jwt_secret: str = ""
    session_ttl_minutes: int = Field(default=480, ge=1)
    allow_ws_query_token: bool = False

    default_quality: str = "medium"
    kill_hotkey: bool = False
    data_dir: str = str(AGENT_DIR / "data")

    # AI (Gemini-first)
    ai_provider: str = "gemini"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-helium"
    gemini_thinking_level: str = "medium"
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-sonnet-5-5"
    max_tool_rounds: int = Field(default=12, ge=1, le=50)

    # MCP / security
    mcp_config_path: str = str(AGENT_DIR / "mcp_config.json")
    mcp_start_timeout_s: float = 30.0
    approval_timeout_s: int = Field(default=60, ge=1, le=600)
    allow_policy_downgrade: bool = False

    # Rate limit login
    login_max_failures: int = 5
    login_lockout_seconds: int = 60

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def data_path(self) -> Path:
        p = Path(self.data_dir)
        p.mkdir(parents=True, exist_ok=True)
        return p


@lru_cache
def get_settings() -> Settings:
    return Settings()
