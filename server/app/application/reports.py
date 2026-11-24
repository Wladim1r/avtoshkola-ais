from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID

from app.application.base import UseCase
from app.application.dto import Progress
from app.application.learning import LearningService
from app.domain.entities import (
    Application,
    Car,
    Contract,
    Document,
    Instructor,
    Lesson,
    LessonStatus,
    Payment,
    Role,
    Student,
    StudentStatus,
    StudyGroup,
)
from app.domain.rules import require


@dataclass(kw_only=True)
class LoadRow:
    resource_type: str
    resource_id: UUID
    name: str
    hour: int
    planned_minutes: int
    completed_minutes: int


@dataclass(kw_only=True)
class RevenueRow:
    month: date
    payments: Decimal
    refunds: Decimal
    net: Decimal


@dataclass(kw_only=True)
class FunnelRow:
    status: str
    count: int


@dataclass(kw_only=True)
class ProgressRow:
    student_id: UUID
    group_id: UUID
    full_name: str
    progress: Progress


@dataclass(kw_only=True)
class Signal:
    kind: str
    entity_id: UUID
    message: str


class ReportService(UseCase):
    def period(self, from_on: date, to_on: date):
        self.roles(Role.ADMIN, Role.DIRECTOR)
        require(
            timedelta(0) <= to_on - from_on <= timedelta(days=366), "Период должен быть до 366 дней"
        )

    def load(self, from_on: date, to_on: date) -> list[LoadRow]:
        self.period(from_on, to_on)

        instructors = {i.id: i.full_name for i in self.repo.find(Instructor)}
        cars = {c.id: c.plate for c in self.repo.find(Car)}
        totals: dict[tuple[str, UUID, int], list[int]] = defaultdict(lambda: [0, 0])

        for lesson in self.repo.find(Lesson):
            if lesson.status not in (LessonStatus.PLANNED, LessonStatus.DONE):
                continue

            start = lesson.starts_at.astimezone(self.timezone)
            end = lesson.ends_at.astimezone(self.timezone)

            if not from_on <= start.date() <= to_on:
                continue

            while start < end:
                next_hour = start.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
                segment_end = min(end, next_hour)
                minutes = int((segment_end - start).total_seconds() / 60)
                index = 1 if lesson.status == LessonStatus.DONE else 0
                totals[("instructor", lesson.instructor_id, start.hour)][index] += minutes

                if lesson.car_id:
                    totals[("car", lesson.car_id, start.hour)][index] += minutes

                start = segment_end

        rows = []

        for (kind, resource_id, hour), values in totals.items():
            name = instructors[resource_id] if kind == "instructor" else cars[resource_id]
            rows.append(
                LoadRow(
                    resource_type=kind,
                    resource_id=resource_id,
                    name=name,
                    hour=hour,
                    planned_minutes=values[0],
                    completed_minutes=values[1],
                )
            )

        return sorted(rows, key=lambda row: (row.resource_type, row.name, row.hour))

    def revenue(self, from_on: date, to_on: date) -> list[RevenueRow]:
        self.period(from_on, to_on)

        totals: dict[date, list[Decimal]] = defaultdict(lambda: [Decimal("0"), Decimal("0")])

        for payment in self.repo.find(Payment):
            if from_on <= payment.paid_on <= to_on:
                month = payment.paid_on.replace(day=1)
                totals[month][0] += payment.amount

        for contract in self.repo.find(Contract):
            if contract.ended_on and from_on <= contract.ended_on <= to_on:
                month = contract.ended_on.replace(day=1)
                totals[month][1] += contract.refund

        return [
            RevenueRow(
                month=month, payments=values[0], refunds=values[1], net=values[0] - values[1]
            )
            for month, values in sorted(totals.items())
        ]

    def funnel(self, from_on: date, to_on: date) -> list[FunnelRow]:
        self.period(from_on, to_on)

        counts: dict[str, int] = defaultdict(int)

        for application in self.repo.find(Application):
            if from_on <= application.created_at.astimezone(self.timezone).date() <= to_on:
                counts[application.status] += 1

        return [FunnelRow(status=status, count=count) for status, count in sorted(counts.items())]

    def progress(self) -> list[ProgressRow]:
        self.roles(Role.ADMIN, Role.DIRECTOR)

        learning = LearningService(self.uow, self.clock, self.timezone, self.actor)
        applications = {a.id: a for a in self.repo.find(Application)}
        rows = []

        for student in self.repo.find(Student):
            application = applications[student.application_id]

            if application.anonymized:
                continue

            rows.append(
                ProgressRow(
                    student_id=student.id,
                    group_id=student.group_id,
                    full_name=application.full_name,
                    progress=learning.progress(student.id),
                )
            )

        return rows

    def signals(self) -> list[Signal]:
        self.roles(Role.ADMIN, Role.DIRECTOR)

        learning = LearningService(self.uow, self.clock, self.timezone, self.actor)
        groups = {g.id: g for g in self.repo.find(StudyGroup)}
        today = self.today()
        signals = []

        for student in self.repo.find(Student):
            if student.status not in (StudentStatus.ENROLLED, StudentStatus.LEARNING):
                continue

            group = groups[student.group_id]

            if today <= group.starts_on:
                continue

            days = max(1, (group.ends_on - group.starts_on).days)
            elapsed = min(days, (today - group.starts_on).days)
            progress = learning.progress(student.id)
            theory_behind = progress.theory_hours * days < group.theory_hours * elapsed
            driving_behind = progress.driving_hours * days < group.driving_hours * elapsed

            if theory_behind or driving_behind:
                signals.append(
                    Signal(
                        kind="behind_plan",
                        entity_id=student.id,
                        message="Ученик отстаёт от равномерного темпа учебного плана",
                    )
                )

        for document in self.repo.find(Document, status="draft"):
            if document.issued_on + timedelta(days=self.policy().unsigned_days) < today:
                signals.append(
                    Signal(
                        kind="unsigned_document",
                        entity_id=document.id,
                        message="Истёк срок подписания документа",
                    )
                )

        return signals
