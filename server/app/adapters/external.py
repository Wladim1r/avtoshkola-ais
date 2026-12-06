import base64
import hashlib
import smtplib
import subprocess
import tomllib
from datetime import UTC, datetime
from email.message import EmailMessage
from io import BytesIO
from pathlib import Path
from string import Template
from tempfile import TemporaryDirectory

import bcrypt
import boto3
from botocore.exceptions import ClientError
from docxtpl import DocxTemplate

from app.application.dto import EmailContent
from app.application.ports import (
    Clock,
    DocumentRenderer,
    EmailRenderer,
    Mailer,
    ObjectStorage,
    PasswordHasher,
)
from app.domain.rules import BusinessError, require
from app.settings import Settings


class SystemClock(Clock):
    def now(self) -> datetime:
        return datetime.now(UTC)


class BcryptHasher(PasswordHasher):
    def hash(self, password: str) -> str:
        encoded = password.encode()

        require(len(encoded) <= 72, "Пароль должен занимать не более 72 байт UTF-8")

        return bcrypt.hashpw(encoded, bcrypt.gensalt()).decode()

    def verify(self, password: str, hashed: str) -> bool:
        if len(password.encode()) > 72:
            return False

        return bcrypt.checkpw(password.encode(), hashed.encode())


class S3Storage(ObjectStorage):
    def __init__(self, settings: Settings):
        self.bucket = settings.s3_bucket
        self.client = boto3.client(
            "s3",
            endpoint_url=settings.s3_endpoint,
            aws_access_key_id=settings.s3_access_key,
            aws_secret_access_key=settings.s3_secret_key,
            region_name=settings.s3_region,
        )

    def ensure_bucket(self):
        try:
            self.client.head_bucket(Bucket=self.bucket)
        except ClientError as error:
            code = error.response["Error"]["Code"]

            if code not in ("404", "NoSuchBucket"):
                raise

            self.client.create_bucket(Bucket=self.bucket)

    def put(self, key: str, data: bytes, content_type: str):
        checksum = base64.b64encode(hashlib.sha256(data).digest()).decode()
        self.client.put_object(
            Bucket=self.bucket,
            Key=key,
            Body=data,
            ContentType=content_type,
            ChecksumSHA256=checksum,
        )

    def get(self, key: str) -> bytes:
        return self.client.get_object(Bucket=self.bucket, Key=key)["Body"].read()

    def delete(self, key: str):
        self.client.delete_object(Bucket=self.bucket, Key=key)


class DocxRenderer(DocumentRenderer):
    def __init__(self, settings: Settings):
        self.templates_dir = Path(settings.templates_dir)
        self.libreoffice = settings.libreoffice

    def render(self, template: str, context: dict) -> tuple[bytes, bytes]:
        source = self.templates_dir / f"{template}.docx"

        require(source.is_file(), "Шаблон не найден", 404)

        document = DocxTemplate(str(source))
        document.render(context, autoescape=True)
        output = BytesIO()
        document.save(output)
        docx = output.getvalue()

        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            target = root / "document.docx"
            target.write_bytes(docx)
            profile = (root / "profile").as_uri()

            try:
                subprocess.run(
                    [
                        self.libreoffice,
                        f"-env:UserInstallation={profile}",
                        "--headless",
                        "--convert-to",
                        "pdf",
                        "--outdir",
                        str(root),
                        str(target),
                    ],
                    check=True,
                    timeout=30,
                    capture_output=True,
                )
                pdf = (root / "document.pdf").read_bytes()
            except (OSError, subprocess.SubprocessError) as error:
                raise BusinessError("Преобразование документа временно недоступно", 503) from error

        return docx, pdf


class FileEmailRenderer(EmailRenderer):
    def __init__(self, settings: Settings):
        self.templates_dir = Path(settings.email_templates_dir)

    def render(self, template: str, context: dict[str, str]) -> EmailContent:
        source = self.templates_dir / f"{template}.toml"

        try:
            with source.open("rb") as file:
                values = tomllib.load(file)

            subject = Template(values["subject"]).substitute(context)
            body = Template(values["body"]).substitute(context)
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise BusinessError("Шаблон письма недоступен или содержит ошибку", 503) from error

        require(
            bool(subject.strip())
            and "\n" not in subject
            and "\r" not in subject
            and bool(body.strip()),
            "Некорректная тема или текст письма",
            503,
        )

        return EmailContent(subject=subject, body=body)


class SmtpMailer(Mailer):
    def __init__(self, settings: Settings):
        self.settings = settings

    def send(self, recipient: str, subject: str, body: str):
        message = EmailMessage()
        message["From"] = self.settings.smtp_from
        message["To"] = recipient
        message["Subject"] = subject
        message.set_content(body)

        with smtplib.SMTP(self.settings.smtp_host, self.settings.smtp_port, timeout=15) as client:
            if self.settings.smtp_starttls:
                client.starttls()

            if self.settings.smtp_user:
                client.login(self.settings.smtp_user, self.settings.smtp_password)

            client.send_message(message)
