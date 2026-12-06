from dataclasses import asdict
from datetime import datetime, timedelta
from uuid import UUID

import pytest
from sqlalchemy import insert, update
from sqlalchemy.exc import IntegrityError

from app.adapters.schema import tables
from app.domain.entities import Lesson, LessonKind
from tests.helpers import driving, post, theory


def lesson_data(kind, seed, clock, duration=2):
    if kind == "theory":
        data = theory(seed, clock)
    else:
        data = driving(seed, clock)

    data["duration"] = duration

    return data


@pytest.mark.parametrize(
    "kind,duration,minutes",
    [
        ("theory", 1, 45),
        ("theory", 2, 90),
        ("driving", 1, 60),
        ("driving", 2, 120),
    ],
)
def test_lesson_end_uses_hour_length(client, seed, clock, kind, duration, minutes):
    data = lesson_data(kind, seed, clock, duration)
    lesson = post(client, "/lessons", data, 201)
    starts_at = datetime.fromisoformat(lesson["starts_at"])
    ends_at = datetime.fromisoformat(lesson["ends_at"])

    assert lesson["duration"] == duration
    assert ends_at - starts_at == timedelta(minutes=minutes)


@pytest.mark.parametrize(
    "kind,duration,minutes",
    [
        ("theory", 1, 60),
        ("theory", 2, 120),
        ("theory", 2, 15),
        ("driving", 1, 45),
        ("driving", 2, 90),
        ("driving", 2, 15),
    ],
)
def test_database_rejects_wrong_lesson_interval(engine, seed, clock, kind, duration, minutes):
    lesson = Lesson(
        kind=LessonKind(kind),
        starts_at=clock.now(),
        ends_at=clock.now() + timedelta(minutes=minutes),
        duration=duration,
        instructor_id=seed.instructor.id,
    )

    if kind == "theory":
        lesson.group_id = seed.group.id
        lesson.classroom_id = seed.classroom.id
    else:
        lesson.car_id = seed.car.id

    with pytest.raises(IntegrityError) as error:
        with engine.begin() as connection:
            connection.execute(insert(tables[Lesson]).values(**asdict(lesson)))

    assert error.value.orig.sqlstate == "23514"
    assert error.value.orig.diag.constraint_name == "lesson_duration_matches_kind"


@pytest.mark.parametrize("kind", ["theory", "driving"])
@pytest.mark.parametrize("field", ["duration", "ends_at"])
def test_database_rejects_inconsistent_lesson_update(client, seed, clock, engine, kind, field):
    lesson = post(client, "/lessons", lesson_data(kind, seed, clock), 201)

    if field == "duration":
        changes = {"duration": 3}
    else:
        starts_at = datetime.fromisoformat(lesson["starts_at"])
        changes = {"ends_at": starts_at + timedelta(minutes=15)}

    with pytest.raises(IntegrityError) as error:
        with engine.begin() as connection:
            connection.execute(
                update(tables[Lesson])
                .where(tables[Lesson].c.id == UUID(lesson["id"]))
                .values(**changes)
            )

    assert error.value.orig.sqlstate == "23514"
    assert error.value.orig.diag.constraint_name == "lesson_duration_matches_kind"
