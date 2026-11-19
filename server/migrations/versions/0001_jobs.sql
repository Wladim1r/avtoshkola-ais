CREATE FUNCTION ensure_archive_partitions(target_year integer) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE
    parent_name text;
    partition_name text;
    storage_clause text;
BEGIN
    IF target_year < 2000 OR target_year > 9999 THEN
        RAISE EXCEPTION 'Invalid archive year';
    END IF;

    PERFORM pg_advisory_xact_lock(705232);

    IF EXISTS (SELECT 1 FROM pg_tablespace WHERE spcname = 'school_archive') THEN
        storage_clause := ' TABLESPACE school_archive';
    ELSE
        storage_clause := '';
    END IF;

    FOREACH parent_name IN ARRAY ARRAY[
        'application', 'contract', 'student', 'payment', 'supplement', 'exam_attempt', 'document'
    ] LOOP
        partition_name := parent_name || '_' || target_year;

        IF to_regclass(partition_name) IS NULL THEN
            EXECUTE format(
                'CREATE TABLE %I PARTITION OF %I FOR VALUES IN (%s)%s',
                partition_name, parent_name, target_year, storage_clause
            );
        END IF;
    END LOOP;
END;
$$;

CREATE TABLE application_active PARTITION OF application FOR VALUES IN (0);
CREATE TABLE contract_active PARTITION OF contract FOR VALUES IN (0);
CREATE TABLE student_active PARTITION OF student FOR VALUES IN (0);
CREATE TABLE payment_active PARTITION OF payment FOR VALUES IN (0);
CREATE TABLE supplement_active PARTITION OF supplement FOR VALUES IN (0);
CREATE TABLE exam_attempt_active PARTITION OF exam_attempt FOR VALUES IN (0);
CREATE TABLE document_active PARTITION OF document FOR VALUES IN (0);

SELECT ensure_archive_partitions(EXTRACT(YEAR FROM CURRENT_DATE)::integer);
SELECT ensure_archive_partitions(EXTRACT(YEAR FROM CURRENT_DATE)::integer + 1);

SELECT cron.schedule(
    'school-partitions', '0 0 1 12 *',
    'SELECT ensure_archive_partitions(EXTRACT(YEAR FROM CURRENT_DATE)::integer + 1)'
);



SELECT cron.schedule(
    'school-retention', '0 4 * * *',
    'INSERT INTO maintenance_task (id, due_on, status)
     VALUES (gen_random_uuid(), CURRENT_DATE, ''pending'') ON CONFLICT (due_on) DO NOTHING'
);
