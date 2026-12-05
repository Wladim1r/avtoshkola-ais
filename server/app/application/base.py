from uuid import UUID
from zoneinfo import ZoneInfo

from app.application.ports import Clock, UnitOfWork
from app.domain.entities import (
    Account,
    Application,
    AuditEntry,
    Evidence,
    Notification,
    Policy,
    Role,
    Student,
)
from app.domain.rules import BusinessError, require


class UseCase:
    def __init__(self, uow: UnitOfWork, clock: Clock, timezone: ZoneInfo, actor: Account | None):
        self.uow = uow
        self.repo = uow.repository
        self.clock = clock
        self.timezone = timezone
        self._actor = actor

    @property
    def actor(self) -> Account:
        if self._actor is None:
            raise BusinessError("Нужна авторизация", 401)

        return self._actor

    def today(self):
        return self.clock.now().astimezone(self.timezone).date()

    def policy(self) -> Policy:
        return self.repo.find(Policy)[0]

    def roles(self, *roles: Role):
        require(self.actor is not None, "Нужна авторизация", 401)
        require(self.actor.role in roles, "Недостаточно прав", 403)

    def admin(self):
        self.roles(Role.ADMIN)

        local = self.clock.now().astimezone(self.timezone)

        require(
            local.weekday() < 5 and 9 <= local.hour < 18,
            "Операция доступна пн–пт с 09:00 до 18:00",
            403,
        )

    def student_access(self, student_id: UUID | None, allow_instructor: bool = False) -> Student:
        require(self.actor is not None, "Нужна авторизация", 401)

        student = self.repo.get(Student, student_id)

        if self.actor.role == Role.STUDENT:
            require(self.actor.student_id == student.id, "Нет доступа к личному делу", 403)
        elif self.actor.role == Role.INSTRUCTOR:
            require(allow_instructor, "Нет доступа к личному делу", 403)
        else:
            self.roles(Role.ADMIN, Role.DIRECTOR)

        return student

    def writable(self, application_id: UUID) -> Application:
        application = self.repo.get(Application, application_id, lock=True)

        require(application.archive_year == 0, "Архивное дело доступно только для чтения")
        require(not application.blocked, "Обработка данных приостановлена")
        require(not application.anonymized, "Данные обезличены")

        return application

    def audit(self, action: str, entity, details: dict | None = None):
        self.repo.add(
            AuditEntry(
                actor_id=self._actor.id if self._actor else None,
                action=action,
                entity_type=type(entity).__name__,
                entity_id=entity.id,
                details=details or {},
                created_at=self.clock.now(),
            )
        )

    def evidence(self, evidence_id: UUID | None, kind: str, application_id: UUID | None = None):
        evidence = self.repo.get(Evidence, evidence_id)

        require(evidence.kind == kind, "Неверный вид документа-основания")
        require(evidence.issued_on <= self.today(), "Основание не может быть датировано будущим")
        require(evidence.application_id == application_id, "Основание относится к другому делу")

        return evidence

    def notify(self, application: Application, subject: str, body: str):
        if application.email and not application.blocked and not application.anonymized:
            self.repo.add(
                Notification(
                    recipient=application.email,
                    subject=subject,
                    body=body,
                    application_id=application.id,
                    next_attempt_at=self.clock.now(),
                )
            )
