"""The event-removal window comes from the constant, not from the refund policy.

``refund_rules.deadlineHours`` answers "is money returned when someone cancels",
which is a different question from "may someone cancel". Reading it as the
cancellation window let a 72-hour refund policy lock the worklist three days
early (while the error message still promised 24 hours), and a 0-hour policy let
a seat be dropped five minutes before the event.

``cancel_registration`` already uses the constant; ``pricing.remove_seat`` now
does too.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.edition import EditionPolicy, Event, EventCategory
from tests.lifecycle_helpers import edition_ctx, login, register_paid

pytestmark = pytest.mark.asyncio


async def _discard_event(db: AsyncSession, event_id: uuid.UUID) -> None:
    """Remove the throwaway event and everything holding it.

    The suite shares one database for the whole session, and
    tests/test_workflow_guards.py books "the first published included-eligible
    event starting in >24h". A leftover fixture event is exactly that, so it is
    deleted rather than merely marked cancelled.
    """
    from sqlalchemy import delete

    from app.models.cancellation import CancellationRequest
    from app.models.commerce import (
        AttendanceRecord,
        IncludedEventSelection,
        Registration,
        Ticket,
    )

    reg_ids = list(
        (await db.execute(select(Registration.id).where(Registration.event_id == event_id)))
        .scalars()
    )
    if reg_ids:
        await db.execute(delete(Ticket).where(Ticket.registration_id.in_(reg_ids)))
        await db.execute(delete(Registration).where(Registration.id.in_(reg_ids)))
    await db.execute(delete(AttendanceRecord).where(AttendanceRecord.event_id == event_id))
    await db.execute(
        delete(IncludedEventSelection).where(IncludedEventSelection.event_id == event_id)
    )
    await db.execute(
        delete(CancellationRequest).where(CancellationRequest.event_id == event_id)
    )
    await db.execute(delete(Event).where(Event.id == event_id))
    await db.commit()


async def _event(db: AsyncSession, edition_id: uuid.UUID, *, starts_in: timedelta) -> Event:
    category = (
        await db.execute(
            select(EventCategory).where(EventCategory.edition_id == edition_id).limit(1)
        )
    ).scalars().first()
    assert category is not None
    now = datetime.now(UTC)
    event = Event(
        edition_id=edition_id,
        category_id=category.id,
        slug=f"cutoff-{uuid.uuid4().hex[:8]}",
        title="Cutoff Window Event",
        summary="Throwaway event for the cancellation-window tests.",
        format="individual",
        team_min_size=1,
        team_max_size=1,
        base_value_paise=20000,
        addon_price_paise=20000,
        capacity=50,
        starts_at=now + starts_in,
        ends_at=now + starts_in + timedelta(hours=2),
        registration_opens_at=now - timedelta(days=1),
        registration_closes_at=now + starts_in - timedelta(minutes=1),
        status="published",
    )
    db.add(event)
    await db.commit()
    await db.refresh(event)
    return event


async def _set_deadline(db: AsyncSession, edition_id: uuid.UUID, hours: int) -> dict:
    """Point the policy's refund deadline somewhere, returning the old rules."""
    policy = (
        await db.execute(
            select(EditionPolicy).where(
                EditionPolicy.edition_id == edition_id,
                EditionPolicy.is_current.is_(True),
            )
        )
    ).scalar_one()
    previous = dict(policy.refund_rules or {})
    policy.refund_rules = {**previous, "allowed": True, "deadlineHours": hours}
    await db.commit()
    return previous


async def _restore_deadline(db: AsyncSession, edition_id: uuid.UUID, previous: dict) -> None:
    policy = (
        await db.execute(
            select(EditionPolicy).where(
                EditionPolicy.edition_id == edition_id,
                EditionPolicy.is_current.is_(True),
            )
        )
    ).scalar_one()
    policy.refund_rules = previous
    await db.commit()


async def _paid_seat(client: AsyncClient, edition_id: str, event_id: uuid.UUID) -> str:
    added = await client.post(
        f"/api/v1/editions/{edition_id}/registrations",
        json={"eventIds": [str(event_id)]},
    )
    assert added.status_code in (200, 201), added.text
    order_id = added.json()["data"]["order"]["orderId"]
    paid = await client.post(f"/api/v1/editions/{edition_id}/payments/{order_id}/mock")
    assert paid.status_code == 200, paid.text
    return added.json()["data"]["registrations"][0]["id"]


async def test_seat_is_still_removable_when_the_refund_window_is_longer(
    admin_client: AsyncClient, db_session
) -> None:
    ctx = await edition_ctx(admin_client, db_session)
    email = "cutoff.long.refund@test.local"
    await register_paid(admin_client, ctx, email)

    previous = await _set_deadline(db_session, ctx.edition_uuid, 72)
    try:
        event = await _event(
            db_session, ctx.edition_uuid, starts_in=timedelta(hours=48)
        )
        seat_id = await _paid_seat(admin_client, str(ctx.edition_id), event.id)

        resp = await admin_client.delete(
            f"/api/v1/editions/{ctx.edition_id}/events/{event.id}"
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["data"]["removed"] is True

        from app.models.commerce import Registration

        seat = await db_session.get(Registration, uuid.UUID(seat_id))
        assert seat is not None and seat.status == "cancelled"
    finally:
        await _restore_deadline(db_session, ctx.edition_uuid, previous)
        await _discard_event(db_session, event.id)


async def test_seat_is_refused_minutes_before_the_start_whatever_the_refund_rule(
    admin_client: AsyncClient, db_session
) -> None:
    ctx = await edition_ctx(admin_client, db_session)
    email = "cutoff.short.refund@test.local"
    await register_paid(admin_client, ctx, email)

    previous = await _set_deadline(db_session, ctx.edition_uuid, 0)
    try:
        event = await _event(
            db_session, ctx.edition_uuid, starts_in=timedelta(minutes=5)
        )
        await _paid_seat(admin_client, str(ctx.edition_id), event.id)

        resp = await admin_client.delete(
            f"/api/v1/editions/{ctx.edition_id}/events/{event.id}"
        )
        assert resp.status_code == 409, resp.text
        assert resp.json()["error"]["code"] == "CANCELLATION_CLOSED"
        # The message states the real window, not whatever the refund rule said.
        assert "24 hours" in resp.json()["error"]["message"]
    finally:
        await _restore_deadline(db_session, ctx.edition_uuid, previous)
        await _discard_event(db_session, event.id)
