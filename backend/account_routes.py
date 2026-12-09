"""Account registration and email verification routes."""

from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from secrets import token_urlsafe
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi_users import FastAPIUsers, schemas
from fastapi_users.authentication import AuthenticationBackend, BearerTransport
from fastapi_users.authentication.strategy.db import DatabaseStrategy
from fastapi_users_db_sqlalchemy.access_token import SQLAlchemyAccessTokenDatabase
from pydantic import BaseModel
from sqlalchemy import delete, select, update
from sqlalchemy.dialects.sqlite import insert
from fastapi_users.exceptions import InvalidPasswordException
from fastapi_users.manager import BaseUserManager, UUIDIDMixin
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.account_web_review import web_access_allowed
from backend.account_database import Account, AccountDatabase, AccountLanguageSettings, AccountSession, AccountSettings, AccountSettingsOnboarding, AccountStorageSettings, SubscriberSessionActivity


SESSION_LIFETIME_SECONDS = 3600
SUBSCRIBER_IDLE_LIMIT = timedelta(minutes=30)
LOCAL_SUBSCRIBER_EMAIL = "subscriber-preview@example.com"


def token_digest(token: str) -> str:
    return sha256(token.encode()).hexdigest()


class AccountSessionStrategy(DatabaseStrategy[Account, UUID, AccountSession]):
    async def write_token(self, user: Account) -> str:
        token = token_urlsafe(32)
        await self.database.create({"token": token_digest(token), "user_id": user.id})
        return token

    async def read_token(self, token, user_manager):
        if not token:
            return None
        hashed_token = token_digest(token)
        user = await super().read_token(hashed_token, user_manager)
        if user is not None and (user.email == LOCAL_SUBSCRIBER_EMAIL or user.signup_store == "web"):
            now = datetime.now(UTC).replace(tzinfo=None)
            if user.signup_store == "web" and not await web_access_allowed(self.database.session, user.id, now):
                return None
            activity = await self.database.session.get(SubscriberSessionActivity, hashed_token)
            if activity is None or activity.last_activity <= now - SUBSCRIBER_IDLE_LIMIT:
                return None
        return user

    async def destroy_token(self, token: str, user: Account) -> None:
        await super().destroy_token(token_digest(token), user)


class SessionRead(BaseModel):
    id: UUID
    created_at: datetime


class StayConnectedProfile(BaseModel):
    profile_confirmed: bool = False
    firstName: str = ""
    lastName: str = ""
    email: str = ""
    contactType: str = ""
    organization: str = ""
    city: str = ""
    state: str = ""
    consent: bool = False


class AccountRead(schemas.BaseUser[UUID]):
    signup_store: str


LanguagePreference = Literal["default", "en", "es"]


class SettingsRead(BaseModel):
    storage_saved: bool = False
    onboarding_complete: bool = False
    language: LanguagePreference = "default"
    ai_mode: Literal["builtin", "own"] = "builtin"
    question_history: Literal["none", "device"] = "none"
    result_download: Literal["downloads", "prompt"] = "downloads"


class SettingsUpdate(BaseModel):
    finish_onboarding: bool = False
    language: LanguagePreference | None = None
    ai_mode: Literal["builtin", "own"]
    question_history: Literal["none", "device"] | None = None
    result_download: Literal["downloads", "prompt"] | None = None


class AccountCreate(schemas.BaseUserCreate):
    pass


class AccountCreateWithSource(AccountCreate):
    signup_store: str


def build_account_router(
    sessions: async_sessionmaker[AsyncSession],
    *,
    verification_secret: str,
    recovery_secret: str,
    send_recovery: Callable[[str, str], Awaitable[None]],
    resolve_signup_store: Callable[[Request], Awaitable[str]],
    send_verification: Callable[[str, str], Awaitable[None]],
    password_routes: bool = True,
    expose_session_dependency: Callable[[Callable], None] | None = None,
    read_profile: Callable[[Account], Awaitable[StayConnectedProfile]] | None = None,
    save_profile: Callable[[Account, StayConnectedProfile], Awaitable[None]] | None = None,
) -> APIRouter:
    if not verification_secret or not recovery_secret or recovery_secret == verification_secret:
        raise ValueError("Distinct verification and recovery secrets are required.")

    class AccountManager(UUIDIDMixin, BaseUserManager[Account, UUID]):
        verification_token_secret = verification_secret
        reset_password_token_secret = recovery_secret

        async def create(self, user_create, safe=False, request=None) -> Account:
            if request is None:
                raise HTTPException(400, "Signup requires a supported app.")
            store = await resolve_signup_store(request)
            if store not in {"apple", "google", "microsoft"}:
                raise HTTPException(400, "Signup requires a supported app.")
            account = AccountCreateWithSource(
                email=user_create.email,
                password=user_create.password,
                signup_store=store,
            )
            return await super().create(account, safe=True, request=request)

        async def validate_password(self, password, user) -> None:
            if len(password) < 12:
                raise InvalidPasswordException(reason="Use at least 12 characters.")

        async def on_after_request_verify(self, user, token, request=None) -> None:
            await send_verification(user.email, token)

        async def on_after_forgot_password(self, user, token, request=None) -> None:
            await send_recovery(user.email, token)

    async def get_session() -> AsyncIterator[AsyncSession]:
        async with sessions() as session:
            yield session

    async def get_strategy(session: AsyncSession = Depends(get_session)):
        return AccountSessionStrategy(
            SQLAlchemyAccessTokenDatabase(session, AccountSession),
            lifetime_seconds=SESSION_LIFETIME_SECONDS,
        )

    async def get_user_manager() -> AsyncIterator[AccountManager]:
        async with sessions() as session:
            yield AccountManager(AccountDatabase(session, Account))

    auth = AuthenticationBackend(
        name="account-session",
        transport=BearerTransport(tokenUrl="/accounts/login"),
        get_strategy=get_strategy,
    )
    users = FastAPIUsers[Account, UUID](get_user_manager, [auth])
    current_account = users.current_user(active=True, verified=True)
    if expose_session_dependency is not None:
        expose_session_dependency(current_account)
    router = APIRouter(prefix="/accounts")
    auth_router = users.get_auth_router(auth, requires_verification=True)
    if password_routes:
        router.include_router(users.get_register_router(AccountRead, AccountCreate))
        router.include_router(users.get_verify_router(AccountRead))
        router.include_router(users.get_reset_password_router())
    else:
        auth_router.routes[:] = [route for route in auth_router.routes if getattr(route, "path", "") == "/logout"]
    router.include_router(auth_router)

    @router.post("/subscriber-activity")
    async def refresh_subscriber_activity(
        request: Request,
        user: Account = Depends(current_account),
        session: AsyncSession = Depends(get_session),
    ):
        if user.email != LOCAL_SUBSCRIBER_EMAIL and user.signup_store != "web":
            raise HTTPException(404)
        now = datetime.now(UTC).replace(tzinfo=None)
        token = token_digest(request.headers["authorization"].split(None, 1)[1])
        last_activity = await session.scalar(
            update(SubscriberSessionActivity)
            .where(
                SubscriberSessionActivity.token == token,
                SubscriberSessionActivity.last_activity > now - SUBSCRIBER_IDLE_LIMIT,
            )
            .values(last_activity=now)
            .returning(SubscriberSessionActivity.last_activity)
        )
        await session.commit()
        if last_activity is None:
            raise HTTPException(401)
        return {"idle_seconds": int(SUBSCRIBER_IDLE_LIMIT.total_seconds())}

    @router.get("/me", response_model=AccountRead)
    async def read_account(user: Account = Depends(current_account)):
        return user

    @router.get("/settings", response_model=SettingsRead)
    async def read_settings(
        user: Account = Depends(current_account),
        session: AsyncSession = Depends(get_session),
    ):
        settings = await session.get(AccountSettings, user.id)
        storage = await session.get(AccountStorageSettings, user.id)
        language = await session.get(AccountLanguageSettings, user.id)
        onboarding = await session.get(AccountSettingsOnboarding, user.id)
        return SettingsRead(
            onboarding_complete=onboarding is not None,
            storage_saved=storage is not None,
            language=language.language if language else "default",
            ai_mode=settings.ai_mode if settings else "builtin",
            question_history=storage.question_history if storage else "none",
            result_download=storage.result_download if storage else "downloads",
        )

    @router.put("/settings", response_model=SettingsRead)
    async def save_settings(
        settings: SettingsUpdate,
        user: Account = Depends(current_account),
        session: AsyncSession = Depends(get_session),
    ):
        await session.execute(
            insert(AccountSettings)
            .values(account_id=user.id, ai_mode=settings.ai_mode)
            .on_conflict_do_update(
                index_elements=[AccountSettings.account_id],
                set_={"ai_mode": settings.ai_mode},
            )
        )
        storage = await session.get(AccountStorageSettings, user.id)
        values = {
            "question_history": settings.question_history or (storage.question_history if storage else "none"),
            "result_download": settings.result_download or (storage.result_download if storage else "downloads"),
        }
        if settings.question_history is not None or settings.result_download is not None:
            await session.execute(
                insert(AccountStorageSettings)
                .values(account_id=user.id, **values)
                .on_conflict_do_update(
                    index_elements=[AccountStorageSettings.account_id], set_=values,
                )
            )
        saved_language = await session.get(AccountLanguageSettings, user.id)
        language = settings.language or (saved_language.language if saved_language else "default")
        if settings.language is not None:
            await session.execute(
                insert(AccountLanguageSettings).values(account_id=user.id, language=language)
                .on_conflict_do_update(
                    index_elements=[AccountLanguageSettings.account_id], set_={"language": language}
                )
            )
        if settings.finish_onboarding:
            await session.execute(
                insert(AccountSettingsOnboarding).values(account_id=user.id)
                .on_conflict_do_nothing(index_elements=[AccountSettingsOnboarding.account_id])
            )
        onboarding = await session.get(AccountSettingsOnboarding, user.id)
        await session.commit()
        return SettingsRead(
            ai_mode=settings.ai_mode, language=language,
            onboarding_complete=onboarding is not None,
            storage_saved=storage is not None or settings.question_history is not None or settings.result_download is not None,
            **values,
        )

    @router.get("/stay-connected", response_model=StayConnectedProfile)
    async def read_stay_connected(user: Account = Depends(current_account)):
        if read_profile is None:
            raise HTTPException(503, "Stay Connected is unavailable.")
        profile = await read_profile(user)
        return profile.model_copy(update={"email": user.email})

    @router.put("/stay-connected", response_model=StayConnectedProfile)
    async def update_stay_connected(
        profile: StayConnectedProfile, user: Account = Depends(current_account)
    ):
        if save_profile is None:
            raise HTTPException(503, "Stay Connected is unavailable.")
        verified_profile = profile.model_copy(update={"email": user.email})
        await save_profile(user, verified_profile)
        return verified_profile.model_copy(update={"profile_confirmed": True})

    @router.get("/sessions", response_model=list[SessionRead])
    async def list_sessions(
        user: Account = Depends(current_account),
        session: AsyncSession = Depends(get_session),
    ):
        cutoff = datetime.now(UTC) - timedelta(seconds=SESSION_LIFETIME_SECONDS)
        return (await session.scalars(
            select(AccountSession)
            .where(AccountSession.user_id == user.id, AccountSession.created_at >= cutoff)
            .order_by(AccountSession.created_at.desc())
        )).all()

    @router.delete("/sessions/{session_id}", status_code=204)
    async def revoke_session(
        session_id: UUID,
        user: Account = Depends(current_account),
        session: AsyncSession = Depends(get_session),
    ):
        await session.execute(
            delete(AccountSession).where(
                AccountSession.id == session_id, AccountSession.user_id == user.id
            )
        )
        await session.commit()
        return Response(status_code=204)

    return router
