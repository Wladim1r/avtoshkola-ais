from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from tests.conftest import PASSWORD
from tests.helpers import driving, post, theory, upload


@pytest.mark.parametrize(
    "case,expected",
    [
        ("past", 422),
        ("sunday", 422),
        ("before_opening", 422),
        ("after_closing", 422),
        ("saturday_after_closing", 422),
        ("outside_group", 422),
        ("without_timezone", 422),
        ("unchanged", 422),
        ("theory_overlap", 409),
        ("resource_overlap", 409),
        ("wrong_category", 409),
        ("inactive_car", 409),
        ("missing_car", 404),
        ("maintenance", 409),
        ("instructor_absence", 409),
        ("too_late", 422),
    ],
)
def test_invalid_reschedule_keeps_original(client, seed, clock, engine, case, expected):
    original = post(client, "/lessons", driving(seed, clock, hour=16), 201)
    start = clock.now().replace(hour=10)
    data = {"starts_at": start.isoformat(), "reason": case}

    if case == "past":
        data["starts_at"] = clock.now().replace(hour=6).isoformat()
    elif case == "sunday":
        data["starts_at"] = (start + timedelta(days=6)).isoformat()
    elif case == "before_opening":
        data["starts_at"] = (start + timedelta(days=1)).replace(hour=4).isoformat()
    elif case == "after_closing":
        data["starts_at"] = start.replace(hour=16).isoformat()
    elif case == "saturday_after_closing":
        data["starts_at"] = (start + timedelta(days=5)).replace(hour=12).isoformat()
    elif case == "outside_group":
        data["starts_at"] = (start + timedelta(days=70)).isoformat()
    elif case == "without_timezone":
        data["starts_at"] = start.replace(tzinfo=None).isoformat()
    elif case == "unchanged":
        data["starts_at"] = original["starts_at"]
    elif case == "theory_overlap":
        post(client, "/lessons", theory(seed, clock), 201)
        data["starts_at"] = start.replace(hour=8, minute=30).isoformat()
    elif case == "resource_overlap":
        post(client, "/lessons", driving(seed, clock, hour=13), 201)
    elif case in ("wrong_category", "inactive_car"):
        car = post(
            client,
            "/cars",
            {
                "plate": "А999ВС777",
                "model": "Другой автомобиль",
                "category": "A" if case == "wrong_category" else "B",
            },
            201,
        )
        data["car_id"] = car["id"]

        if case == "inactive_car":
            response = client.patch(f"/api/v1/cars/{car['id']}", json={"active": False})
            assert response.status_code == 200
    elif case == "missing_car":
        data["car_id"] = str(uuid4())
    elif case == "maintenance":
        target = clock.now() + timedelta(days=1)
        post(
            client,
            f"/cars/{seed.car.id}/maintenance",
            {"service_date": str(target.date())},
            201,
        )
        data["starts_at"] = target.replace(hour=10).isoformat()
    elif case == "instructor_absence":
        post(
            client,
            f"/instructors/{seed.instructor.id}/absences",
            {"starts_at": start.isoformat(), "ends_at": (start + timedelta(hours=2)).isoformat()},
            201,
        )
    elif case == "too_late":
        clock.value = clock.value.replace(hour=10)
        data["starts_at"] = start.replace(hour=12).isoformat()

    post(client, f"/lessons/{original['id']}/reschedule", data, expected)

    with engine.connect() as connection:
        status = connection.execute(
            text("SELECT status FROM lesson WHERE id = :id"), {"id": UUID(original["id"])}
        ).scalar_one()
        replacements = connection.execute(
            text("SELECT count(*) FROM lesson WHERE previous_id = :id"),
            {"id": UUID(original["id"])},
        ).scalar_one()

    assert status == "planned" and replacements == 0


@pytest.mark.parametrize("seconds,expected", [(0, 200), (1, 422)])
def test_four_hour_boundary_for_student_transfer(app, client, seed, clock, seconds, expected):
    lesson = post(client, "/lessons", driving(seed, clock, hour=16), 201)
    clock.value = clock.value.replace(hour=9) + timedelta(seconds=seconds)

    with TestClient(app, base_url="https://school.test") as student:
        post(student, "/auth/login", {"login": "student", "password": PASSWORD})
        post(
            student,
            f"/lessons/{lesson['id']}/reschedule",
            {"starts_at": clock.value.replace(hour=12).isoformat(), "reason": "Граница 4 часов"},
            expected,
        )


def test_absent_student_gets_no_hours_and_cannot_take_exam(client, seed, clock):
    lesson = post(client, "/lessons", driving(seed, clock), 201)
    clock.value = clock.value.replace(hour=13)
    post(
        client,
        f"/lessons/{lesson['id']}/complete",
        {"attendance": [{"student_id": str(seed.student.id), "present": False}]},
    )
    progress = client.get(f"/api/v1/students/{seed.student.id}/progress").json()
    assert progress["driving_hours"] == 0 and not progress["eligible"]
    post(
        client,
        f"/students/{seed.student.id}/exams",
        {
            "kind": "driving",
            "passed": True,
            "examined_on": str(clock.now().date()),
            "evidence_id": upload(client, "exam_statement", clock, seed.application.id),
        },
        422,
    )
