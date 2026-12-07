import os
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.adapters.database import SqlUnitOfWork
from app.adapters.external import BcryptHasher
from app.adapters.schema import metadata
from app.application.ports import Clock, DocumentRenderer, ObjectStorage
from app.domain.entities import (
    Account,
    Application,
    ApplicationStatus,
    Car,
    Category,
    Classroom,
    Contract,
    Curriculum,
    Evidence,
    Instructor,
    Policy,
    Role,
    Student,
    StudyGroup,
    Tariff,
)
from app.main import create_app
from app.settings import Settings

PASSWORD = "test-admin-password"


class FixedClock(Clock):
    def __init__(self):
        self.value = datetime(2026, 11, 30, 7, tzinfo=UTC)

    def now(self):
        return self.value


class MemoryStorage(ObjectStorage):
    def __init__(self):
        self.objects = {}

    def put(self, key, data, content_type):
        self.objects[key] = data

    def get(self, key):
        return self.objects[key]

    def delete(self, key):
        self.objects.pop(key, None)


class StubRenderer(DocumentRenderer):
    def render(self, template, context):
        return b"DOCX", b"%PDF-test"


@pytest.fixture(scope="session")
def engine():
    url = os.environ["TEST_DATABASE_URL"]
    engine = create_engine(url, pool_pre_ping=True)

    yield engine

    engine.dispose()


@pytest.fixture(autouse=True)
def reset_database(engine):
    names = ", ".join(f'"{table.name}"' for table in metadata.sorted_tables)

    with engine.begin() as connection:
        connection.execute(text(f"TRUNCATE {names} CASCADE"))


@pytest.fixture
def clock():
    return FixedClock()


@pytest.fixture
def storage():
    return MemoryStorage()


@pytest.fixture
def seed(engine, clock):
    with SqlUnitOfWork(engine) as uow:
        repo = uow.repository
        actor = repo.add(
            Account(
                login="admin",
                password_hash=BcryptHasher().hash(PASSWORD),
                role=Role.ADMIN,
                full_name="Администратор",
                status="active",
                must_change_password=False,
            )
        )
        policy = repo.add(Policy())
        instructor = repo.add(
            Instructor(
                full_name="Инструктор",
                email="instructor@example.test",
                categories=["A", "B"],
            )
        )
        car = repo.add(Car(plate="А123ВС777", model="Учебный", category=Category.B))
        classroom = repo.add(Classroom(name="Кабинет 1", capacity=20))
        curriculum = repo.add(
            Curriculum(
                name="Категория B",
                category=Category.B,
                theory_hours=2,
                driving_hours=2,
            )
        )
        tariff = repo.add(Tariff(name="Основной", category=Category.B, amount=Decimal("10000")))
        uow.flush()
        group = repo.add(
            StudyGroup(
                name="B-1",
                category=Category.B,
                starts_on=clock.now().date(),
                ends_on=clock.now().date() + timedelta(days=60),
                theory_hours=2,
                driving_hours=2,
                instructor_id=instructor.id,
            )
        )
        application = repo.add(
            Application(
                number=repo.next_number("application", 2026),
                full_name="Иванов Иван",
                birth_date=date(2000, 1, 1),
                phone="+79001234567",
                email="student@example.test",
                category=Category.B,
                expected_end=group.ends_on,
                medical_number="1234",
                medical_issued=clock.now().date(),
                identity_type="паспорт",
                identity_series="1234",
                identity_number="123456",
                identity_date=date(2020, 1, 1),
                status=ApplicationStatus.ARCHIVED,
                created_at=clock.now(),
            )
        )
        uow.flush()
        evidence = repo.add(
            Evidence(
                kind="contract",
                number="1",
                issued_on=clock.now().date(),
                key=f"evidence/{uuid4()}",
                sha256="a" * 64,
                content_type="application/pdf",
                created_by=actor.id,
                application_id=application.id,
                created_at=clock.now(),
            )
        )
        uow.flush()
        contract = repo.add(
            Contract(
                number=repo.next_number("contract", 2026),
                application_id=application.id,
                group_id=group.id,
                amount=tariff.amount,
                signed_on=clock.now().date(),
                evidence_id=evidence.id,
                status="signed",
            )
        )
        uow.flush()
        student = repo.add(
            Student(
                application_id=application.id,
                contract_id=contract.id,
                group_id=group.id,
            )
        )
        uow.flush()
        student_account = repo.add(
            Account(
                login="student",
                password_hash=BcryptHasher().hash(PASSWORD),
                role=Role.STUDENT,
                full_name=application.full_name,
                email=application.email,
                student_id=student.id,
                status="active",
                must_change_password=False,
            )
        )
        uow.commit()

    return SimpleNamespace(
        actor=actor,
        instructor=instructor,
        car=car,
        classroom=classroom,
        curriculum=curriculum,
        tariff=tariff,
        group=group,
        application=application,
        contract=contract,
        student=student,
        student_account=student_account,
        policy=policy,
    )


@pytest.fixture
def app(engine, clock, storage, seed):
    settings = Settings(
        database_url=os.environ["TEST_APP_DATABASE_URL"],
        allowed_origins=["https://school.test"],
        cookie_secure=True,
    )

    app_engine = create_engine(settings.database_url, pool_pre_ping=True)

    yield create_app(settings, app_engine, clock, storage, StubRenderer())

    app_engine.dispose()


@pytest.fixture
def client(app):
    with TestClient(app, base_url="https://school.test") as client:
        response = client.post("/api/v1/auth/login", json={"login": "admin", "password": PASSWORD})
        assert response.status_code == 200, response.text

        yield client


@pytest.fixture
def instructor_client(app, engine, seed):
    with SqlUnitOfWork(engine) as uow:
        uow.repository.add(
            Account(
                login="instructor",
                password_hash=seed.actor.password_hash,
                role=Role.INSTRUCTOR,
                full_name=seed.instructor.full_name,
                instructor_id=seed.instructor.id,
                status="active",
                must_change_password=False,
            )
        )
        uow.commit()

    with TestClient(app, base_url="https://school.test") as client:
        response = client.post(
            "/api/v1/auth/login", json={"login": "instructor", "password": PASSWORD}
        )
        assert response.status_code == 200, response.text

        yield client
