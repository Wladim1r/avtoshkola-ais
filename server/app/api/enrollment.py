from uuid import UUID

from fastapi import APIRouter, Query, Request

from app.api.dependencies import Actor, Uow, service
from app.application.dto import (
    ApplicationDetails,
    ApplicationInput,
    ApplicationReview,
    ContractInput,
    ContractSignInput,
    EnrollmentInput,
    PaymentInput,
    Progress,
    StudentFile,
    SupplementInput,
    TerminateInput,
)
from app.application.enrollment import EnrollmentService
from app.application.learning import LearningService
from app.domain.entities import (
    Application,
    ApplicationStatus,
    Contract,
    ExamAttempt,
    Payment,
    Role,
    Student,
    Supplement,
)
from app.domain.rules import require

router = APIRouter(tags=["Заявки и обучение"])


def enrollment(request, uow, actor=None):
    return EnrollmentService(
        uow,
        request.app.state.clock,
        request.app.state.timezone,
        actor,
        hasher=request.app.state.hasher,
        email_renderer=request.app.state.email_renderer,
    )


@router.post(
    "/applications",
    response_model=Application,
    status_code=201,
    description=(
        "Email обязателен. Плановая дата окончания определяется по ближайшей незакрытой "
        "группе выбранной категории с началом сегодня или позже. По ней проверяется возраст. "
        "Если подходящей группы нет, заявка не принимается. После сохранения заявки "
        "в очередь отправки добавляется письмо "
        "с приглашением в автошколу для проверки документов и оформления договора."
    ),
)
def apply(data: ApplicationInput, request: Request, uow: Uow):
    return enrollment(request, uow).apply(data)


@router.get("/applications", response_model=list[Application])
def applications(
    uow: Uow,
    actor: Actor,
    status: ApplicationStatus | None = None,
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=200),
):
    require(actor.role == Role.ADMIN, "Недостаточно прав", 403)
    filters = {"status": status} if status else {}

    return uow.repository.find(Application, **filters)[offset : offset + limit]


@router.get("/applications/{application_id}", response_model=Application)
def application(application_id: UUID, uow: Uow, actor: Actor):
    require(actor.role == Role.ADMIN, "Недостаточно прав", 403)

    return uow.repository.get(Application, application_id)


@router.put("/applications/{application_id}/details", response_model=Application)
def details(
    application_id: UUID, data: ApplicationDetails, request: Request, uow: Uow, actor: Actor
):
    return enrollment(request, uow, actor).details(application_id, data)


@router.post("/applications/{application_id}/review", response_model=Application)
def review(application_id: UUID, data: ApplicationReview, request: Request, uow: Uow, actor: Actor):
    return enrollment(request, uow, actor).review(application_id, data)


@router.post("/contracts", response_model=Contract, status_code=201)
def contract(data: ContractInput, request: Request, uow: Uow, actor: Actor):
    return enrollment(request, uow, actor).contract(data)


@router.get("/contracts", response_model=list[Contract])
def contracts(
    uow: Uow,
    actor: Actor,
    application_id: UUID | None = None,
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=200),
):
    require(actor.role == Role.ADMIN, "Недостаточно прав", 403)
    filters = {"application_id": application_id} if application_id else {}

    return uow.repository.find(Contract, **filters)[offset : offset + limit]


@router.get("/contracts/{contract_id}", response_model=Contract)
def get_contract(contract_id: UUID, uow: Uow, actor: Actor):
    require(actor.role in (Role.ADMIN, Role.STUDENT), "Недостаточно прав", 403)

    if actor.role == Role.STUDENT:
        student = uow.repository.get(Student, actor.student_id)
        require(student.contract_id == contract_id, "Нет доступа к договору", 403)

    return uow.repository.get(Contract, contract_id)


@router.post("/contracts/{contract_id}/sign", response_model=Contract)
def sign(contract_id: UUID, data: ContractSignInput, request: Request, uow: Uow, actor: Actor):
    return enrollment(request, uow, actor).sign(contract_id, data)


@router.post("/contracts/{contract_id}/payments", response_model=Payment, status_code=201)
def payment(contract_id: UUID, data: PaymentInput, request: Request, uow: Uow, actor: Actor):
    return enrollment(request, uow, actor).payment(contract_id, data)


@router.get("/contracts/{contract_id}/payments", response_model=list[Payment])
def payments(contract_id: UUID, uow: Uow, actor: Actor):
    get_contract(contract_id, uow, actor)

    return uow.repository.find(Payment, contract_id=contract_id)


@router.post("/contracts/{contract_id}/enroll", response_model=Student, status_code=201)
def enroll(contract_id: UUID, data: EnrollmentInput, request: Request, uow: Uow, actor: Actor):
    return enrollment(request, uow, actor).enroll(contract_id, data)


@router.post("/contracts/{contract_id}/supplements", response_model=Supplement, status_code=201)
def supplement(contract_id: UUID, data: SupplementInput, request: Request, uow: Uow, actor: Actor):
    return enrollment(request, uow, actor).supplement(contract_id, data)


@router.post("/contracts/{contract_id}/terminate", response_model=Contract)
def terminate(contract_id: UUID, data: TerminateInput, request: Request, uow: Uow, actor: Actor):
    return service(LearningService, request, uow, actor).terminate(contract_id, data)


@router.get("/students", response_model=list[Student])
def students(
    uow: Uow,
    actor: Actor,
    group_id: UUID | None = None,
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=200),
):
    require(actor.role in (Role.ADMIN, Role.STUDENT), "Недостаточно прав", 403)

    if actor.role == Role.STUDENT:
        return [uow.repository.get(Student, actor.student_id)]

    filters = {"group_id": group_id} if group_id else {}

    return uow.repository.find(Student, **filters)[offset : offset + limit]


@router.get("/students/{student_id}/progress", response_model=Progress)
def progress(student_id: UUID, request: Request, uow: Uow, actor: Actor):
    return service(LearningService, request, uow, actor).progress(student_id)


@router.get("/students/{student_id}", response_model=StudentFile)
def student_file(student_id: UUID, request: Request, uow: Uow, actor: Actor):
    require(actor.role in (Role.ADMIN, Role.STUDENT), "Недостаточно прав", 403)
    student = service(LearningService, request, uow, actor).student_access(student_id)

    return StudentFile(
        student=student,
        application=uow.repository.get(Application, student.application_id),
        contract=uow.repository.get(Contract, student.contract_id),
    )


@router.get("/students/{student_id}/exams", response_model=list[ExamAttempt])
def exams(student_id: UUID, request: Request, uow: Uow, actor: Actor):
    service(LearningService, request, uow, actor).student_access(student_id)

    return uow.repository.find(ExamAttempt, student_id=student_id)


@router.post("/students/{student_id}/graduate", response_model=Student)
def graduate(student_id: UUID, request: Request, uow: Uow, actor: Actor):
    return service(LearningService, request, uow, actor).finish(student_id)
