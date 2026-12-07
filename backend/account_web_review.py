"""Persist web registration reviews and enforce their access cutoff."""
from datetime import datetime, timedelta
from typing import Literal
from uuid import UUID

from sqlalchemy import ForeignKey, String, Text, delete, select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from backend.account_audit import record_account_event
from backend.account_signup_sync import queue_contact_update
from backend.account_database import Account, AccountBase, AccountSession


class WebRegistration(AccountBase):
    __tablename__ = "bta_web_registrations"

    account_id: Mapped[UUID] = mapped_column(ForeignKey("bta_accounts.id", ondelete="CASCADE"), primary_key=True)
    starts_at: Mapped[datetime]
    ends_at: Mapped[datetime] = mapped_column(index=True)
    decision: Mapped[str] = mapped_column(String(8), default="pending")
    reason: Mapped[str | None] = mapped_column(Text)
    reviewer_id: Mapped[UUID | None]
    decided_at: Mapped[datetime | None]
    suspended_at: Mapped[datetime | None]


class WebRegistrationNotice(AccountBase):
    __tablename__ = "bta_web_registration_notices"

    account_id: Mapped[UUID] = mapped_column(
        ForeignKey("bta_web_registrations.account_id", ondelete="CASCADE"), primary_key=True,
    )
    kind: Mapped[str] = mapped_column(String(24), primary_key=True)
    queued_at: Mapped[datetime]
    sent_at: Mapped[datetime | None]
    discarded_at: Mapped[datetime | None]


def queue_web_registration(session: AsyncSession, account_id: UUID, now: datetime) -> None:
    session.add(WebRegistration(account_id=account_id, starts_at=now, ends_at=now + timedelta(days=7)))
    session.add(WebRegistrationNotice(account_id=account_id, kind="admin_review", queued_at=now))
    record_account_event(session, account_id=account_id, now=now, action="web_registration", outcome="verified")
    record_account_event(session, account_id=account_id, now=now, action="web_trial", outcome="started")
    record_account_event(session, account_id=account_id, now=now, action="admin_review", outcome="queued")
    record_account_event(session, account_id=account_id, now=now, action="crm_signup_sync", outcome="queued")


async def record_web_decision(
    session: AsyncSession, *, account_id: UUID, reviewer: Account,
    decision: Literal["approved", "denied"], reason: str, now: datetime, reviewer_ids: frozenset[UUID] = frozenset(),
) -> bool:
    if not (
        reviewer.is_active and reviewer.is_verified and (reviewer.is_superuser or reviewer.id in reviewer_ids)
    ):
        raise PermissionError("An active, verified Admin is required.")
    reason = reason.strip()
    if decision not in ("approved", "denied") or not 1 <= len(reason) <= 1000:
        raise ValueError("A valid decision and a reason of up to 1,000 characters are required.")
    updated = await session.scalar(
        update(WebRegistration)
        .where(
            WebRegistration.account_id == account_id, WebRegistration.decision == "pending",
            WebRegistration.ends_at > now, WebRegistration.suspended_at.is_(None),
        )
        .values(decision=decision, reason=reason, reviewer_id=reviewer.id, decided_at=now)
        .returning(WebRegistration.account_id)
    )
    if updated is None:
        return False
    session.add(WebRegistrationNotice(account_id=account_id, kind="decision", queued_at=now))
    if decision == "approved":
        await queue_contact_update(session, account_id, "status", {"bta_account_status": "Active"})
    record_account_event(
        session, account_id=account_id, now=now, action="admin_decision",
        outcome=decision, actor_id=reviewer.id,
    )
    return True


async def web_access_allowed(session: AsyncSession, account_id: UUID, now: datetime) -> bool:
    registration = await session.get(WebRegistration, account_id)
    if registration is None:
        # Existing accounts have no trial row. Do not choose their cutoff retroactively.
        return True
    return registration.decision == "approved" or registration.ends_at > now


async def suspend_expired_registrations(session: AsyncSession, now: datetime) -> None:
    expired = (
        select(WebRegistration.account_id)
        .where(
            WebRegistration.ends_at <= now,
            WebRegistration.decision.in_(("pending", "denied")),
            WebRegistration.suspended_at.is_(None),
        )
    )
    account_ids = (await session.scalars(expired)).all()
    if account_ids:
        await session.execute(delete(AccountSession).where(AccountSession.user_id.in_(account_ids)))
        for account_id in account_ids:
            await queue_contact_update(session, account_id, "status", {"bta_account_status": "Suspended"})
            record_account_event(session, account_id=account_id, now=now, action="web_access", outcome="suspended")
            record_account_event(session, account_id=account_id, now=now, action="account_sessions", outcome="revoked")
        await session.execute(
            update(WebRegistration).where(WebRegistration.account_id.in_(account_ids)).values(suspended_at=now)
        )


async def queue_web_trial_reminders(session: AsyncSession, now: datetime) -> None:
    due = select(WebRegistration.account_id).where(
        WebRegistration.decision == "pending",
        WebRegistration.ends_at > now,
        WebRegistration.ends_at <= now + timedelta(hours=72),
    )
    for account_id in (await session.scalars(due)).all():
        queued = await session.scalar(
            insert(WebRegistrationNotice).values(
                account_id=account_id, kind="trial_reminder", queued_at=now,
            ).on_conflict_do_nothing(
                index_elements=[WebRegistrationNotice.account_id, WebRegistrationNotice.kind],
            ).returning(WebRegistrationNotice.account_id),
        )
        if queued is not None:
            record_account_event(session, account_id=account_id, now=now, action="trial_reminder", outcome="queued")
