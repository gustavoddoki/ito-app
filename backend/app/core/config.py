from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Carteira Universal de Beneficios"
    environment: str = "local"
    database_url: str = "sqlite:///./dev.db"
    blockchain_mode: str = "simulated"
    helius_api_key: str | None = None
    helius_rpc_url: str | None = None
    solana_cluster: str = "devnet"
    solana_fee_payer_keypair: str | None = None
    auto_create_tables: bool = True
    daily_customer_points_limit: int = 500
    daily_program_points_limit: int = 5000
    fiscal_validation_mode: str = "fixture"
    fiscal_pilot_uf: str = "PR"
    fiscal_payload_encryption_key: str | None = None
    fiscal_validation_timeout_seconds: int = 12
    fiscal_validation_max_attempts: int = 3
    fiscal_daily_claim_limit: int = 10
    fiscal_monthly_claim_limit: int = 100
    fiscal_device_daily_limit: int = 20
    fiscal_auto_process_scans: bool = False
    fiscal_mint_enabled: bool = True
    auth_secret: str = "change-me-in-production"
    qr_signing_secret: str = "change-me-in-production"
    auth_code: str = "123456"
    access_token_minutes: int = 15
    refresh_token_days: int = 30
    admin_api_key: str = "local-admin"
    daily_customer_token_limit: int = 100_000
    daily_program_token_limit: int = 1_000_000
    purchase_scan_device_daily_limit: int = 20
    helius_webhook_secret: str = "local-helius-secret"
    settlement_interval_seconds: int = 3600
    fee_payer_daily_lamports_limit: int = 10_000_000
    fee_payer_minimum_balance_lamports: int = 50_000_000
    solana_estimated_fee_lamports: int = 5000
    canonicalization_version: int = 1
    outbox_max_attempts: int = 10

    model_config = SettingsConfigDict(env_file=(".env", "backend/.env", "../.env"), env_file_encoding="utf-8", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    return Settings()
