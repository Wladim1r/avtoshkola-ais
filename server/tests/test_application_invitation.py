from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi.testclient import TestClient

from app.adapters.database import SqlUnitOfWork
from app.adapters.external import FileEmailRenderer, SmtpMailer
from app.domain.entities import Application, Notification
from app.settings import Settings
from app.worker import run_once


def application_data(seed):
    return {
        "full_name": "Саша Тестовый",
        "birth_date": "2000-01-15",
        "phone": "+79009991122",
        "email": f"applicant-{uuid4().hex}@example.test",
        "category": "B",
        "expected_end": str(seed.group.ends_on),
    }


def test_public_application_queues_invitation_and_sends_via_smtp(app, seed, clock, engine, storage):
    data = application_data(seed)

    with TestClient(app, base_url="https://school.test") as client:
        response = client.post("/api/v1/applications", json=data)

    assert response.status_code == 201, response.text
    application = response.json()
    application_id = UUID(application["id"])
    assert application["status"] == "submitted"

    with SqlUnitOfWork(engine) as uow:
        notifications = uow.repository.find(Notification, application_id=application_id)
        assert len(notifications) == 1
        invitation = notifications[0]
        assert invitation.recipient == data["email"]
        assert application["number"] in invitation.subject
        assert data["full_name"] in invitation.body
        assert "Адрес:" in invitation.body
        assert "медицинское заключение" in invitation.body
        assert invitation.sent_at is None
        subject = invitation.subject
        body = invitation.body

    settings = Settings(
        smtp_host="mail",
        smtp_port=1025,
        smtp_user="",
        smtp_password="",
        smtp_starttls=False,
        smtp_from="school@example.test",
    )
    mailer = SmtpMailer(settings)
    timezone = ZoneInfo("Europe/Moscow")
    run_once(engine, clock, timezone, storage, mailer)
    run_once(engine, clock, timezone, storage, mailer)

    with SqlUnitOfWork(engine) as uow:
        invitation = uow.repository.find(Notification, application_id=application_id)[0]
        assert invitation.sent_at == clock.now()

    with httpx.Client(base_url="http://mail:8025", trust_env=False) as mailpit:
        response = mailpit.get("/api/v1/search", params={"query": f"to:{data['email']}"})
        response.raise_for_status()
        messages = response.json()["messages"]
        assert len(messages) == 1

        response = mailpit.get(f"/api/v1/message/{messages[0]['ID']}")
        response.raise_for_status()
        message = response.json()
        assert message["Subject"] == subject
        assert message["Text"].replace("\r\n", "\n") == body


@pytest.mark.parametrize("email", [None, "invalid", "missing"])
def test_application_requires_email(client, seed, engine, email):
    data = application_data(seed)

    if email == "missing":
        data.pop("email")
    else:
        data["email"] = email

    response = client.post("/api/v1/applications", json=data)

    assert response.status_code == 422
    assert any(item["loc"][-1] == "email" for item in response.json()["details"]["errors"])

    with SqlUnitOfWork(engine) as uow:
        assert not uow.repository.find(Application, phone=data["phone"])
        assert not uow.repository.find(Notification)


def test_invalid_application_does_not_queue_invitation(client, seed, engine):
    data = application_data(seed)
    data["birth_date"] = "2020-01-01"
    response = client.post("/api/v1/applications", json=data)

    assert response.status_code == 422

    with SqlUnitOfWork(engine) as uow:
        assert not uow.repository.find(Application, phone=data["phone"])
        assert not uow.repository.find(Notification)


@pytest.mark.parametrize(
    "template",
    [
        None,
        'subject = "Заявка"\nbody = "$unknown"\n',
        'subject = "Заявка"\nbody = "незавершённый текст',
    ],
)
def test_template_failure_rolls_back_application(app, client, seed, engine, tmp_path, template):
    if template is not None:
        (tmp_path / "application_received.toml").write_text(template, encoding="utf-8")

    app.state.email_renderer = FileEmailRenderer(Settings(email_templates_dir=str(tmp_path)))
    data = application_data(seed)
    response = client.post("/api/v1/applications", json=data)

    assert response.status_code == 503

    with SqlUnitOfWork(engine) as uow:
        assert not uow.repository.find(Application, phone=data["phone"])
        assert not uow.repository.find(Notification)


def test_template_changes_apply_to_new_invitations(app, client, seed, engine, tmp_path):
    source = tmp_path / "application_received.toml"
    source.write_text(
        'subject = "Заявка № $application_number"\n'
        'body = "$full_name, подойдите по адресу: ул. Учебная, д. 1."\n',
        encoding="utf-8",
    )
    app.state.email_renderer = FileEmailRenderer(Settings(email_templates_dir=str(tmp_path)))
    data = application_data(seed)
    first = client.post("/api/v1/applications", json=data)
    assert first.status_code == 201, first.text

    source.write_text(
        'subject = "Приглашение № $application_number"\n'
        'body = "$full_name, подойдите по адресу: ул. Новая, д. 2."\n',
        encoding="utf-8",
    )
    second = client.post("/api/v1/applications", json=data)
    assert second.status_code == 201, second.text

    with SqlUnitOfWork(engine) as uow:
        first_invitation = uow.repository.find(
            Notification, application_id=UUID(first.json()["id"])
        )[0]
        second_invitation = uow.repository.find(
            Notification, application_id=UUID(second.json()["id"])
        )[0]

        assert "ул. Учебная, д. 1" in first_invitation.body
        assert "ул. Новая, д. 2" in second_invitation.body
        assert first_invitation.subject == f"Заявка № {first.json()['number']}"
        assert second_invitation.subject == f"Приглашение № {second.json()['number']}"
