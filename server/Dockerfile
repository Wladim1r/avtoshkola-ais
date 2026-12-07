FROM python:3.14-slim-trixie AS base

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends libreoffice-writer fonts-liberation curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY server/requirements.lock /app/requirements.lock

RUN pip install --no-cache-dir -r requirements.lock \
    && useradd --create-home --uid 10001 school \
    && mkdir /app/clock \
    && chown school:school /app/clock

COPY server/pyproject.toml server/alembic.ini /app/
COPY server/app /app/app
COPY server/migrations /app/migrations
COPY server/templates /app/templates

RUN pip install --no-cache-dir --no-deps .

FROM base AS runtime

USER school

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]

FROM base AS test

ENV RUFF_CACHE_DIR=/tmp/ruff MYPY_CACHE_DIR=/tmp/mypy COVERAGE_FILE=/tmp/.coverage
ENV PYTEST_ADDOPTS="-o cache_dir=/tmp/pytest-cache"

COPY server/requirements-test.lock /app/requirements-test.lock

RUN pip install --no-cache-dir -r requirements-test.lock

COPY server/tests /app/tests

USER school

CMD ["pytest"]
