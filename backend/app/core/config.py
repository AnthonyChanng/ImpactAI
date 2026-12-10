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
    # Requests allowed in 60 seconds, for a public host; 0, the default, is no limit. "Reads"
    # are GET requests under /api and "compute" is the POST requests under /api/analysis, which
    # run a model on every call. The client limits are per caller address and the total limits
    # are for all callers together. See backend/app/core/rate_limit.py.
    rate_limit_client_reads: int = Field(0, ge=0)
    rate_limit_client_compute: int = Field(0, ge=0)
    rate_limit_total_reads: int = Field(0, ge=0)
    rate_limit_total_compute: int = Field(0, ge=0)
    # A value only the site's proxy knows, for a public host. When set, a request under /api
    # must carry it in the X-Origin-Secret header or is refused with 403, so the API cannot be
    # called around the proxy and its copies. Empty, the default, is no check.
    origin_secret: str = ""
    coach_llm_url: str = ""
    coach_llm_api_key: str = ""
    coach_llm_model: str = ""


settings = Settings()
