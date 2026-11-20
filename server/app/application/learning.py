from dataclasses import asdict
from decimal import Decimal
from uuid import UUID

from app.application.base import UseCase
from app.application.dto import ExamInput, Progress, TerminateInput
from app.application.scheduling import ScheduleService
from app.domain.entities import (
    Account,
    Attendance,
    Contract,
    Document,
    DocumentKind,
    ExamAttempt,
    Lesson,
    LessonKind,
    LessonStatus,
    LoginSession,
    Payment,
    Student,
    StudentStatus,
    StudyGroup,
    Supplement,
)
from app.domain.rules import refund_amount, require, validate_age, workdays_after


class LearningService(UseCase):
    def progress(self, student_id: UUID) -> Progress:
        student = self.student_access(student_id)
        group = self.repo.get(StudyGroup, student.group_id)
        attendance = self.repo.find(Attendance, student_id=student.id, present=True)
        lesson_ids = {a.lesson_id for a in attendance}
        lessons = self.repo.find(Lesson, status=LessonStatus.DONE)
        theory = 0
        driving = 0

        for lesson in lessons:
            if lesson.id not in lesson_ids:
                continue

            if lesson.kind == LessonKind.THEORY:
                if lesson.evidence_id is not None:
                    theory += lesson.duration
            else:
                driving += lesson.duration

        return Progress(
            student_id=student.id,
            theory_hours=theory,
            driving_hours=driving,
            theory_required=group.theory_hours,
            driving_required=group.driving_hours,
            eligible=theory >= group.theory_hours and driving >= group.driving_hours,
        )

    def both_passed(self, student_id: UUID) -> bool:
        attempts = self.repo.find(ExamAttempt, student_id=student_id)
        passed = {a.kind for a in attempts if a.passed and not a.annulled_reason}

        return passed == {LessonKind.THEORY, LessonKind.DRIVING}

    def exam(self, student_id: UUID, data: ExamInput) -> ExamAttempt:
        self.admin()
        self.repo.lock_schedule()

        student = self.repo.get(Student, student_id, lock=True)
        application = self.writable(student.application_id)
        contract = self.repo.get(Contract, student.contract_id)

        require(student.status == StudentStatus.LEARNING, "Ученик не находится в обучении")
        require(contract.status == "signed", "Договор не действует")
        require(
            contract.signed_on is not None
            and contract.signed_on <= data.examined_on <= self.today(),
            "Неверная дата экзамена",
        )
        require(self.progress(student_id).eligible, "Не набраны часы учебного плана")

        attendance = self.repo.find(Attendance, student_id=student.id, present=True)
        lesson_ids = {a.lesson_id for a in attendance}
        completed_lessons = [
            lesson
            for lesson in self.repo.find(Lesson, status=LessonStatus.DONE)
            if lesson.id in lesson_ids
        ]
        theory_before = 0
        driving_before = 0

        for lesson in completed_lessons:
            if lesson.ends_at.astimezone(self.timezone).date() > data.examined_on:
                continue

            if lesson.kind == LessonKind.THEORY and lesson.evidence_id:
                theory_before += lesson.duration
            elif lesson.kind == LessonKind.DRIVING:
                driving_before += lesson.duration

        group = self.repo.get(StudyGroup, student.group_id)
        require(
            theory_before >= group.theory_hours and driving_before >= group.driving_hours,
            "На дату экзамена часы ещё не были набраны",
        )
        evidence = self.evidence(data.evidence_id, "exam_statement", application.id)
        require(evidence.issued_on == data.examined_on, "Дата экзамена не совпадает с ведомостью")

        attempts = self.repo.find(ExamAttempt, student_id=student_id, kind=data.kind)
        valid = [a for a in attempts if not a.annulled_reason]

        require(not any(a.passed for a in valid), "Эта часть экзамена уже сдана")

        supplements = self.repo.find(Supplement, contract_id=contract.id)
        allowed = self.policy().exam_attempts + sum(
            s.extra_attempts for s in supplements if s.signed_on <= data.examined_on
        )

        require(len(valid) < allowed, "Нужно дополнительное соглашение для новых попыток")

        if valid:
            previous = max(valid, key=lambda attempt: attempt.examined_on)
            earliest = workdays_after(previous.examined_on, self.policy().retake_workdays)
            require(data.examined_on >= earliest, "Пересдача назначена слишком рано")

        attempt = self.repo.add(
            ExamAttempt(
                student_id=student.id,
                attempt_number=max((a.attempt_number for a in attempts), default=0) + 1,
                **asdict(data),
            )
        )
        self.uow.flush()

        if self.both_passed(student.id):
            student.status = StudentStatus.ATTESTED
            self.notify(application, "Аттестация", "Обе части внутреннего экзамена сданы.")

        self.audit("exam_recorded", attempt, {"sha256": evidence.sha256})

        return attempt

    def annul(self, attempt_id: UUID, reason: str) -> ExamAttempt:
        self.admin()
        self.repo.lock_schedule()

        attempt = self.repo.get(ExamAttempt, attempt_id, lock=True)
        student = self.repo.get(Student, attempt.student_id, lock=True)
        self.writable(student.application_id)

        require(attempt.annulled_reason is None, "Результат уже аннулирован")
        certificates = self.repo.find(
            Document,
            contract_id=student.contract_id,
            kind=DocumentKind.CERTIFICATE,
        )
        require(
            not any(d.status != "void" for d in certificates),
            "Сначала погасите сформированное свидетельство",
        )

        attempt.annulled_reason = reason
        student.status = StudentStatus.LEARNING
        self.audit("exam_annulled", attempt, {"reason": reason})

        return attempt

    def deactivate_student(self, student: Student):
        for account in self.repo.find(Account, student_id=student.id):
            account.status = "deactivated"
            account.password_hash = None

            for session in self.repo.find(LoginSession, account_id=account.id):
                self.repo.delete(session)

    def finish(self, student_id: UUID) -> Student:
        self.admin()
        self.repo.lock_schedule()

        student = self.repo.get(Student, student_id, lock=True)
        application = self.writable(student.application_id)
        contract = self.repo.get(Contract, student.contract_id, lock=True)

        require(
            student.status == StudentStatus.ATTESTED and self.both_passed(student.id),
            "Аттестация не пройдена",
        )
        validate_age(application.birth_date, application.category, self.today())

        certificates = self.repo.find(
            Document,
            contract_id=contract.id,
            kind=DocumentKind.CERTIFICATE,
            status="signed",
        )
        require(bool(certificates), "Нужно подписанное свидетельство")

        self.finish_schedule(student, "Завершение обучения")
        student.status = StudentStatus.GRADUATED
        student.completed_on = self.today()
        contract.status = "fulfilled"
        contract.ended_on = self.today()
        self.deactivate_student(student)
        self.audit("student_graduated", student)
        self.notify(application, "Выпуск", "Обучение завершено, свидетельство оформлено.")
        self.repo.archive(application.id, self.today().year)

        return self.repo.get(Student, student.id)

    def terminate(self, contract_id: UUID, data: TerminateInput) -> Contract:
        self.admin()
        self.repo.lock_schedule()

        contract = self.repo.get(Contract, contract_id, lock=True)
        application = self.writable(contract.application_id)

        require(contract.status == "signed", "Расторгается только действующий договор")
        evidence = self.evidence(data.evidence_id, "termination", application.id)
        students = self.repo.find(Student, contract_id=contract.id)
        payments = self.repo.find(Payment, contract_id=contract.id)
        paid = sum((payment.amount for payment in payments), Decimal("0"))
        group = self.repo.get(StudyGroup, contract.group_id)
        completed = 0

        if students:
            student = students[0]
            progress = self.progress(student.id)
            completed = min(progress.theory_hours, group.theory_hours) + min(
                progress.driving_hours, group.driving_hours
            )
            self.finish_schedule(student, data.reason)
            student.status = StudentStatus.EXPELLED
            student.completed_on = self.today()
            self.deactivate_student(student)

        refund = refund_amount(
            paid, contract.amount, completed, group.theory_hours + group.driving_hours
        )

        require(
            refund == 0 or data.refund_reference is not None, "Нужны реквизиты возврата средств"
        )

        contract.refund = refund
        contract.refund_reference = data.refund_reference
        contract.status = "terminated"
        contract.ended_on = self.today()
        contract.termination_evidence_id = evidence.id
        self.audit(
            "contract_terminated", contract, {"sha256": evidence.sha256, "reason": data.reason}
        )
        self.notify(application, "Расторжение договора", f"Договор расторгнут. Возврат: {refund}.")
        self.repo.archive(application.id, self.today().year)

        return self.repo.get(Contract, contract.id)

    def finish_schedule(self, student: Student, reason: str):
        attendance = self.repo.find(Attendance, student_id=student.id)
        schedule = ScheduleService(self.uow, self.clock, self.timezone, self.actor)

        for record in attendance:
            lesson = self.repo.get(Lesson, record.lesson_id)

            if lesson.status != LessonStatus.PLANNED:
                continue

            if lesson.kind == LessonKind.DRIVING:
                lesson.status = LessonStatus.CANCELLED
                lesson.reason = reason
                schedule.notify_lesson(lesson, [student], "Занятие отменено")
            else:
                self.repo.delete(record)
