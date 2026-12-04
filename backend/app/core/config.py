from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    coupon_every_n_orders: int = Field(default=5, ge=1)  # N
    coupon_discount_percent: int = Field(default=10, ge=1, le=100)  # X
    database_path: Path = Path("data/checkout.db")
    db_busy_timeout_ms: int = Field(default=5000, ge=0)
    max_qty_per_line: int = Field(default=100, ge=1)
    seed_on_startup: bool = True
    log_level: str = "INFO"
