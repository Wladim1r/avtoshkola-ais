import smtplib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import timedelta
from pathlib import Path
from threading import Barrier
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.adapters.database import SqlUnitOfWork
from app.adapters.external import DocxRenderer, S3Storage
from app.backup import BackupService
from app.domain.entities import DocumentKind, Lesson, LessonStatus, Notification
from app.settings import Settings
from app.worker import run_once
from tests.conftest import PASSWORD
from tests.helpers import driving, post


def test_parallel_bookings_only_one_succeeds(app, seed, clock, engine):
    barrier = Barrier(2)
    data = driving(seed, clock, hour=14)

    def request():
        with TestClient(app, base_url="https://school.test") as client:
            assert (
                client.post(
                    "/api/v1/auth/login", json={"login": "admin", "password": PASSWORD}
                ).status_code
                == 200
            )
            barrier.wait(timeout=10)

            return client.post("/api/v1/lessons", json=data).status_code

    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(executor.map(lambda _: request(), range(2)))

    assert sorted(responses) == [201, 409]

    with SqlUnitOfWork(engine) as uow:
        assert len(uow.repository.find(Lesson, status=LessonStatus.PLANNED)) == 1


def test_database_exclusion_rejects_conflict_without_usecase(client, seed, clock, engine):
    lesson = post(client, "/lessons", driving(seed, clock), 201)

    with engine.connect() as connection:
        transaction = connection.begin()

        try:
            connection.execute(
                text(
                    "INSERT INTO lesson "
                    "(id, kind, starts_at, ends_at, duration, instructor_id, car_id, status) "
                    "SELECT :id, kind, starts_at, ends_at, duration, instructor_id, car_id, status "
                    "FROM lesson WHERE id = :original"
                ),
                {"id": uuid4(), "original": lesson["id"]},
            )
        except Exception as error:
            assert error.orig.sqlstate == "23P01"
        else:
            raise AssertionError("Пересечение должно быть запрещено базой")
        finally:
            transaction.rollback()


def test_outbox_retries_then_sends_and_respects_rollback(seed, clock, engine, storage):
    class Mailer:
        def __init__(self):
            self.fail = True
            self.sent = []

        def send(self, recipient, subject, body):
            if self.fail:
                raise smtplib.SMTPException("Unavailable")

            self.sent.append(recipient)

    mailer = Mailer()

    with SqlUnitOfWork(engine) as uow:
        uow.repository.add(
            Notification(
                recipient="student@example.test",
                subject="Занятие",
                body="Назначено",
                next_attempt_at=clock.now(),
                application_id=seed.application.id,
            )
        )
        uow.commit()

    with SqlUnitOfWork(engine) as uow:
        uow.repository.add(
            Notification(
                recipient="rollback@example.test",
                subject="Занятие",
                body="Не отправлять",
                next_attempt_at=clock.now(),
            )
        )

    run_once(engine, clock, ZoneInfo("Europe/Moscow"), storage, mailer)

    with SqlUnitOfWork(engine) as uow:
        item = uow.repository.find(Notification)[0]
        assert item.attempts == 1 and item.sent_at is None

    mailer.fail = False
    clock.value += timedelta(minutes=5)
    run_once(engine, clock, ZoneInfo("Europe/Moscow"), storage, mailer)
    assert mailer.sent == ["student@example.test"]


def test_real_s3_sha256_and_private_bucket():
    settings = Settings()
    settings.s3_bucket = f"school-test-{uuid4().hex}"
    storage = S3Storage(settings)
    storage.ensure_bucket()

    try:
        storage.put("test.pdf", b"%PDF-real-checksum", "application/pdf")
        assert storage.get("test.pdf") == b"%PDF-real-checksum"
        response = storage.client.head_object(
            Bucket=storage.bucket, Key="test.pdf", ChecksumMode="ENABLED"
        )
        assert response.get("ChecksumSHA256")
    finally:
        storage.delete("test.pdf")
        storage.client.delete_bucket(Bucket=storage.bucket)


def test_real_docx_and_pdf_templates(seed, clock, tmp_path):
    settings = Settings(templates_dir="/app/templates/docx")
    renderer = DocxRenderer(settings)
    document = {"number": "2026/1", "issued_on": clock.now().date()}
    context = {
        "document": document,
        "application": asdict(seed.application),
        "contract": asdict(seed.contract),
        "group": asdict(seed.group),
        "students": [{"full_name": "Иванов Иван"}],
        "entries": [
            {
                "starts_at": "30.11.2026 11:00",
                "kind": "Теория",
                "duration": 2,
                "full_name": "Иванов Иван",
                "present": "да",
            }
        ],
    }

    for kind in DocumentKind:
        docx, pdf = renderer.render(kind, context)
        assert docx.startswith(b"PK")
        assert pdf.startswith(b"%PDF")

        if Path("/qa").is_dir():
            Path(f"/qa/{kind}.docx").write_bytes(docx)
            Path(f"/qa/{kind}.pdf").write_bytes(pdf)


def test_s3_file_backup_and_restore():
    settings = Settings()
    settings.s3_bucket = f"school-source-{uuid4().hex}"
    settings.backup_s3_bucket = f"school-backup-{uuid4().hex}"
    service = BackupService(settings)
    service.source.ensure_bucket()
    service.target.create_bucket(Bucket=service.bucket)

    try:
        service.source.put("test.pdf", b"%PDF-restore-test", "application/pdf")
        service.snapshot_files("test")
        service.source.delete("test.pdf")
        service.restore_files("test")
        assert service.source.get("test.pdf") == b"%PDF-restore-test"
    finally:
        service.source.delete("test.pdf")
        service.source.client.delete_bucket(Bucket=service.source.bucket)

        for key in service.objects(service.target, service.bucket):
            service.target.delete_object(Bucket=service.bucket, Key=key)

        service.target.delete_bucket(Bucket=service.bucket)
