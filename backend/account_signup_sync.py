"""Deliver pending verified-signup updates from a single scheduled worker."""

import asyncio
import logging
from collections.abc import Mapping
from datetime import UTC, datetime
from uuid import UUID, uuid4

from requests import RequestException
from sqlalchemy import delete, select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.account_audit import record_account_event
from backend.account_database import Account, ContactUpdateJob, VerifiedSignupJob
from backend.platform.integrations.hubspot.hubspot_service import HubSpotService


logger = logging.getLogger(__name__)


async def deliver_verified_signups(
    sessions: async_sessionmaker[AsyncSession],
    hubspot: HubSpotService,
    signup_store_values: Mapping[str, str],
) -> int:
    """Run one delivery pass and return the number of updates confirmed."""
    async with sessions() as session:
        pending_ids = (
            await session.scalars(
                select(VerifiedSignupJob.account_id)
                .join(Account, Account.id == VerifiedSignupJob.account_id)
                .where(VerifiedSignupJob.delivered_at.is_(None), Account.signup_store.in_(tuple(signup_store_values)))
                .order_by(VerifiedSignupJob.last_attempt_at, VerifiedSignupJob.account_id)
                .limit(50)
            )
        ).all()

    delivered = 0
    for account_id in pending_ids:
        async with sessions() as session:
            job = await session.get(VerifiedSignupJob, account_id)
            account = await session.get(Account, account_id)
            if not job or job.delivered_at or not account or not account.is_verified:
                continue

            outcome = "retried" if job.last_attempt_at else "attempted"
            job.last_attempt_at = datetime.now(UTC)
            record_account_event(
                session, account_id=account_id, now=job.last_attempt_at, action="crm_signup_sync", outcome=outcome,
            )
            email = account.email
            store_value = signup_store_values[account.signup_store]
            await session.commit()

            try:
                await asyncio.to_thread(
                    hubspot.link_verified_account,
                    email=email,
                    account_id=str(account_id),
                    signup_store_value=store_value,
                )
            except RequestException as error:
                status = error.response.status_code if error.response is not None else None
                category = f"http_{status}" if status is not None else "transport"
                logger.warning("Verified signup CRM delivery failed: %s", category)
                record_account_event(session, account_id=account_id, now=datetime.now(UTC),
                                     action="crm_signup_sync", outcome="failed", category=category)
                await session.commit()
                continue
            except (ValueError, KeyError):
                logger.warning("Verified signup CRM delivery failed: invalid configuration or record")
                record_account_event(session, account_id=account_id, now=datetime.now(UTC),
                                     action="crm_signup_sync", outcome="failed", category="configuration_or_record")
                await session.commit()
                continue

            job = await session.get(VerifiedSignupJob, account_id, populate_existing=True)
            if job is not None:
                job.delivered_at = datetime.now(UTC)
                record_account_event(session, account_id=account_id, now=job.delivered_at,
                                     action="crm_signup_sync", outcome="delivered")
                await session.commit()
                delivered += 1

    return delivered


async def queue_contact_update(
    session: AsyncSession, account_id: UUID, kind: str, properties: dict[str, str],
) -> None:
    previous = await session.get(ContactUpdateJob, (account_id, kind))
    if previous is not None:
        properties = {**previous.properties, **properties}
    values = {"revision": uuid4(), "properties": properties, "last_attempt_at": None}
    await session.execute(
        insert(ContactUpdateJob).values(account_id=account_id, kind=kind, **values)
        .on_conflict_do_update(index_elements=[ContactUpdateJob.account_id, ContactUpdateJob.kind], set_=values)
    )
    record_account_event(session, account_id=account_id, now=datetime.now(UTC),
                         action="crm_contact_update", outcome="queued", category=kind)


async def deliver_contact_updates(
    sessions: async_sessionmaker[AsyncSession], hubspot: HubSpotService,
) -> None:
    async with sessions() as session:
        pending = (await session.execute(
            select(ContactUpdateJob.account_id, ContactUpdateJob.kind)
            .join(VerifiedSignupJob, VerifiedSignupJob.account_id == ContactUpdateJob.account_id)
            .where(VerifiedSignupJob.delivered_at.is_not(None))
            .order_by(ContactUpdateJob.last_attempt_at, ContactUpdateJob.account_id, ContactUpdateJob.kind)
            .limit(50)
        )).all()
    for account_id, kind in pending:
        async with sessions.begin() as session:
            job = await session.get(ContactUpdateJob, (account_id, kind))
            if job is None:
                continue
            revision, properties = job.revision, job.properties
            outcome = "retried" if job.last_attempt_at is not None else "attempted"
            job.last_attempt_at = datetime.now(UTC)
            record_account_event(session, account_id=account_id, now=job.last_attempt_at,
                                 action="crm_contact_update", outcome=outcome, category=kind)
        try:
            await asyncio.to_thread(hubspot.update_linked_contact, account_id=str(account_id), properties=properties)
        except (RequestException, ValueError, KeyError) as error:
            category = "configuration_or_record"
            if isinstance(error, RequestException):
                status = error.response.status_code if error.response is not None else None
                category = f"http_{status}" if status is not None else "transport"
            async with sessions.begin() as session:
                record_account_event(session, account_id=account_id, now=datetime.now(UTC),
                                     action="crm_contact_update", outcome="failed", category=category)
            continue
        async with sessions.begin() as session:
            await session.execute(delete(ContactUpdateJob).where(
                ContactUpdateJob.account_id == account_id,
                ContactUpdateJob.kind == kind,
                ContactUpdateJob.revision == revision,
            ))
            record_account_event(session, account_id=account_id, now=datetime.now(UTC),
                                 action="crm_contact_update", outcome="delivered", category=kind)
