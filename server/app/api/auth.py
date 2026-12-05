from uuid import UUID

from fastapi import APIRouter, Request, Response

from app.api.dependencies import Actor, Token, Uow, auth_service
from app.application.auth import account_view
from app.application.dto import (
    AccountInput,
    AccountStatusInput,
    AccountView,
    LoginInput,
    PasswordInput,
)
from app.domain.entities import Account, Role
from app.domain.rules import require

router = APIRouter(tags=["Учётные записи"])


@router.post("/auth/login", response_model=AccountView)
def login(data: LoginInput, request: Request, response: Response, uow: Uow):
    result = auth_service(request, uow).login(data.login, data.password)
    response.set_cookie(
        "school_session",
        result.token,
        httponly=True,
        secure=request.app.state.settings.cookie_secure,
        samesite="strict",
        max_age=43200,
        path="/",
    )

    return result.account


@router.get("/auth/me", response_model=AccountView)
def me(actor: Actor):
    return account_view(actor)


@router.post("/auth/logout", status_code=204)
def logout(request: Request, response: Response, uow: Uow, token: Token):
    if token:
        auth_service(request, uow).logout(token)

    response.delete_cookie("school_session", path="/")


@router.post("/auth/password", status_code=204)
def password(data: PasswordInput, request: Request, response: Response, uow: Uow, actor: Actor):
    auth_service(request, uow, actor).change_password(data.current_password, data.new_password)
    response.delete_cookie("school_session", path="/")


@router.get("/accounts", response_model=list[AccountView])
def accounts(uow: Uow, actor: Actor, offset: int = 0, limit: int = 100):
    require(actor.role == Role.ADMIN, "Недостаточно прав", 403)
    require(offset >= 0 and 1 <= limit <= 200, "Некорректная пагинация")

    return [account_view(a) for a in uow.repository.find(Account)[offset : offset + limit]]


@router.post("/accounts", response_model=AccountView, status_code=201)
def create_account(data: AccountInput, request: Request, uow: Uow, actor: Actor):
    return auth_service(request, uow, actor).create(data)


@router.patch("/accounts/{account_id}/status", response_model=AccountView)
def account_status(
    account_id: UUID, data: AccountStatusInput, request: Request, uow: Uow, actor: Actor
):
    return auth_service(request, uow, actor).set_status(account_id, data.status)
