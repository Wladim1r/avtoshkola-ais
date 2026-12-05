import hashlib
from datetime import datetime, timedelta

from app.adapters.database import SqlUnitOfWork
from app.domain.entities import Application, Attendance, Contract, Document, Student
from tests.helpers import complete_training, driving, pass_exams, post, theory, upload


def test_application_contract_payment_enrollment(client, seed, clock):
    application = post(
        client,
        "/applications",
        {
            "full_name": "Петров Пётр",
            "birth_date": "2000-01-01",
            "phone": "+79001234568",
            "category": "B",
            "expected_end": str(seed.group.ends_on),
            "email": "petr@example.test",
        },
        201,
    )
    application_id = application["id"]
    post(client, f"/applications/{application_id}/review", {"status": "review"})
    response = client.put(
        f"/api/v1/applications/{application_id}/details",
        json={
            "full_name": "Петров Пётр",
            "birth_date": "2000-01-01",
            "phone": "+79001234568",
            "email": "petr@example.test",
            "identity_type": "паспорт",
            "identity_series": "1234",
            "identity_number": "123457",
            "identity_date": "2020-01-01",
            "medical_number": "1235",
            "medical_issued": str(clock.now().date()),
        },
    )
    assert response.status_code == 200, response.text
    post(client, f"/applications/{application_id}/review", {"status": "contract"})
    contract = post(
        client,
        "/contracts",
        {
            "application_id": application_id,
            "group_id": str(seed.group.id),
            "tariff_id": str(seed.tariff.id),
        },
        201,
    )
    contract_id = contract["id"]
    payment_evidence = upload(client, "payment", clock, application_id)
    payment = {
        "amount": "5000",
        "paid_on": str(clock.now().date()),
        "reference": "Чек 42",
        "evidence_id": payment_evidence,
    }
    post(client, f"/contracts/{contract_id}/payments", payment, 422)
    contract_evidence = upload(client, "contract", clock, application_id)
    post(
        client,
        f"/contracts/{contract_id}/sign",
        {
            "evidence_id": contract_evidence,
            "signed_on": str(clock.now().date()),
        },
    )
    credentials = {"login": "petr", "temporary_password": "temporary-password"}
    post(client, f"/contracts/{contract_id}/enroll", credentials, 422)
    post(client, f"/contracts/{contract_id}/payments", payment, 201)
    post(client, f"/contracts/{contract_id}/payments", payment, 409)
    student = post(client, f"/contracts/{contract_id}/enroll", credentials, 201)
    assert student["group_id"] == str(seed.group.id)
    assert client.get(f"/api/v1/contracts/{contract_id}/payments").json()[0]["amount"] == "5000.00"
    post(client, f"/contracts/{contract_id}/enroll", credentials, 409)


def test_attendance_hours_exams_certificate_archive(client, seed, clock, engine):
    assert not client.get(f"/api/v1/students/{seed.student.id}/progress").json()["eligible"]
    complete_training(client, seed, clock)
    progress = client.get(f"/api/v1/students/{seed.student.id}/progress").json()
    assert progress["theory_hours"] == 2
    assert progress["driving_hours"] == 2
    assert progress["eligible"]
    pass_exams(client, seed, clock)
    document = post(
        client, "/documents/certificate/render", {"contract_id": str(seed.contract.id)}, 201
    )
    assert client.get(f"/api/v1/documents/{document['id']}/file").content.startswith(b"%PDF")
    evidence_id = upload(client, "certificate", clock, seed.application.id)
    post(client, f"/documents/{document['id']}/sign", {"evidence_id": evidence_id})
    result = post(client, f"/students/{seed.student.id}/graduate", {})
    assert result["archive_year"] == 2026
    assert result["status"] == "graduated"

    with SqlUnitOfWork(engine) as uow:
        for entity, entity_id in (
            (Application, seed.application.id),
            (Student, seed.student.id),
            (Contract, seed.contract.id),
            (Document, document["id"]),
        ):
            record = uow.repository.get(entity, entity_id)
            assert record.archive_year == 2026

        for record in uow.repository.find(Attendance, student_id=seed.student.id):
            assert record.archive_year == 2026

    response = client.post(
        "/api/v1/auth/login", json={"login": "student", "password": "test-admin-password"}
    )
    assert response.status_code == 401


def test_document_integrity_and_void(client, seed, clock, storage):
    evidence_id = upload(client, "payment", clock, seed.application.id)
    original = client.get(f"/api/v1/evidence/{evidence_id}/file")
    assert original.status_code == 200
    assert hashlib.sha256(original.content).hexdigest()
    storage.objects[f"evidence/{evidence_id}"] = b"modified"
    assert client.get(f"/api/v1/evidence/{evidence_id}/file").status_code == 409

    for kind in ("contract", "order", "reference", "group_journal"):
        data = (
            {"group_id": str(seed.group.id)}
            if kind == "group_journal"
            else {"contract_id": str(seed.contract.id)}
        )
        document = post(client, f"/documents/{kind}/render", data, 201)
        assert client.get(f"/api/v1/documents/{document['id']}/file?format=docx").content == b"DOCX"
        post(client, f"/documents/{document['id']}/void", {"reason": "Ошибка реквизитов"})


def test_reschedule_is_atomic_and_keeps_history(client, seed, clock, engine):
    original = post(client, "/lessons", driving(seed, clock, hour=14), 201)
    slots = client.get(f"/api/v1/lessons/{original['id']}/reschedule-slots").json()
    assert slots
    assert all(
        datetime.fromisoformat(slot["starts_at"]) != datetime.fromisoformat(original["starts_at"])
        or slot["car_id"] != original["car_id"]
        for slot in slots
    )
    replacement = post(
        client,
        f"/lessons/{original['id']}/reschedule",
        {
            "starts_at": clock.now().replace(hour=13).isoformat(),
            "reason": "Перенос по просьбе ученика",
        },
    )
    assert replacement["previous_id"] == original["id"]
    records = client.get(
        "/api/v1/lessons",
        params={
            "starts_at": clock.now().isoformat(),
            "ends_at": (clock.now() + timedelta(days=1)).isoformat(),
        },
    ).json()
    assert {record["status"] for record in records} == {"planned", "rescheduled"}
    post(
        client,
        f"/lessons/{original['id']}/reschedule",
        {
            "starts_at": clock.now().replace(hour=15).isoformat(),
            "reason": "Ещё раз",
        },
        422,
    )


def test_theory_blocks_driving_and_adjacent_intervals_are_allowed(client, seed, clock):
    post(client, "/lessons", theory(seed, clock), 201)
    data = driving(seed, clock, hour=12)
    conflict = post(client, "/lessons", data, 409)
    assert conflict["details"]["slots"]
    data["starts_at"] = clock.now().replace(hour=9, minute=30).isoformat()
    post(client, "/lessons", data, 201)


def test_maintenance_absence_and_schedule_changes(client, seed, clock):
    maintenance = post(
        client,
        f"/cars/{seed.car.id}/maintenance",
        {
            "service_date": str(clock.now().date()),
        },
        201,
    )
    post(client, "/lessons", driving(seed, clock), 409)
    assert client.delete(f"/api/v1/maintenance/{maintenance['id']}").status_code == 204
    absence = post(
        client,
        f"/instructors/{seed.instructor.id}/absences",
        {
            "starts_at": clock.now().replace(hour=10).isoformat(),
            "ends_at": clock.now().replace(hour=12).isoformat(),
        },
        201,
    )
    post(client, "/lessons", driving(seed, clock), 409)
    assert client.delete(f"/api/v1/absences/{absence['id']}").status_code == 204
    lesson = post(client, "/lessons", driving(seed, clock), 201)
    assert client.patch(f"/api/v1/cars/{seed.car.id}", json={"active": False}).status_code == 409
    post(client, f"/lessons/{lesson['id']}/cancel", {"reason": "ТО"})
    assert client.patch(f"/api/v1/cars/{seed.car.id}", json={"active": False}).status_code == 200
