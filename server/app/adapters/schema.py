from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    MetaData,
    Numeric,
    String,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ExcludeConstraint
from sqlalchemy.orm import registry

from app.domain import entities as e

metadata = MetaData()
mapper_registry = registry(metadata=metadata)
tables: dict[type[e.Entity], Table] = {}


def identifier():
    return Column("id", Uuid, primary_key=True)


def archive_year():
    return Column("archive_year", Integer, primary_key=True, server_default="0")


def string(name: str, length: int = 255, nullable: bool = False):
    return Column(name, String(length), nullable=nullable)


def enumeration(name, enum_class, length):
    values = [item.value for item in enum_class]

    return Column(
        name,
        Enum(enum_class, native_enum=False, values_callable=lambda items: values, length=length),
        nullable=False,
    )


def reference(name: str, table: str, nullable: bool = False):
    return Column(name, Uuid, ForeignKey(f"{table}.id"), nullable=nullable, index=True)


def personal_reference(name: str, table: str):
    return ForeignKeyConstraint(
        [name, "archive_year"],
        [f"{table}.id", f"{table}.archive_year"],
        onupdate="CASCADE",
        deferrable=True,
        initially="DEFERRED",
    )


def register(entity, name, *columns, personal=False):
    options: dict[str, Any] = {}

    if personal:
        options["postgresql_partition_by"] = "LIST (archive_year)"

    table = Table(name, metadata, identifier(), *columns, **options)
    mapper_registry.map_imperatively(entity, table)
    tables[entity] = table

    return table


register(
    e.Account,
    "account",
    string("login"),
    string("password_hash", nullable=True),
    enumeration("role", e.Role, 20),
    string("full_name"),
    string("email", nullable=True),
    Column("student_id", Uuid, nullable=True, unique=True),
    reference("instructor_id", "instructor", nullable=True),
    string("status", 20),
    Column("failed_logins", Integer, nullable=False),
    Column("must_change_password", Boolean, nullable=False),
    UniqueConstraint("login"),
    UniqueConstraint("instructor_id"),
    CheckConstraint("role IN ('admin', 'instructor', 'student', 'director')"),
    CheckConstraint("status IN ('created', 'active', 'blocked', 'deactivated')"),
)

register(
    e.LoginSession,
    "login_session",
    string("token_hash", 64),
    reference("account_id", "account"),
    Column("expires_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint("token_hash"),
)

register(
    e.Application,
    "application",
    archive_year(),
    string("number", 40),
    string("full_name"),
    Column("birth_date", Date, nullable=True),
    string("phone", 30),
    enumeration("category", e.Category, 1),
    Column("expected_end", Date, nullable=False),
    string("email", nullable=True),
    string("identity_type", nullable=True),
    string("identity_series", nullable=True),
    string("identity_number", nullable=True),
    Column("identity_date", Date, nullable=True),
    string("medical_number", nullable=True),
    Column("medical_issued", Date, nullable=True),
    enumeration("status", e.ApplicationStatus, 20),
    Column("rejection_reason", Text, nullable=True),
    Column("rejected_at", Date, nullable=True),
    Column("blocked", Boolean, nullable=False),
    Column("anonymized", Boolean, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint("number", "archive_year"),
    CheckConstraint("category IN ('A', 'B')"),
    personal=True,
)

register(
    e.Curriculum,
    "curriculum",
    string("name"),
    enumeration("category", e.Category, 1),
    Column("theory_hours", Integer, nullable=False),
    Column("driving_hours", Integer, nullable=False),
    Column("active", Boolean, nullable=False),
    CheckConstraint("category IN ('A', 'B') AND theory_hours > 0 AND driving_hours > 0"),
)

register(
    e.Tariff,
    "tariff",
    string("name"),
    enumeration("category", e.Category, 1),
    Column("amount", Numeric(12, 2), nullable=False),
    Column("active", Boolean, nullable=False),
    CheckConstraint("amount > 0 AND category IN ('A', 'B')"),
)

register(
    e.Instructor,
    "instructor",
    string("full_name"),
    string("email", nullable=True),
    Column("categories", JSON, nullable=False),
    string("status", 20),
    CheckConstraint("status IN ('working', 'unavailable', 'dismissed')"),
)

register(
    e.InstructorAbsence,
    "instructor_absence",
    reference("instructor_id", "instructor"),
    Column("starts_at", DateTime(timezone=True), nullable=False),
    Column("ends_at", DateTime(timezone=True), nullable=False),
    CheckConstraint("ends_at > starts_at"),
)

register(
    e.Car,
    "car",
    string("plate", 12),
    string("model"),
    enumeration("category", e.Category, 1),
    Column("active", Boolean, nullable=False),
    UniqueConstraint("plate"),
    CheckConstraint("category IN ('A', 'B')"),
)

register(
    e.Maintenance,
    "maintenance",
    reference("car_id", "car"),
    Column("service_date", Date, nullable=False),
    UniqueConstraint("car_id", "service_date"),
)

register(
    e.Classroom,
    "classroom",
    string("name"),
    Column("capacity", Integer, nullable=False),
    Column("active", Boolean, nullable=False),
    UniqueConstraint("name"),
    CheckConstraint("capacity > 0"),
)

register(
    e.StudyGroup,
    "study_group",
    string("name"),
    enumeration("category", e.Category, 1),
    Column("starts_on", Date, nullable=False),
    Column("ends_on", Date, nullable=False),
    Column("theory_hours", Integer, nullable=False),
    Column("driving_hours", Integer, nullable=False),
    reference("instructor_id", "instructor"),
    Column("closed", Boolean, nullable=False),
    UniqueConstraint("name"),
    CheckConstraint("ends_on >= starts_on AND theory_hours > 0 AND driving_hours > 0"),
)

register(
    e.Contract,
    "contract",
    archive_year(),
    string("number", 40),
    Column("application_id", Uuid, nullable=False, index=True),
    reference("group_id", "study_group"),
    Column("amount", Numeric(12, 2), nullable=False),
    Column("signed_on", Date, nullable=True),
    reference("evidence_id", "evidence", nullable=True),
    reference("guardian_evidence_id", "evidence", nullable=True),
    reference("termination_evidence_id", "evidence", nullable=True),
    string("status", 20),
    Column("ended_on", Date, nullable=True),
    Column("refund", Numeric(12, 2), nullable=False),
    string("refund_reference", nullable=True),
    personal_reference("application_id", "application"),
    UniqueConstraint("application_id", "archive_year"),
    UniqueConstraint("number", "archive_year"),
    CheckConstraint("amount > 0 AND refund >= 0"),
    CheckConstraint("status IN ('draft', 'signed', 'terminated', 'fulfilled')"),
    personal=True,
)

register(
    e.Student,
    "student",
    archive_year(),
    Column("application_id", Uuid, nullable=False, index=True),
    Column("contract_id", Uuid, nullable=False, index=True),
    reference("group_id", "study_group"),
    enumeration("status", e.StudentStatus, 20),
    Column("completed_on", Date, nullable=True),
    personal_reference("application_id", "application"),
    personal_reference("contract_id", "contract"),
    UniqueConstraint("application_id", "archive_year"),
    UniqueConstraint("contract_id", "archive_year"),
    personal=True,
)

register(
    e.Payment,
    "payment",
    archive_year(),
    Column("contract_id", Uuid, nullable=False, index=True),
    Column("amount", Numeric(12, 2), nullable=False),
    Column("paid_on", Date, nullable=False),
    string("reference"),
    reference("evidence_id", "evidence", nullable=True),
    personal_reference("contract_id", "contract"),
    UniqueConstraint("reference", "contract_id", "archive_year"),
    CheckConstraint("amount > 0"),
    personal=True,
)

register(
    e.Supplement,
    "supplement",
    archive_year(),
    Column("contract_id", Uuid, nullable=False, index=True),
    reference("evidence_id", "evidence", nullable=True),
    Column("signed_on", Date, nullable=False),
    Column("extra_attempts", Integer, nullable=False),
    personal_reference("contract_id", "contract"),
    CheckConstraint("extra_attempts > 0"),
    personal=True,
)

lesson = register(
    e.Lesson,
    "lesson",
    enumeration("kind", e.LessonKind, 20),
    Column("starts_at", DateTime(timezone=True), nullable=False, index=True),
    Column("ends_at", DateTime(timezone=True), nullable=False),
    Column("duration", Integer, nullable=False),
    reference("instructor_id", "instructor"),
    reference("group_id", "study_group", nullable=True),
    reference("car_id", "car", nullable=True),
    reference("classroom_id", "classroom", nullable=True),
    enumeration("status", e.LessonStatus, 20),
    reference("previous_id", "lesson", nullable=True),
    reference("evidence_id", "evidence", nullable=True),
    Column("reason", Text, nullable=True),
    CheckConstraint("ends_at > starts_at AND duration > 0"),
    CheckConstraint(
        "(kind = 'theory' AND ends_at - starts_at = duration * INTERVAL '45 minutes') "
        "OR (kind = 'driving' AND ends_at - starts_at = duration * INTERVAL '60 minutes')",
        name="lesson_duration_matches_kind",
    ),
    CheckConstraint("status IN ('planned', 'done', 'rescheduled', 'cancelled')"),
    CheckConstraint(
        "(kind = 'driving' AND car_id IS NOT NULL AND group_id IS NULL "
        "AND classroom_id IS NULL) OR (kind = 'theory' AND car_id IS NULL "
        "AND group_id IS NOT NULL AND classroom_id IS NOT NULL)"
    ),
)

for resource in ("instructor_id", "car_id", "classroom_id", "group_id"):
    lesson.append_constraint(
        ExcludeConstraint(
            (lesson.c[resource], "="),
            (func.tstzrange(lesson.c.starts_at, lesson.c.ends_at, "[)"), "&&"),
            where=text("status IN ('planned', 'done')"),
            name=f"lesson_{resource}_overlap",
            using="gist",
        )
    )

register(
    e.Attendance,
    "attendance",
    reference("lesson_id", "lesson"),
    Column("student_id", Uuid, nullable=False, index=True),
    Column("archive_year", Integer, nullable=False),
    Column("present", Boolean, nullable=True),
    personal_reference("student_id", "student"),
    UniqueConstraint("lesson_id", "student_id"),
)

register(
    e.ExamAttempt,
    "exam_attempt",
    archive_year(),
    Column("student_id", Uuid, nullable=False, index=True),
    enumeration("kind", e.LessonKind, 20),
    Column("attempt_number", Integer, nullable=False),
    Column("examined_on", Date, nullable=False),
    Column("passed", Boolean, nullable=False),
    reference("evidence_id", "evidence", nullable=True),
    Column("annulled_reason", Text, nullable=True),
    personal_reference("student_id", "student"),
    UniqueConstraint("student_id", "kind", "attempt_number", "archive_year"),
    CheckConstraint("attempt_number > 0 AND kind IN ('theory', 'driving')"),
    personal=True,
)

register(
    e.Evidence,
    "evidence",
    string("kind", 40),
    string("number"),
    Column("issued_on", Date, nullable=False),
    string("key", 500),
    string("sha256", 64),
    string("content_type", 100),
    reference("created_by", "account"),
    Column("application_id", Uuid, nullable=True, index=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Index("evidence_key_unique", "key", unique=True, postgresql_where=text("key <> ''")),
)

register(
    e.Document,
    "document",
    archive_year(),
    enumeration("kind", e.DocumentKind, 30),
    string("number", 40),
    Column("issued_on", Date, nullable=False),
    Column("contract_id", Uuid, nullable=True, index=True),
    reference("group_id", "study_group", nullable=True),
    string("docx_key", 500),
    string("pdf_key", 500),
    string("status", 20),
    reference("evidence_id", "evidence", nullable=True),
    Column("void_reason", Text, nullable=True),
    personal_reference("contract_id", "contract"),
    UniqueConstraint("kind", "number", "archive_year"),
    CheckConstraint("status IN ('draft', 'signed', 'void')"),
    personal=True,
)

register(
    e.Notification,
    "notification_outbox",
    string("recipient"),
    string("subject"),
    Column("body", Text, nullable=False),
    Column("application_id", Uuid, nullable=True, index=True),
    Column("attempts", Integer, nullable=False),
    Column("next_attempt_at", DateTime(timezone=True), nullable=False, index=True),
    Column("sent_at", DateTime(timezone=True), nullable=True),
)

register(
    e.AuditEntry,
    "audit_entry",
    reference("actor_id", "account", nullable=True),
    string("action", 80),
    string("entity_type", 80),
    Column("entity_id", Uuid, nullable=True, index=True),
    Column("details", JSON, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, index=True),
)

register(
    e.PrivacyRequest,
    "privacy_request",
    Column("application_id", Uuid, nullable=False, index=True),
    string("kind", 20),
    Column("received_on", Date, nullable=False),
    Column("due_on", Date, nullable=False),
    string("status", 20),
    Column("extended", Boolean, nullable=False),
    Column("resolution", Text, nullable=True),
)

register(
    e.Policy,
    "policy",
    Column("medical_valid_months", Integer, nullable=False),
    Column("reschedule_hours", Integer, nullable=False),
    Column("retake_workdays", Integer, nullable=False),
    Column("exam_attempts", Integer, nullable=False),
    Column("login_attempts", Integer, nullable=False),
    Column("slot_minutes", Integer, nullable=False),
    Column("search_days", Integer, nullable=False),
    Column("unsigned_days", Integer, nullable=False),
)

number_counter = Table(
    "number_counter",
    metadata,
    Column("kind", String(40), primary_key=True),
    Column("year", Integer, primary_key=True),
    Column("value", Integer, nullable=False),
)

register(e.StorageDeletion, "storage_deletion", string("key", 500))

register(
    e.MaintenanceTask,
    "maintenance_task",
    Column("due_on", Date, nullable=False),
    string("status", 20),
    UniqueConstraint("due_on"),
)
