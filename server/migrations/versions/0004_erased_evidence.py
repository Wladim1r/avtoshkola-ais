from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    op.drop_constraint("evidence_key_key", "evidence", type_="unique")
    op.create_index(
        "evidence_key_unique",
        "evidence",
        ["key"],
        unique=True,
        postgresql_where="key <> ''",
    )


def downgrade():
    op.drop_index("evidence_key_unique", table_name="evidence")
    op.create_unique_constraint("evidence_key_key", "evidence", ["key"])
