from calendar import monthrange
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

from app.domain.entities import Category


class BusinessError(Exception):
    def __init__(self, message: str, status: int = 422, details: dict | None = None):
        self.message = message
        self.status = status
        self.details = details or {}

        super().__init__(message)


def require(condition: bool, message: str, status: int = 422):
    if not condition:
        raise BusinessError(message, status)


def age_on(birth_date: date | None, target: date) -> int:
    if birth_date is None:
        raise BusinessError("Не указана дата рождения")

    years = target.year - birth_date.year

    if (target.month, target.day) < (birth_date.month, birth_date.day):
        years -= 1

    return years


def validate_age(birth_date: date | None, category: Category, ends_on: date):
    minimum = 18 if category == Category.A else 17

    require(age_on(birth_date, ends_on) >= minimum, "Недостаточный возраст к окончанию обучения")


def add_months(value: date | None, months: int) -> date:
    if value is None:
        raise BusinessError("Не указана дата")

    month_index = value.year * 12 + value.month - 1 + months
    year, month = divmod(month_index, 12)
    month += 1
    day = min(value.day, monthrange(year, month)[1])

    return date(year, month, day)


def workdays_after(value: date, count: int) -> date:
    result = value

    while count > 0:
        result += timedelta(days=1)

        if result.weekday() < 5:
            count -= 1

    return result


def overlaps(start: datetime, end: datetime, other_start: datetime, other_end: datetime) -> bool:
    return start < other_end and other_start < end


def validate_school_hours(start: datetime, end: datetime, timezone: ZoneInfo):
    require(start.tzinfo is not None and end.tzinfo is not None, "Нужен часовой пояс")

    local_start = start.astimezone(timezone)
    local_end = end.astimezone(timezone)
    weekday = local_start.weekday()
    opens = time(9) if weekday == 5 else time(8)
    closes = time(16) if weekday == 5 else time(20)

    require(
        weekday < 6
        and local_start.date() == local_end.date()
        and local_start.time() >= opens
        and local_end.time() <= closes,
        "Занятие выходит за часы работы автошколы",
    )


def refund_amount(paid: Decimal, price: Decimal, completed: int, required: int) -> Decimal:
    fraction = Decimal(min(completed, required)) / Decimal(required)
    consumed = price * fraction
    refund = max(Decimal("0"), paid - consumed)

    return refund.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
