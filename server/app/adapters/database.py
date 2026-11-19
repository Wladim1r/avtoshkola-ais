from datetime import datetime
from uuid import UUID

from sqlalchemy import Engine, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.adapters.schema import number_counter, tables
from app.application.ports import Repository, UnitOfWork
from app.domain.entities import Application, Entity, Notification
from app.domain.rules import BusinessError


class SqlRepository(Repository):
    def __init__(self, session: Session):
        self.session = session

    def get[T: Entity](self, entity: type[T], entity_id: UUID | None, lock: bool = False) -> T:
        query = select(entity).where(tables[entity].c.id == entity_id)

        if lock:
            query = query.with_for_update()

        result = self.session.scalars(query).one_or_none()

        if result is None:
            raise BusinessError("Запись не найдена", 404)

        return result

    def find[T: Entity](self, entity: type[T], **filters) -> list[T]:
        query = select(entity)

        for name, value in filters.items():
            query = query.where(getattr(entity, name) == value)

        return list(self.session.scalars(query.order_by(tables[entity].c.id)))

    def add[T: Entity](self, entity: T) -> T:
        self.session.add(entity)

        return entity

    def delete(self, entity: Entity):
        self.session.delete(entity)

    def lock_schedule(self):
        self.session.execute(text("SELECT pg_advisory_xact_lock(705231)"))

    def next_number(self, kind: str, year: int) -> str:
        insertion = insert(number_counter).values(kind=kind, year=year, value=1)
        query = insertion.on_conflict_do_update(
            index_elements=[number_counter.c.kind, number_counter.c.year],
            set_={"value": number_counter.c.value + 1},
        ).returning(number_counter.c.value)
        value = self.session.scalar(query)

        return f"{year}/{value}"

    def archive(self, application_id: UUID, year: int):
        self.session.flush()
        self.session.execute(text("SELECT ensure_archive_partitions(:year)"), {"year": year})
        self.session.execute(
            update(Application)
            .where(tables[Application].c.id == application_id)
            .values(archive_year=year)
            .execution_options(synchronize_session=False)
        )
        self.session.expunge_all()

    def pending_notifications(self, now: datetime) -> list[Notification]:
        table = tables[Notification]
        query = (
            select(Notification)
            .where(table.c.sent_at.is_(None), table.c.next_attempt_at <= now)
            .order_by(table.c.next_attempt_at)
            .limit(25)
            .with_for_update(skip_locked=True)
        )

        return list(self.session.scalars(query))


class SqlUnitOfWork(UnitOfWork):
    def __init__(self, engine: Engine):
        self.engine = engine

    def __enter__(self):
        self.session = Session(self.engine, expire_on_commit=False)
        self.repository = SqlRepository(self.session)
        self.cleanups = []
        self.committed = False

        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.session.rollback()
        self.session.close()

        if not self.committed:
            for cleanup in reversed(self.cleanups):
                cleanup()

    def flush(self):
        self.session.flush()

    def commit(self):
        try:
            self.session.commit()
            self.committed = True
        except IntegrityError as error:
            self.session.rollback()

            raise BusinessError("Конфликт данных или пересечение ресурсов", 409) from error

    def on_rollback(self, callback):
        self.cleanups.append(callback)
