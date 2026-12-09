"""Passwordless web accounts. The mail and CRM transports are injected for testing."""
import asyncio
import logging
import os
import smtplib
import ssl
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from hmac import compare_digest, digest
from pathlib import Path
from secrets import randbelow, token_urlsafe
from time import monotonic

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import JSON, URL, event, func, select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import Mapped, mapped_column
from typing import Literal
from uuid import UUID

from backend.account_audit import record_account_event
from backend.account_database import Account, AccountBase, AccountSession, SubscriberSessionActivity, VerifiedSignupJob
from backend.account_routes import (
    SESSION_LIFETIME_SECONDS, SUBSCRIBER_IDLE_LIMIT, StayConnectedProfile, build_account_router, token_digest,
)
from backend.account_signup_sync import deliver_contact_updates, deliver_verified_signups, queue_contact_update
from backend.account_web_review import (
    WebRegistration, WebRegistrationNotice, queue_web_trial_reminders, record_web_decision, start_web_trial,
    suspend_expired_registrations, web_access_allowed,
)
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


REMEMBER_COOKIE = "__Host-bta-remember"


class CodeVerification(CodeRequest):
    remember_session: bool = False
    code: str = Field(pattern=r"^[0-9]{6}$")


class WebReviewDecision(BaseModel):
    account_id: UUID
    decision: Literal["approved", "denied"]
    reason: str = Field(min_length=1, max_length=1000)


def utc_now():
    return datetime.now(UTC).replace(tzinfo=None)


def mail_failure_category(error: OSError | smtplib.SMTPException) -> str:
    if isinstance(error, smtplib.SMTPAuthenticationError):
        return "authentication"
    if isinstance(error, smtplib.SMTPRecipientsRefused):
        return "recipient_rejected"
    if isinstance(error, smtplib.SMTPResponseException):
        return f"smtp_{error.smtp_code}"
    return "timeout" if isinstance(error, TimeoutError) else "transport"


def smtp_sender_from_environment(*, account_notices=False):
    host = os.environ["BTA_WEB_SMTP_HOST"]
    port = int(os.environ.get("BTA_WEB_SMTP_PORT", "465"))
    sender = os.environ["BTA_WEB_SMTP_FROM"]
    username = os.environ["BTA_WEB_SMTP_USERNAME"]
    password = os.environ["BTA_WEB_SMTP_PASSWORD"]

    def send(email: str, subject: str, text: str):
        message = EmailMessage()
        message["From"] = sender
        message["To"] = email
        message["Subject"] = subject
        message.set_content(text)
        with smtplib.SMTP_SSL(host, port, context=ssl.create_default_context(), timeout=10) as client:
            client.login(username, password)
            client.send_message(message)

    async def send_notice(email: str, subject: str, text: str):
        await asyncio.to_thread(send, email, subject, text)

    async def deliver(email: str, code: str):
        await send_notice(email, "Your BTA sign-in code", f"Your BTA code is {code}. It expires in 10 minutes.")

    if account_notices:
        return send_notice

    return deliver


def mount_web_accounts(
    app: FastAPI, *, sessions, secret: bytes, send_code, origin: str, signup_queued=None,
    reviewer_ids: frozenset[UUID] = frozenset(), signup_enabled: bool = True,
):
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
        if body.mode == "signup" and not signup_enabled:
            raise HTTPException(503, "Web signup is temporarily unavailable.")
        async with sessions() as session:
            account = await lookup(session, email)
            if account is not None and (not account.is_active or account.is_superuser):
                return generic
            if account is not None and not await web_access_allowed(session, account.id, now):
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
            except (smtplib.SMTPException, OSError) as error:
                logging.getLogger(__name__).warning("Web verification email failed: %s", mail_failure_category(error))
        return generic

    @app.post("/accounts/web/verify-code")
    async def verify_code(body: CodeVerification, request: Request, response: Response):
        require_origin(request)
        email = body.email.strip().casefold()
        now = utc_now()
        if body.mode == "signup" and not signup_enabled:
            raise HTTPException(503, "Web signup is temporarily unavailable.")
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
                record_account_event(session, account_id=account.id, now=now, action="web_registration", outcome="verified")
                record_account_event(session, account_id=account.id, now=now, action="crm_signup_sync", outcome="queued")
            elif account is None or not account.is_active or account.is_superuser or not account.is_verified:
                raise HTTPException(409, "This code is no longer valid. Request a new code.")
            if not new_account and not await web_access_allowed(session, account.id, now):
                raise HTTPException(409, "This code is no longer valid. Request a new code.")
            if account.signup_store == "web":
                await start_web_trial(session, account.id, now)
            await session.execute(update(WebCode).where(WebCode.email == email).values(fingerprint=""))
            token = token_urlsafe(32)
            hashed = token_digest(token)
            session.add(AccountSession(token=hashed, user_id=account.id))
            await session.flush()
            session.add(SubscriberSessionActivity(token=hashed, last_activity=now))
            await session.commit()
        if new_account and signup_queued is not None:
            signup_queued()
        if body.remember_session:
            response.set_cookie(
                REMEMBER_COOKIE, token, max_age=SESSION_LIFETIME_SECONDS,
                path="/", secure=True, httponly=True, samesite="strict",
            )
        else:
            response.delete_cookie(REMEMBER_COOKIE, path="/", secure=True, httponly=True, samesite="strict")
        response.headers["Cache-Control"] = "no-store"
        return {"access_token": token, "new_account": new_account}

    async def disabled(*_):
        raise HTTPException(404)

    async def read_profile(account):
        async with sessions() as session:
            profile = await session.get(WebProfile, str(account.id))
            return StayConnectedProfile.model_validate({**profile.details, "profile_confirmed": True}) if profile else StayConnectedProfile()

    async def save_profile(account, profile):
        async with sessions() as session:
            details = profile.model_dump(exclude={"email", "profile_confirmed"})
            await session.execute(insert(WebProfile).values(account_id=str(account.id), details=details)
                .on_conflict_do_update(index_elements=[WebProfile.account_id], set_={"details": details}))
            names = {
                field: value.strip() for field, value in (("firstname", profile.firstName), ("lastname", profile.lastName))
                if value.strip()
            }
            if names:
                await queue_contact_update(session, account.id, "profile", names)
            await session.commit()
        if names and signup_queued is not None:
            signup_queued()

    router = build_account_router(
        sessions, verification_secret=secret.hex(), recovery_secret=secret.hex()+"-unused",
        password_routes=False, send_recovery=disabled, resolve_signup_store=disabled, send_verification=disabled,
        expose_session_dependency=lambda dep: setattr(app.state, "require_reader_session", dep),
        read_profile=read_profile, save_profile=save_profile,
    )
    app.include_router(router)
    require_account = app.state.require_reader_session

    async def require_reviewer(account: Account = Depends(require_account)):
        if account.id not in reviewer_ids:
            raise HTTPException(403, "Registration review requires an authorized Admin.")
        return account

    @app.get("/accounts/web/reviews")
    async def pending_reviews(response: Response, reviewer: Account = Depends(require_reviewer)):
        async with sessions() as session:
            rows = (await session.execute(
                select(WebRegistration, Account.email)
                .join(Account, Account.id == WebRegistration.account_id)
                .where(WebRegistration.decision == "pending", WebRegistration.ends_at > utc_now())
                .order_by(WebRegistration.ends_at)
                .limit(100)
            )).all()
        response.headers["Cache-Control"] = "no-store"
        return [{
            "account_id": str(registration.account_id), "email": email,
            "ends_at": registration.ends_at.replace(tzinfo=UTC),
        } for registration, email in rows]

    @app.post("/accounts/web/reviews")
    async def decide_review(body: WebReviewDecision, request: Request, reviewer: Account = Depends(require_reviewer)):
        require_origin(request)
        if not body.reason.strip():
            raise HTTPException(422, "Enter a reason for the decision.")
        async with sessions.begin() as session:
            updated = await record_web_decision(
                session, account_id=body.account_id, reviewer=reviewer, reviewer_ids=reviewer_ids,
                decision=body.decision, reason=body.reason, now=utc_now(),
            )
            if not updated:
                raise HTTPException(409, "This registration is no longer awaiting a decision.")
        if signup_queued is not None:
            signup_queued()
        return {"decision": body.decision}

    @app.middleware("http")
    async def remembered_session_transport(request: Request, call_next):
        if request.url.path == "/accounts/web/restore-session" and request.method == "POST":
            token = request.cookies.get(REMEMBER_COOKIE, "")
            request.scope["headers"] = [
                (name, value) for name, value in request.scope["headers"] if name.lower() != b"authorization"
            ]
            if len(token) == 43 and token.isascii() and all(c.isalnum() or c in "-_" for c in token):
                request.scope["headers"].append((b"authorization", f"Bearer {token}".encode()))
        response = await call_next(request)
        if (
            request.url.path == "/accounts/logout" and (response.status_code < 300 or response.status_code == 401)
        ) or (request.url.path == "/accounts/web/restore-session" and response.status_code == 401):
            response.delete_cookie(REMEMBER_COOKIE, path="/", secure=True, httponly=True, samesite="strict")
        return response

    @app.post("/accounts/web/restore-session")
    async def restore_session(request: Request, response: Response, account: Account = Depends(require_account)):
        require_origin(request)
        token = request.cookies[REMEMBER_COOKIE]
        hashed = token_digest(token)
        async with sessions() as session:
            activity = await session.get(SubscriberSessionActivity, hashed)
            entry = await session.get(AccountSession, hashed)
            if activity is None or entry is None:
                raise HTTPException(401)
            idle_end = activity.last_activity + SUBSCRIBER_IDLE_LIMIT
            absolute_end = entry.created_at.replace(tzinfo=None) + timedelta(seconds=SESSION_LIFETIME_SECONDS)
            remaining = int((min(idle_end, absolute_end) - utc_now()).total_seconds())
            if remaining <= 0:
                raise HTTPException(401)
        response.headers["Cache-Control"] = "no-store"
        return {
            "access_token": token, "account_id": str(account.id), "email": account.email,
            "signup_store": account.signup_store, "remaining_seconds": remaining,
        }


async def deliver_web_registration_notices(sessions, send_notice, review_inbox: str, now: datetime) -> None:
    async with sessions() as session:
        pending = (await session.execute(
            select(WebRegistrationNotice, WebRegistration, Account.email)
            .join(WebRegistration, WebRegistration.account_id == WebRegistrationNotice.account_id)
            .join(Account, Account.id == WebRegistration.account_id)
            .where(WebRegistrationNotice.sent_at.is_(None), WebRegistrationNotice.discarded_at.is_(None))
            .order_by(WebRegistrationNotice.queued_at)
            .limit(50)
        )).all()
        for notice, registration, email in pending:
            cutoff = registration.ends_at.strftime("%Y-%m-%d at %H:%M UTC")
            if notice.kind == "admin_review":
                destination, subject = review_inbox, "BTA web registration needs review"
                review_url = os.environ["BTA_WEB_ORIGIN"].rstrip("/") + "/admin/reviews"
                body = f"Review BTA account {registration.account_id} before its trial ends on {cutoff}.\n{review_url}"
            elif notice.kind == "trial_reminder":
                if registration.decision != "pending" or registration.ends_at <= now:
                    notice.discarded_at = now
                    await session.commit()
                    continue
                destination, subject = email, "Your BTA web trial is ending"
                body = f"Your web registration is still under review. Unless approved, access ends on {cutoff}."
            else:
                destination, subject = email, "Your BTA web registration decision"
                if registration.decision == "approved":
                    body = "Your web registration was approved. Continue using your existing BTA account."
                else:
                    body = (
                        f"Your web registration was not approved. Your trial access ends on {cutoff}. "
                        "After that, open your device's app store, search for Bible Therapy Assistant, "
                        "and follow the registration instructions."
                    )
            try:
                await send_notice(destination, subject, body)
            except (smtplib.SMTPException, OSError) as error:
                category = mail_failure_category(error)
                logging.getLogger(__name__).warning("Web registration notice delivery failed: %s", category)
                record_account_event(session, account_id=registration.account_id, now=utc_now(),
                                     action=notice.kind, outcome="failed", category=category)
                await session.commit()
                continue
            notice.sent_at = utc_now()
            record_account_event(session, account_id=registration.account_id, now=notice.sent_at,
                                 action=notice.kind, outcome="sent")
            await session.commit()


def mount_configured_web_accounts(app: FastAPI):
    db = Path(os.environ["BTA_WEB_ACCOUNT_DB"])
    if not db.is_absolute() or not db.parent.is_dir() or db.is_symlink():
        raise ValueError("Web accounts require a configured persistent SQLite path.")
    production = os.getenv("FLY_APP_NAME") == "biblesearchsite"
    if os.getenv("BTA_WEB_REQUIRE_VOLUME", "1" if production else "0") == "1" and not db.parent.is_mount():
        raise ValueError("Web accounts require a mounted Fly volume.")
    default_enabled = "0" if production else "1"
    signup_enabled = os.getenv("BTA_WEB_SIGNUP_ENABLED", default_enabled) == "1"
    delivery_enabled = os.getenv("BTA_WEB_OUTBOX_DELIVERY_ENABLED", default_enabled) == "1"
    sender = smtp_sender_from_environment()
    notice_sender = smtp_sender_from_environment(account_notices=True)
    review_inbox = os.environ.get("BTA_WEB_REVIEW_INBOX", "info@bibleta.com")
    reviewer_ids = frozenset(
        UUID(value.strip()) for value in os.environ.get("BTA_WEB_REVIEWER_IDS", "").split(",") if value.strip()
    )
    hubspot = HubSpotService()
    if not hubspot.access_token:
        raise ValueError("Web account CRM sync requires the approved HubSpot credential.")
    web_value = os.environ["BTA_WEB_HUBSPOT_SOURCE_VALUE"]
    engine = create_async_engine(URL.create("sqlite+aiosqlite", database=str(db)))
    sessions = async_sessionmaker(engine, expire_on_commit=False)

    @event.listens_for(engine.sync_engine, "connect")
    def enable_foreign_keys(connection, _record):
        connection.execute("PRAGMA foreign_keys=ON")

    signup_ready = asyncio.Event()
    logger = logging.getLogger(__name__)

    last_worker_pass: float | None = None

    @app.get("/health/accounts", include_in_schema=False)
    async def account_health(response: Response):
        response.headers["Cache-Control"] = "no-store"
        if last_worker_pass is None or monotonic() - last_worker_pass > 180:
            return Response(status_code=503, headers={"Cache-Control": "no-store"})
        return {"status": "ok"}

    async def sync_loop():
        nonlocal last_worker_pass
        while True:
            signup_ready.clear()
            try:
                async with sessions.begin() as session:
                    now = utc_now()
                    await suspend_expired_registrations(session, now)
                    await queue_web_trial_reminders(session, now)
                if delivery_enabled:
                    await deliver_verified_signups(sessions, hubspot, {"web": web_value})
                    await deliver_contact_updates(sessions, hubspot)
                    await deliver_web_registration_notices(sessions, notice_sender, review_inbox, now)
                last_worker_pass = monotonic()
            except SQLAlchemyError:
                logger.warning("Verified signup sync pass failed: database error")
            try:
                await asyncio.wait_for(signup_ready.wait(), timeout=60)
            except TimeoutError:
                pass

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
    mount_web_accounts(
        app, sessions=sessions, secret=os.environ["BTA_WEB_CODE_SECRET"].encode(),
        send_code=sender, origin=os.environ["BTA_WEB_ORIGIN"], signup_queued=signup_ready.set,
        reviewer_ids=reviewer_ids, signup_enabled=signup_enabled,
    )
