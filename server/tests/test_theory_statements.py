from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app.adapters.database import SqlUnitOfWork
from app.domain.entities import Account, Attendance, AuditEntry, Instructor, Lesson, Role
from tests.conftest import PASSWORD
from tests.helpers import post, theory, upload


def statement_data(clock):
    return {
        "kind": "theory_statement",
        "number": "ТЕОРИЯ-1",
        "issued_on": str(clock.now().date()),
        "signed": "true",
    }


@pytest.mark.parametrize("present", [True, False])
def test_instructor_uploads_statement_and_completes_own_theory(
    client, instructor_client, seed, clock, engine, present
):
    lesson = post(client, "/lessons", theory(seed, clock), 201)
    clock.value = clock.value.replace(hour=16)
    evidence = upload(instructor_client, "theory_statement", clock)
    marks = [{"student_id": str(seed.student.id), "present": present}]
    result = post(
        instructor_client,
        f"/lessons/{lesson['id']}/complete",
        {"attendance": marks, "evidence_id": evidence},
    )

    assert result["status"] == "done"
    assert result["evidence_id"] == evidence
    account = instructor_client.get("/api/v1/auth/me").json()

    with SqlUnitOfWork(engine) as uow:
        attendance = uow.repository.find(Attendance, lesson_id=UUID(lesson["id"]))
        audit = uow.repository.find(
            AuditEntry, action="lesson_completed", entity_id=UUID(lesson["id"])
        )

        assert attendance[0].present is present
        assert audit[0].actor_id == UUID(account["id"])

    progress = client.get(f"/api/v1/students/{seed.student.id}/progress").json()
    assert progress["theory_hours"] == (2 if present else 0)


def test_administrator_cannot_upload_or_complete_theory(
    client, instructor_client, seed, clock, engine, storage
):
    lesson = post(client, "/lessons", theory(seed, clock), 201)
    response = client.post(
        "/api/v1/evidence",
        data=statement_data(clock),
        files={"file": ("statement.pdf", b"%PDF-1.4\nStatement", "application/pdf")},
    )

    assert response.status_code == 403
    assert not storage.objects

    clock.value = clock.value.replace(hour=13)
    evidence = upload(instructor_client, "theory_statement", clock)
    post(
        client,
        f"/lessons/{lesson['id']}/complete",
        {
            "attendance": [{"student_id": str(seed.student.id), "present": True}],
            "evidence_id": evidence,
        },
        403,
    )

    with SqlUnitOfWork(engine) as uow:
        assert uow.repository.get(Lesson, UUID(lesson["id"])).status == "planned"
        assert uow.repository.find(Attendance, lesson_id=UUID(lesson["id"]))[0].present is None


@pytest.mark.parametrize("kind", ["contract", "payment", "exam_statement", "group_journal"])
def test_instructor_cannot_upload_administrator_documents(instructor_client, clock, storage, kind):
    data = statement_data(clock)
    data["kind"] = kind
    response = instructor_client.post(
        "/api/v1/evidence",
        data=data,
        files={"file": ("statement.pdf", b"%PDF-1.4\nStatement", "application/pdf")},
    )

    assert response.status_code == 403
    assert not storage.objects


@pytest.mark.parametrize(
    "signed,content_type,contents",
    [
        ("false", "application/pdf", b"%PDF-1.4\nStatement"),
        ("true", "text/plain", b"Statement"),
        ("true", "application/pdf", b"Not a PDF"),
    ],
)
def test_instructor_statement_still_requires_signed_valid_scan(
    instructor_client, clock, storage, signed, content_type, contents
):
    data = statement_data(clock)
    data["signed"] = signed
    response = instructor_client.post(
        "/api/v1/evidence",
        data=data,
        files={"file": ("statement.pdf", contents, content_type)},
    )

    assert response.status_code == 422
    assert not storage.objects


def test_instructor_cannot_complete_theory_without_statement(
    client, instructor_client, seed, clock
):
    lesson = post(client, "/lessons", theory(seed, clock), 201)
    clock.value = clock.value.replace(hour=13)
    result = post(
        instructor_client,
        f"/lessons/{lesson['id']}/complete",
        {"attendance": [{"student_id": str(seed.student.id), "present": True}]},
        422,
    )

    assert result["message"] == "Нужна подписанная ведомость теории"


def test_instructor_cannot_complete_theory_before_it_ends(
    client, instructor_client, seed, clock
):
    lesson = post(client, "/lessons", theory(seed, clock), 201)
    evidence = upload(instructor_client, "theory_statement", clock)
    result = post(
        instructor_client,
        f"/lessons/{lesson['id']}/complete",
        {
            "attendance": [{"student_id": str(seed.student.id), "present": True}],
            "evidence_id": evidence,
        },
        422,
    )

    assert result["message"] == "Занятие ещё не закончилось"


def test_instructor_cannot_use_another_instructors_statement(
    client, instructor_client, app, seed, clock, engine
):
    lesson = post(client, "/lessons", theory(seed, clock), 201)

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

    with TestClient(app, base_url="https://school.test") as other_client:
        post(other_client, "/auth/login", {"login": "other-instructor", "password": PASSWORD})
        evidence = upload(other_client, "theory_statement", clock)

    clock.value = clock.value.replace(hour=13)
    post(
        instructor_client,
        f"/lessons/{lesson['id']}/complete",
        {
            "attendance": [{"student_id": str(seed.student.id), "present": True}],
            "evidence_id": evidence,
        },
        403,
    )
