from dataclasses import asdict, dataclass
from datetime import datetime, time, timedelta
from uuid import UUID

from app.application.base import UseCase
from app.application.dto import CompleteLessonInput, LessonInput, RescheduleInput, Slot
from app.domain.entities import (
    Application,
    Attendance,
    Car,
    Category,
    Classroom,
    Contract,
    Instructor,
    InstructorAbsence,
    Lesson,
    LessonKind,
    LessonStatus,
    Maintenance,
    Notification,
    Role,
    Student,
    StudentStatus,
    StudyGroup,
)
from app.domain.rules import (
    BusinessError,
    age_on,
    overlaps,
    require,
    validate_school_hours,
)


@dataclass
class ScheduleSnapshot:
    lessons: list[Lesson]
    attendance: list[Attendance]
    absences: list[InstructorAbsence]
    maintenance: list[Maintenance]
    applications: dict[UUID, Application]
    contracts: dict[UUID, Contract]
    groups: dict[UUID, StudyGroup]
    instructors: dict[UUID, Instructor]
    cars: dict[UUID, Car]
    classrooms: dict[UUID, Classroom]


class ScheduleService(UseCase):
    def snapshot(self) -> ScheduleSnapshot:
        lessons = self.repo.find(Lesson)

        return ScheduleSnapshot(
            lessons=[
                lesson
                for lesson in lessons
                if lesson.status in (LessonStatus.PLANNED, LessonStatus.DONE)
            ],
            attendance=self.repo.find(Attendance),
            absences=self.repo.find(InstructorAbsence),
            maintenance=self.repo.find(Maintenance),
            applications={item.id: item for item in self.repo.find(Application)},
            contracts={item.id: item for item in self.repo.find(Contract)},
            groups={item.id: item for item in self.repo.find(StudyGroup)},
            instructors={item.id: item for item in self.repo.find(Instructor)},
            cars={item.id: item for item in self.repo.find(Car)},
            classrooms={item.id: item for item in self.repo.find(Classroom)},
        )

    def participants(self, lesson: Lesson) -> list[Student]:
        attendance = self.repo.find(Attendance, lesson_id=lesson.id)

        return [self.repo.get(Student, a.student_id) for a in attendance]

    def access(self, lesson: Lesson, instructor_allowed: bool = False):
        require(self.actor is not None, "Нужна авторизация", 401)

        if self.actor.role == Role.ADMIN:
            return

        if self.actor.role == Role.INSTRUCTOR and instructor_allowed:
            require(
                lesson.instructor_id == self.actor.instructor_id,
                "Это занятие другого инструктора",
                403,
            )

            return

        self.roles(Role.STUDENT)

        student_ids = {s.id for s in self.participants(lesson)}

        require(
            self.actor.student_id is not None and self.actor.student_id in student_ids,
            "Это занятие другого ученика",
            403,
        )

    def visible_lessons(self, starts_at: datetime, ends_at: datetime) -> list[Lesson]:
        self.roles(Role.ADMIN, Role.INSTRUCTOR, Role.STUDENT)
        require(starts_at.tzinfo is not None and ends_at.tzinfo is not None, "Нужен часовой пояс")
        require(
            timedelta(0) < ends_at - starts_at <= timedelta(days=93),
            "Период должен быть до 93 дней",
        )

        lessons = self.repo.find(Lesson)

        if self.actor.role == Role.INSTRUCTOR:
            lessons = [
                lesson for lesson in lessons if lesson.instructor_id == self.actor.instructor_id
            ]
        elif self.actor.role == Role.STUDENT:
            attendance = self.repo.find(Attendance, student_id=self.actor.student_id)
            lesson_ids = {a.lesson_id for a in attendance}
            lessons = [lesson for lesson in lessons if lesson.id in lesson_ids]

        return sorted(
            [
                lesson
                for lesson in lessons
                if overlaps(starts_at, ends_at, lesson.starts_at, lesson.ends_at)
            ],
            key=lambda lesson: lesson.starts_at,
        )

    def check(
        self,
        lesson: Lesson,
        students: list[Student],
        snapshot: ScheduleSnapshot,
        exclude_id: UUID | None = None,
    ):
        require(lesson.starts_at >= self.clock.now(), "Нельзя бронировать прошедшее время")
        validate_school_hours(lesson.starts_at, lesson.ends_at, self.timezone)

        instructor = snapshot.instructors.get(lesson.instructor_id)

        if instructor is None:
            raise BusinessError("Инструктор не найден", 404)

        require(instructor.status == "working", "Инструктор недоступен", 409)

        student_ids = {s.id for s in students}
        lesson_ids = {a.lesson_id for a in snapshot.attendance if a.student_id in student_ids}
        group_ids = {s.group_id for s in students}
        local_date = lesson.starts_at.astimezone(self.timezone).date()

        for student in students:
            require(
                student.status in (StudentStatus.ENROLLED, StudentStatus.LEARNING),
                "Ученик не обучается",
            )

            application = snapshot.applications[student.application_id]
            contract = snapshot.contracts[student.contract_id]
            group = snapshot.groups[student.group_id]

            require(application.archive_year == 0, "Архивное дело доступно только для чтения")
            require(
                not application.blocked and not application.anonymized,
                "Обработка данных недоступна",
            )

            require(contract.status == "signed", "Договор не действует")
            require(not group.closed, "Группа закрыта")
            require(group.starts_on <= local_date <= group.ends_on, "Занятие вне периода обучения")
            require(group.category in instructor.categories, "Категория инструктора не подходит")

            if lesson.kind == LessonKind.DRIVING and group.category == Category.B:
                require(
                    age_on(application.birth_date, local_date) >= 16, "Вождение B доступно с 16 лет"
                )

        if lesson.kind == LessonKind.THEORY:
            if lesson.group_id is None or lesson.classroom_id is None:
                raise BusinessError("Нужны группа и кабинет")

            theory_group = snapshot.groups.get(lesson.group_id)
            classroom = snapshot.classrooms.get(lesson.classroom_id)

            if theory_group is None or classroom is None:
                raise BusinessError("Группа или кабинет не найдены", 404)

            require(not theory_group.closed, "Группа закрыта")
            require(
                theory_group.starts_on <= local_date <= theory_group.ends_on,
                "Занятие вне периода обучения",
            )
            require(
                theory_group.category in instructor.categories, "Категория инструктора не подходит"
            )
            require(classroom.active, "Кабинет недоступен", 409)
            require(len(students) <= classroom.capacity, "Недостаточно мест в кабинете", 409)
        else:
            if lesson.car_id is None:
                raise BusinessError("Нужен автомобиль")

            car = snapshot.cars.get(lesson.car_id)
            group = snapshot.groups[students[0].group_id]

            if car is None:
                raise BusinessError("Автомобиль не найден", 404)

            require(car.active and car.category == group.category, "Автомобиль не подходит", 409)

            for maintenance in snapshot.maintenance:
                require(
                    maintenance.car_id != car.id or maintenance.service_date != local_date,
                    "Автомобиль на ТО",
                    409,
                )

        for absence in snapshot.absences:
            require(
                absence.instructor_id != instructor.id
                or not overlaps(
                    lesson.starts_at, lesson.ends_at, absence.starts_at, absence.ends_at
                ),
                "Инструктор недоступен в этот период",
                409,
            )

        for existing in snapshot.lessons:
            if existing.id == exclude_id:
                continue

            if not overlaps(lesson.starts_at, lesson.ends_at, existing.starts_at, existing.ends_at):
                continue

            conflict = (
                existing.instructor_id == lesson.instructor_id
                or (lesson.car_id is not None and existing.car_id == lesson.car_id)
                or (
                    lesson.classroom_id is not None and existing.classroom_id == lesson.classroom_id
                )
                or (lesson.group_id is not None and existing.group_id == lesson.group_id)
                or existing.id in lesson_ids
                or existing.group_id in group_ids
            )

            require(not conflict, "Пересечение занятий ученика, группы или ресурсов", 409)

    def build(self, data: LessonInput) -> tuple[Lesson, list[Student]]:
        if data.kind == LessonKind.DRIVING:
            require(
                data.student_id is not None and data.car_id is not None, "Нужны ученик и автомобиль"
            )
            require(
                data.group_id is None and data.classroom_id is None,
                "У вождения нет группы и кабинета",
            )

            student = self.student_access(data.student_id)
            students = [self.repo.get(Student, student.id, lock=True)]
            minutes = 60
        else:
            self.admin()
            require(
                data.group_id is not None and data.classroom_id is not None,
                "Нужны группа и кабинет",
            )
            require(data.student_id is None and data.car_id is None, "Теория назначается группе")

            group = self.repo.get(StudyGroup, data.group_id, lock=True)
            students = [
                s
                for s in self.repo.find(Student, group_id=group.id)
                if s.status in (StudentStatus.ENROLLED, StudentStatus.LEARNING)
            ]
            require(bool(students), "В группе нет учеников")
            minutes = 45

        require(data.starts_at.tzinfo is not None, "Нужен часовой пояс")

        values = asdict(data)
        values.pop("student_id")
        lesson = Lesson(
            ends_at=data.starts_at + timedelta(minutes=minutes * data.duration), **values
        )

        return lesson, students

    def book(self, data: LessonInput) -> Lesson:
        self.roles(Role.ADMIN, Role.STUDENT)

        if self.actor.role == Role.ADMIN:
            self.admin()

        self.repo.lock_schedule()
        lesson, students = self.build(data)
        snapshot = self.snapshot()

        try:
            self.check(lesson, students, snapshot)
        except BusinessError as error:
            if error.status == 409 and lesson.kind == LessonKind.DRIVING:
                slots = self.find_slots(students[0], lesson, snapshot, limit=5)
                error.details["slots"] = [asdict(slot) for slot in slots]

            raise

        self.repo.add(lesson)
        self.uow.flush()

        for student in students:
            self.repo.add(Attendance(lesson_id=lesson.id, student_id=student.id))

        self.audit("lesson_booked", lesson)
        self.notify_lesson(lesson, students, "Занятие назначено")

        return lesson

    def ensure_reschedulable(self, lesson: Lesson):
        require(lesson.status == LessonStatus.PLANNED, "Занятие не запланировано")
        require(
            lesson.starts_at - self.clock.now() >= timedelta(hours=self.policy().reschedule_hours),
            "До начала занятия осталось меньше допустимого срока переноса",
        )

    def reschedule(self, lesson_id: UUID, data: RescheduleInput) -> Lesson:
        self.roles(Role.ADMIN, Role.STUDENT)

        if self.actor.role == Role.ADMIN:
            self.admin()

        self.repo.lock_schedule()
        old = self.repo.get(Lesson, lesson_id, lock=True)
        self.access(old)
        self.ensure_reschedulable(old)

        if old.kind == LessonKind.THEORY:
            self.admin()
            require(data.car_id is None, "У теории нет автомобиля")

        students = self.participants(old)
        duration = old.ends_at - old.starts_at
        require(data.starts_at.tzinfo is not None, "Нужен часовой пояс")

        new = Lesson(
            kind=old.kind,
            starts_at=data.starts_at,
            ends_at=data.starts_at + duration,
            duration=old.duration,
            instructor_id=old.instructor_id,
            group_id=old.group_id,
            car_id=data.car_id or old.car_id,
            classroom_id=old.classroom_id,
            previous_id=old.id,
        )
        require(new.starts_at != old.starts_at or new.car_id != old.car_id, "Занятие не изменилось")
        self.check(new, students, self.snapshot(), exclude_id=old.id)

        old.status = LessonStatus.RESCHEDULED
        old.reason = data.reason
        self.uow.flush()
        self.repo.add(new)
        self.uow.flush()

        for student in students:
            self.repo.add(Attendance(lesson_id=new.id, student_id=student.id))

        self.audit("lesson_rescheduled", old, {"new_id": str(new.id)})
        self.notify_lesson(new, students, "Занятие перенесено", previous_start=old.starts_at)

        return new

    def cancel(self, lesson_id: UUID, reason: str) -> Lesson:
        self.roles(Role.ADMIN, Role.STUDENT)
        self.repo.lock_schedule()

        lesson = self.repo.get(Lesson, lesson_id, lock=True)
        self.access(lesson)

        require(lesson.status == LessonStatus.PLANNED, "Занятие не запланировано")
        require(lesson.starts_at > self.clock.now(), "Занятие уже началось")

        if self.actor.role == Role.STUDENT:
            require(lesson.kind == LessonKind.DRIVING, "Отмена теории доступна администратору", 403)
            self.ensure_reschedulable(lesson)
        else:
            self.admin()

        lesson.status = LessonStatus.CANCELLED
        lesson.reason = reason
        self.audit("lesson_cancelled", lesson)
        self.notify_lesson(lesson, self.participants(lesson), "Занятие отменено")

        return lesson

    def complete(self, lesson_id: UUID, data: CompleteLessonInput) -> Lesson:
        self.roles(Role.ADMIN, Role.INSTRUCTOR)
        self.repo.lock_schedule()

        lesson = self.repo.get(Lesson, lesson_id, lock=True)
        self.access(lesson, instructor_allowed=True)

        if lesson.kind == LessonKind.THEORY:
            self.roles(Role.INSTRUCTOR)
        elif self.actor.role == Role.ADMIN:
            self.admin()

        require(lesson.status == LessonStatus.PLANNED, "Занятие уже обработано")
        require(lesson.ends_at <= self.clock.now(), "Занятие ещё не закончилось")

        attendance = self.repo.find(Attendance, lesson_id=lesson.id)
        expected = {a.student_id for a in attendance}
        actual = {a.student_id for a in data.attendance}

        require(
            expected == actual and len(actual) == len(data.attendance),
            "Нужны отметки всех участников без повторов",
        )

        if lesson.kind == LessonKind.THEORY:
            require(data.evidence_id is not None, "Нужна подписанная ведомость теории")
            evidence = self.evidence(data.evidence_id, "theory_statement")
            require(
                evidence.created_by == self.actor.id,
                "Ведомость загружена другим пользователем",
                403,
            )

            lesson.evidence_id = data.evidence_id
        else:
            require(data.evidence_id is None, "Для журнала вождения основание не требуется")

        marks = {a.student_id: a.present for a in data.attendance}

        for record in attendance:
            student = self.repo.get(Student, record.student_id)
            self.writable(student.application_id)
            require(
                student.status in (StudentStatus.ENROLLED, StudentStatus.LEARNING),
                "Ученик завершил обучение",
            )
            record.present = marks[student.id]
            student.status = StudentStatus.LEARNING

        lesson.status = LessonStatus.DONE
        self.audit("lesson_completed", lesson)

        return lesson

    def notify_lesson(
        self,
        lesson: Lesson,
        students: list[Student],
        subject: str,
        previous_start: datetime | None = None,
    ):
        local = lesson.starts_at.astimezone(self.timezone)

        if previous_start is not None:
            previous_local = previous_start.astimezone(self.timezone)
            kind = (
                "Теоретическое занятие"
                if lesson.kind == LessonKind.THEORY
                else "Занятие по вождению"
            )
            body = (
                f"{kind} перенесено с {previous_local:%d.%m.%Y %H:%M} "
                f"на {local:%d.%m.%Y %H:%M}."
            )
        else:
            body = f"{subject}. Начало: {local:%d.%m.%Y %H:%M}."

        for student in students:
            application = self.repo.get(Application, student.application_id)
            self.notify(application, subject, body)

        instructor = self.repo.get(Instructor, lesson.instructor_id)

        if instructor.email:
            self.repo.add(
                Notification(
                    recipient=instructor.email,
                    subject=subject,
                    body=body,
                    next_attempt_at=self.clock.now(),
                )
            )

    def find_slots(
        self,
        student: Student,
        original: Lesson,
        snapshot: ScheduleSnapshot,
        limit: int,
        exclude_id: UUID | None = None,
    ) -> list[Slot]:

        policy = self.policy()
        group = snapshot.groups[student.group_id]
        cars = [c for c in snapshot.cars.values() if c.active and c.category == group.category]
        now = self.clock.now().astimezone(self.timezone)
        duration = original.ends_at - original.starts_at
        candidates = []

        for day_offset in range(policy.search_days):
            day = now.date() + timedelta(days=day_offset)

            if day.weekday() == 6:
                continue

            opens = time(9) if day.weekday() == 5 else time(8)
            closes = time(16) if day.weekday() == 5 else time(20)
            start = datetime.combine(day, opens, self.timezone)
            closing = datetime.combine(day, closes, self.timezone)

            def car_priority(car, target_day=day):
                load = sum(
                    lesson.duration
                    for lesson in snapshot.lessons
                    if lesson.car_id == car.id
                    and lesson.starts_at.astimezone(self.timezone).date() == target_day
                )

                return car.id != original.car_id, load, str(car.id)

            ordered_cars = sorted(cars, key=car_priority)

            while start + duration <= closing:
                if start >= now:
                    for car in ordered_cars:
                        if (
                            exclude_id is not None
                            and start == original.starts_at
                            and car.id == original.car_id
                        ):
                            continue

                        candidate = Lesson(
                            kind=LessonKind.DRIVING,
                            starts_at=start,
                            ends_at=start + duration,
                            duration=original.duration,
                            instructor_id=original.instructor_id,
                            car_id=car.id,
                        )

                        try:
                            self.check(candidate, [student], snapshot, exclude_id)
                        except BusinessError:
                            continue

                        candidates.append(
                            Slot(
                                starts_at=start,
                                ends_at=start + duration,
                                instructor_id=original.instructor_id,
                                car_id=car.id,
                            )
                        )

                        break

                start += timedelta(minutes=policy.slot_minutes)

        candidates.sort(
            key=lambda slot: (
                abs((slot.starts_at - original.starts_at).total_seconds()),
                slot.car_id != original.car_id,
                slot.starts_at,
            )
        )

        return candidates[:limit]

    def slots(self, data: LessonInput, limit: int) -> list[Slot]:
        self.roles(Role.ADMIN, Role.STUDENT)
        require(data.kind == LessonKind.DRIVING, "Подбор доступен для вождения")

        lesson, students = self.build(data)

        return self.find_slots(students[0], lesson, self.snapshot(), limit)

    def reschedule_slots(self, lesson_id: UUID, limit: int) -> list[Slot]:
        self.roles(Role.ADMIN, Role.STUDENT)

        lesson = self.repo.get(Lesson, lesson_id)
        self.access(lesson)
        self.ensure_reschedulable(lesson)
        require(lesson.kind == LessonKind.DRIVING, "Подбор доступен для вождения")

        return self.find_slots(
            self.participants(lesson)[0], lesson, self.snapshot(), limit, lesson.id
        )
