\set ON_ERROR_STOP on
\getenv app_password SCHOOL_APP_PASSWORD

BEGIN;

-- При первом запуске создаём пользователя приложения.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'school_app') THEN
        CREATE ROLE school_app LOGIN;
    END IF;
END;
$$;

-- Устанавливаем пароль из .env. Этот шаг работает и при повторном запуске.
ALTER ROLE school_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
    NOREPLICATION NOBYPASSRLS PASSWORD :'app_password';

-- Подключение к базе автошколы.
REVOKE CONNECT ON DATABASE school FROM PUBLIC;
GRANT CONNECT ON DATABASE school TO school, school_app;

-- Приложение может обращаться к таблицам в public.
-- Создание новых таблиц остаётся за администратором.
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO school_app;

-- Администратор заранее готовит архивные секции.
SELECT public.ensure_archive_partitions(EXTRACT(YEAR FROM CURRENT_DATE)::integer);
SELECT public.ensure_archive_partitions(EXTRACT(YEAR FROM CURRENT_DATE)::integer + 1);

-- Основные операции приложения.
GRANT SELECT, INSERT, UPDATE, DELETE
ON ALL TABLES IN SCHEMA public
TO school_app;

-- Очередь обслуживания обрабатывает worker.
-- Версию миграции ведёт Alembic.
REVOKE SELECT, INSERT, UPDATE, DELETE
ON TABLE public.maintenance_task, public.alembic_version
FROM school_app;

-- В журнал можно добавлять записи и читать его.
-- При обезличивании разрешено менять только поле details.
REVOKE UPDATE, DELETE ON TABLE public.audit_entry FROM school_app;
GRANT UPDATE (details) ON TABLE public.audit_entry TO school_app;

-- Приложение работает через student, contract и другие родительские таблицы.
-- Убираем выданные выше права на прямое обращение к отдельным секциям.
SELECT format(
    'REVOKE SELECT, INSERT, UPDATE, DELETE ON TABLE %I.%I FROM school_app',
    n.nspname,
    c.relname
)
FROM pg_class AS c
JOIN pg_namespace AS n ON n.oid = c.relnamespace
WHERE n.nspname = 'public'
  AND c.relispartition
  AND c.relkind IN ('r', 'p')
\gexec

COMMIT;