"""Structured account events for authorized support and aggregate reporting."""
from datetime import datetime
from uuid import UUID

from sqlalchemy import String
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from backend.account_database import AccountBase


class AccountAuditEvent(AccountBase):
    __tablename__ = "bta_account_audit_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[UUID] = mapped_column(index=True)
    occurred_at: Mapped[datetime] = mapped_column(index=True)
    action: Mapped[str] = mapped_column(String(40))
    outcome: Mapped[str] = mapped_column(String(24))
    actor_id: Mapped[UUID | None]
    category: Mapped[str | None] = mapped_column(String(64))


def record_account_event(
    session: AsyncSession, *, account_id: UUID, now: datetime, action: str, outcome: str,
    actor_id: UUID | None = None, category: str | None = None,
) -> None:
    session.add(AccountAuditEvent(
        account_id=account_id, occurred_at=now, action=action, outcome=outcome,
        actor_id=actor_id, category=category,
    ))
