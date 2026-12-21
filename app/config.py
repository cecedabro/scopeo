"""All settings come from environment variables (or a local .env file). Secrets are never committed:
in the cluster they come from OpenBao through an ExternalSecret."""

from functools import lru_cache
from urllib.parse import urlparse

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Scopeo"
    base_url: str = "http://localhost:8000"
    database_url: str = "postgresql+psycopg://scopeo:scopeo@localhost:5432/scopeo"
    # Where Seerr lives inside the cluster. Scopeo talks to Seerr only, as the logged-in user.
    seerr_url: str = "http://seerr.media.svc.cluster.local:5055"
    # Encrypts the stored Seerr sessions. Changing it logs everyone out of Seerr (not out of Scopeo).
    secret_key: str = "dev-only-change-me"

    invite_hours: int = 48
    device_days: int = 365
    # Failed attempts allowed per window (see services/ratelimit.py).
    redeem_failures_per_10min: int = 10
    login_failures_per_ip_10min: int = 10
    login_failures_per_user_15min: int = 5

    @model_validator(mode="after")
    def _guard_production(self) -> "Settings":
        host = urlparse(self.base_url).hostname or ""
        local = host in {"localhost", "127.0.0.1", "testserver"} or host.endswith(".localhost")
        if not local and (self.secret_key == "dev-only-change-me" or len(self.secret_key) < 32):
            raise ValueError("Set SECRET_KEY to a random value of at least 32 characters")
        return self

    @property
    def secure_cookies(self) -> bool:
        return self.base_url.startswith("https://")


@lru_cache
def get_settings() -> Settings:
    return Settings()
