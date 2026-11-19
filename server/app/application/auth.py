import hashlib
import secrets
from dataclasses import asdict
from datetime import timedelta
from uuid import UUID

from app.application.base import UseCase
from app.application.dto import AccountInput, AccountView, SessionResult
from app.application.ports import PasswordHasher
from app.domain.entities import Account, Instructor, LoginSession, Role
from app.domain.rules import BusinessError, require


def account_view(account: Account) -> AccountView:
    values = asdict(account)
    values.pop("password_hash")
    values.pop("failed_logins")

    return AccountView(**values)


class AuthService(UseCase):
    def __init__(self, *args, hasher: PasswordHasher, **kwargs):
        super().__init__(*args, **kwargs)

        self.hasher = hasher

    def login(self, login: str, password: str) -> SessionResult:
        accounts = self.repo.find(Account, login=login)

        if not accounts:
            self.hasher.verify(password, self.hasher.hash("invalid-login-placeholder"))

            raise BusinessError("Неверный логин или пароль", 401)

        account = self.repo.get(Account, accounts[0].id, lock=True)

        require(account.status not in ("blocked", "deactivated"), "Вход заблокирован", 401)

        if not account.password_hash or not self.hasher.verify(password, account.password_hash):
            account.failed_logins += 1

            if account.failed_logins >= self.policy().login_attempts:
                account.status = "blocked"

            self.audit("login_failed", account)
            self.uow.commit()

            raise BusinessError("Неверный логин или пароль", 401)

        account.failed_logins = 0
        token = secrets.token_urlsafe(48)
        expires_at = self.clock.now() + timedelta(hours=12)

        self.repo.add(
            LoginSession(
                token_hash=hashlib.sha256(token.encode()).hexdigest(),
                account_id=account.id,
                expires_at=expires_at,
            )
        )
        self.audit("login", account)

        return SessionResult(account=account_view(account), token=token, expires_at=expires_at)

    def authenticate(self, token: str) -> Account:
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        sessions = self.repo.find(LoginSession, token_hash=token_hash)

        require(bool(sessions), "Сессия не найдена", 401)

        session = sessions[0]

        require(session.expires_at > self.clock.now(), "Сессия истекла", 401)

        account = self.repo.get(Account, session.account_id)

        require(account.status in ("created", "active"), "Учётная запись недоступна", 401)

        return account

    def logout(self, token: str):
        token_hash = hashlib.sha256(token.encode()).hexdigest()

        for session in self.repo.find(LoginSession, token_hash=token_hash):
            self.repo.delete(session)

    def change_password(self, current: str, new: str):
        require(self.actor is not None, "Нужна авторизация", 401)

        account = self.repo.get(Account, self.actor.id, lock=True)

        require(
            account.password_hash is not None
            and self.hasher.verify(current, account.password_hash),
            "Неверный текущий пароль",
        )
        require(current != new, "Новый пароль должен отличаться")

        account.password_hash = self.hasher.hash(new)
        account.must_change_password = False
        account.status = "active"

        for session in self.repo.find(LoginSession, account_id=account.id):
            self.repo.delete(session)

        self.audit("password_changed", account)

    def create(self, data: AccountInput) -> AccountView:
        self.admin()
        require(data.role != Role.STUDENT, "Учётная запись ученика создаётся при зачислении")
        require(not self.repo.find(Account, login=data.login), "Логин уже занят", 409)

        if data.role == Role.INSTRUCTOR:
            require(data.instructor_id is not None, "Нужен инструктор")

            instructor = self.repo.get(Instructor, data.instructor_id)

            require(instructor.status != "dismissed", "Инструктор уволен")
            require(
                not self.repo.find(Account, instructor_id=instructor.id),
                "Учётная запись инструктора уже существует",
                409,
            )
        else:
            require(data.instructor_id is None, "Привязка к инструктору не нужна")

        account = self.repo.add(
            Account(
                login=data.login,
                password_hash=self.hasher.hash(data.temporary_password),
                full_name=data.full_name,
                email=data.email,
                role=data.role,
                instructor_id=data.instructor_id,
            )
        )
        self.audit("account_created", account)

        return account_view(account)

    def set_status(self, account_id: UUID, status: str) -> AccountView:
        self.admin()

        account = self.repo.get(Account, account_id, lock=True)

        require(account.id != self.actor.id, "Нельзя заблокировать собственную учётную запись")
        require(account.status != "deactivated", "Деактивация необратима")

        account.status = status
        account.failed_logins = 0

        if status == "deactivated":
            account.password_hash = None

        for session in self.repo.find(LoginSession, account_id=account.id):
            self.repo.delete(session)

        self.audit("account_status", account, {"status": status})

        return account_view(account)
