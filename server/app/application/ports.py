from abc import ABC, abstractmethod
from collections.abc import Callable
from datetime import datetime
from typing import Any
from uuid import UUID

from app.application.dto import EmailContent
from app.domain.entities import Entity, Notification


class Repository(ABC):
    @abstractmethod
    def get[T: Entity](self, entity: type[T], entity_id: UUID | None, lock: bool = False) -> T:
        raise NotImplementedError

    @abstractmethod
    def find[T: Entity](self, entity: type[T], **filters: Any) -> list[T]:
        raise NotImplementedError

    @abstractmethod
    def add[T: Entity](self, entity: T) -> T:
        raise NotImplementedError

    @abstractmethod
    def delete(self, entity: Entity):
        raise NotImplementedError

    @abstractmethod
    def lock_schedule(self):
        raise NotImplementedError

    @abstractmethod
    def next_number(self, kind: str, year: int) -> str:
        raise NotImplementedError

    @abstractmethod
    def archive(self, application_id: UUID, year: int):
        raise NotImplementedError

    @abstractmethod
    def pending_notifications(self, now: datetime) -> list[Notification]:
        raise NotImplementedError


class UnitOfWork(ABC):
    repository: Repository

    @abstractmethod
    def __enter__(self):
        raise NotImplementedError

    @abstractmethod
    def __exit__(self, exc_type, exc_value, traceback):
        raise NotImplementedError

    @abstractmethod
    def flush(self):
        raise NotImplementedError

    @abstractmethod
    def commit(self):
        raise NotImplementedError

    @abstractmethod
    def on_rollback(self, callback: Callable[[], None]):
        raise NotImplementedError


type UnitOfWorkFactory = Callable[[], UnitOfWork]


class PasswordHasher(ABC):
    @abstractmethod
    def hash(self, password: str) -> str:
        raise NotImplementedError

    @abstractmethod
    def verify(self, password: str, hashed: str) -> bool:
        raise NotImplementedError


class ObjectStorage(ABC):
    @abstractmethod
    def put(self, key: str, data: bytes, content_type: str):
        raise NotImplementedError

    @abstractmethod
    def get(self, key: str) -> bytes:
        raise NotImplementedError

    @abstractmethod
    def delete(self, key: str):
        raise NotImplementedError


class DocumentRenderer(ABC):
    @abstractmethod
    def render(self, template: str, context: dict) -> tuple[bytes, bytes]:
        raise NotImplementedError


class Mailer(ABC):
    @abstractmethod
    def send(self, recipient: str, subject: str, body: str):
        raise NotImplementedError


class EmailRenderer(ABC):
    @abstractmethod
    def render(self, template: str, context: dict[str, str]) -> EmailContent:
        raise NotImplementedError


class Clock(ABC):
    @abstractmethod
    def now(self) -> datetime:
        raise NotImplementedError
