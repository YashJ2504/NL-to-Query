from functools import lru_cache
from urllib.parse import quote_plus

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=("../.env", ".env"), extra="ignore")

    openai_api_key: str = ""
    openai_model: str = "gpt-5-mini"
    # minimal | low | medium | high for reasoning models; leave empty for non-reasoning models.
    openai_reasoning_effort: str = ""

    postgres_db: str = "store"
    postgres_user: str = "store_admin"
    postgres_password: str = "admin_pw"
    postgres_ro_user: str = "store_reader"
    postgres_ro_password: str = "reader_pw"
    postgres_host: str = "localhost"
    postgres_port: int = 5432

    mongo_db: str = "store"
    mongo_user: str = "store_admin"
    mongo_password: str = "admin_pw"
    mongo_ro_user: str = "store_reader"
    mongo_ro_password: str = "reader_pw"
    mongo_host: str = "localhost"
    mongo_port: int = 27017

    seed_force: bool = False
    cors_origins: str = "http://localhost:3000"

    # Rate limits on POST /api/query (the endpoint that spends OpenAI tokens). 0 disables.
    rate_limit_per_minute: int = 10   # per client IP, rolling 60s
    daily_question_limit: int = 500   # all clients together, per UTC day
    # Only set true behind a reverse proxy you control; otherwise clients can spoof their IP.
    trust_forwarded_for: bool = False

    # Query-path guard rails
    row_limit: int = 500
    statement_timeout_ms: int = 5000
    max_attempts: int = 3  # first try + 2 LLM-assisted fixes
    max_chain_values: int = 5000
    answer_row_sample: int = 60

    def pg_dsn(self, readonly: bool = True, driver: str = "postgresql") -> str:
        user, pw = (
            (self.postgres_ro_user, self.postgres_ro_password)
            if readonly
            else (self.postgres_user, self.postgres_password)
        )
        return (
            f"{driver}://{quote_plus(user)}:{quote_plus(pw)}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    def mongo_uri(self, readonly: bool = True) -> str:
        user, pw = (
            (self.mongo_ro_user, self.mongo_ro_password)
            if readonly
            else (self.mongo_user, self.mongo_password)
        )
        # Reader is created in the app DB; admin (root) lives in "admin".
        auth_db = self.mongo_db if readonly else "admin"
        return (
            f"mongodb://{quote_plus(user)}:{quote_plus(pw)}@{self.mongo_host}:{self.mongo_port}/"
            f"?authSource={auth_db}"
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
