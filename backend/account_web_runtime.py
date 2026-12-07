"""Passwordless web accounts. The mail and CRM transports are injected for testing."""
import asyncio
import os
import smtplib
import ssl
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from hmac import compare_digest, digest
from pathlib import Path
from secrets import randbelow, token_urlsafe

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import JSON, URL, event, func, select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import Mapped, mapped_column
from typing import Literal

from backend.account_database import Account, AccountBase, AccountSession, SubscriberSessionActivity, VerifiedSignupJob
from backend.account_routes import StayConnectedProfile, build_account_router, token_digest
from backend.account_signup_sync import deliver_verified_signups
from backend.platform.integrations.hubspot.hubspot_service import HubSpotService


class WebCode(AccountBase):
    __tablename__ = "bta_web_codes"

    email: Mapped[str] = mapped_column(primary_key=True)
    mode: Mapped[str]
    fingerprint: Mapped[str]
    issued_at: Mapped[datetime]
    attempts: Mapped[int]


class WebProfile(AccountBase):
    __tablename__ = "bta_web_profiles"

    account_id: Mapped[str] = mapped_column(primary_key=True)
    details: Mapped[dict] = mapped_column(JSON)


class CodeRequest(BaseModel):
    email: EmailStr
    mode: Literal["signup", "signin"]


class CodeVerification(CodeRequest):
    code: str = Field(pattern=r"^[0-9]{6}$")


def utc_now():
    return datetime.now(UTC).replace(tzinfo=None)


def smtp_sender_from_environment():
    host = os.environ["BTA_WEB_SMTP_HOST"]
    port = int(os.environ.get("BTA_WEB_SMTP_PORT", "465"))
    sender = os.environ["BTA_WEB_SMTP_FROM"]
    username = os.environ["BTA_WEB_SMTP_USERNAME"]
    password = os.environ["BTA_WEB_SMTP_PASSWORD"]

    def send(email: str, code: str):
        message = EmailMessage()
        message["From"] = sender
        message["To"] = email
        message["Subject"] = "Your BTA sign-in code"
        message.set_content(f"Your BTA code is {code}. It expires in 10 minutes.")
        with smtplib.SMTP_SSL(host, port, context=ssl.create_default_context(), timeout=10) as client:
            client.login(username, password)
            client.send_message(message)

    async def deliver(email: str, code: str):
        await asyncio.to_thread(send, email, code)

    return deliver


def mount_web_accounts(app: FastAPI, *, sessions, secret: bytes, send_code, origin: str):
    if len(secret) < 32:
        raise ValueError("Web account verification requires a strong secret.")

    def fingerprint(email: str, mode: str, code: str) -> str:
        return digest(secret, f"{email}:{mode}:{code}".encode(), "sha256").hex()

    def require_origin(request: Request):
        if request.headers.get("origin") != origin:
            raise HTTPException(403)

    async def lookup(session, email):
        return await session.scalar(select(Account).where(func.lower(Account.email) == email))

    @app.post("/accounts/web/request-code", status_code=202)
    async def request_code(body: CodeRequest, request: Request):
        require_origin(request)
        email = body.email.strip().casefold()
        now = utc_now()
        code = f"{randbelow(1_000_000):06d}"
        generic = {"message": "If this address is eligible, BTA will email a code."}
        async with sessions() as session:
            account = await lookup(session, email)
            if account is not None and (not account.is_active or account.is_superuser):
                return generic
            if body.mode == "signin" and (account is None or not account.is_verified):
                return generic
            values = {"mode": body.mode, "fingerprint": fingerprint(email, body.mode, code), "issued_at": now, "attempts": 0}
            inserted = await session.scalar(
                insert(WebCode).values(email=email, **values).on_conflict_do_update(
                    index_elements=[WebCode.email], set_=values,
                    where=WebCode.issued_at <= now - timedelta(seconds=60),
                ).returning(WebCode.email)
            )
            await session.commit()
        if inserted:
            try:
                await send_code(email, code)
            except (smtplib.SMTPException, OSError):
                # Keep recipient and code out of logs and give no account-existence signal.
                pass
        return generic

    @app.post("/accounts/web/verify-code")
    async def verify_code(body: CodeVerification, request: Request):
        require_origin(request)
        email = body.email.strip().casefold()
        now = utc_now()
        cutoff = now - timedelta(minutes=10)
        async with sessions() as session:
            code = (await session.execute(
                update(WebCode).where(
                    WebCode.email == email, WebCode.mode == body.mode,
                    WebCode.issued_at > cutoff, WebCode.fingerprint != "", WebCode.attempts < 3,
                ).values(attempts=WebCode.attempts + 1).returning(WebCode.fingerprint, WebCode.attempts)
            )).one_or_none()
            if code is None:
                previous = await session.get(WebCode, email)
                if previous is None or previous.mode != body.mode or not previous.fingerprint:
                    raise HTTPException(409, "This code is no longer valid. Request a new code.")
                if previous.issued_at <= cutoff:
                    raise HTTPException(410, "This code has expired. Request a new code.")
                raise HTTPException(429, "Too many attempts. Request a new code.")
            if not compare_digest(code.fingerprint, fingerprint(email, body.mode, body.code)):
                await session.commit()
                if code.attempts == 3:
                    raise HTTPException(429, "Too many attempts. Request a new code.")
                raise HTTPException(400, "That code did not match. Check the six digits and try again.")

            account = await lookup(session, email)
            new_account = account is None and body.mode == "signup"
            if new_account:
                account = Account(email=email, hashed_password="passwordless-account", signup_store="web",
                                  is_verified=True, is_active=True)
                session.add(account)
                await session.flush()
                session.add(VerifiedSignupJob(account_id=account.id))
            elif account is None or not account.is_active or account.is_superuser or not account.is_verified:
                raise HTTPException(409, "This code is no longer valid. Request a new code.")
            await session.execute(update(WebCode).where(WebCode.email == email).values(fingerprint=""))
            token = token_urlsafe(32)
            hashed = token_digest(token)
            session.add(AccountSession(token=hashed, user_id=account.id))
            await session.flush()
            session.add(SubscriberSessionActivity(token=hashed, last_activity=now))
            await session.commit()
        return {"access_token": token, "new_account": new_account}

    async def disabled(*_):
        raise HTTPException(404)

    async def read_profile(account):
        async with sessions() as session:
            profile = await session.get(WebProfile, str(account.id))
            return StayConnectedProfile.model_validate(profile.details) if profile else StayConnectedProfile()

    async def save_profile(account, profile):
        async with sessions() as session:
            details = profile.model_dump(exclude={"email"})
            await session.execute(insert(WebProfile).values(account_id=str(account.id), details=details)
                .on_conflict_do_update(index_elements=[WebProfile.account_id], set_={"details": details}))
            await session.commit()

    router = build_account_router(
        sessions, verification_secret=secret.hex(), recovery_secret=secret.hex()+"-unused",
        password_routes=False, send_recovery=disabled, resolve_signup_store=disabled, send_verification=disabled,
        expose_session_dependency=lambda dep: setattr(app.state, "require_reader_session", dep),
        read_profile=read_profile, save_profile=save_profile,
    )
    app.include_router(router)


def mount_configured_web_accounts(app: FastAPI):
    db = Path(os.environ["BTA_WEB_ACCOUNT_DB"])
    if not db.is_absolute() or not db.parent.is_dir() or db.is_symlink():
        raise ValueError("Web accounts require a configured persistent SQLite path.")
    sender = smtp_sender_from_environment()
    hubspot = HubSpotService()
    if not hubspot.access_token:
        raise ValueError("Web account CRM sync requires the approved HubSpot credential.")
    web_value = os.environ["BTA_WEB_HUBSPOT_SOURCE_VALUE"]
    engine = create_async_engine(URL.create("sqlite+aiosqlite", database=str(db)))
    sessions = async_sessionmaker(engine, expire_on_commit=False)

    @event.listens_for(engine.sync_engine, "connect")
    def enable_foreign_keys(connection, _record):
        connection.execute("PRAGMA foreign_keys=ON")

    async def sync_loop():
        while True:
            try:
                await deliver_verified_signups(sessions, hubspot, {"web": web_value})
            except (ValueError, KeyError):
                # Preserve pending records when the CRM configuration is incomplete.
                pass
            await asyncio.sleep(60)

    lifespan = app.router.lifespan_context

    @asynccontextmanager
    async def account_lifespan(application):
        async with lifespan(application):
            async with engine.begin() as connection:
                await connection.run_sync(AccountBase.metadata.create_all)
            worker = asyncio.create_task(sync_loop())
            try:
                yield
            finally:
                worker.cancel()
                await asyncio.gather(worker, return_exceptions=True)
                await engine.dispose()

    app.router.lifespan_context = account_lifespan
    mount_web_accounts(app, sessions=sessions, secret=os.environ["BTA_WEB_CODE_SECRET"].encode(),
                       send_code=sender, origin=os.environ["BTA_WEB_ORIGIN"])
