from decimal import Decimal
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str

    # LLM 提供方配置：通过 LLM_PROTOCOL 选择 anthropic / openai 兼容端点
    llm_protocol: str = "anthropic"
    base_url: str = ""           # 自定义代理或第三方端点（OpenAI 兼容或 Anthropic 兼容）
    secret_key: str = ""         # 自定义代理 API key；优先级高于 anthropic_api_key
    anthropic_api_key: str = ""  # 仅在 protocol=anthropic 且未提供 secret_key 时使用
    llm_model: str = "claude-sonnet-4-6"
    llm_stub: bool = False
    log_level: str = "INFO"

    tolerance: float = 0.02
    tax_rate: float = 0.13
    timing_tolerance_days: int = 3
    large_amount_threshold: Decimal = Decimal("10000")

    jwt_secret: str = "dev-change-me"  # 生产换 32+ 字节随机串
    jwt_ttl_hours: int = 8


settings = Settings()
