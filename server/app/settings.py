from typing import Self

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://school:school@localhost:5432/school"
    timezone: str = "Europe/Moscow"
    allowed_origins: list[str] = ["https://localhost:8443", "http://localhost:5173"]
    cookie_secure: bool = True
    bootstrap_login: str = "admin"
    bootstrap_password: str = ""
    s3_endpoint: str = "http://s3:9000"
    s3_access_key: str = ""
    s3_secret_key: str = ""
    s3_bucket: str = "school-documents"
    s3_region: str = "us-east-1"
    smtp_host: str = "mail"
    smtp_port: int = 1025
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "school@localhost"
    smtp_starttls: bool = False
    templates_dir: str = "/app/templates/docx"
    email_templates_dir: str = "/app/templates/emails"
    libreoffice: str = "/usr/bin/libreoffice"
    max_upload_bytes: int = 10 * 1024 * 1024
    backup_s3_url: str = "http://s3:9000"
    backup_s3_bucket: str = "school-backups"
    backup_s3_key: str = ""
    backup_s3_key_secret: str = ""
    backup_s3_region: str = "us-east-1"
    clock_file: str = ""
    retention_minutes: int = Field(default=0, ge=0)

    @model_validator(mode="after")
    def validate_settings(self) -> Self:
        if not self.backup_s3_key:
            self.backup_s3_key = self.s3_access_key

        if not self.backup_s3_key_secret:
            self.backup_s3_key_secret = self.s3_secret_key

        if self.retention_minutes and not self.clock_file:
            raise ValueError("Ускоренное обезличивание требует CLOCK_FILE")

        return self
