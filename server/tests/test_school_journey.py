from contextlib import ExitStack
from datetime import timedelta
from io import BytesIO
from types import SimpleNamespace
from uuid import UUID, uuid4
from zipfile import ZipFile
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.adapters.database import SqlUnitOfWork
from app.adapters.external import DocxRenderer, S3Storage, SmtpMailer
from app.domain.entities import Account, Notification
from app.settings import Settings
from app.worker import run_once
from tests.conftest import PASSWORD
from tests.helpers import driving, post, theory, upload

TEMPORARY_PASSWORD = "journey-temporary-password"
NEW_PASSWORD = "journey-changed-password"


def activate(client, login):
    account = post(client, "/auth/login", {"login": login, "password": TEMPORARY_PASSWORD})
    assert account["must_change_password"]
    assert client.get("/api/v1/students").status_code == 403

    response = client.post(
        "/api/v1/auth/password",
        json={"current_password": TEMPORARY_PASSWORD, "new_password": NEW_PASSWORD},
    )
    assert response.status_code == 204, response.text
    assert client.get("/api/v1/auth/me").status_code == 401
    post(client, "/auth/login", {"login": login, "password": NEW_PASSWORD})


@pytest.fixture
def staff(client, app, seed):
    with ExitStack() as stack:
        members = {"admin": client}

        for role in ("instructor", "director"):
            data = {
                "login": f"journey-{role}",
                "temporary_password": TEMPORARY_PASSWORD,
                "full_name": f"Проверка роли {role}",
                "role": role,
            }

            if role == "instructor":
                data["instructor_id"] = str(seed.instructor.id)

            post(client, "/accounts", data, 201)
            member = stack.enter_context(TestClient(app, base_url="https://school.test"))
            activate(member, data["login"])
            members[role] = member

        yield SimpleNamespace(**members)


@pytest.fixture
def real_services(app):
    settings = Settings(s3_bucket=f"school-journey-{uuid4().hex}")
    storage = S3Storage(settings)
    storage.ensure_bucket()
    app.state.storage = storage
    app.state.renderer = DocxRenderer(settings)

    yield SimpleNamespace(settings=settings, storage=storage)

    objects = storage.client.list_objects_v2(Bucket=storage.bucket).get("Contents", [])

    for item in objects:
        storage.delete(item["Key"])

    storage.client.delete_bucket(Bucket=storage.bucket)


def admit(admin, guest, seed, clock, login="journey-student"):
    application = post(
        guest,
        "/applications",
        {
            "full_name": "Саша Проверочный",
            "birth_date": "2000-01-15",
            "phone": "+79001234599",
            "email": f"{login}@example.test",
            "category": "B",
            "expected_end": str(seed.group.ends_on),
        },
        201,
    )
    path = f"/applications/{application['id']}"
    post(admin, f"{path}/review", {"status": "contract"}, 422)
    post(admin, f"{path}/review", {"status": "review"})
    post(admin, f"{path}/review", {"status": "incomplete"}, 422)
    post(admin, f"{path}/review", {"status": "incomplete", "reason": "Нужны реквизиты"})
    post(admin, f"{path}/review", {"status": "review"})
    details = {
        "full_name": application["full_name"],
        "birth_date": application["birth_date"],
        "phone": application["phone"],
        "email": application["email"],
        "identity_type": "паспорт",
        "identity_series": "1234",
        "identity_number": "987654",
        "identity_date": "2020-01-15",
        "medical_number": "МЕД-987654",
        "medical_issued": str(clock.now().date()),
    }
    response = admin.put(f"/api/v1{path}/details", json=details)
    assert response.status_code == 200, response.text
    post(admin, f"{path}/review", {"status": "contract"})
    contract = post(
        admin,
        "/contracts",
        {
            "application_id": application["id"],
            "group_id": str(seed.group.id),
            "tariff_id": str(seed.tariff.id),
        },
        201,
    )
    contract_path = f"/contracts/{contract['id']}"
    credentials = {"login": login, "temporary_password": TEMPORARY_PASSWORD}
    post(admin, f"{contract_path}/enroll", credentials, 422)
    evidence = upload(admin, "contract", clock, application["id"])
    post(
        admin,
        f"{contract_path}/sign",
        {"evidence_id": evidence, "signed_on": str(clock.now().date())},
    )
    post(admin, f"{contract_path}/enroll", credentials, 422)
    assert admin.put(f"/api/v1{path}/details", json=details).status_code == 422
    evidence = upload(admin, "payment", clock, application["id"])
    payment = {
        "amount": "10000",
        "paid_on": str(clock.now().date()),
        "reference": str(uuid4()),
        "evidence_id": evidence,
    }
    post(admin, f"{contract_path}/payments", payment, 201)
    post(admin, f"{contract_path}/payments", payment, 409)
    student = post(admin, f"{contract_path}/enroll", credentials, 201)
    post(admin, f"{contract_path}/enroll", credentials, 409)

    return SimpleNamespace(application=application, contract=contract, student=student)


def test_full_journey_all_roles_real_documents_mail_and_archive(
    staff, app, seed, clock, engine, real_services
):
    admin = staff.admin
    instructor = staff.instructor
    director = staff.director

    with TestClient(app, base_url="https://school.test") as student:
        assert student.get("/api/v1/students").status_code == 401
        pupil = admit(admin, student, seed, clock)
        student_id = pupil.student["id"]
        application_id = pupil.application["id"]
        contract_id = pupil.contract["id"]
        activate(student, "journey-student")
        assert student.get(f"/api/v1/students/{seed.student.id}").status_code == 403
        assert student.get(f"/api/v1/contracts/{seed.contract.id}").status_code == 403
        assert student.get("/api/v1/students").json() == [pupil.student]
        assert [g["id"] for g in student.get("/api/v1/groups").json()] == [str(seed.group.id)]

        document = post(
            admin, "/documents/contract/render", {"contract_id": contract_id}, 201
        )
        pdf = student.get(f"/api/v1/documents/{document['id']}/file")
        docx = student.get(f"/api/v1/documents/{document['id']}/file?format=docx")
        assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")

        with ZipFile(BytesIO(docx.content)) as archive:
            assert "Саша Проверочный" in archive.read("word/document.xml").decode()

        exam_data = {
            "kind": "theory",
            "passed": True,
            "examined_on": str(clock.now().date()),
            "evidence_id": upload(admin, "exam_statement", clock, application_id),
        }
        post(admin, f"/students/{student_id}/exams", exam_data, 422)
        post(admin, f"/students/{student_id}/graduate", {}, 422)
        post(admin, "/documents/certificate/render", {"contract_id": contract_id}, 422)

        post(admin, "/classrooms", {"name": "Чужой кабинет", "capacity": 10}, 201)
        theory_lesson = post(admin, "/lessons", theory(seed, clock), 201)
        for member in (student, instructor):
            rooms = member.get("/api/v1/classrooms")
            assert rooms.status_code == 200 and [r["id"] for r in rooms.json()] == [
                str(seed.classroom.id)
            ]
        marks = [
            {"student_id": str(seed.student.id), "present": True},
            {"student_id": student_id, "present": True},
        ]
        lesson_data = driving(seed, clock, hour=16, student_id=student_id)
        original = post(student, "/lessons", lesson_data, 201)
        post(
            instructor,
            f"/lessons/{original['id']}/complete",
            {"attendance": [marks[1]]},
            422,
        )
        slots = student.get(f"/api/v1/lessons/{original['id']}/reschedule-slots").json()
        assert slots and all(slot["instructor_id"] == str(seed.instructor.id) for slot in slots)
        post(
            student,
            f"/lessons/{original['id']}/reschedule",
            {
                "starts_at": clock.now().replace(hour=8, minute=30).isoformat(),
                "reason": "Пересечение с теорией",
            },
            409,
        )
        moved = post(
            student,
            f"/lessons/{original['id']}/reschedule",
            {
                "starts_at": clock.now().replace(hour=12).isoformat(),
                "reason": "Корректный перенос",
            },
        )
        assert moved["previous_id"] == original["id"]
        next_day = driving(seed, clock, hour=13, student_id=student_id)
        next_day["starts_at"] = (clock.now() + timedelta(days=1, hours=3)).isoformat()
        future = post(student, "/lessons", next_day, 201)
        temporary = driving(seed, clock, hour=18, student_id=student_id)
        cancelled = post(student, "/lessons", temporary, 201)
        post(student, f"/lessons/{cancelled['id']}/cancel", {"reason": "Проверка отмены"})
        post(student, f"/lessons/{theory_lesson['id']}/cancel", {"reason": "Нельзя"}, 403)

        clock.value = clock.value.replace(hour=14)
        post(
            instructor,
            f"/lessons/{theory_lesson['id']}/complete",
            {"attendance": marks},
            422,
        )
        theory_evidence = upload(admin, "theory_statement", clock)
        post(
            instructor,
            f"/lessons/{theory_lesson['id']}/complete",
            {"attendance": marks, "evidence_id": theory_evidence},
        )
        post(instructor, f"/lessons/{moved['id']}/complete", {"attendance": [marks[1]]})
        post(instructor, f"/lessons/{moved['id']}/complete", {"attendance": [marks[1]]}, 422)
        progress = student.get(f"/api/v1/students/{student_id}/progress").json()
        assert (progress["theory_hours"], progress["driving_hours"], progress["eligible"]) == (
            2,
            2,
            True,
        )
        post(student, f"/students/{student_id}/exams", exam_data, 403)
        post(instructor, f"/students/{student_id}/exams", exam_data, 403)
        post(admin, f"/students/{student_id}/exams", exam_data, 201)
        post(admin, "/documents/certificate/render", {"contract_id": contract_id}, 422)
        exam_data["kind"] = "driving"
        exam_data["evidence_id"] = upload(admin, "exam_statement", clock, application_id)
        post(admin, f"/students/{student_id}/exams", exam_data, 201)
        post(admin, f"/students/{student_id}/graduate", {}, 422)
        certificate = post(
            admin, "/documents/certificate/render", {"contract_id": contract_id}, 201
        )
        evidence = upload(admin, "certificate", clock, application_id)
        post(admin, f"/documents/{certificate['id']}/sign", {"evidence_id": evidence})
        post(admin, "/documents/certificate/render", {"contract_id": contract_id}, 409)
        export = student.get(f"/api/v1/privacy/applications/{application_id}/export")
        assert export.status_code == 200 and len(export.json()["exams"]) == 2

        params = {"from_on": "2026-11-01", "to_on": "2026-12-31"}

        for report in ("revenue", "load", "funnel"):
            response = director.get(f"/api/v1/reports/{report}", params=params)
            assert response.status_code == 200, response.text

        assert director.get("/api/v1/reports/progress").status_code == 200
        assert director.get("/api/v1/reports/signals").status_code == 200
        assert director.get("/api/v1/contracts").status_code == 403
        assert instructor.get("/api/v1/reports/revenue", params=params).status_code == 403
        graduated = post(admin, f"/students/{student_id}/graduate", {})
        assert graduated["status"] == "graduated" and graduated["archive_year"] == 2026
        assert student.get("/api/v1/auth/me").status_code == 401
        post(student, "/auth/login", {"login": "journey-student", "password": NEW_PASSWORD}, 401)
        post(admin, f"/students/{student_id}/graduate", {}, 422)
        archived_payment = post(
            admin,
            f"/contracts/{contract_id}/payments",
            {
                "amount": "1",
                "paid_on": str(clock.now().date()),
                "reference": "Запись в архив",
                "evidence_id": evidence,
            },
            422,
        )
        assert "Архив" in archived_payment["message"]
        reference = post(admin, "/documents/reference/render", {"contract_id": contract_id}, 201)
        assert reference["archive_year"] == 2026
        post(admin, "/documents/order/render", {"contract_id": contract_id}, 422)

        with engine.connect() as connection:
            for name, entity_id in (
                ("application", application_id),
                ("contract", contract_id),
                ("student", student_id),
                ("payment", None),
                ("exam_attempt", None),
                ("document", certificate["id"]),
            ):
                if entity_id is None:
                    column = "student_id" if name == "exam_attempt" else "contract_id"
                    entity_id = student_id if name == "exam_attempt" else contract_id
                else:
                    column = "id"

                records = connection.execute(
                    text(f"SELECT tableoid::regclass::text FROM {name} WHERE {column} = :id"),
                    {"id": UUID(entity_id)},
                ).scalars().all()
                assert records and set(records) == {f"{name}_2026"}

            status = connection.execute(
                text("SELECT status FROM lesson WHERE id = :id"), {"id": UUID(future["id"])}
            ).scalar_one()
            assert status == "cancelled"

        run_once(
            engine,
            clock,
            ZoneInfo("Europe/Moscow"),
            real_services.storage,
            SmtpMailer(real_services.settings),
        )

        with SqlUnitOfWork(engine) as uow:
            notifications = uow.repository.find(Notification, application_id=UUID(application_id))
            assert len(notifications) >= 7 and all(n.sent_at for n in notifications)
            assert any(n.subject == "Выпуск" for n in notifications)
            account = uow.repository.find(Account, student_id=UUID(student_id))[0]
            assert account.password_hash is None and account.status == "deactivated"

        response = httpx.get("http://mail:8025/api/v1/messages")
        assert response.status_code == 200 and response.json()["total"] >= 7


def test_role_access_matrix(staff, app, seed, clock):
    endpoints = {
        "/applications": (200, 403, 403, 403),
        "/contracts": (200, 403, 403, 403),
        "/students": (200, 403, 403, 200),
        "/accounts": (200, 403, 403, 403),
        "/audit": (200, 403, 403, 403),
        "/privacy/requests": (200, 403, 403, 403),
        "/classrooms": (200, 200, 403, 200),
        "/documents": (200, 403, 403, 200),
        "/reports/progress": (200, 403, 200, 403),
        "/reports/signals": (200, 403, 200, 403),
        "/reference": (200, 200, 200, 200),
    }

    with TestClient(app, base_url="https://school.test") as student:
        post(student, "/auth/login", {"login": "student", "password": PASSWORD})
        members = (staff.admin, staff.instructor, staff.director, student)

        for path, statuses in endpoints.items():
            for member, expected in zip(members, statuses, strict=True):
                response = member.get(f"/api/v1{path}")
                assert response.status_code == expected, (path, response.text)

        for member in members[1:]:
            post(member, "/lessons", theory(seed, clock), 403)
            post(member, f"/groups/{seed.group.id}/close", {}, 403)
            post(member, f"/students/{seed.student.id}/graduate", {}, 403)
            post(member, "/documents/reference/render", {"contract_id": str(seed.contract.id)}, 403)
