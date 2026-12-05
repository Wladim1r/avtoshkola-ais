from collections.abc import Generator
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import APIKeyCookie

from app.application.auth import AuthService
from app.application.ports import UnitOfWork
from app.domain.entities import Account
from app.domain.rules import require

session_cookie = APIKeyCookie(name="school_session", auto_error=False)


def transaction(request: Request) -> Generator[UnitOfWork]:
    with request.app.state.uow_factory() as uow:
        yield uow

        uow.commit()


Uow = Annotated[UnitOfWork, Depends(transaction, scope="function")]
Token = Annotated[str | None, Depends(session_cookie)]


def auth_service(request: Request, uow: UnitOfWork, actor: Account | None = None) -> AuthService:
    return AuthService(
        uow,
        request.app.state.clock,
        request.app.state.timezone,
        actor,
        hasher=request.app.state.hasher,
    )


def current_account(request: Request, uow: Uow, token: Token) -> Account:
    require(token is not None, "Нужна авторизация", 401)

    account = auth_service(request, uow).authenticate(token or "")

    if account.must_change_password:
        allowed = {
            "/api/v1/auth/me",
            "/api/v1/auth/password",
            "/api/v1/auth/logout",
        }
        require(request.url.path in allowed, "Смените временный пароль", 403)

    return account


Actor = Annotated[Account, Depends(current_account)]


def service(service_type, request: Request, uow: UnitOfWork, actor: Account | None = None):
    return service_type(uow, request.app.state.clock, request.app.state.timezone, actor)
