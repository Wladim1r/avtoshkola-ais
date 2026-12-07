from datetime import timedelta
from zoneinfo import ZoneInfo

import pytest

from app.adapters.database import SqlUnitOfWork
from app.application.privacy import PrivacyService
from app.domain.entities import Application, Category, StudyGroup
from tests.helpers import driving, post, theory, upload


@pytest.mark.parametrize("category,birth", [("A", "2009-12-31"), ("B", "2010-12-31")])
def test_application_rejects_insufficient_age(client, seed, engine, category, birth):
    with SqlUnitOfWork(engine) as uow:
        group = uow.repository.get(StudyGroup, seed.group.id)
        group.category = Category(category)
        uow.commit()

    response = post(
        client,
        "/applications",
        {
            "full_name": "Абитуриент",
            "birth_date": birth,
            "email": "applicant@example.test",
            "phone": "+79001234567",
            "category": category,
        },
        422,
    )
    assert response["message"] == "Недостаточный возраст к окончанию обучения"


def test_application_requires_phone_digits(client, seed):
    post(
        client,
        "/applications",
        {
            "full_name": "Абитуриент",
            "birth_date": "2000-01-01",
            "phone": "-------",
            "email": "applicant@example.test",
            "category": "B",
        },
        422,
    )


def test_minor_requires_guardian_and_medical_validity(client, seed, clock):
    application = post(
        client,
        "/applications",
        {
            "full_name": "Несовершеннолетний",
            "email": "minor@example.test",
            "birth_date": "2009-12-31",
            "phone": "+79001234568",
            "category": "B",
        },
        201,
    )
    application_id = application["id"]
    post(client, f"/applications/{application_id}/review", {"status": "review"})
    details = {
        "full_name": "Несовершеннолетний",
        "birth_date": "2009-12-31",
        "phone": "+79001234568",
        "email": None,
        "identity_type": "паспорт",
        "identity_series": "1234",
        "identity_number": "123458",
        "identity_date": "2024-01-01",
        "medical_number": "1",
        "medical_issued": "2025-11-30",
    }
    assert (
        client.put(f"/api/v1/applications/{application_id}/details", json=details).status_code
        == 200
    )
    post(client, f"/applications/{application_id}/review", {"status": "contract"})
    data = {
        "application_id": application_id,
        "group_id": str(seed.group.id),
        "tariff_id": str(seed.tariff.id),
    }
    post(client, "/contracts", data, 422)

    details["medical_issued"] = str(clock.now().date())
    assert (
        client.put(f"/api/v1/applications/{application_id}/details", json=details).status_code
        == 200
    )

    contract = post(client, "/contracts", data, 201)
    evidence = upload(client, "contract", clock, application_id)
    signing = {"evidence_id": evidence, "signed_on": str(clock.now().date())}
    post(client, f"/contracts/{contract['id']}/sign", signing, 422)
    signing["guardian_evidence_id"] = upload(client, "guardian_consent", clock, application_id)
    post(client, f"/contracts/{contract['id']}/sign", signing)


def test_reference_versions_and_group_snapshot(client, seed, clock):
    curriculum = post(
        client,
        "/curricula",
        {
            "name": "A",
            "category": "A",
            "theory_hours": 10,
            "driving_hours": 5,
        },
        201,
    )
    assert (
        client.put(
            f"/api/v1/curricula/{curriculum['id']}",
            json={
                "name": "A обновлённый",
                "category": "A",
                "theory_hours": 12,
                "driving_hours": 6,
            },
        ).status_code
        == 200
    )
    tariff = post(client, "/tariffs", {"name": "A", "category": "A", "amount": "5000"}, 201)
    assert (
        client.put(
            f"/api/v1/tariffs/{tariff['id']}",
            json={
                "name": "A новый тариф",
                "category": "A",
                "amount": "6000",
            },
        ).status_code
        == 200
    )
    group = post(
        client,
        "/groups",
        {
            "name": "A-1",
            "curriculum_id": curriculum["id"],
            "starts_on": str(clock.now().date()),
            "ends_on": str(clock.now().date() + timedelta(days=30)),
            "instructor_id": str(seed.instructor.id),
        },
        201,
    )
    assert group["theory_hours"] == 12
    post(client, f"/groups/{group['id']}/close", {})
    assert client.get("/api/v1/groups").status_code == 200
    assert client.get("/api/v1/reference").status_code == 200
    assert client.put("/api/v1/reference/policy", json={"search_days": 7}).status_code == 200


def test_resource_edits_preserve_existing_bookings(client, seed, clock):
    post(client, "/lessons", theory(seed, clock), 201)
    assert (
        client.put(
            f"/api/v1/classrooms/{seed.classroom.id}",
            json={
                "name": "Кабинет 1",
                "capacity": 2,
            },
        ).status_code
        == 200
    )
    assert (
        client.put(
            f"/api/v1/instructors/{seed.instructor.id}",
            json={
                "full_name": "Инструктор",
                "email": "instructor@example.test",
                "categories": ["A"],
            },
        ).status_code
        == 422
    )
    assert (
        client.patch(
            f"/api/v1/instructors/{seed.instructor.id}/status", json={"status": "dismissed"}
        ).status_code
        == 409
    )
    post(client, "/lessons", driving(seed, clock), 201)
    assert (
        client.put(
            f"/api/v1/cars/{seed.car.id}",
            json={
                "plate": "А124ВС777",
                "model": "Учебный",
                "category": "B",
            },
        ).status_code
        == 422
    )


def test_rejected_application_is_deleted_after_30_days(client, seed, clock, engine):
    application = post(
        client,
        "/applications",
        {
            "full_name": "Отклонённая заявка",
            "email": "rejected@example.test",
            "birth_date": "2000-01-01",
            "phone": "+79001234568",
            "category": "B",
        },
        201,
    )
    application_id = application["id"]
    post(client, f"/applications/{application_id}/review", {"status": "review"})
    post(
        client, f"/applications/{application_id}/review", {"status": "rejected", "reason": "Отказ"}
    )
    clock.value += timedelta(days=30)

    with SqlUnitOfWork(engine) as uow:
        PrivacyService(uow, clock, ZoneInfo("Europe/Moscow"), None).retention()
        uow.commit()

    with SqlUnitOfWork(engine) as uow:
        assert not uow.repository.find(Application, id=application_id)
