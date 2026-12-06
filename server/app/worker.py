import logging
import time
from datetime import timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import create_engine

from app.adapters.database import SqlUnitOfWork
from app.adapters.demo_clock import configured_clock
from app.adapters.external import S3Storage, SmtpMailer
from app.application.privacy import PrivacyService
from app.domain.entities import MaintenanceTask, StorageDeletion
from app.settings import Settings

logger = logging.getLogger(__name__)


def run_once(engine, clock, timezone, storage, mailer, retention_minutes=None):
    now = clock.now()
    local = now.astimezone(timezone)

    if local.weekday() == 5 and 1 <= local.hour < 4:
        return

    with SqlUnitOfWork(engine) as uow:
        for notification in uow.repository.pending_notifications(now):
            try:
                mailer.send(notification.recipient, notification.subject, notification.body)
                notification.sent_at = now
            except Exception:
                notification.attempts += 1
                delay = min(3600, 30 * 2 ** min(notification.attempts, 7))
                notification.next_attempt_at = now + timedelta(seconds=delay)
                logger.warning("Notification delivery failed: %s", notification.id)

        uow.commit()

    with SqlUnitOfWork(engine) as uow:
        privacy = PrivacyService(uow, clock, timezone, None)

        if retention_minutes:
            privacy.retention(retention_minutes)

        for task in uow.repository.find(MaintenanceTask, status="pending"):
            task = uow.repository.get(MaintenanceTask, task.id, lock=True)

            if task.status == "pending" and task.due_on <= local.date():
                privacy.retention(retention_minutes)
                task.status = "done"

        uow.commit()

    with SqlUnitOfWork(engine) as uow:
        for deletion in uow.repository.find(StorageDeletion)[:100]:
            storage.delete(deletion.key)
            uow.repository.delete(deletion)

        uow.commit()


def main():
    logging.basicConfig(level=logging.INFO)
    settings = Settings()
    engine = create_engine(settings.database_url, pool_pre_ping=True)
    clock = configured_clock(settings)
    timezone = ZoneInfo(settings.timezone)
    storage = S3Storage(settings)
    mailer = SmtpMailer(settings)

    while True:
        try:
            run_once(
                engine, clock, timezone, storage, mailer, settings.demo_retention_minutes or None
            )
        except Exception as error:
            logger.error("Background cycle failed: %s", type(error).__name__)

        time.sleep(5)


if __name__ == "__main__":
    main()
