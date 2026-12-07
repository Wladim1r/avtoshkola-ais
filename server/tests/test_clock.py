from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from app.adapters.clock import AdjustableClock, configured_clock
from app.adapters.database import SqlUnitOfWork
from app.adapters.external import SystemClock
from app.domain.entities import Application, StorageDeletion
from app.settings import Settings
from app.worker import run_once
from tests.helpers import complete_training, pass_exams, post, upload


def test_clock_keeps_running_and_can_advance(tmp_path, clock):
    adjustable = AdjustableClock(str(tmp_path / "clock.json"), clock)
    assert adjustable.now() == clock.now()

    start = datetime.fromisoformat("2026-12-07T09:15:00+03:00")
    adjustable.set(start)
    clock.value += timedelta(minutes=3)
    assert adjustable.now() == start + timedelta(minutes=3)

    adjustable.set(adjustable.now() + timedelta(hours=4))
    clock.value += timedelta(seconds=7)
    assert adjustable.now() == start + timedelta(hours=4, minutes=3, seconds=7)


def test_backups_use_storage_credentials_by_default():
    settings = Settings(
        s3_access_key="storage-key",
        s3_secret_key="storage-secret",
        backup_s3_key="",
        backup_s3_key_secret="",
    )

    assert settings.backup_s3_key == "storage-key"
    assert settings.backup_s3_key_secret == "storage-secret"


def test_short_retention_is_disabled_by_default():
    settings = Settings()
    assert settings.retention_minutes == 0
    assert isinstance(configured_clock(settings), SystemClock)

    with pytest.raises(ValidationError):
        Settings(retention_minutes=5, clock_file="")


def test_frontend_receives_school_time(client, clock):
    response = client.get("/api/v1/auth/me")
    assert response.headers["X-School-Time"] == clock.now().isoformat()


@pytest.mark.parametrize("ending", ["graduate", "terminate"])
def test_worker_anonymizes_five_minutes_after_completion(
    client, instructor_client, seed, clock, engine, storage, ending
):
    if ending == "graduate":
        complete_training(client, seed, clock, instructor_client)
        pass_exams(client, seed, clock)
        document = post(
            client, "/documents/certificate/render", {"contract_id": str(seed.contract.id)}, 201
        )
        evidence = upload(client, "certificate", clock, seed.application.id)
        post(client, f"/documents/{document['id']}/sign", {"evidence_id": evidence})
        post(client, f"/students/{seed.student.id}/graduate", {})
    else:
        evidence = upload(client, "termination", clock, seed.application.id)
        post(
            client,
            f"/contracts/{seed.contract.id}/terminate",
            {"evidence_id": evidence, "reason": "Расторжение договора"},
        )

    class Mailer:
        def send(self, recipient, subject, body):
            pass

    clock.value += timedelta(minutes=5) - timedelta(seconds=1)
    run_once(engine, clock, ZoneInfo("Europe/Moscow"), storage, Mailer(), 5)

    with SqlUnitOfWork(engine) as uow:
        assert not uow.repository.get(Application, seed.application.id).anonymized

    clock.value += timedelta(seconds=1)
    run_once(engine, clock, ZoneInfo("Europe/Moscow"), storage, Mailer(), 5)

    with SqlUnitOfWork(engine) as uow:
        assert uow.repository.get(Application, seed.application.id).anonymized
        assert not uow.repository.find(StorageDeletion)
