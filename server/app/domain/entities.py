from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID, uuid4


class Role(StrEnum):
    ADMIN = "admin"
    INSTRUCTOR = "instructor"
    STUDENT = "student"
    DIRECTOR = "director"


class Category(StrEnum):
    A = "A"
    B = "B"


class ApplicationStatus(StrEnum):
    SUBMITTED = "submitted"
    REVIEW = "review"
    INCOMPLETE = "incomplete"
    REJECTED = "rejected"
    CONTRACT = "contract"
    ARCHIVED = "archived"


class StudentStatus(StrEnum):
    ENROLLED = "enrolled"
    LEARNING = "learning"
    ATTESTED = "attested"
    GRADUATED = "graduated"
    EXPELLED = "expelled"


class LessonKind(StrEnum):
    THEORY = "theory"
    DRIVING = "driving"


class LessonStatus(StrEnum):
    PLANNED = "planned"
    DONE = "done"
    RESCHEDULED = "rescheduled"
    CANCELLED = "cancelled"


class DocumentKind(StrEnum):
    CONTRACT = "contract"
    ORDER = "order"
    REFERENCE = "reference"
    GROUP_JOURNAL = "group_journal"
    CERTIFICATE = "certificate"


@dataclass(kw_only=True)
class Entity:
    id: UUID = field(default_factory=uuid4)


@dataclass(kw_only=True)
class PersonalEntity(Entity):
    archive_year: int = 0


@dataclass(kw_only=True)
class Account(Entity):
    login: str
    password_hash: str | None
    role: Role
    full_name: str
    email: str | None = None
    student_id: UUID | None = None
    instructor_id: UUID | None = None
    status: str = "created"
    failed_logins: int = 0
    must_change_password: bool = True


@dataclass(kw_only=True)
class LoginSession(Entity):
    token_hash: str
    account_id: UUID
    expires_at: datetime


@dataclass(kw_only=True)
class Application(PersonalEntity):
    number: str
    full_name: str
    birth_date: date | None
    phone: str
    category: Category
    expected_end: date
    email: str | None = None
    identity_type: str | None = None
    identity_series: str | None = None
    identity_number: str | None = None
    identity_date: date | None = None
    medical_number: str | None = None
    medical_issued: date | None = None
    status: ApplicationStatus = ApplicationStatus.SUBMITTED
    rejection_reason: str | None = None
    rejected_at: date | None = None
    blocked: bool = False
    anonymized: bool = False
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass(kw_only=True)
class Curriculum(Entity):
    name: str
    category: Category
    theory_hours: int
    driving_hours: int
    active: bool = True


@dataclass(kw_only=True)
class Tariff(Entity):
    name: str
    category: Category
    amount: Decimal
    active: bool = True


@dataclass(kw_only=True)
class Instructor(Entity):
    full_name: str
    email: str | None
    categories: list[str]
    status: str = "working"


@dataclass(kw_only=True)
class InstructorAbsence(Entity):
    instructor_id: UUID
    starts_at: datetime
    ends_at: datetime


@dataclass(kw_only=True)
class Car(Entity):
    plate: str
    model: str
    category: Category
    active: bool = True


@dataclass(kw_only=True)
class Maintenance(Entity):
    car_id: UUID
    service_date: date


@dataclass(kw_only=True)
class Classroom(Entity):
    name: str
    capacity: int
    active: bool = True


@dataclass(kw_only=True)
class StudyGroup(Entity):
    name: str
    category: Category
    starts_on: date
    ends_on: date
    theory_hours: int
    driving_hours: int
    instructor_id: UUID
    closed: bool = False


@dataclass(kw_only=True)
class Contract(PersonalEntity):
    number: str
    application_id: UUID
    group_id: UUID
    amount: Decimal
    signed_on: date | None = None
    evidence_id: UUID | None = None
    guardian_evidence_id: UUID | None = None
    termination_evidence_id: UUID | None = None
    status: str = "draft"
    ended_on: date | None = None
    refund: Decimal = Decimal("0")
    refund_reference: str | None = None


@dataclass(kw_only=True)
class Student(PersonalEntity):
    application_id: UUID
    contract_id: UUID
    group_id: UUID
    status: StudentStatus = StudentStatus.ENROLLED
    completed_on: date | None = None


@dataclass(kw_only=True)
class Payment(PersonalEntity):
    contract_id: UUID
    amount: Decimal
    paid_on: date
    reference: str
    evidence_id: UUID | None


@dataclass(kw_only=True)
class Supplement(PersonalEntity):
    contract_id: UUID
    evidence_id: UUID | None
    extra_attempts: int
    signed_on: date


@dataclass(kw_only=True)
class Lesson(Entity):
    kind: LessonKind
    starts_at: datetime
    ends_at: datetime
    duration: int
    instructor_id: UUID
    group_id: UUID | None = None
    car_id: UUID | None = None
    classroom_id: UUID | None = None
    status: LessonStatus = LessonStatus.PLANNED
    previous_id: UUID | None = None
    evidence_id: UUID | None = None
    reason: str | None = None


@dataclass(kw_only=True)
class Attendance(Entity):
    lesson_id: UUID
    student_id: UUID
    archive_year: int = 0
    present: bool | None = None


@dataclass(kw_only=True)
class ExamAttempt(PersonalEntity):
    student_id: UUID
    kind: LessonKind
    attempt_number: int
    examined_on: date
    passed: bool
    evidence_id: UUID | None
    annulled_reason: str | None = None


@dataclass(kw_only=True)
class Evidence(Entity):
    kind: str
    number: str
    issued_on: date
    key: str
    sha256: str
    content_type: str
    created_by: UUID
    application_id: UUID | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass(kw_only=True)
class Document(PersonalEntity):
    kind: DocumentKind
    number: str
    issued_on: date
    contract_id: UUID | None = None
    group_id: UUID | None = None
    docx_key: str = ""
    pdf_key: str = ""
    status: str = "draft"
    evidence_id: UUID | None = None
    void_reason: str | None = None


@dataclass(kw_only=True)
class Notification(Entity):
    recipient: str
    subject: str
    body: str
    application_id: UUID | None = None
    attempts: int = 0
    next_attempt_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    sent_at: datetime | None = None


@dataclass(kw_only=True)
class AuditEntry(Entity):
    actor_id: UUID | None
    action: str
    entity_type: str
    entity_id: UUID | None
    details: dict = field(default_factory=dict)
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass(kw_only=True)
class PrivacyRequest(Entity):
    application_id: UUID
    kind: str
    received_on: date
    due_on: date
    status: str = "open"
    extended: bool = False
    resolution: str | None = None


@dataclass(kw_only=True)
class Policy(Entity):
    medical_valid_months: int = 12
    reschedule_hours: int = 4
    retake_workdays: int = 2
    exam_attempts: int = 3
    login_attempts: int = 5
    slot_minutes: int = 30
    search_days: int = 14
    unsigned_days: int = 3


@dataclass(kw_only=True)
class StorageDeletion(Entity):
    key: str


@dataclass(kw_only=True)
class MaintenanceTask(Entity):
    due_on: date
    status: str = "pending"
