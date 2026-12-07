from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.adapters.database import SqlUnitOfWork
from app.domain.entities import Account, Instructor, Role
from tests.conftest import PASSWORD
from tests.helpers import driving, post, theory


def test_login_lockout_persists_on_error(client, engine, seed):
    for _ in range(5):
        response = client.post("/api/v1/auth/login", json={"login": "student", "password": "wrong"})
        assert response.status_code == 401

    with SqlUnitOfWork(engine) as uow:
        account = uow.repository.get(Account, seed.student_account.id)
        assert account.status == "blocked"
        assert account.failed_logins == 5

    assert (
        client.patch(
            f"/api/v1/accounts/{seed.student_account.id}/status", json={"status": "active"}
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/v1/auth/login", json={"login": "student", "password": PASSWORD}
        ).status_code
        == 200
    )


def test_password_change_revokes_sessions(client, seed, engine):
    result = post(
        client,
        "/accounts",
        {
            "login": "director",
            "temporary_password": "temporary-password",
            "full_name": "Директор",
            "role": "director",
            "email": "director@example.test",
        },
        201,
    )
    response = client.post(
        "/api/v1/auth/login", json={"login": "director", "password": "temporary-password"}
    )
    assert response.status_code == 200
    assert "password_hash" not in response.json()
    assert "httponly" in response.headers["set-cookie"].lower()
    assert "samesite=strict" in response.headers["set-cookie"].lower()
    assert client.get("/api/v1/reports/signals").status_code == 403
    response = client.post(
        "/api/v1/auth/password",
        json={
            "current_password": "temporary-password",
            "new_password": "new-director-password",
        },
    )
    assert response.status_code == 204
    assert client.get("/api/v1/auth/me").status_code == 401
    assert (
        client.post(
            "/api/v1/auth/login", json={"login": "director", "password": "new-director-password"}
        ).status_code
        == 200
    )
    assert client.get("/api/v1/reports/signals").status_code == 200
    assert client.get("/api/v1/applications").status_code == 403
    assert result["role"] == "director"


def test_student_cannot_access_other_files_or_director_actions(client, seed, clock):
    post(client, "/auth/login", {"login": "student", "password": PASSWORD})
    assert client.get("/api/v1/applications").status_code == 403
    assert client.get("/api/v1/reports/signals").status_code == 403
    data = driving(seed, clock)
    data["student_id"] = str(uuid4())
    post(client, "/lessons", data, 404)
    assert client.get(f"/api/v1/students/{seed.student.id}/progress").status_code == 200
    assert (
        client.get(f"/api/v1/privacy/applications/{seed.application.id}/export").status_code == 200
    )


@pytest.mark.parametrize("kind", ["driving", "theory"])
def test_instructor_only_completes_own_lessons(client, seed, clock, engine, kind):
    data = theory(seed, clock) if kind == "theory" else driving(seed, clock)
    lesson = post(client, "/lessons", data, 201)

    with SqlUnitOfWork(engine) as uow:
        other = uow.repository.add(Instructor(full_name="Другой", email=None, categories=["B"]))
        uow.flush()
        uow.repository.add(
            Account(
                login="other-instructor",
                password_hash=seed.actor.password_hash,
                full_name="Другой",
                role=Role.INSTRUCTOR,
                instructor_id=other.id,
                status="active",
                must_change_password=False,
            )
        )
        uow.commit()

    post(client, "/auth/login", {"login": "other-instructor", "password": PASSWORD})
    clock.value = clock.value.replace(hour=13)
    post(
        client,
        f"/lessons/{lesson['id']}/complete",
        {
            "attendance": [{"student_id": str(seed.student.id), "present": True}],
        },
        403,
    )
    assert client.get(f"/api/v1/lessons/{lesson['id']}/attendance").status_code == 403


def test_maintenance_window_origin_and_admin_hours(client, clock, seed):
    response = client.post(
        "/api/v1/auth/login",
        json={"login": "admin", "password": PASSWORD},
        headers={"Origin": "https://evil.test"},
    )
    assert response.status_code == 403
    clock.value = datetime(2026, 12, 4, 20, tzinfo=UTC)
    post(client, "/auth/login", {"login": "admin", "password": PASSWORD})
    clock.value = datetime(2026, 12, 4, 23, tzinfo=UTC)
    assert client.get("/api/v1/auth/me").status_code == 200
    assert client.post("/api/v1/auth/logout").status_code == 503
    clock.value = datetime(2026, 12, 1, 17, tzinfo=UTC)
    post(
        client,
        "/curricula",
        {
            "name": "Новый",
            "category": "A",
            "theory_hours": 10,
            "driving_hours": 10,
        },
        403,
    )


def test_no_authentication_secrets_in_validation_or_openapi(client):
    response = client.post(
        "/api/v1/accounts",
        json={
            "login": "test",
            "temporary_password": "secret",
            "full_name": "Имя",
            "role": "admin",
        },
    )
    assert response.status_code == 422
    assert "secret" not in response.text
    schema = client.get("/openapi.json").json()
    assert "password_hash" not in str(schema["components"]["schemas"]["AccountView"])
    assert client.get("/docs/openapi.yml").status_code == 200
    assert client.get("/health").status_code == 200
    assert client.get("/metrics").status_code == 200


def test_deactivation_revokes_cookie(client, seed, app):
    with TestClient(app, base_url="https://school.test") as student:
        post(student, "/auth/login", {"login": "student", "password": PASSWORD})
        assert student.get("/api/v1/auth/me").status_code == 200
        response = client.patch(
            f"/api/v1/accounts/{seed.student_account.id}/status", json={"status": "deactivated"}
        )
        assert response.status_code == 200
        assert student.get("/api/v1/auth/me").status_code == 401
