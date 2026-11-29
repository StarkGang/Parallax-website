"""Repeat actions must say whether they applied anything.

Cancel, join and checkout all answered 200 for a repeat click exactly as they
did for the first one, so a caller (a portal button, a support script, an agent
reading the screen) could not tell "done" from "already done". Each response now
carries ``applied`` / ``already*`` alongside the data.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.models.commerce import ConventionPass, Registration
from app.models.edition import Event
from tests.lifecycle_helpers import edition_ctx, login_as_user, make_user_with_role

pytestmark = pytest.mark.asyncio

BASE = "/api/v1/editions"


@pytest.fixture
async def attendee(client: AsyncClient, db_session):
    ctx = await edition_ctx(client, db_session)
    user = await make_user_with_role(db_session, ctx, "participant")
    await login_as_user(client, db_session, user)
    return ctx, user


async def _open_event(db_session, edition_id, *, team: bool = False) -> Event:
    template = (await db_session.execute(select(Event).limit(1))).scalars().first()
    assert template is not None
    starts = datetime.now(UTC) + timedelta(days=40)
    event = Event(
        edition_id=uuid.UUID(str(edition_id)),
        category_id=template.category_id,
        slug=f"repeat-{uuid.uuid4().hex[:8]}",
        title="Repeat action event",
        summary="",
        status="published",
        venue_room="Hall",
        capacity=50,
        addon_price_paise=10000,
        included_eligible=False,
        format="team" if team else "individual",
        team_min_size=2 if team else 1,
        team_max_size=4 if team else 1,
        starts_at=starts,
        ends_at=starts + timedelta(hours=3),
        registration_opens_at=datetime.now(UTC) - timedelta(days=1),
        registration_closes_at=starts,
    )
    db_session.add(event)
    await db_session.flush()
    return event


async def _pass_and_seat(client: AsyncClient, db_session, ctx, user, event) -> str:
    """Give the attendee an active pass and one included seat; return its id."""
    user_pass = ConventionPass(
        user_id=user.id,
        edition_id=ctx.edition_uuid,
        status="active",
        price_paise=50000,
        policy_version=1,
        lunch_days=[],
    )
    db_session.add(user_pass)
    await db_session.flush()
    seat = Registration(
        edition_id=ctx.edition_uuid,
        event_id=event.id,
        user_id=user.id,
        kind="included",
        fee_paise=0,
        status="confirmed",
        registration_number=f"INC-{uuid.uuid4().hex[:6].upper()}",
    )
    db_session.add(seat)
    await db_session.commit()
    return str(seat.id)


async def test_repeat_cancel_says_it_was_already_cancelled(
    client: AsyncClient, db_session, attendee
):
    ctx, user = attendee
    event = await _open_event(db_session, ctx.edition_id)
    seat_id = await _pass_and_seat(client, db_session, ctx, user, event)

    # Instant cancel is gone: the old endpoint only explains the new flow.
    first = await client.delete(f"{BASE}/{ctx.edition_id}/registrations/{seat_id}")
    assert first.status_code == 409, first.text
    assert first.json()["error"]["code"] == "CANCELLATION_REQUIRES_REQUEST"

    filed = await client.post(
        f"{BASE}/{ctx.edition_id}/registrations/{seat_id}/cancellation-request",
        json={"reason": "Cannot attend this year"},
    )
    assert filed.status_code in (200, 201), filed.text
    assert filed.json()["data"]["status"] == "pending"

    # A second click cannot open a second request or touch the seat.
    again = await client.post(
        f"{BASE}/{ctx.edition_id}/registrations/{seat_id}/cancellation-request",
        json={"reason": "Cannot attend this year"},
    )
    assert again.status_code == 409, again.text
    assert again.json()["error"]["code"] == "REQUEST_ALREADY_OPEN"


async def test_repeat_join_says_it_was_already_a_member(
    client: AsyncClient, db_session, attendee
):
    ctx, user = attendee
    event = await _open_event(db_session, ctx.edition_id, team=True)
    await _pass_and_seat(client, db_session, ctx, user, event)

    created = await client.post(
        f"{BASE}/{ctx.edition_id}/teams",
        json={"eventId": str(event.id), "name": "Repeat Team"},
    )
    assert created.status_code in (200, 201), created.text
    code = created.json()["data"]["inviteCode"]

    first = await client.post(
        f"{BASE}/{ctx.edition_id}/teams/join", json={"inviteCode": code}
    )
    assert first.status_code == 200, first.text
    assert first.json()["data"]["applied"] is False
    assert first.json()["data"]["alreadyMember"] is True


async def test_repeat_checkout_says_the_basket_was_already_paid(
    client: AsyncClient, db_session, attendee
):
    ctx, user = attendee
    event = await _open_event(db_session, ctx.edition_id, team=False)
    await _pass_and_seat(client, db_session, ctx, user, event)

    # An included seat for a second event, so the basket has something to buy.
    second = await _open_event(db_session, ctx.edition_id, team=False)
    # Release the session's write transaction: the API writes through its own.
    await db_session.commit()
    added = await client.post(
        f"{BASE}/{ctx.edition_id}/basket/events", json={"eventIds": [str(second.id)]}
    )
    assert added.status_code in (200, 201), added.text
    quote_id = added.json()["data"]["quoteId"]

    first = await client.post(
        f"{BASE}/{ctx.edition_id}/checkout",
        json={"quoteId": quote_id},
        headers={"Idempotency-Key": str(uuid.uuid4())},
    )
    assert first.status_code in (200, 201), first.text
    assert first.json()["data"]["applied"] is True

    again = await client.post(
        f"{BASE}/{ctx.edition_id}/checkout",
        json={"quoteId": quote_id},
        headers={"Idempotency-Key": str(uuid.uuid4())},
    )
    assert again.status_code in (200, 201), again.text
    assert again.json()["data"]["applied"] is False
    assert again.json()["data"]["alreadyApplied"] is True
