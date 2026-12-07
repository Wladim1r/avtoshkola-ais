import json
from datetime import datetime
from pathlib import Path

from app.adapters.external import SystemClock
from app.application.ports import Clock
from app.domain.rules import require
from app.settings import Settings


class AdjustableClock(Clock):
    def __init__(self, path: str, real_clock: Clock | None = None):
        self.path = Path(path)
        self.real_clock = real_clock or SystemClock()

    def now(self) -> datetime:
        if not self.path.exists():
            return self.real_clock.now()

        values = json.loads(self.path.read_text())
        virtual = datetime.fromisoformat(values["virtual"])
        recorded = datetime.fromisoformat(values["recorded"])

        return virtual + (self.real_clock.now() - recorded)

    def set(self, value: datetime):
        require(value.tzinfo is not None, "Укажите дату с часовым поясом")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        values = {"virtual": value.isoformat(), "recorded": self.real_clock.now().isoformat()}
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(values))
        temporary.replace(self.path)


def configured_clock(settings: Settings) -> Clock:
    if settings.clock_file:
        return AdjustableClock(settings.clock_file)

    return SystemClock()
