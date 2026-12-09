"""SQLite persistence for account verification and the CRM outbox."""

from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from fastapi_users.db import SQLAlchemyBaseUserTableUUID, SQLAlchemyUserDatabase
from fastapi_users_db_sqlalchemy.access_token import SQLAlchemyBaseAccessTokenTable
from sqlalchemy import JSON, ForeignKey, String, delete
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class AccountBase(DeclarativeBase):
    pass


class Account(SQLAlchemyBaseUserTableUUID, AccountBase):
    __tablename__ = "bta_accounts"

    signup_store: Mapped[str] = mapped_column(String(32))


class AccountSession(SQLAlchemyBaseAccessTokenTable[UUID], AccountBase):
    __tablename__ = "bta_account_sessions"

    id: Mapped[UUID] = mapped_column(default=uuid4, unique=True)
    token: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("bta_accounts.id", ondelete="CASCADE"), index=True
    )


class LocalSubscriberCode(AccountBase):
    __tablename__ = "bta_local_subscriber_codes"

    email: Mapped[str] = mapped_column(String(254), primary_key=True)
    code_digest: Mapped[str] = mapped_column(String(64))
    issued_at: Mapped[datetime]
    attempts: Mapped[int]


class SubscriberSessionActivity(AccountBase):
    __tablename__ = "bta_subscriber_session_activity"

    token: Mapped[str] = mapped_column(ForeignKey("bta_account_sessions.token", ondelete="CASCADE"), primary_key=True)
    last_activity: Mapped[datetime]


class AccountSettings(AccountBase):
    __tablename__ = "bta_account_settings"

    account_id: Mapped[UUID] = mapped_column(
        ForeignKey("bta_accounts.id", ondelete="CASCADE"), primary_key=True
    )
    ai_mode: Mapped[str] = mapped_column(String(16))


class AccountStorageSettings(AccountBase):
    __tablename__ = "bta_account_storage_settings"

    account_id: Mapped[UUID] = mapped_column(
        ForeignKey("bta_accounts.id", ondelete="CASCADE"), primary_key=True
    )
    question_history: Mapped[str] = mapped_column(String(16))
    result_download: Mapped[str] = mapped_column(String(16))


class AccountLanguageSettings(AccountBase):
    __tablename__ = "bta_account_language_settings"

    account_id: Mapped[UUID] = mapped_column(
        ForeignKey("bta_accounts.id", ondelete="CASCADE"), primary_key=True
    )
    language: Mapped[str] = mapped_column(String(16))


class AccountSettingsOnboarding(AccountBase):
    __tablename__ = "bta_account_settings_onboarding"

    account_id: Mapped[UUID] = mapped_column(
        ForeignKey("bta_accounts.id", ondelete="CASCADE"), primary_key=True
    )


class VerifiedSignupJob(AccountBase):
    __tablename__ = "bta_verified_signup_outbox"

    account_id: Mapped[UUID] = mapped_column(
        ForeignKey("bta_accounts.id", ondelete="CASCADE"), primary_key=True
    )

    last_attempt_at: Mapped[datetime | None]
    delivered_at: Mapped[datetime | None]


class ContactUpdateJob(AccountBase):
    __tablename__ = "bta_contact_update_outbox"

    account_id: Mapped[UUID] = mapped_column(
        ForeignKey("bta_accounts.id", ondelete="CASCADE"), primary_key=True
    )
    kind: Mapped[str] = mapped_column(String(16), primary_key=True)
    revision: Mapped[UUID]
    properties: Mapped[dict[str, str]] = mapped_column(JSON)
    last_attempt_at: Mapped[datetime | None]


class AccountDatabase(SQLAlchemyUserDatabase[Account, UUID]):
    async def update(self, user: Account, update_dict: dict[str, Any]) -> Account:
        newly_verified = update_dict.get("is_verified") is True and not user.is_verified
        password_changed = "hashed_password" in update_dict
        if not newly_verified and not password_changed:
            return await super().update(user, update_dict)

        try:
            for field, value in update_dict.items():
                setattr(user, field, value)
            await self.session.flush()
            if newly_verified:
                await self.session.execute(
                    insert(VerifiedSignupJob)
                    .values(account_id=user.id)
                    .on_conflict_do_nothing(index_elements=[VerifiedSignupJob.account_id])
                )
            if password_changed:
                await self.session.execute(
                    delete(AccountSession).where(AccountSession.user_id == user.id)
                )
            await self.session.commit()
        except Exception:
            await self.session.rollback()
            raise

        await self.session.refresh(user)
        return user
