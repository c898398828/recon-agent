from decimal import Decimal
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    anthropic_api_key: str = ""
    llm_model: str = "claude-sonnet-4-6"
    llm_stub: bool = False
    log_level: str = "INFO"

    tolerance: float = 0.02
    tax_rate: float = 0.13
    timing_tolerance_days: int = 3
    large_amount_threshold: Decimal = Decimal("10000")


settings = Settings()
