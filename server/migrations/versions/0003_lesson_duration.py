from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    op.create_check_constraint(
        "lesson_duration_matches_kind",
        "lesson",
        "(kind = 'theory' AND ends_at - starts_at = duration * INTERVAL '45 minutes') "
        "OR (kind = 'driving' AND ends_at - starts_at = duration * INTERVAL '60 minutes')",
    )


def downgrade():
    op.drop_constraint("lesson_duration_matches_kind", "lesson", type_="check")
