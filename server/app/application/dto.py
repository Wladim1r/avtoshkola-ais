from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, StringConstraints

from app.domain.entities import (
    Application,
    ApplicationStatus,
    Category,
    Contract,
    LessonKind,
    Policy,
    Role,
    Student,
)

type Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
type Email = Annotated[
    str, StringConstraints(pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$", max_length=254)
]
type Password = Annotated[str, Field(min_length=12, max_length=72)]
type Hours = Annotated[int, Field(ge=1, le=999)]
type Money = Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2)]


@dataclass(kw_only=True)
class ApplicationInput:
    full_name: Text
    birth_date: date
    phone: Annotated[str, StringConstraints(pattern=r"^\+?[0-9]{7,15}$")]
    category: Category
    expected_end: date
    email: Email


@dataclass(kw_only=True)
class EmailContent:
    subject: str
    body: str


@dataclass(kw_only=True)
class ApplicationDetails:
    full_name: Text
    birth_date: date
    phone: Annotated[str, StringConstraints(pattern=r"^\+?[0-9]{7,15}$")]
    email: Email | None
    identity_type: Text
    identity_series: Text
    identity_number: Text
    identity_date: date
    medical_number: Text
    medical_issued: date


@dataclass(kw_only=True)
class ApplicationReview:
    status: ApplicationStatus
    reason: Text | None = None


@dataclass(kw_only=True)
class CurriculumInput:
    name: Text
    category: Category
    theory_hours: Hours
    driving_hours: Hours


@dataclass(kw_only=True)
class TariffInput:
    name: Text
    category: Category
    amount: Money


@dataclass(kw_only=True)
class InstructorInput:
    full_name: Text
    categories: Annotated[list[Category], Field(min_length=1, max_length=2)]
    email: Email | None = None


@dataclass(kw_only=True)
class InstructorStatusInput:
    status: Literal["working", "unavailable", "dismissed"]


@dataclass(kw_only=True)
class AbsenceInput:
    starts_at: datetime
    ends_at: datetime


@dataclass(kw_only=True)
class CarInput:
    plate: Annotated[str, StringConstraints(strip_whitespace=True, min_length=6, max_length=12)]
    model: Text
    category: Category


@dataclass(kw_only=True)
class ActiveInput:
    active: bool


@dataclass(kw_only=True)
class MaintenanceInput:
    service_date: date


@dataclass(kw_only=True)
class ClassroomInput:
    name: Text
    capacity: Annotated[int, Field(ge=1, le=200)]


@dataclass(kw_only=True)
class GroupInput:
    name: Text
    curriculum_id: UUID
    starts_on: date
    ends_on: date
    instructor_id: UUID


@dataclass(kw_only=True)
class ContractInput:
    application_id: UUID
    group_id: UUID
    tariff_id: UUID


@dataclass(kw_only=True)
class ContractSignInput:
    evidence_id: UUID
    signed_on: date
    guardian_evidence_id: UUID | None = None


@dataclass(kw_only=True)
class EnrollmentInput:
    login: Text
    temporary_password: Password


@dataclass(kw_only=True)
class PaymentInput:
    amount: Money
    paid_on: date
    reference: Text
    evidence_id: UUID


@dataclass(kw_only=True)
class SupplementInput:
    evidence_id: UUID
    signed_on: date
    extra_attempts: Annotated[int, Field(ge=1, le=10)]


@dataclass(kw_only=True)
class TerminateInput:
    evidence_id: UUID
    reason: Text
    refund_reference: Text | None = None


@dataclass(kw_only=True)
class LessonInput:
    kind: LessonKind
    starts_at: datetime
    duration: Annotated[int, Field(ge=1, le=8)]
    instructor_id: UUID
    student_id: UUID | None = None
    group_id: UUID | None = None
    car_id: UUID | None = None
    classroom_id: UUID | None = None


@dataclass(kw_only=True)
class RescheduleInput:
    starts_at: datetime
    car_id: UUID | None = None
    reason: Text


@dataclass(kw_only=True)
class ReasonInput:
    reason: Text


@dataclass(kw_only=True)
class AttendanceInput:
    student_id: UUID
    present: bool


@dataclass(kw_only=True)
class CompleteLessonInput:
    attendance: Annotated[list[AttendanceInput], Field(min_length=1, max_length=200)]
    evidence_id: UUID | None = None


@dataclass(kw_only=True)
class ExamInput:
    kind: LessonKind
    examined_on: date
    passed: bool
    evidence_id: UUID


@dataclass(kw_only=True)
class RenderDocumentInput:
    contract_id: UUID | None = None
    group_id: UUID | None = None


@dataclass(kw_only=True)
class EvidenceLinkInput:
    evidence_id: UUID


@dataclass(kw_only=True)
class LoginInput:
    login: Text
    password: str


@dataclass(kw_only=True)
class PasswordInput:
    current_password: str
    new_password: Password


@dataclass(kw_only=True)
class AccountInput:
    login: Text
    temporary_password: Password
    full_name: Text
    role: Role
    email: Email | None = None
    instructor_id: UUID | None = None


@dataclass(kw_only=True)
class AccountStatusInput:
    status: Literal["blocked", "active", "deactivated"]


@dataclass(kw_only=True)
class AccountView:
    id: UUID
    login: str
    full_name: str
    role: Role
    email: str | None
    status: str
    must_change_password: bool
    student_id: UUID | None
    instructor_id: UUID | None


@dataclass(kw_only=True)
class SessionResult:
    account: AccountView
    token: str
    expires_at: datetime


@dataclass(kw_only=True)
class Progress:
    student_id: UUID
    theory_hours: int
    driving_hours: int
    theory_required: int
    driving_required: int
    eligible: bool


@dataclass(kw_only=True)
class Slot:
    starts_at: datetime
    ends_at: datetime
    instructor_id: UUID
    car_id: UUID


@dataclass(kw_only=True)
class PolicyInput:
    medical_valid_months: Annotated[int, Field(ge=1, le=60)] = 12
    reschedule_hours: Annotated[int, Field(ge=1, le=168)] = 4
    retake_workdays: Annotated[int, Field(ge=1, le=30)] = 2
    exam_attempts: Annotated[int, Field(ge=1, le=10)] = 3
    login_attempts: Annotated[int, Field(ge=3, le=20)] = 5
    slot_minutes: Annotated[int, Field(ge=15, le=60)] = 30
    search_days: Annotated[int, Field(ge=1, le=60)] = 14
    unsigned_days: Annotated[int, Field(ge=1, le=30)] = 3


@dataclass(kw_only=True)
class PrivacyRequestInput:
    application_id: UUID
    kind: Literal["provide", "correct", "block", "destroy"]


@dataclass(kw_only=True)
class PrivacyResolutionInput:
    resolution: Text
    corrected_details: ApplicationDetails | None = None


@dataclass(kw_only=True)
class ValidationIssue:
    loc: list[str | int]
    msg: str
    type: str


@dataclass(kw_only=True)
class ErrorDetails:
    slots: list[Slot] | None = None
    errors: list[ValidationIssue] | None = None


@dataclass(kw_only=True)
class ErrorResponse:
    message: str
    details: ErrorDetails = field(default_factory=ErrorDetails)


@dataclass(kw_only=True)
class ReferenceData:
    policy: Policy
    categories: list[str]


@dataclass(kw_only=True)
class AttendanceView:
    student_id: UUID
    full_name: str
    present: bool | None


@dataclass(kw_only=True)
class StudentFile:
    student: Student
    application: Application
    contract: Contract
