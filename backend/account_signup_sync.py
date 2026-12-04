"""Deliver pending verified-signup updates from a single scheduled worker."""

import asyncio
from collections.abc import Mapping
from datetime import UTC, datetime

from requests import RequestException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.account_database import Account, VerifiedSignupJob
from backend.platform.integrations.hubspot.hubspot_service import HubSpotService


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

            job.last_attempt_at = datetime.now(UTC)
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
            except RequestException:
                continue

            job = await session.get(VerifiedSignupJob, account_id, populate_existing=True)
            if job is not None:
                job.delivered_at = datetime.now(UTC)
                await session.commit()
                delivered += 1

    return delivered
