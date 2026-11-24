CREATE OR REPLACE FUNCTION run_database_backup(backup_kind text) RETURNS void
LANGUAGE plpgsql AS $$
BEGIN
    IF backup_kind = 'init' THEN
        COPY (SELECT '') TO PROGRAM 'pgbackrest --stanza=school stanza-create';
    ELSIF backup_kind = 'full' THEN
        COPY (SELECT '') TO PROGRAM 'pgbackrest --stanza=school --type=full backup';
    ELSIF backup_kind = 'incr' THEN
        COPY (SELECT '') TO PROGRAM 'pgbackrest --stanza=school --type=incr backup';
    ELSE
        RAISE EXCEPTION 'Invalid backup type';
    END IF;
END;
$$;
