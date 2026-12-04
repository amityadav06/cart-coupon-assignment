"""Application settings, read from the environment (and `.env`) and validated at startup."""

from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration. Invalid values fail fast when the app is created."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # N: every Nth successful order reaches a new coupon milestone.
    coupon_every_n_orders: int = Field(default=5, ge=1)
    # X: percentage discount copied onto each coupon when it is generated.
    coupon_discount_percent: int = Field(default=10, ge=1, le=100)
    database_path: Path = Path("data/checkout.db")
    max_qty_per_line: int = Field(default=100, ge=1)
    seed_on_startup: bool = True
    log_level: str = "INFO"


def load_settings() -> Settings:
    """Build settings from the environment; raises a ValidationError naming any bad value."""
    return Settings()
