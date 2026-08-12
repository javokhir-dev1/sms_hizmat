from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="SMS_", extra="ignore")

    database_url: str = "sqlite:///./sms_gateway.db"

    # Telefon xabarni "band qilgan"dan keyin shuncha soniya ichida hisobot
    # bermasa, xabar qayta navbatga qaytariladi.
    claim_timeout_seconds: int = 120

    # Bitta xabar uchun maksimal urinishlar soni.
    max_attempts: int = 3

    # Bitta poll so'rovida telefon ola oladigan maksimal xabarlar soni.
    max_poll_batch: int = 20

    # Qurilma shuncha soniya ichida xabar bermasa, offline hisoblanadi.
    device_offline_after_seconds: int = 90


settings = Settings()
