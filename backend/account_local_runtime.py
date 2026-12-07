"""Synthetic account fixtures for local and protected Stage validation."""

import os
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from hmac import compare_digest, digest
from secrets import randbelow
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from sqlalchemy import URL, event, select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.account_database import Account, AccountBase, AccountSession, LocalSubscriberCode, SubscriberSessionActivity
from fastapi_users_db_sqlalchemy.access_token import SQLAlchemyAccessTokenDatabase
from backend.bta_help import build_help_router
from backend.account_routes import AccountSessionStrategy, LOCAL_SUBSCRIBER_EMAIL, SESSION_LIFETIME_SECONDS, StayConnectedProfile, build_account_router, token_digest


MAX_CODE_ATTEMPTS = 3
STAGE_ACCOUNT_ORIGIN = "https://bta-stage.vercel.app"
STAGE_ACCOUNT_ROUTES = {
    "/accounts/local-demo-session": {"POST"},
    "/accounts/local-subscriber-code": {"POST"},
    "/accounts/local-subscriber-verify": {"POST"},
    "/accounts/me": {"GET"},
    "/accounts/settings": {"GET", "PUT"},
    "/accounts/stay-connected": {"GET", "PUT"},
    "/accounts/logout": {"POST"},
    "/accounts/subscriber-activity": {"POST"},
    "/help/topics": {"GET"},
    "/help/how-to": {"POST"},
    "/help/gaps": {"POST"},
}


STAGE_WEB_ROUTES = {
    path: methods for path, methods in STAGE_ACCOUNT_ROUTES.items()
    if not path.startswith(("/accounts/local-", "/help/"))
}
STAGE_WEB_ROUTES.update({
    "/accounts/web/request-code": {"POST"},
    "/accounts/web/verify-code": {"POST"},
    "/accounts/web/restore-session": {"POST"},
    "/accounts/web/reviews": {"GET", "POST"},
    "/api/query": {"POST"},
    "/api/results/stream": {"POST"},
    "/api/scripture/options": {"GET"},
})


def mount_stage_web_gateway(app: FastAPI) -> None:
    from starlette.responses import Response

    gateway_token = os.environ["BTA_STAGE_ACCOUNT_GATEWAY_TOKEN"].encode()
    if len(gateway_token) < 32:
        raise ValueError("Stage account gateway token is missing or too short.")

    @app.middleware("http")
    async def accept_stage_reader_session(request: Request, call_next):
        path = request.url.path
        if path not in STAGE_WEB_ROUTES:
            return await call_next(request)
        gateway = request.headers.getlist("x-bta-stage-account-gateway")
        if (
            len(gateway) != 1 or not compare_digest(gateway[0].encode(), gateway_token)
            or request.method not in STAGE_WEB_ROUTES[path] or request.url.query
        ):
            return Response(status_code=404)
        sessions = request.headers.getlist("x-bta-stage-account-session")
        request.scope["headers"] = [
            (name, value) for name, value in request.scope["headers"]
            if name.lower() != b"authorization"
        ]
        if len(sessions) == 1:
            request.scope["headers"].append((b"authorization", sessions[0].encode()))
        return await call_next(request)


def mount_stage_account_fixture(app: FastAPI) -> None:
    if (
        os.environ.get("FLY_APP_NAME") != "bta-stage"
        or os.environ.get("BTA_STAGE_FIXTURE_ENABLED") != "1"
        or os.environ.get("BTA_STAGE_PROVIDER_ENABLED") != "0"
    ):
        raise ValueError("Stage account fixture requires the provider-free bta-stage runtime.")
    gateway_token = os.environ["BTA_STAGE_ACCOUNT_GATEWAY_TOKEN"].encode()
    if len(gateway_token) < 32:
        raise ValueError("Stage account gateway token is missing or too short.")
    @app.middleware("http")
    async def restore_account_session(request: Request, call_next):
        if request.url.path in STAGE_ACCOUNT_ROUTES:
            headers = request.headers.getlist("x-bta-stage-account-gateway")
            session_tokens = request.headers.getlist("x-bta-stage-account-session")
            request.scope["headers"] = [
                (name, value) for name, value in request.scope["headers"]
                if name.lower() != b"authorization"
            ]
            if (
                len(headers) == 1
                and compare_digest(headers[0].encode(), gateway_token)
                and len(session_tokens) == 1
            ):
                request.scope["headers"].append((b"authorization", session_tokens[0].encode()))
        return await call_next(request)

    scratch = Path("/tmp/bta-stage-accounts")
    scratch.mkdir(mode=0o700, exist_ok=True)
    if scratch.is_symlink():
        raise ValueError("Stage account fixture requires a dedicated local SQLite directory.")
    _mount_account_fixture(
        app,
        database=scratch / "synthetic.sqlite",
        preview_enabled=True,
        origin=STAGE_ACCOUNT_ORIGIN,
        env_prefix="BTA_STAGE_ACCOUNT",
        gateway_token=gateway_token,
    )


def mount_local_account_fixture(app: FastAPI) -> None:
    worktree = Path(__file__).resolve().parent.parent
    database = Path(os.environ["BTA_LOCAL_ACCOUNT_DB"]).resolve()
    scratch = (worktree / ".git-local-tmp").resolve()
    if scratch != worktree / ".git-local-tmp" or not database.is_relative_to(scratch):
        raise ValueError("Local account database must be in the worktree scratch directory.")
    _mount_account_fixture(
        app,
        database=database,
        preview_enabled=os.getenv("BTA_LOCAL_PROFILE_PREVIEW") == "1",
        origin="http://127.0.0.1:18762",
        env_prefix="BTA_LOCAL_ACCOUNT",
    )


def _mount_account_fixture(
    app: FastAPI,
    *,
    database: Path,
    preview_enabled: bool,
    origin: str,
    env_prefix: str,
    gateway_token: bytes | None = None,
) -> None:
    store = os.environ[f"{env_prefix}_STORE"]
    if store not in {"apple", "google", "microsoft"}:
        raise ValueError("Unsupported fixture signup store.")

    engine = create_async_engine(URL.create("sqlite+aiosqlite", database=str(database)))

    @event.listens_for(engine.sync_engine, "connect")
    def enable_foreign_keys(connection, _record) -> None:
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    sessions = async_sessionmaker(engine, expire_on_commit=False)
    preview_email = "profile-demo@example.com"
    subscriber_preview_email = LOCAL_SUBSCRIBER_EMAIL

    original_lifespan = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        async with original_lifespan(application):
            try:
                async with engine.begin() as connection:
                    await connection.run_sync(AccountBase.metadata.create_all)
                if preview_enabled:
                    async with sessions() as session:
                        for fixture_email in (preview_email, subscriber_preview_email):
                            await session.execute(
                                insert(Account)
                                .values(
                                    email=fixture_email,
                                    hashed_password="local-demo-no-password",
                                    signup_store=store,
                                    is_verified=True,
                                )
                                .on_conflict_do_nothing(index_elements=[Account.email])
                            )
                        await session.commit()
                yield
            finally:
                await engine.dispose()

    app.router.lifespan_context = lifespan

    async def require_fixture_access(request: Request) -> None:
        if gateway_token is not None:
            headers = request.headers.getlist("x-bta-stage-account-gateway")
            if (
                len(headers) != 1
                or not compare_digest(headers[0].encode(), gateway_token)
                or request.method not in STAGE_ACCOUNT_ROUTES.get(request.url.path, ())
                or request.url.query
            ):
                raise HTTPException(404)
            return
        if not request.client or request.client.host not in {"127.0.0.1", "::1"}:
            raise HTTPException(404)
        if preview_enabled and request.url.path in {
            "/accounts/register", "/accounts/login", "/accounts/request-verify-token",
            "/accounts/verify", "/accounts/forgot-password", "/accounts/reset-password",
        }:
            raise HTTPException(404)

    if preview_enabled:
        secret = os.environ[f"{env_prefix}_VERIFICATION_SECRET"].encode()

        class CodeRequest(BaseModel):
            email: str = Field(max_length=254)

        class CodeVerification(CodeRequest):
            code: str = Field(pattern=r"^[0-9]{6}$")

        def require_preview_origin(request: Request) -> None:
            if request.headers.get("origin") != origin:
                raise HTTPException(404)

        def sign_code(code: str) -> str:
            return digest(secret, f"{subscriber_preview_email}:{code}".encode(), "sha256").hex()

        async def issue_fixture_session(email: str) -> dict[str, str]:
            async with sessions() as session:
                account = await session.scalar(select(Account).where(Account.email == email))
                if account is None or not account.is_verified or not account.is_active:
                    raise HTTPException(503, "Demo account unavailable.")
                strategy = AccountSessionStrategy(
                    SQLAlchemyAccessTokenDatabase(session, AccountSession),
                    lifetime_seconds=SESSION_LIFETIME_SECONDS,
                )
                token = await strategy.write_token(account)
                if email == subscriber_preview_email:
                    session.add(SubscriberSessionActivity(
                        token=token_digest(token), last_activity=datetime.now(UTC).replace(tzinfo=None),
                    ))
                    await session.commit()
                return {"access_token": token}

        @app.post("/accounts/local-demo-session", dependencies=[Depends(require_fixture_access), Depends(require_preview_origin)])
        async def local_demo_session() -> dict[str, str]:
            return await issue_fixture_session(preview_email)

        @app.post("/accounts/local-subscriber-code", dependencies=[Depends(require_fixture_access), Depends(require_preview_origin)])
        async def request_subscriber_code(body: CodeRequest) -> dict[str, str]:
            if body.email.strip().lower() != subscriber_preview_email:
                raise HTTPException(400, "Use the synthetic preview email.")
            now = datetime.now(UTC).replace(tzinfo=None)
            code = f"{randbelow(1_000_000):06d}"
            values = {"code_digest": sign_code(code), "issued_at": now, "attempts": 0}
            async with sessions() as session:
                issued = await session.scalar(
                    insert(LocalSubscriberCode).values(email=subscriber_preview_email, **values)
                    .on_conflict_do_update(
                        index_elements=[LocalSubscriberCode.email],
                        set_=values,
                        where=LocalSubscriberCode.issued_at <= now - timedelta(seconds=15),
                    ).returning(LocalSubscriberCode.email)
                )
                await session.commit()
            if issued is None:
                raise HTTPException(429, "Wait 15 seconds before asking for another code.")
            return {"preview_code": code}

        @app.post("/accounts/local-subscriber-verify", dependencies=[Depends(require_fixture_access), Depends(require_preview_origin)])
        async def verify_subscriber_code(body: CodeVerification) -> dict[str, str]:
            if body.email.strip().lower() != subscriber_preview_email:
                raise HTTPException(400, "Invalid or expired code.")
            cutoff = datetime.now(UTC).replace(tzinfo=None) - timedelta(minutes=10)
            async with sessions() as session:
                challenge = (await session.execute(
                    update(LocalSubscriberCode)
                    .where(
                        LocalSubscriberCode.email == subscriber_preview_email,
                        LocalSubscriberCode.issued_at > cutoff,
                        LocalSubscriberCode.code_digest != "",
                        LocalSubscriberCode.attempts < MAX_CODE_ATTEMPTS,
                    )
                    .values(attempts=LocalSubscriberCode.attempts + 1)
                    .returning(LocalSubscriberCode.code_digest, LocalSubscriberCode.attempts)
                )).one_or_none()
                if challenge is None:
                    existing = await session.get(LocalSubscriberCode, subscriber_preview_email)
                    if existing is None or not existing.code_digest:
                        raise HTTPException(409, "This code is no longer valid. Request a new code.")
                    if existing.issued_at <= cutoff:
                        raise HTTPException(410, "This code has expired. Request a new code.")
                    raise HTTPException(429, "Too many attempts. Request a new code.")

                accepted = compare_digest(challenge.code_digest, sign_code(body.code))
                if accepted:
                    await session.execute(
                        update(LocalSubscriberCode).where(LocalSubscriberCode.email == subscriber_preview_email)
                        .values(code_digest="")
                    )
                await session.commit()

            if not accepted:
                if challenge.attempts == MAX_CODE_ATTEMPTS:
                    raise HTTPException(429, "Too many attempts. Request a new code.")
                raise HTTPException(400, "That code did not match. Check the six digits and try again.")
            return await issue_fixture_session(subscriber_preview_email)

    app.include_router(build_help_router(sessions), dependencies=[Depends(require_fixture_access)])

    async def resolve_store(_request: Request) -> str:
        return store

    async def send_verification(email: str, token: str) -> None:
        sink = getattr(app.state, "local_verification_sink", None)
        if sink is None:
            raise HTTPException(503, "Local verification fixture is not configured.")
        await sink(email, token)

    async def send_recovery(email: str, token: str) -> None:
        sink = getattr(app.state, "local_recovery_sink", None)
        if sink is None:
            raise HTTPException(503, "Local recovery fixture is not configured.")
        await sink(email, token)

    profiles = {}

    async def read_profile(account: Account) -> StayConnectedProfile:
        if account.id in profiles:
            return profiles[account.id]
        if preview_enabled and account.email in {preview_email, subscriber_preview_email}:
            return StayConnectedProfile(firstName="Demo", lastName="Reader", contactType="Individual")
        return StayConnectedProfile()

    async def save_profile(account: Account, profile: StayConnectedProfile) -> None:
        profiles[account.id] = profile

    app.include_router(build_account_router(
        sessions,
        verification_secret=os.environ[f"{env_prefix}_VERIFICATION_SECRET"],
        recovery_secret=os.environ[f"{env_prefix}_RECOVERY_SECRET"],
        send_recovery=send_recovery,
        resolve_signup_store=resolve_store,
        send_verification=send_verification,
        expose_session_dependency=lambda dependency: setattr(app.state, "require_reader_session", dependency),
        read_profile=read_profile,
        save_profile=save_profile,
    ), dependencies=[Depends(require_fixture_access)])
