from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, File, Form, Request, Response, UploadFile

from app.api.dependencies import Actor, Uow
from app.application.documents import DocumentService
from app.application.dto import EvidenceLinkInput, ReasonInput, RenderDocumentInput
from app.domain.entities import Document, DocumentKind, Evidence, Role, Student
from app.domain.rules import require

router = APIRouter(tags=["Документы"])


def documents(request, uow, actor):
    return DocumentService(
        uow,
        request.app.state.clock,
        request.app.state.timezone,
        actor,
        storage=request.app.state.storage,
        renderer=request.app.state.renderer,
    )


@router.post("/evidence", response_model=Evidence, status_code=201)
def upload(
    request: Request,
    uow: Uow,
    actor: Actor,
    file: Annotated[UploadFile, File()],
    kind: Annotated[str, Form()],
    number: Annotated[str, Form()],
    issued_on: Annotated[date, Form()],
    signed: Annotated[bool, Form()],
    application_id: Annotated[UUID | None, Form()] = None,
):
    data = file.file.read(request.app.state.settings.max_upload_bytes + 1)
    require(len(data) <= request.app.state.settings.max_upload_bytes, "Файл превышает 10 МиБ", 413)

    return documents(request, uow, actor).upload_evidence(
        kind,
        number,
        issued_on,
        application_id,
        data,
        file.content_type,
        signed,
    )


@router.get(
    "/evidence/{evidence_id}/file",
    response_class=Response,
    responses={
        200: {
            "content": {
                kind: {"schema": {"type": "string", "format": "binary"}}
                for kind in ("application/pdf", "image/png", "image/jpeg")
            }
        }
    },
)
def evidence_file(evidence_id: UUID, request: Request, uow: Uow, actor: Actor):
    data, media_type = documents(request, uow, actor).download_evidence(evidence_id)

    return Response(data, media_type=media_type, headers={"Content-Disposition": "attachment"})


@router.post("/documents/{template}/render", response_model=Document, status_code=201)
def render(
    template: DocumentKind, data: RenderDocumentInput, request: Request, uow: Uow, actor: Actor
):
    return documents(request, uow, actor).render(template, data)


@router.get("/documents", response_model=list[Document])
def list_documents(
    uow: Uow, actor: Actor, contract_id: UUID | None = None, group_id: UUID | None = None
):
    require(actor.role in (Role.ADMIN, Role.STUDENT), "Недостаточно прав", 403)

    if actor.role == Role.STUDENT:
        student = uow.repository.get(Student, actor.student_id)
        require(
            contract_id is None or contract_id == student.contract_id,
            "Нет доступа к документам",
            403,
        )
        contract_id = student.contract_id

    filters = {}

    if contract_id is not None:
        filters["contract_id"] = contract_id

    if group_id is not None:
        filters["group_id"] = group_id

    return uow.repository.find(Document, **filters)


@router.post("/documents/{document_id}/sign", response_model=Document)
def sign(document_id: UUID, data: EvidenceLinkInput, request: Request, uow: Uow, actor: Actor):
    return documents(request, uow, actor).sign(document_id, data.evidence_id)


@router.post("/documents/{document_id}/void", response_model=Document)
def void(document_id: UUID, data: ReasonInput, request: Request, uow: Uow, actor: Actor):
    return documents(request, uow, actor).void(document_id, data.reason)


@router.get(
    "/documents/{document_id}/file",
    response_class=Response,
    responses={
        200: {
            "content": {
                kind: {"schema": {"type": "string", "format": "binary"}}
                for kind in (
                    "application/pdf",
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            }
        }
    },
)
def download(
    document_id: UUID,
    request: Request,
    uow: Uow,
    actor: Actor,
    format: Literal["pdf", "docx"] = "pdf",
):
    data, extension = documents(request, uow, actor).download(document_id, format)
    media_type = "application/pdf"

    if extension == "docx":
        media_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

    return Response(
        data,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="document.{extension}"'},
    )
