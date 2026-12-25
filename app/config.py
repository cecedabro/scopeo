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
    # Where Seerr lives inside the cluster. Pages use it as the logged-in user.
    seerr_url: str = "http://seerr.media.svc.cluster.local"
    # Only for cancelling requests and deleting titles (web/routes/manage.py). Without all three keys
    # those buttons are not there.
    radarr_url: str = "http://radarr.media.svc.cluster.local:7878"
    sonarr_url: str = "http://sonarr.media.svc.cluster.local:8989"
    radarr_api_key: str = ""
    sonarr_api_key: str = ""
    seerr_api_key: str = ""
    # The film helper (services/helper.py). It is only there with both addresses and all three keys, each of
    # at least 32 characters. The service calls back on helper_port with helper_lookup_key.
    helper_ask_url: str = ""
    helper_ask_key: str = ""
    helper_switch_url: str = ""
    helper_switch_key: str = ""
    helper_lookup_key: str = ""
    helper_port: int = 8001
    # Encrypts the stored Seerr sessions. Changing it logs everyone out of Seerr (not out of Scopeo).
    secret_key: str = "dev-only-change-me"

    timezone: str = "Europe/Amsterdam"  # for the times in the history of a request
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
