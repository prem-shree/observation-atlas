from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql://atlas:atlas@localhost:5432/atlas"
    redis_url: str = "redis://localhost:6379/0"
    log_level: str = "INFO"
    migrations_dir: Path = ROOT / "database" / "migrations"
    seeds_dir: Path = ROOT / "database" / "seeds"

    # API
    admin_token: str = ""  # admin API stays closed until this is at least 24 characters
    cors_origins: str = ""  # comma separated; same-origin deployments need none
    trusted_proxies: str = "127.0.0.1"  # peers whose X-Forwarded-For is believed
    rate_limit_per_minute: int = 300
    media_rate_limit_per_minute: int = 120
    max_features: int = Field(2000, ge=100, le=5000)
    docs_enabled: bool = True

    # Ingestion
    user_agent: str = "observation-atlas/0.1"
    worker_concurrency: int = 6
    track_retention_hours: int = 48
    seed_demo: bool = False
    https_proxy: str = ""

    # Provider credentials. Read by adapters only and never returned by any endpoint.
    adsb_lol_api_key: str = ""
    adsb_hubs: str = "51.5,-0.3,250;40.7,-73.9,250;35.6,139.8,250"
    opensky_client_id: str = ""
    opensky_client_secret: str = ""

    @property
    def cors_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
