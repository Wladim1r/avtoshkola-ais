import argparse
from datetime import datetime, timedelta

from app.adapters.demo_clock import DemoClock
from app.domain.rules import require
from app.settings import Settings


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["init", "set", "advance", "now"])
    parser.add_argument("--at", type=datetime.fromisoformat)
    parser.add_argument("--minutes", type=int, default=0)
    arguments = parser.parse_args()
    settings = Settings()
    require(bool(settings.demo_clock_file), "Команда доступна только в демонстрационном контуре")
    clock = DemoClock(settings.demo_clock_file)

    if arguments.action == "set" or (arguments.action == "init" and not clock.path.exists()):
        require(arguments.at is not None, "Укажите --at с датой и часовым поясом")
        clock.set(arguments.at)
    elif arguments.action == "advance":
        require(arguments.minutes > 0, "Укажите положительное число минут")
        clock.set(clock.now() + timedelta(minutes=arguments.minutes))

    print(clock.now().isoformat())


if __name__ == "__main__":
    main()
