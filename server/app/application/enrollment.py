from dataclasses import asdict
from decimal import Decimal
from uuid import UUID

from app.application.base import UseCase
from app.application.dto import (
    ApplicationDetails,
    ApplicationInput,
    ApplicationReview,
    ContractInput,
    ContractSignInput,
    EnrollmentInput,
    PaymentInput,
    SupplementInput,
)
from app.application.ports import EmailRenderer, PasswordHasher
from app.domain.entities import (
    Account,
    Application,
    ApplicationStatus,
    Attendance,
    Classroom,
    Contract,
    Lesson,
    LessonStatus,
    Payment,
    Role,
    Student,
    StudyGroup,
    Supplement,
    Tariff,
)
from app.domain.rules import add_months, age_on, require, validate_age

APPLICATION_STATUS_LABELS = {
    ApplicationStatus.SUBMITTED: "Подана",
    ApplicationStatus.REVIEW: "На проверке",
    ApplicationStatus.INCOMPLETE: "Нужно дозаполнить",
    ApplicationStatus.REJECTED: "Отклонена",
    ApplicationStatus.CONTRACT: "К договору",
    ApplicationStatus.ARCHIVED: "В архиве",
}


class EnrollmentService(UseCase):
    def __init__(self, *args, hasher: PasswordHasher, email_renderer: EmailRenderer, **kwargs):
        super().__init__(*args, **kwargs)

        self.hasher = hasher
        self.email_renderer = email_renderer

    def apply(self, data: ApplicationInput) -> Application:
        today = self.today()
        require(data.birth_date <= today, "Дата рождения находится в будущем")

        groups = self.repo.find(StudyGroup, category=data.category, closed=False)
        groups = [group for group in groups if group.starts_on >= today]
        require(bool(groups), "Набор на выбранную категорию пока не открыт")

        group = min(groups, key=lambda group: (group.starts_on, group.ends_on, group.id))
        validate_age(data.birth_date, data.category, group.ends_on)

        application = self.repo.add(
            Application(
                number=self.repo.next_number("application", today.year),
                created_at=self.clock.now(),
                expected_end=group.ends_on,
                **asdict(data),
            )
        )
        self.audit("application_submitted", application)

        invitation = self.email_renderer.render(
            "application_received",
            {
                "full_name": application.full_name,
                "application_number": application.number,
                "category": application.category,
            },
        )
        self.notify(application, invitation.subject, invitation.body)

        return application

    def details(self, application_id: UUID, data: ApplicationDetails) -> Application:
        self.admin()

        application = self.writable(application_id)

        require(
            application.status
            in (
                ApplicationStatus.SUBMITTED,
                ApplicationStatus.REVIEW,
                ApplicationStatus.INCOMPLETE,
                ApplicationStatus.CONTRACT,
            ),
            "Сведения фиксируются до оформления договора",
        )
        require(
            all(
                contract.status == "draft"
                for contract in self.repo.find(Contract, application_id=application.id)
            ),
            "Подписанное личное дело уточняется через запрос субъекта ПДн",
        )
        self.validate_details(application, data)

        for name, value in asdict(data).items():
            setattr(application, name, value)

        self.audit("application_details", application)

        return application

    def validate_details(self, application: Application, data: ApplicationDetails):
        validate_age(data.birth_date, application.category, application.expected_end)
        require(data.birth_date <= data.identity_date <= self.today(), "Неверная дата документа")
        require(data.medical_issued <= self.today(), "Неверная дата медицинского заключения")

    def review(self, application_id: UUID, data: ApplicationReview) -> Application:
        self.admin()

        application = self.writable(application_id)
        transitions = {
            ApplicationStatus.SUBMITTED: {ApplicationStatus.REVIEW},
            ApplicationStatus.REVIEW: {
                ApplicationStatus.INCOMPLETE,
                ApplicationStatus.REJECTED,
                ApplicationStatus.CONTRACT,
            },
            ApplicationStatus.INCOMPLETE: {ApplicationStatus.REVIEW, ApplicationStatus.REJECTED},
        }

        require(data.status in transitions.get(application.status, set()), "Недопустимый переход")

        if data.status in (ApplicationStatus.INCOMPLETE, ApplicationStatus.REJECTED):
            require(data.reason is not None, "Нужна причина")

        application.status = data.status
        application.rejection_reason = data.reason

        if data.status == ApplicationStatus.REJECTED:
            application.rejected_at = self.today()

        status_label = APPLICATION_STATUS_LABELS[data.status]

        self.audit("application_review", application, {"status": data.status})
        self.notify(application, "Статус заявки", f"Статус заявки: {status_label}.")

        return application

    def validate_enrollment(self, application: Application, group: StudyGroup):
        require(not group.closed, "Группа закрыта")
        require(group.ends_on >= self.today(), "Обучение группы уже закончено")
        require(application.category == group.category, "Категория группы не совпадает")
        require(application.birth_date is not None, "Не указана дата рождения")
        validate_age(application.birth_date, application.category, group.ends_on)
        require(
            all(
                (
                    application.identity_type,
                    application.identity_series,
                    application.identity_number,
                    application.identity_date,
                )
            ),
            "Нужны реквизиты документа, удостоверяющего личность",
        )
        require(
            bool(application.medical_number) and application.medical_issued is not None,
            "Нужно медицинское заключение",
        )
        require(
            application.medical_issued is not None
            and application.medical_issued <= self.today()
            and add_months(application.medical_issued, self.policy().medical_valid_months)
            >= group.ends_on,
            "Медицинское заключение не действует до окончания обучения",
        )

    def contract(self, data: ContractInput) -> Contract:
        self.admin()

        application = self.writable(data.application_id)
        group = self.repo.get(StudyGroup, data.group_id)
        tariff = self.repo.get(Tariff, data.tariff_id)

        require(application.status == ApplicationStatus.CONTRACT, "Заявка не проверена")
        require(
            not self.repo.find(Contract, application_id=application.id), "Договор уже есть", 409
        )
        require(tariff.active and tariff.category == group.category, "Тариф не подходит")
        self.validate_enrollment(application, group)

        contract = self.repo.add(
            Contract(
                number=self.repo.next_number("contract", self.today().year),
                application_id=application.id,
                group_id=group.id,
                amount=tariff.amount,
            )
        )
        self.audit("contract_drafted", contract)

        return contract

    def sign(self, contract_id: UUID, data: ContractSignInput) -> Contract:
        self.admin()

        contract = self.repo.get(Contract, contract_id, lock=True)
        application = self.writable(contract.application_id)
        group = self.repo.get(StudyGroup, contract.group_id)

        require(contract.status == "draft", "Договор уже подписан")
        require(data.signed_on <= self.today(), "Дата подписания в будущем")
        self.validate_enrollment(application, group)
        evidence = self.evidence(data.evidence_id, "contract", application.id)
        require(evidence.issued_on == data.signed_on, "Дата основания не совпадает")

        if age_on(application.birth_date, data.signed_on) < 18:
            require(
                data.guardian_evidence_id is not None, "Нужно письменное согласие представителя"
            )
            self.evidence(data.guardian_evidence_id, "guardian_consent", application.id)

        contract.evidence_id = evidence.id
        contract.guardian_evidence_id = data.guardian_evidence_id
        contract.signed_on = data.signed_on
        contract.status = "signed"
        self.audit("contract_signed", contract, {"sha256": evidence.sha256})

        return contract

    def payment(self, contract_id: UUID, data: PaymentInput) -> Payment:
        self.admin()

        contract = self.repo.get(Contract, contract_id, lock=True)
        application = self.writable(contract.application_id)

        require(contract.status == "signed", "Оплата возможна только по подписанному договору")
        require(
            contract.signed_on is not None and contract.signed_on <= data.paid_on <= self.today(),
            "Некорректная дата оплаты",
        )
        evidence = self.evidence(data.evidence_id, "payment", application.id)
        require(evidence.issued_on == data.paid_on, "Дата платёжного документа не совпадает")
        require(
            not self.repo.find(Payment, evidence_id=evidence.id),
            "Платёжное основание уже использовано",
            409,
        )

        payments = self.repo.find(Payment, contract_id=contract.id)
        paid = sum((p.amount for p in payments), Decimal("0"))

        require(paid + data.amount <= contract.amount, "Оплата превышает сумму договора")

        payment = self.repo.add(Payment(contract_id=contract.id, **asdict(data)))
        self.audit("payment_recorded", payment, {"sha256": evidence.sha256})

        return payment

    def enroll(self, contract_id: UUID, data: EnrollmentInput) -> Student:
        self.admin()
        self.repo.lock_schedule()

        contract = self.repo.get(Contract, contract_id, lock=True)
        application = self.writable(contract.application_id)
        group = self.repo.get(StudyGroup, contract.group_id, lock=True)

        require(contract.status == "signed", "Договор не подписан")
        require(bool(self.repo.find(Payment, contract_id=contract.id)), "Нужна первая оплата")
        require(not self.repo.find(Student, contract_id=contract.id), "Ученик уже зачислен", 409)
        require(not self.repo.find(Account, login=data.login), "Логин занят", 409)
        self.validate_enrollment(application, group)

        theory = [
            lesson
            for lesson in self.repo.find(Lesson, group_id=group.id, status=LessonStatus.PLANNED)
            if lesson.starts_at > self.clock.now()
        ]

        for lesson in theory:
            classroom = self.repo.get(Classroom, lesson.classroom_id)
            attendees = self.repo.find(Attendance, lesson_id=lesson.id)
            require(len(attendees) < classroom.capacity, "В кабинете недостаточно мест", 409)

        student = self.repo.add(
            Student(
                application_id=application.id,
                contract_id=contract.id,
                group_id=group.id,
            )
        )
        self.uow.flush()
        self.repo.add(
            Account(
                login=data.login,
                password_hash=self.hasher.hash(data.temporary_password),
                role=Role.STUDENT,
                full_name=application.full_name,
                email=application.email,
                student_id=student.id,
            )
        )

        for lesson in theory:
            self.repo.add(Attendance(lesson_id=lesson.id, student_id=student.id))

        application.status = ApplicationStatus.ARCHIVED
        self.audit("student_enrolled", student)
        self.notify(application, "Зачисление", f"Вы зачислены в группу {group.name}.")

        return student

    def supplement(self, contract_id: UUID, data: SupplementInput) -> Supplement:
        self.admin()

        contract = self.repo.get(Contract, contract_id, lock=True)
        application = self.writable(contract.application_id)

        require(contract.status == "signed", "Договор не действует")
        require(
            contract.signed_on is not None and contract.signed_on <= data.signed_on <= self.today(),
            "Некорректная дата соглашения",
        )
        evidence = self.evidence(data.evidence_id, "supplement", application.id)
        require(evidence.issued_on == data.signed_on, "Дата основания не совпадает")
        require(
            not self.repo.find(Supplement, evidence_id=evidence.id),
            "Дополнительное соглашение уже учтено",
            409,
        )

        supplement = self.repo.add(Supplement(contract_id=contract.id, **asdict(data)))
        self.audit("supplement_signed", supplement, {"sha256": evidence.sha256})

        return supplement
