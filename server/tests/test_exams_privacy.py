from datetime import timedelta
from zoneinfo import ZoneInfo

from app.adapters.database import SqlUnitOfWork
from app.application.privacy import PrivacyService
from app.domain.entities import (
    Account,
    Application,
    Evidence,
    Notification,
    Payment,
)
from tests.conftest import PASSWORD
from tests.helpers import complete_training, driving, pass_exams, post, upload


def test_exam_attempt_limits_workdays_supplement_and_annul(client, instructor_client, seed, clock):
    complete_training(client, seed, clock, instructor_client)
    path = f"/students/{seed.student.id}/exams"

    for index in range(3):
        post(client, "/auth/login", {"login": "admin", "password": PASSWORD})
        evidence = upload(client, "exam_statement", clock, seed.application.id)
        data = {
            "kind": "theory",
            "examined_on": str(clock.now().date()),
            "passed": False,
            "evidence_id": evidence,
        }
        attempt = post(client, path, data, 201)
        assert attempt["attempt_number"] == index + 1

        if index == 0:
            post(client, path, data, 422)

        days = 4 if clock.value.weekday() == 4 else 2
        clock.value += timedelta(days=days)

    post(client, "/auth/login", {"login": "admin", "password": PASSWORD})
    evidence = upload(client, "exam_statement", clock, seed.application.id)
    data = {
        "kind": "theory",
        "examined_on": str(clock.now().date()),
        "passed": True,
        "evidence_id": evidence,
    }
    post(client, path, data, 422)
    supplement_evidence = upload(client, "supplement", clock, seed.application.id)
    supplement = {
        "evidence_id": supplement_evidence,
        "signed_on": str(clock.now().date()),
        "extra_attempts": 1,
    }
    post(client, f"/contracts/{seed.contract.id}/supplements", supplement, 201)
    post(
        client,
        f"/contracts/{seed.contract.id}/supplements",
        supplement,
        409,
    )
    attempt = post(client, path, data, 201)
    assert attempt["attempt_number"] == 4
    post(client, f"/exams/{attempt['id']}/annul", {"reason": "Ошибка ведомости"})
    result = post(client, path, data, 201)
    assert result["attempt_number"] == 5


def test_refund_archive_and_anonymization_removes_personal_records(
    client, seed, clock, engine, storage
):
    evidence = upload(client, "payment", clock, seed.application.id)
    post(
        client,
        f"/contracts/{seed.contract.id}/payments",
        {
            "amount": "10000",
            "paid_on": str(clock.now().date()),
            "reference": "Чек 100",
            "evidence_id": evidence,
        },
        201,
    )
    post(client, "/documents/reference/render", {"contract_id": str(seed.contract.id)}, 201)
    termination = upload(client, "termination", clock, seed.application.id)
    contract = post(
        client,
        f"/contracts/{seed.contract.id}/terminate",
        {
            "evidence_id": termination,
            "reason": "Заявление ученика",
            "refund_reference": "Возврат 100",
        },
    )
    assert contract["refund"] == "10000.00"
    assert contract["archive_year"] == 2026
    clock.value = clock.value.replace(year=2036, month=12, day=1)

    with SqlUnitOfWork(engine) as uow:
        PrivacyService(uow, clock, ZoneInfo("Europe/Moscow"), None).retention()
        uow.commit()

    with SqlUnitOfWork(engine) as uow:
        application = uow.repository.get(Application, seed.application.id)
        account = uow.repository.get(Account, seed.student_account.id)
        assert (
            application.anonymized and not application.full_name and application.birth_date is None
        )
        assert account.password_hash is None and account.email is None and not account.full_name
        assert not uow.repository.find(Evidence, application_id=application.id)
        payment = uow.repository.find(Payment, contract_id=seed.contract.id)[0]
        assert payment.evidence_id is None
        assert not uow.repository.find(Notification, application_id=application.id)


def test_privacy_request_blocks_writes_and_retained_data_are_restricted(client, seed, clock):
    request = post(
        client,
        "/privacy/requests",
        {
            "application_id": str(seed.application.id),
            "kind": "destroy",
        },
        201,
    )
    assert request["due_on"] == "2026-12-09"
    result = post(
        client,
        f"/privacy/requests/{request['id']}/resolve",
        {
            "resolution": "Договор и оплаты подлежат хранению, данные заблокированы",
        },
    )
    assert result["status"] == "restricted"
    data = client.get(f"/api/v1/privacy/applications/{seed.application.id}/export").json()
    assert data["application"]["blocked"]
    request = post(
        client,
        "/privacy/requests",
        {
            "application_id": str(seed.application.id),
            "kind": "provide",
        },
        201,
    )
    extended = post(client, f"/privacy/requests/{request['id']}/extend", {})
    assert extended["due_on"] == "2026-12-21"
    post(
        client,
        f"/privacy/requests/{request['id']}/resolve",
        {"resolution": "Сведения предоставлены"},
    )
    assert client.get("/api/v1/privacy/requests").status_code == 200
    assert client.get("/api/v1/audit").status_code == 200


def test_reports_use_confirmed_payments_and_attendance(client, instructor_client, seed, clock):
    complete_training(client, seed, clock, instructor_client)
    evidence = upload(client, "payment", clock, seed.application.id)
    post(
        client,
        f"/contracts/{seed.contract.id}/payments",
        {
            "amount": "4000",
            "paid_on": str(clock.now().date()),
            "reference": "Чек 4000",
            "evidence_id": evidence,
        },
        201,
    )
    params = {"from_on": "2026-11-01", "to_on": "2026-12-31"}
    revenue = client.get("/api/v1/reports/revenue", params=params)
    assert revenue.status_code == 200
    assert revenue.json()[0]["net"] == "4000.00"
    load = client.get("/api/v1/reports/load", params=params).json()
    assert sum(row["completed_minutes"] for row in load if row["resource_type"] == "car") == 120
    assert client.get("/api/v1/reports/funnel", params=params).status_code == 200
    assert client.get("/api/v1/reports/progress").json()[0]["progress"]["eligible"]
    assert client.get("/api/v1/reports/signals").status_code == 200


def test_certificate_must_be_voided_before_exam_annulment(client, instructor_client, seed, clock):
    complete_training(client, seed, clock, instructor_client)
    pass_exams(client, seed, clock)
    attempts = client.get(f"/api/v1/students/{seed.student.id}/exams").json()
    document = post(
        client, "/documents/certificate/render", {"contract_id": str(seed.contract.id)}, 201
    )
    attempt = next(a for a in attempts if a["kind"] == "driving")
    post(client, f"/exams/{attempt['id']}/annul", {"reason": "Ошибка ведомости"}, 422)
    post(client, f"/documents/{document['id']}/void", {"reason": "Ошибка ведомости"})
    post(client, f"/exams/{attempt['id']}/annul", {"reason": "Ошибка ведомости"})
    post(client, f"/students/{seed.student.id}/graduate", {}, 422)
    post(client, "/documents/certificate/render", {"contract_id": str(seed.contract.id)}, 422)


def test_partial_training_refund_cancels_future_lessons_and_allows_group_close(
    client, seed, clock
):
    evidence = upload(client, "payment", clock, seed.application.id)
    post(
        client,
        f"/contracts/{seed.contract.id}/payments",
        {
            "amount": "10000",
            "paid_on": str(clock.now().date()),
            "reference": "Оплата полного курса",
            "evidence_id": evidence,
        },
        201,
    )
    post(client, f"/groups/{seed.group.id}/close", {}, 422)
    done = post(client, "/lessons", driving(seed, clock), 201)
    future_data = driving(seed, clock)
    future_data["starts_at"] = (clock.now() + timedelta(days=1, hours=3)).isoformat()
    future = post(client, "/lessons", future_data, 201)
    clock.value = clock.value.replace(hour=13)
    post(
        client,
        f"/lessons/{done['id']}/complete",
        {"attendance": [{"student_id": str(seed.student.id), "present": True}]},
    )
    termination = upload(client, "termination", clock, seed.application.id)
    data = {"evidence_id": termination, "reason": "Расторжение после половины курса"}
    post(client, f"/contracts/{seed.contract.id}/terminate", data, 422)
    data["refund_reference"] = "Возврат по чеку 1"
    result = post(client, f"/contracts/{seed.contract.id}/terminate", data)
    assert result["refund"] == "5000.00"
    lessons = client.get(
        "/api/v1/lessons",
        params={
            "starts_at": clock.now().replace(hour=0).isoformat(),
            "ends_at": (clock.now() + timedelta(days=2)).isoformat(),
        },
    ).json()
    assert next(item for item in lessons if item["id"] == future["id"])["status"] == "cancelled"
    result = post(client, f"/groups/{seed.group.id}/close", {})
    assert result["closed"]
