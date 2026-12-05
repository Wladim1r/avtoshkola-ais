from datetime import date
from uuid import UUID

from fastapi import APIRouter, Query, Request

from app.api.dependencies import Actor, Uow, service
from app.application.dto import PrivacyRequestInput, PrivacyResolutionInput
from app.application.privacy import PrivacyService
from app.application.reports import (
    FunnelRow,
    LoadRow,
    ProgressRow,
    ReportService,
    RevenueRow,
    Signal,
)
from app.domain.entities import AuditEntry, PrivacyRequest, Role
from app.domain.rules import require

router = APIRouter(tags=["Отчёты и администрирование"])


@router.get("/reports/load", response_model=list[LoadRow])
def load(from_on: date, to_on: date, request: Request, uow: Uow, actor: Actor):
    return service(ReportService, request, uow, actor).load(from_on, to_on)


@router.get("/reports/revenue", response_model=list[RevenueRow])
def revenue(from_on: date, to_on: date, request: Request, uow: Uow, actor: Actor):
    return service(ReportService, request, uow, actor).revenue(from_on, to_on)


@router.get("/reports/funnel", response_model=list[FunnelRow])
def funnel(from_on: date, to_on: date, request: Request, uow: Uow, actor: Actor):
    return service(ReportService, request, uow, actor).funnel(from_on, to_on)


@router.get("/reports/progress", response_model=list[ProgressRow])
def progress(request: Request, uow: Uow, actor: Actor):
    return service(ReportService, request, uow, actor).progress()


@router.get("/reports/signals", response_model=list[Signal])
def signals(request: Request, uow: Uow, actor: Actor):
    return service(ReportService, request, uow, actor).signals()


@router.get("/audit", response_model=list[AuditEntry])
def audit(
    uow: Uow,
    actor: Actor,
    entity_id: UUID | None = None,
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=200),
):
    require(actor.role == Role.ADMIN, "Недостаточно прав", 403)
    filters = {"entity_id": entity_id} if entity_id else {}
    records = uow.repository.find(AuditEntry, **filters)
    records.sort(key=lambda record: record.created_at, reverse=True)

    return records[offset : offset + limit]


@router.post("/privacy/requests", response_model=PrivacyRequest, status_code=201)
def privacy_request(data: PrivacyRequestInput, request: Request, uow: Uow, actor: Actor):
    return service(PrivacyService, request, uow, actor).request(data)


@router.get("/privacy/requests", response_model=list[PrivacyRequest])
def privacy_requests(uow: Uow, actor: Actor):
    require(actor.role == Role.ADMIN, "Недостаточно прав", 403)

    return uow.repository.find(PrivacyRequest)


@router.post("/privacy/requests/{request_id}/extend", response_model=PrivacyRequest)
def extend(request_id: UUID, request: Request, uow: Uow, actor: Actor):
    return service(PrivacyService, request, uow, actor).extend(request_id)


@router.post("/privacy/requests/{request_id}/resolve", response_model=PrivacyRequest)
def resolve(
    request_id: UUID, data: PrivacyResolutionInput, request: Request, uow: Uow, actor: Actor
):
    return service(PrivacyService, request, uow, actor).resolve(request_id, data)


@router.get("/privacy/applications/{application_id}/export")
def export(application_id: UUID, request: Request, uow: Uow, actor: Actor):
    return service(PrivacyService, request, uow, actor).export(application_id)
