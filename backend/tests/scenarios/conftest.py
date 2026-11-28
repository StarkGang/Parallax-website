"""Fixtures for the scenario suite.

Reuses the root ``tests/conftest.py`` engine/seed, the lifecycle helpers and the
movable ``clock`` fixture; only ``world`` is new.

The world tears down everything it created. The engine and the seeded database
are session-scoped, so without this a scenario would leave users, passes,
seats, teams and refunds behind and break the pre-existing tests that assume a
pristine database.
"""

from __future__ import annotations

import uuid

import pytest_asyncio
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

# Re-exported so pytest registers it for every scenario module.
from tests.lifecycle_helpers import clock  # noqa: F401
from tests.scenarios.helpers import World, edition_ctx_for


async def _cleanup(db: AsyncSession, world: World) -> None:
    """Delete everything the world created, children before parents."""
    user_ids = [uid for uid, _ in world.tracked]
    if not user_ids and not world.created_events:
        return

    from app.models.commerce import (
        ConventionPass,
        AttendanceRecord,
        EventQuote,
        IncludedEventSelection,
        PaymentOrder,
        Refund,
        Registration,
        Team,
        TeamMember,
        Ticket,
    )
    from app.models.edition import Event
    from app.models.registration import CollegeRegistration, RegistrationDocument
    from app.models.user import User

    order_ids = list(
        (
            await db.execute(
                select(PaymentOrder.id).where(PaymentOrder.user_id.in_(user_ids))
            )
        ).scalars()
    )
    reg_ids = list(
        (
            await db.execute(
                select(Registration.id).where(Registration.user_id.in_(user_ids))
            )
        ).scalars()
    )
    pass_reg_ids = list(
        (
            await db.execute(
                select(CollegeRegistration.id).where(
                    CollegeRegistration.user_id.in_(user_ids)
                )
            )
        ).scalars()
    )

    if order_ids:
        await db.execute(delete(Refund).where(Refund.order_id.in_(order_ids)))
    if reg_ids:
        await db.execute(
            delete(RegistrationDocument).where(
                RegistrationDocument.registration_id.in_(reg_ids + pass_reg_ids)
            )
        )
        await db.execute(
            delete(AttendanceRecord).where(AttendanceRecord.user_id.in_(user_ids))
        )
        await db.execute(delete(Ticket).where(Ticket.registration_id.in_(reg_ids)))
    await db.execute(delete(TeamMember).where(TeamMember.user_id.in_(user_ids)))
    pass_ids = list(
        (
            await db.execute(
                select(ConventionPass.id).where(ConventionPass.user_id.in_(user_ids))
            )
        ).scalars()
    )
    if pass_ids:
        await db.execute(
            delete(IncludedEventSelection).where(
                IncludedEventSelection.pass_id.in_(pass_ids)
            )
        )
    await db.execute(delete(EventQuote).where(EventQuote.user_id.in_(user_ids)))
    if order_ids:
        await db.execute(delete(PaymentOrder).where(PaymentOrder.id.in_(order_ids)))
    if reg_ids:
        await db.execute(delete(Registration).where(Registration.id.in_(reg_ids)))
    if pass_reg_ids:
        await db.execute(
            delete(CollegeRegistration).where(CollegeRegistration.id.in_(pass_reg_ids))
        )

    # Teams and events created by the scenario (cascades clear their children).
    if world.created_events:
        await db.execute(delete(Team).where(Team.event_id.in_(world.created_events)))
        await db.execute(delete(Event).where(Event.id.in_(world.created_events)))
    if user_ids:
        await db.execute(delete(User).where(User.id.in_(user_ids)))
    await db.commit()


@pytest_asyncio.fixture
async def world(db_session: AsyncSession) -> World:
    """A fresh world bound to the edition the public API resolves as current."""
    from app.db.session import get_session_factory

    factory = get_session_factory()
    async with factory() as fresh:
        ctx = await edition_ctx_for(fresh)
    ctx.db = db_session
    world = World(db=db_session, ctx=ctx)
    try:
        yield world
    finally:
        await _cleanup(db_session, world)
