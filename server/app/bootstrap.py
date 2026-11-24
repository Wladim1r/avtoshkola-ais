import time
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import create_engine

from app.adapters.database import SqlUnitOfWork
from app.adapters.external import BcryptHasher, S3Storage
from app.domain.entities import Account, MaintenanceTask, Policy, Role
from app.domain.rules import require
from app.settings import Settings


def bootstrap():
    settings = Settings()
    engine = create_engine(settings.database_url)

    with SqlUnitOfWork(engine) as uow:
        repo = uow.repository

        if not repo.find(Policy):
            repo.add(Policy())

        if not repo.find(Account):
            require(
                len(settings.bootstrap_password) >= 12, "Задайте BOOTSTRAP_PASSWORD от 12 символов"
            )
            repo.add(
                Account(
                    login=settings.bootstrap_login,
                    password_hash=BcryptHasher().hash(settings.bootstrap_password),
                    role=Role.ADMIN,
                    full_name="Администратор",
                    status="active",
                )
            )

        today = datetime.now(ZoneInfo(settings.timezone)).date()

        if not repo.find(MaintenanceTask, due_on=today):
            repo.add(MaintenanceTask(due_on=today))
        else:
            for task in repo.find(MaintenanceTask, due_on=today):
                task.status = "pending"

        uow.commit()

    storage = S3Storage(settings)

    for attempt in range(20):
        try:
            storage.ensure_bucket()

            break
        except Exception:
            if attempt == 19:
                raise

            time.sleep(2)


if __name__ == "__main__":
    bootstrap()
