import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError


def test_api_uses_restricted_database_role(app):
    with app.state.engine.connect() as connection:
        role = connection.execute(
            text(
                "SELECT current_user, rolsuper, rolcreatedb, rolcreaterole, rolbypassrls "
                "FROM pg_roles WHERE rolname = current_user"
            )
        ).one()

    assert role == ("school_app", False, False, False, False)


@pytest.mark.parametrize(
    "statement",
    [
        "CREATE TABLE public.forbidden_app_table (id integer)",
        "SELECT * FROM public.maintenance_task",
        "SELECT * FROM public.alembic_version",
        "SELECT * FROM public.application_active",
        "DELETE FROM public.audit_entry",
        "UPDATE public.audit_entry SET action = 'changed'",
    ],
)
def test_app_role_cannot_change_schema_or_service_data(app, statement):
    with pytest.raises(DBAPIError) as error:
        with app.state.engine.begin() as connection:
            connection.execute(text(statement))

    assert error.value.orig.sqlstate == "42501"


def test_app_role_can_clear_audit_details(client, app):
    with app.state.engine.begin() as connection:
        changed = connection.execute(
            text("UPDATE public.audit_entry SET details = '{}'::json RETURNING id")
        ).all()

    assert changed
