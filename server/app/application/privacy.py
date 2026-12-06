from dataclasses import asdict
from datetime import timedelta
from uuid import UUID

from app.application.base import UseCase
from app.application.dto import PrivacyRequestInput, PrivacyResolutionInput
from app.domain.entities import (
    Account,
    Application,
    ApplicationStatus,
    Attendance,
    AuditEntry,
    Contract,
    Document,
    Evidence,
    ExamAttempt,
    Lesson,
    LoginSession,
    Notification,
    Payment,
    PrivacyRequest,
    Role,
    StorageDeletion,
    Student,
    StudyGroup,
    Supplement,
)
from app.domain.rules import BusinessError, add_months, require, validate_age, workdays_after


class PrivacyService(UseCase):
    def request(self, data: PrivacyRequestInput) -> PrivacyRequest:
        self.admin()
        self.repo.lock_schedule()

        application = self.repo.get(Application, data.application_id, lock=True)
        require(not application.anonymized, "Данные уже обезличены")

        days = 10 if data.kind == "provide" else 7
        request = self.repo.add(
            PrivacyRequest(
                application_id=application.id,
                kind=data.kind,
                received_on=self.today(),
                due_on=workdays_after(self.today(), days),
            )
        )

        if data.kind in ("correct", "block", "destroy"):
            application.blocked = True

            for notification in self.repo.find(Notification, application_id=application.id):
                if notification.sent_at is None:
                    self.repo.delete(notification)

        self.audit("privacy_requested", request)

        return request

    def extend(self, request_id: UUID) -> PrivacyRequest:
        self.admin()

        request = self.repo.get(PrivacyRequest, request_id, lock=True)

        require(
            request.kind == "provide" and request.status == "open" and not request.extended,
            "Продление недоступно",
        )

        request.extended = True
        request.due_on = workdays_after(request.due_on, 5)
        self.audit("privacy_extended", request)

        return request

    def resolve(self, request_id: UUID, data: PrivacyResolutionInput) -> PrivacyRequest:
        self.admin()
        self.repo.lock_schedule()

        request = self.repo.get(PrivacyRequest, request_id, lock=True)
        application = self.repo.get(Application, request.application_id, lock=True)

        require(request.status == "open", "Запрос уже обработан")

        if request.kind == "correct":
            if data.corrected_details is None:
                raise BusinessError("Нужны уточнённые сведения")
            details = data.corrected_details

            require(
                details.birth_date <= details.identity_date <= self.today(),
                "Неверные даты документа",
            )
            require(details.medical_issued <= self.today(), "Неверная дата заключения")

            for contract in self.repo.find(Contract, application_id=application.id):
                group = self.repo.get(StudyGroup, contract.group_id)
                validate_age(details.birth_date, group.category, group.ends_on)
                require(
                    add_months(details.medical_issued, self.policy().medical_valid_months)
                    >= group.ends_on,
                    "Медицинское заключение не действует до окончания обучения",
                )

            for name, value in asdict(details).items():
                setattr(application, name, value)

            application.blocked = False

            for student in self.repo.find(Student, application_id=application.id):
                for account in self.repo.find(Account, student_id=student.id):
                    account.full_name = details.full_name
                    account.email = details.email
        elif request.kind == "destroy":
            contracts = self.repo.find(Contract, application_id=application.id)

            if contracts:
                application.blocked = True
                request.status = "restricted"
            else:
                self.anonymize(application)
        elif request.kind == "block":
            application.blocked = True

        if request.status == "open":
            request.status = "resolved"

        request.resolution = data.resolution
        self.audit("privacy_resolved", request, {"status": request.status})

        return request

    def export(self, application_id: UUID) -> dict:
        self.roles(Role.ADMIN, Role.STUDENT)

        application = self.repo.get(Application, application_id)
        students = self.repo.find(Student, application_id=application.id)

        if self.actor.role == Role.STUDENT:
            require(
                bool(students) and students[0].id == self.actor.student_id,
                "Нет доступа к личному делу",
                403,
            )

        contracts = self.repo.find(Contract, application_id=application.id)
        contract_ids = {c.id for c in contracts}
        student_ids = {s.id for s in students}

        return {
            "application": asdict(application),
            "students": [asdict(s) for s in students],
            "contracts": [asdict(c) for c in contracts],
            "payments": [
                asdict(p) for p in self.repo.find(Payment) if p.contract_id in contract_ids
            ],
            "exams": [
                asdict(a) for a in self.repo.find(ExamAttempt) if a.student_id in student_ids
            ],
            "documents": [
                asdict(d) for d in self.repo.find(Document) if d.contract_id in contract_ids
            ],
        }

    def anonymize(self, application: Application):
        contracts = self.repo.find(Contract, application_id=application.id)
        contract_ids = {c.id for c in contracts}
        students = self.repo.find(Student, application_id=application.id)
        related_ids = {application.id} | contract_ids | {s.id for s in students}
        application.full_name = ""
        application.birth_date = None
        application.phone = ""
        application.email = None
        application.identity_type = None
        application.identity_series = None
        application.identity_number = None
        application.identity_date = None
        application.medical_number = None
        application.medical_issued = None
        application.rejection_reason = None
        application.anonymized = True
        application.blocked = True

        for student in students:
            for account in self.repo.find(Account, student_id=student.id):
                account.full_name = ""
                account.email = None
                account.login = f"archived-{account.id}"
                account.password_hash = None
                account.status = "deactivated"

                for session in self.repo.find(LoginSession, account_id=account.id):
                    self.repo.delete(session)

            for attempt in self.repo.find(ExamAttempt, student_id=student.id):
                attempt.evidence_id = None
                attempt.annulled_reason = "annulled" if attempt.annulled_reason else None
                related_ids.add(attempt.id)

            for attendance in self.repo.find(Attendance, student_id=student.id):
                lesson = self.repo.get(Lesson, attendance.lesson_id)
                lesson.reason = None
                related_ids.add(lesson.id)

                if lesson.evidence_id:
                    self.erase_shared_evidence(lesson.evidence_id, related_ids)

            for journal in self.repo.find(Document, group_id=student.group_id):
                for key in (journal.docx_key, journal.pdf_key):
                    if key:
                        self.repo.add(StorageDeletion(key=key))

                journal.docx_key = ""
                journal.pdf_key = ""
                related_ids.add(journal.id)

                if journal.evidence_id:
                    self.erase_shared_evidence(journal.evidence_id, related_ids)

        for contract in contracts:
            contract.evidence_id = None
            contract.guardian_evidence_id = None
            contract.termination_evidence_id = None
            contract.refund_reference = None

            for payment in self.repo.find(Payment, contract_id=contract.id):
                payment.reference = str(payment.id)
                payment.evidence_id = None
                related_ids.add(payment.id)

            for supplement in self.repo.find(Supplement, contract_id=contract.id):
                supplement.evidence_id = None
                related_ids.add(supplement.id)

            for document in self.repo.find(Document, contract_id=contract.id):
                for key in (document.docx_key, document.pdf_key):
                    if key:
                        self.repo.add(StorageDeletion(key=key))

                document.docx_key = ""
                document.pdf_key = ""
                document.evidence_id = None
                document.void_reason = "void" if document.void_reason else None
                related_ids.add(document.id)

        for notification in self.repo.find(Notification, application_id=application.id):
            self.repo.delete(notification)

        for evidence in self.repo.find(Evidence, application_id=application.id):
            self.repo.add(StorageDeletion(key=evidence.key))
            related_ids.add(evidence.id)
            self.repo.delete(evidence)

        for request in self.repo.find(PrivacyRequest, application_id=application.id):
            request.resolution = None

        for audit in self.repo.find(AuditEntry):
            if audit.entity_id in related_ids:
                audit.details = {}

        self.audit("personal_data_anonymized", application)

    def erase_shared_evidence(self, evidence_id: UUID, related_ids: set[UUID]):
        evidence = self.repo.get(Evidence, evidence_id)

        if evidence.key:
            self.repo.add(StorageDeletion(key=evidence.key))
            evidence.key = ""
            evidence.number = str(evidence.id)

        related_ids.add(evidence.id)

    def retention_expired(self, contract: Contract, minutes: int | None) -> bool:
        if contract.ended_on is None:
            return False

        if minutes is None:
            return add_months(contract.ended_on, 120) <= self.today()

        events = self.repo.find(AuditEntry, entity_id=contract.id, action="contract_terminated")

        for student in self.repo.find(Student, contract_id=contract.id):
            events.extend(
                self.repo.find(AuditEntry, entity_id=student.id, action="student_graduated")
            )

        for event in events:
            if event.created_at + timedelta(minutes=minutes) <= self.clock.now():
                return True

        return False

    def retention(self, minutes: int | None = None):
        self.repo.lock_schedule()

        for application in self.repo.find(Application, anonymized=False):
            if application.status == ApplicationStatus.REJECTED and application.rejected_at:
                if application.rejected_at + timedelta(days=30) <= self.today():
                    self.anonymize(application)

                    for request in self.repo.find(PrivacyRequest, application_id=application.id):
                        self.repo.delete(request)

                    self.repo.delete(application)

                continue

            contracts = self.repo.find(Contract, application_id=application.id)

            for contract in contracts:
                if self.retention_expired(contract, minutes):
                    self.anonymize(application)

                    break

        for session in self.repo.find(LoginSession):
            if session.expires_at <= self.clock.now():
                self.repo.delete(session)
