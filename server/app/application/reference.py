from dataclasses import asdict
from uuid import UUID

from app.application.base import UseCase
from app.application.dto import AbsenceInput, GroupInput
from app.domain.entities import (
    Account,
    Attendance,
    Car,
    Classroom,
    Curriculum,
    Instructor,
    InstructorAbsence,
    Lesson,
    LessonStatus,
    LoginSession,
    Maintenance,
    Policy,
    Student,
    StudentStatus,
    StudyGroup,
    Tariff,
)
from app.domain.rules import overlaps, require


class ReferenceService(UseCase):
    def update(self, entity, entity_id: UUID, data):
        self.admin()
        self.repo.lock_schedule()

        require(
            entity in (Curriculum, Tariff, Instructor, Car, Classroom), "Неизвестный справочник"
        )
        record = self.repo.get(entity, entity_id, lock=True)
        values = asdict(data)

        if entity == Instructor:
            groups = self.repo.find(StudyGroup, instructor_id=record.id, closed=False)
            require(
                all(group.category in values["categories"] for group in groups),
                "Категория используется в открытой группе",
            )

            for account in self.repo.find(Account, instructor_id=record.id):
                account.full_name = values["full_name"]
                account.email = values["email"]
        elif entity == Car:
            used = self.repo.find(Lesson, car_id=record.id)
            require(
                not used
                or (record.category == values["category"] and record.plate == values["plate"]),
                "Номер и категория использованного автомобиля сохраняются в истории",
            )
        elif entity == Classroom:
            for lesson in self.repo.find(
                Lesson, classroom_id=record.id, status=LessonStatus.PLANNED
            ):
                require(
                    len(self.repo.find(Attendance, lesson_id=lesson.id)) <= values["capacity"],
                    "В кабинете запланировано больше участников",
                    409,
                )

        for name, value in values.items():
            setattr(record, name, value)

        self.audit("reference_updated", record)

        return record

    def create(self, entity, data):
        self.admin()

        require(
            entity in (Curriculum, Tariff, Instructor, Car, Classroom), "Неизвестный справочник"
        )

        record = self.repo.add(entity(**asdict(data)))
        self.audit("reference_created", record)

        return record

    def set_active(self, entity, entity_id: UUID, active: bool):
        self.admin()
        self.repo.lock_schedule()

        require(entity in (Curriculum, Tariff, Car, Classroom), "Неизвестный справочник")

        record = self.repo.get(entity, entity_id, lock=True)

        if not active and entity in (Car, Classroom):
            field = "car_id" if entity == Car else "classroom_id"
            lessons = self.repo.find(Lesson, **{field: entity_id, "status": LessonStatus.PLANNED})

            require(not lessons, "Сначала перенесите или отмените запланированные занятия", 409)

        record.active = active
        self.audit("reference_active", record, {"active": active})

        return record

    def instructor_status(self, instructor_id: UUID, status: str) -> Instructor:
        self.admin()
        self.repo.lock_schedule()

        instructor = self.repo.get(Instructor, instructor_id, lock=True)

        require(instructor.status != "dismissed", "Увольнение необратимо")

        if status != "working":
            lessons = self.repo.find(
                Lesson,
                instructor_id=instructor_id,
                status=LessonStatus.PLANNED,
            )

            require(not lessons, "Сначала перенесите или отмените занятия инструктора", 409)

        instructor.status = status

        if status == "dismissed":
            for account in self.repo.find(Account, instructor_id=instructor_id):
                account.status = "deactivated"
                account.password_hash = None

                for session in self.repo.find(LoginSession, account_id=account.id):
                    self.repo.delete(session)

        self.audit("instructor_status", instructor, {"status": status})

        return instructor

    def absence(self, instructor_id: UUID, data: AbsenceInput) -> InstructorAbsence:
        self.admin()
        self.repo.lock_schedule()
        self.repo.get(Instructor, instructor_id)
        require(data.starts_at.tzinfo is not None, "Нужен часовой пояс")
        require(data.ends_at.tzinfo is not None, "Нужен часовой пояс")
        require(data.ends_at > data.starts_at, "Некорректный интервал")

        lessons = self.repo.find(Lesson, instructor_id=instructor_id, status=LessonStatus.PLANNED)

        for lesson in lessons:
            require(
                not overlaps(data.starts_at, data.ends_at, lesson.starts_at, lesson.ends_at),
                "Период недоступности пересекает запланированное занятие",
                409,
            )

        absence = self.repo.add(InstructorAbsence(instructor_id=instructor_id, **asdict(data)))
        self.audit("instructor_absence", absence)

        return absence

    def maintenance(self, car_id: UUID, service_date) -> Maintenance:
        self.admin()
        self.repo.lock_schedule()

        car = self.repo.get(Car, car_id)

        require(car.active, "Автомобиль списан")
        require(service_date >= self.today(), "Нельзя планировать ТО в прошлом")

        lessons = self.repo.find(Lesson, car_id=car_id, status=LessonStatus.PLANNED)

        for lesson in lessons:
            require(
                lesson.starts_at.astimezone(self.timezone).date() != service_date,
                "Сначала перенесите занятия на дату ТО",
                409,
            )

        maintenance = self.repo.add(Maintenance(car_id=car_id, service_date=service_date))
        self.audit("maintenance_planned", maintenance)

        return maintenance

    def remove_maintenance(self, maintenance_id: UUID):
        self.admin()
        self.repo.lock_schedule()

        maintenance = self.repo.get(Maintenance, maintenance_id)

        require(maintenance.service_date >= self.today(), "История ТО сохраняется")

        self.audit("maintenance_cancelled", maintenance)
        self.repo.delete(maintenance)

    def remove_absence(self, absence_id: UUID):
        self.admin()
        self.repo.lock_schedule()

        absence = self.repo.get(InstructorAbsence, absence_id)

        require(absence.starts_at > self.clock.now(), "История недоступности сохраняется")

        self.audit("absence_cancelled", absence)
        self.repo.delete(absence)

    def group(self, data: GroupInput) -> StudyGroup:
        self.admin()

        curriculum = self.repo.get(Curriculum, data.curriculum_id)
        instructor = self.repo.get(Instructor, data.instructor_id)

        require(curriculum.active, "Учебный план неактивен")
        require(instructor.status == "working", "Инструктор недоступен")
        require(curriculum.category in instructor.categories, "Категория инструктора не подходит")
        require(data.ends_on >= data.starts_on >= self.today(), "Некорректные даты группы")

        group = self.repo.add(
            StudyGroup(
                name=data.name,
                category=curriculum.category,
                starts_on=data.starts_on,
                ends_on=data.ends_on,
                theory_hours=curriculum.theory_hours,
                driving_hours=curriculum.driving_hours,
                instructor_id=instructor.id,
            )
        )
        self.audit("group_created", group)

        return group

    def close_group(self, group_id: UUID) -> StudyGroup:
        self.admin()
        self.repo.lock_schedule()

        group = self.repo.get(StudyGroup, group_id, lock=True)
        students = self.repo.find(Student, group_id=group_id)

        require(not group.closed, "Группа уже закрыта")
        require(
            all(s.status in (StudentStatus.GRADUATED, StudentStatus.EXPELLED) for s in students),
            "В группе остались обучающиеся",
        )
        require(
            not self.repo.find(Lesson, group_id=group_id, status=LessonStatus.PLANNED),
            "Остались запланированные занятия",
        )

        group.closed = True
        self.audit("group_closed", group)

        return group

    def update_policy(self, data) -> Policy:
        self.admin()

        policy = self.repo.get(Policy, self.policy().id, lock=True)

        for name, value in asdict(data).items():
            setattr(policy, name, value)

        self.audit("policy_updated", policy)

        return policy
