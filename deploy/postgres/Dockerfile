FROM postgres:17-bookworm

RUN apt-get update \
    && apt-get install -y --no-install-recommends postgresql-17-cron pgbackrest \
    && rm -rf /var/lib/apt/lists/* \
    && mkdir -p /var/lib/postgresql/archive \
    && chown postgres:postgres /var/lib/postgresql/archive

COPY pgbackrest.conf /etc/pgbackrest/pgbackrest.conf
COPY init.sh /docker-entrypoint-initdb.d/10-school.sh
