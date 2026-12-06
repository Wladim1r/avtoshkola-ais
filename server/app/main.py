import logging
from functools import partial
from time import perf_counter
from zoneinfo import ZoneInfo

import yaml
from botocore.exceptions import BotoCoreError, ClientError
from fastapi import FastAPI, Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from app.adapters.database import SqlUnitOfWork
from app.adapters.demo_clock import configured_clock
from app.adapters.external import (
    BcryptHasher,
    DocxRenderer,
    FileEmailRenderer,
    S3Storage,
)
from app.api import administration, auth, documents, enrollment, lessons, reference
from app.application.dto import ErrorResponse
from app.domain.rules import BusinessError
from app.settings import Settings

requests_total = Counter(
    "school_http_requests_total", "HTTP requests", ["method", "path", "status"]
)
request_duration = Histogram("school_http_request_seconds", "HTTP duration", ["method", "path"])
logger = logging.getLogger(__name__)


def create_app(settings=None, engine=None, clock=None, storage=None, renderer=None):
    settings = settings or Settings()
    engine = engine or create_engine(settings.database_url, pool_pre_ping=True)
    app = FastAPI(
        title="АИС Автошкола",
        version="1.0.0",
        description=(
            "Время передаётся в ISO 8601 с часовым поясом. Категории: A, B. "
            "Авторизация: cookie school_session, после первого входа требуется смена пароля. "
            "Изменения администратора доступны пн–пт 09:00–18:00 по времени автошколы. "
            "В субботу 01:00–04:00 система доступна только для чтения. "
            "409 означает конфликт данных, 422 — нарушение бизнес-правила. "
            "Сканы подписанных оснований загружаются отдельно; контрольная сумма — SHA-256."
        ),
        responses={
            status: {"model": ErrorResponse} for status in (401, 403, 404, 409, 410, 413, 422, 503)
        },
    )
    app.state.settings = settings
    app.state.engine = engine
    app.state.uow_factory = partial(SqlUnitOfWork, engine)
    app.state.clock = clock or configured_clock(settings)
    app.state.timezone = ZoneInfo(settings.timezone)
    app.state.hasher = BcryptHasher()
    app.state.storage = storage or S3Storage(settings)
    app.state.renderer = renderer or DocxRenderer(settings)
    app.state.email_renderer = FileEmailRenderer(settings)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Content-Type"],
    )

    @app.middleware("http")
    async def request_rules(request: Request, call_next):
        started = perf_counter()

        if request.method not in ("GET", "HEAD", "OPTIONS"):
            local = app.state.clock.now().astimezone(app.state.timezone)

            if local.weekday() == 5 and 1 <= local.hour < 4:
                return JSONResponse(
                    {"message": "Регламентное окно: доступно только чтение", "details": {}},
                    status_code=503,
                )

            origin = request.headers.get("origin")

            if origin and origin not in settings.allowed_origins:
                return JSONResponse(
                    {"message": "Недопустимый Origin", "details": {}}, status_code=403
                )

        response = await call_next(request)
        route = request.scope.get("route")
        path = route.path if route else "unmatched"
        requests_total.labels(request.method, path, response.status_code).inc()
        request_duration.labels(request.method, path).observe(perf_counter() - started)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-School-Time"] = app.state.clock.now().isoformat()

        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"

        return response

    @app.exception_handler(BusinessError)
    async def business_error(request, error):
        return JSONResponse(
            jsonable_encoder({"message": error.message, "details": error.details}),
            status_code=error.status,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, error):
        errors = [
            {"loc": item["loc"], "msg": item["msg"], "type": item["type"]}
            for item in error.errors()
        ]

        return JSONResponse(
            jsonable_encoder({"message": "Ошибка входных данных", "details": {"errors": errors}}),
            status_code=422,
        )

    @app.exception_handler(IntegrityError)
    async def integrity_error(request, error):
        return JSONResponse(
            {"message": "Конфликт данных или ресурсов", "details": {}}, status_code=409
        )

    async def storage_error(request, error):
        logger.error("Object storage error: %s", type(error).__name__)

        return JSONResponse(
            {"message": "Хранилище временно недоступно", "details": {}}, status_code=503
        )

    app.add_exception_handler(ClientError, storage_error)
    app.add_exception_handler(BotoCoreError, storage_error)

    for router in (
        auth.router,
        enrollment.router,
        reference.router,
        lessons.router,
        documents.router,
        administration.router,
    ):
        app.include_router(router, prefix="/api/v1")

    @app.get("/health", include_in_schema=False)
    def health():
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))

        return {"status": "ok"}

    @app.get("/metrics", include_in_schema=False)
    def metrics():
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    @app.get("/docs/openapi.yml", include_in_schema=False)
    def openapi_yaml():
        return Response(
            yaml.safe_dump(app.openapi(), allow_unicode=True, sort_keys=False),
            media_type="application/yaml",
        )

    return app


app = create_app()
