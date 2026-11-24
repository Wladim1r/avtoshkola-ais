from pathlib import Path

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.execute(Path(__file__).with_name("0002_backup.sql").read_text())


def downgrade():
    op.execute("DROP FUNCTION IF EXISTS run_database_backup(text)")
