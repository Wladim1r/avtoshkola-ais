from datetime import UTC, date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from app.domain.entities import Category
from app.domain.rules import (
    BusinessError,
    add_months,
    age_on,
    overlaps,
    refund_amount,
    validate_age,
    validate_school_hours,
    workdays_after,
)


@pytest.mark.parametrize("category,age", [(Category.A, 18), (Category.B, 17)])
def test_age_at_actual_end(category, age):
    end = date(2026, 11, 30)
    birth = date(2026 - age, 11, 30)
    validate_age(birth, category, end)

    with pytest.raises(BusinessError):
        validate_age(birth.replace(day=1, month=12), category, end)


def test_calendar_boundaries():
    assert age_on(date(2008, 12, 1), date(2026, 11, 30)) == 17
    assert add_months(date(2024, 2, 29), 12) == date(2025, 2, 28)
    assert workdays_after(date(2026, 12, 4), 2) == date(2026, 12, 8)


def test_half_open_intervals():
    start = datetime(2026, 11, 30, 8, tzinfo=UTC)
    end = start.replace(hour=9)
    assert not overlaps(start, end, end, end.replace(hour=10))
    assert overlaps(start, end, start.replace(minute=30), end.replace(minute=30))


def test_local_school_hours():
    timezone = ZoneInfo("Europe/Moscow")
    validate_school_hours(
        datetime(2026, 11, 30, 5, tzinfo=UTC),
        datetime(2026, 11, 30, 17, tzinfo=UTC),
        timezone,
    )

    with pytest.raises(BusinessError):
        validate_school_hours(
            datetime(2026, 12, 6, 10, tzinfo=UTC),
            datetime(2026, 12, 6, 11, tzinfo=UTC),
            timezone,
        )


def test_refund_never_exceeds_payment_and_uses_price():
    assert refund_amount(Decimal("1000"), Decimal("10000"), 0, 4) == Decimal("1000.00")
    assert refund_amount(Decimal("1000"), Decimal("10000"), 2, 4) == Decimal("0.00")
    assert refund_amount(Decimal("10000"), Decimal("10000"), 1, 4) == Decimal("7500.00")
