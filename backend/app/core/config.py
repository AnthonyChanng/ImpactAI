from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str = "postgresql+psycopg://impactai:impactai@localhost:5432/impactai"
    artifact_dir: Path = Path("ml/artifacts")
    peer_interval_dir: Path = Path("data/research/peer-intervals-20261017")
    cors_origins: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]
    # How long a CDN in front of the API may keep a successful GET /api response, in seconds.
    # 0, the default, sends no cache headers. The data changes only when a build or a model
    # version is imported, so a public host can set a day.
    cdn_cache_seconds: int = Field(0, ge=0)
    # Whether POST /api/analysis/coach stores each report it computes. A public host turns
    # this off: one row per performance would grow without bound.
    store_coach_reports: bool = True
    coach_llm_url: str = ""
    coach_llm_api_key: str = ""
    coach_llm_model: str = ""


settings = Settings()
