#!/bin/sh
set -eu

mkdir -p /var/lib/postgresql/archive/partitions
chown postgres:postgres /var/lib/postgresql/archive/partitions

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
CREATE TABLESPACE school_archive LOCATION '/var/lib/postgresql/archive/partitions';
SQL
