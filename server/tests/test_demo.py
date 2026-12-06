from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from app.adapters.database import SqlUnitOfWork
from app.adapters.demo_clock import DemoClock, configured_clock
from app.adapters.external import SystemClock
from app.domain.entities import Application, StorageDeletion
from app.settings import Settings
from app.worker import run_once
from tests.helpers import complete_training, pass_exams, post, upload


def test_demo_clock_keeps_running_and_can_advance(tmp_path, clock):
    demo = DemoClock(str(tmp_path / "clock.json"), clock)
    start = datetime.fromisoformat("2026-12-07T09:15:00+03:00")
    demo.set(start)
    clock.value += timedelta(minutes=3)
    assert demo.now() == start + timedelta(minutes=3)
    demo.set(demo.now() + timedelta(hours=4))
    clock.value += timedelta(seconds=7)
    assert demo.now() == start + timedelta(hours=4, minutes=3, seconds=7)


def test_short_retention_is_disabled_by_default():
    settings = Settings()
    assert settings.demo_retention_minutes == 0
    assert isinstance(configured_clock(settings), SystemClock)

    with pytest.raises(ValidationError):
        Settings(demo_retention_minutes=5, demo_clock_file="")


def test_frontend_receives_school_time(client, clock):
    response = client.get("/api/v1/auth/me")
    assert response.headers["X-School-Time"] == clock.now().isoformat()


@pytest.mark.parametrize("ending", ["graduate", "terminate"])
def test_demo_worker_anonymizes_five_minutes_after_completion(
    client, seed, clock, engine, storage, ending
):
    if ending == "graduate":
        complete_training(client, seed, clock)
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
            {"evidence_id": evidence, "reason": "Демонстрация расторжения"},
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
