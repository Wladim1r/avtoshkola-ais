from dataclasses import replace
from datetime import timedelta
from uuid import uuid4

import pytest

from app.adapters.database import SqlUnitOfWork
from app.domain.entities import Application, Category, Contract, Notification, StudyGroup
from tests.helpers import post


@pytest.fixture
def application_data():
    return {
        "full_name": "Новый ученик",
        "birth_date": "2000-01-01",
        "phone": "+79001234999",
        "email": "new-student@example.test",
        "category": "B",
    }


def test_application_uses_nearest_open_group(client, seed, engine, clock, application_data):
    today = clock.now().date()

    with SqlUnitOfWork(engine) as uow:
        group = uow.repository.get(StudyGroup, seed.group.id)
        group.starts_on = today + timedelta(days=10)
        nearest = replace(
            group,
            id=uuid4(),
            name="Ближайшая группа",
            starts_on=today + timedelta(days=2),
            ends_on=today + timedelta(days=40),
        )
        uow.repository.add(nearest)

        for changes in [
            {"closed": True},
            {"category": Category.A},
            {"starts_on": today - timedelta(days=1)},
        ]:
            values = {"id": uuid4(), "name": str(uuid4()), "starts_on": today, **changes}
            uow.repository.add(replace(group, **values))

        uow.commit()

    application = post(client, "/applications", application_data, 201)
    assert application["expected_end"] == str(nearest.ends_on)

    with SqlUnitOfWork(engine) as uow:
        assert len(uow.repository.find(Contract)) == 1

    schema = client.get("/openapi.json").json()["components"]["schemas"]["ApplicationInput"]
    assert "expected_end" not in schema["properties"]


@pytest.mark.parametrize("unavailable", ["closed", "started", "other_category"])
def test_application_requires_open_intake(
    client, seed, engine, clock, application_data, unavailable
):
    with SqlUnitOfWork(engine) as uow:
        group = uow.repository.get(StudyGroup, seed.group.id)

        if unavailable == "closed":
            group.closed = True
        elif unavailable == "started":
            group.starts_on = clock.now().date() - timedelta(days=1)
        else:
            group.category = Category.A

        uow.commit()

    response = post(client, "/applications", application_data, 422)
    assert response["message"] == "Набор на выбранную категорию пока не открыт"

    with SqlUnitOfWork(engine) as uow:
        assert not uow.repository.find(Application, phone=application_data["phone"])
        assert not uow.repository.find(Notification)


@pytest.mark.parametrize("category,minimum", [(Category.A, 18), (Category.B, 17)])
@pytest.mark.parametrize("days_after", [0, 1])
def test_age_is_checked_on_group_end(
    client, seed, engine, application_data, category, minimum, days_after
):
    with SqlUnitOfWork(engine) as uow:
        group = uow.repository.get(StudyGroup, seed.group.id)
        group.category = category
        birthday = group.ends_on.replace(year=group.ends_on.year - minimum)
        uow.commit()

    application_data["category"] = category
    application_data["birth_date"] = str(birthday + timedelta(days=days_after))
    application_data["expected_end"] = "2040-01-01"
    response = post(client, "/applications", application_data, 422 if days_after else 201)

    if days_after:
        assert response["message"] == "Недостаточный возраст к окончанию обучения"
    else:
        assert response["expected_end"] == str(group.ends_on)
