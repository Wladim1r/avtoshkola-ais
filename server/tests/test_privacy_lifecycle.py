from datetime import timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import text

from app.adapters.database import SqlUnitOfWork
from app.application.privacy import PrivacyService
from app.domain.entities import Evidence, StorageDeletion
from app.worker import run_once
from tests.helpers import driving, post, theory, upload


def test_personal_data_correction_unblocks_case_and_updates_account(client, seed, clock):
    request = post(
        client,
        "/privacy/requests",
        {"application_id": str(seed.application.id), "kind": "correct"},
        201,
    )
    post(client, "/lessons", driving(seed, clock), 422)
    post(client, f"/privacy/requests/{request['id']}/extend", {}, 422)
    details = {
        "full_name": "Иванов Иван Исправленный",
        "birth_date": "2000-01-01",
        "phone": "+79001234569",
        "email": "corrected@example.test",
        "identity_type": "паспорт",
        "identity_series": "1234",
        "identity_number": "123456",
        "identity_date": "2020-01-01",
        "medical_number": "1234",
        "medical_issued": str(clock.now().date()),
    }
    resolution = {"resolution": "Сведения исправлены", "corrected_details": details}
    result = post(client, f"/privacy/requests/{request['id']}/resolve", resolution)
    assert result["status"] == "resolved"
    post(client, f"/privacy/requests/{request['id']}/resolve", resolution, 422)
    post(client, "/lessons", driving(seed, clock), 201)
    export = client.get(f"/api/v1/privacy/applications/{seed.application.id}/export").json()
    assert export["application"]["full_name"] == details["full_name"]
    assert not export["application"]["blocked"]
    account = next(a for a in client.get("/api/v1/accounts").json() if a["login"] == "student")
    assert account["full_name"] == details["full_name"]
    assert account["email"] == details["email"]


def test_multiple_shared_statements_are_erased_after_retention(
    client, instructor_client, seed, clock, engine, storage
):
    statements = []

    for hour in (11, 14):
        lesson = post(client, "/lessons", theory(seed, clock, hour=hour), 201)
        evidence = upload(instructor_client, "theory_statement", clock)
        statements.append(evidence)

    clock.value = clock.value.replace(hour=13)

    for lesson, evidence in zip(
        client.get(
            "/api/v1/lessons",
            params={
                "starts_at": clock.value.replace(hour=0).isoformat(),
                "ends_at": (clock.value + timedelta(days=1)).isoformat(),
            },
        ).json(),
        statements,
        strict=True,
    ):
        post(
            instructor_client,
            f"/lessons/{lesson['id']}/complete",
            {
                "attendance": [{"student_id": str(seed.student.id), "present": True}],
                "evidence_id": evidence,
            },
        )

    termination = upload(client, "termination", clock, seed.application.id)
    post(
        client,
        f"/contracts/{seed.contract.id}/terminate",
        {"evidence_id": termination, "reason": "Завершение проверки"},
    )
    before_expiry = clock.value.replace(year=2036) - timedelta(days=1)
    clock.value = before_expiry

    with SqlUnitOfWork(engine) as uow:
        PrivacyService(uow, clock, ZoneInfo("Europe/Moscow"), None).retention()
        uow.commit()

    assert all(f"evidence/{item}" in storage.objects for item in statements)
    clock.value += timedelta(days=1)

    with SqlUnitOfWork(engine) as uow:
        PrivacyService(uow, clock, ZoneInfo("Europe/Moscow"), None).retention()
        uow.commit()

    with SqlUnitOfWork(engine) as uow:
        for item in statements:
            assert not uow.repository.get(Evidence, UUID(item)).key

        assert uow.repository.find(StorageDeletion)

    class Mailer:
        def __init__(self):
            self.recipients = []

        def send(self, recipient, subject, body):
            self.recipients.append(recipient)

    mailer = Mailer()
    run_once(engine, clock, ZoneInfo("Europe/Moscow"), storage, mailer)
    assert seed.application.email not in mailer.recipients
    assert all(f"evidence/{item}" not in storage.objects for item in statements)

    with engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM storage_deletion")).scalar_one() == 0
