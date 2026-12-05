from pathlib import Path

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    schema = Path(__file__).with_name("0001_schema.sql").read_text()
    jobs = Path(__file__).with_name("0001_jobs.sql").read_text()

    op.execute(schema)
    op.execute(jobs)


def downgrade():
    op.execute("SELECT cron.unschedule(jobid) FROM cron.job WHERE jobname LIKE 'school-%'")
    op.execute("DROP FUNCTION IF EXISTS ensure_archive_partitions(integer)")

    tables = (
        "storage_deletion",
        "maintenance_task",
        "privacy_request",
        "audit_entry",
        "notification_outbox",
        "document",
        "exam_attempt",
        "attendance",
        "lesson",
        "supplement",
        "payment",
        "student",
        "contract",
        "evidence",
        "login_session",
        "account",
        "study_group",
        "instructor_absence",
        "maintenance",
        "instructor",
        "car",
        "classroom",
        "tariff",
        "curriculum",
        "application",
        "policy",
        "number_counter",
    )

    for table in tables:
        op.execute(f'DROP TABLE IF EXISTS "{table}" CASCADE')

    op.execute("DROP EXTENSION IF EXISTS pg_cron")
    op.execute("DROP EXTENSION IF EXISTS btree_gist")
