"""StockScout configuration — Pydantic Settings reading from env + TOML.

Priority: environment variables > ~/.stockscout/config.toml > defaults.
For development, create a .env file in the project root (gitignored).
For distribution, `stockscout init` creates the TOML file.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import tomllib
from pydantic import BaseModel
from pydantic_settings import BaseSettings, SettingsConfigDict

CONFIG_DIR = Path.home() / ".stockscout"
CONFIG_PATH = CONFIG_DIR / "config.toml"
PROJECT_ROOT = Path(__file__).resolve().parents[3]


class LLMSettings(BaseModel):
    provider: str = "ollama"
    model: str = "llama3.1"
    fallback_model: str = "claude-sonnet-4-6"
    cost_budget_usd: float = 1.0
    max_concurrent_calls: int = 5


class StockScoutSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="STOCKSCOUT_",
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",

    )

    # Data source keys
    fmp_api_key: Optional[str] = None
    edgar_user_agent: str = "StockScout chamin@blackeaglelabs.ai"

    # Observability
    langfuse_public_key: Optional[str] = None
    langfuse_secret_key: Optional[str] = None
    langfuse_host: str = "https://cloud.langfuse.com"

    # Database
    db_path: str = str(CONFIG_DIR / "stockscout.db")

    # LLM
    llm_model: str = ""
    llm_provider: str = ""
    llm: LLMSettings = LLMSettings()


def load_settings() -> StockScoutSettings:
    """Load settings from env vars, .env file, and config.toml."""
    toml_data: dict = {}
    if CONFIG_PATH.exists():
        with open(CONFIG_PATH, "rb") as f:
            toml_data = tomllib.load(f)

    # Flatten TOML sections for env override compatibility
    flat: dict = {}
    for key, val in toml_data.items():
        if isinstance(val, dict):
            for sub_key, sub_val in val.items():
                flat[f"{key}_{sub_key}"] = sub_val
        else:
            flat[key] = val

    # Map TOML keys to settings fields
    kwargs: dict = {}
    key_map = {
        "fmp_api_key": "fmp_api_key",
        "edgar_user_agent": "edgar_user_agent",
        "langfuse_public_key": "langfuse_public_key",
        "langfuse_secret_key": "langfuse_secret_key",
        "langfuse_host": "langfuse_host",
        "db_path": "db_path",
        "llm_provider": "llm",
        "llm_model": "llm",
    }

    settings = StockScoutSettings()

    if settings.llm_model:
        settings.llm.model = settings.llm_model
    if settings.llm_provider:
        settings.llm.provider = settings.llm_provider


    # Override with TOML values where present
    if "fmp_api_key" in flat:
        settings.fmp_api_key = flat["fmp_api_key"]
    if "edgar_user_agent" in flat:
        settings.edgar_user_agent = flat["edgar_user_agent"]
    if "langfuse_public_key" in flat:
        settings.langfuse_public_key = flat["langfuse_public_key"]
    if "langfuse_secret_key" in flat:
        settings.langfuse_secret_key = flat["langfuse_secret_key"]
    if "db_path" in flat:
        settings.db_path = flat["db_path"]

    # LLM section from TOML
    if "llm" in toml_data:
        llm_toml = toml_data["llm"]
        settings.llm = LLMSettings(**llm_toml)

    return settings


# Singleton for convenience
_settings: StockScoutSettings | None = None


def get_settings() -> StockScoutSettings:
    global _settings
    if _settings is None:
        _settings = load_settings()
    return _settings
