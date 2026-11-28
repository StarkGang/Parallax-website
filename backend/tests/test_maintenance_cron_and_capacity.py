"""Regression tests for the run-2 security audit fixes.

1. ``POST /admin/maintenance/expire-orders`` must never be reachable without
   either the maintenance cron token or the settings.manage permission, and the
   sweep it triggers must be scoped to the edition in the path.
2. ``consume_quote`` must re-check capacity and event state before creating
   seats: two overlapping quotes for a near-capacity event must not both
   confirm.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.models.commerce import ConventionPass, PaymentOrder
from app.models.edition import ConventionEdition, Event, EventCategory
from app.models.user import User
from app.services import pricing
from app.services.editions import current_policy

CRON_TOKEN = "test-cron-token-0123456789abcdef"
MAINTENANCE_URL = "/api/v1/editions/{edition_id}/admin/maintenance/expire-orders"


async def _current_edition(db):
    edition = (
        await db.execute(
            select(ConventionEdition)
            .order_by(ConventionEdition.starts_at.desc())
            .limit(1)
        )
    ).scalars().first()
    assert edition is not None
    return edition


async def _user_by_email(db, email: str) -> User:
    user = (
        await db.execute(select(User).where(User.email_normalized == email))
    ).scalars().first()
    if user is None:
        # Test ordering must not matter: this file may run before any other
        # test has logged the account in, so create it on demand.
        user = User(
            email=email,
            email_normalized=email,
            full_name=email.split("@")[0],
            email_verified=True,
            status="active",
            google_sub=f"test-{email}",
        )
        db.add(user)
        await db.flush()
    return user


async def _grant_pass(db, user_id, edition_id, policy) -> None:
    existing = (
        await db.execute(
            select(ConventionPass).where(
                ConventionPass.user_id == user_id,
                ConventionPass.edition_id == edition_id,
            )
        )
    ).scalars().first()
    if existing is None:
        db.add(
            ConventionPass(
                edition_id=edition_id,
                user_id=user_id,
                price_paise=0,
                policy_version=policy.version,
                lunch_days=[],
                status="active",
                paid_at=datetime.now(UTC),
            )
        )
        await db.flush()


# --------------------------------------------------------------------------- #
# 1. expire-orders authentication and scoping
# --------------------------------------------------------------------------- #


@pytest.mark.asyncio
async def test_expire_orders_requires_auth_or_cron_token(client: AsyncClient):
    edition = None
    # The edition id in the path is irrelevant to the gate: an unauthenticated
    # caller with no token must be rejected before any state is touched.
    resp = await client.post(MAINTENANCE_URL.format(edition_id=uuid.uuid4()))
    assert resp.status_code == 401, resp.text


@pytest.mark.asyncio
async def test_expire_orders_rejects_participant(participant_client: AsyncClient):
    resp = await participant_client.post(
        MAINTENANCE_URL.format(edition_id=uuid.uuid4())
    )
    assert resp.status_code == 403, resp.text


@pytest.mark.asyncio
async def test_expire_orders_accepts_cron_token(client: AsyncClient, db_session):
    edition = await _current_edition(db_session)
    cron = await client.post(
        MAINTENANCE_URL.format(edition_id=edition.id),
        headers={"X-Cron-Token": CRON_TOKEN},
    )
    assert cron.status_code == 200, cron.text


@pytest.mark.asyncio
async def test_expire_orders_rejects_wrong_cron_token(client: AsyncClient, db_session):
    edition = await _current_edition(db_session)
    wrong = await client.post(
        MAINTENANCE_URL.format(edition_id=edition.id),
        headers={"X-Cron-Token": "not-the-token"},
    )
    assert wrong.status_code == 401, wrong.text


@pytest.mark.asyncio
async def test_expire_orders_allows_staff(admin_client: AsyncClient, db_session):
    edition = await _current_edition(db_session)
    resp = await admin_client.post(MAINTENANCE_URL.format(edition_id=edition.id))
    assert resp.status_code == 200, resp.text


@pytest.mark.asyncio
async def test_expire_orders_scoped_to_path_edition(
    client: AsyncClient, db_session
):
    edition = await _current_edition(db_session)
    user = await _user_by_email(db_session, "participant@parallax.local")

    other_edition_id = uuid.uuid4()
    stale_elsewhere = PaymentOrder(
        edition_id=other_edition_id,
        user_id=user.id,
        purpose="registration",
        amount_paise=10_000,
        status="created",
        created_at=datetime.now(UTC) - timedelta(hours=2),
    )
    db_session.add(stale_elsewhere)
    await db_session.commit()

    resp = await client.post(
        MAINTENANCE_URL.format(edition_id=edition.id),
        headers={"X-Cron-Token": CRON_TOKEN},
    )
    assert resp.status_code == 200, resp.text

    await db_session.refresh(stale_elsewhere)
    assert stale_elsewhere.status == "created", (
        "The cron route must only expire orders belonging to the edition in "
        "its path."
    )


async def _dedicated_event(db_session, edition, *, capacity: int = 1) -> Event:
    """A private event row so suite-wide state cannot skew the assertion."""
    category = (
        await db_session.execute(
            select(EventCategory).where(EventCategory.edition_id == edition.id).limit(1)
        )
    ).scalars().first()
    assert category is not None
    event = Event(
        edition_id=edition.id,
        category_id=category.id,
        slug=f"audit-capacity-{uuid.uuid4().hex[:8]}",
        title="Audit Capacity Fixture",
        summary="Regression fixture event",
        format="individual",
        base_value_paise=0,
        addon_price_paise=0,
        capacity=capacity,
        starts_at=datetime.now(UTC) + timedelta(days=7),
        ends_at=datetime.now(UTC) + timedelta(days=7, hours=2),
        registration_opens_at=datetime.now(UTC) - timedelta(days=1),
        registration_closes_at=datetime.now(UTC) + timedelta(days=6),
        status="open",
    )
    db_session.add(event)
    await db_session.flush()
    return event


# --------------------------------------------------------------------------- #
# 2. consume_quote capacity / event-state re-check
# --------------------------------------------------------------------------- #


@pytest.mark.asyncio
async def test_consume_quote_refuses_over_capacity(db_session):
    edition = await _current_edition(db_session)
    policy = await current_policy(db_session, edition.id)
    event = await _dedicated_event(db_session, edition, capacity=1)

    alice = await _user_by_email(db_session, "participant@parallax.local")
    bob = await _user_by_email(db_session, "owner@parallax.local")
    await _grant_pass(db_session, alice.id, edition.id, policy)
    await _grant_pass(db_session, bob.id, edition.id, policy)

    # Both quotes are built while the event still has room: each one
    # passes the capacity check at build time.
    quote_a = await pricing.build_quote(
        db_session, user_id=alice.id, edition=edition, policy=policy,
        event_ids=[event.id],
    )
    quote_b = await pricing.build_quote(
        db_session, user_id=bob.id, edition=edition, policy=policy,
        event_ids=[event.id],
    )
    assert quote_a.id != quote_b.id

    regs_a, order_a, applied_a = await pricing.consume_quote(
        db_session, user_id=alice.id, quote=quote_a
    )
    assert applied_a is True
    # Alice's seat is free and confirmed at consume time; the event is now
    # at capacity.
    assert all(r.status in ("confirmed", "pending") for r in regs_a)

    # Bob's checkout must now refuse: the event is full. Before the fix,
    # this call confirmed a second seat past the declared capacity.
    from app.core.errors import Conflict

    with pytest.raises(Conflict):
        await pricing.consume_quote(db_session, user_id=bob.id, quote=quote_b)


@pytest.mark.asyncio
async def test_consume_quote_refuses_closed_event(db_session):
    edition = await _current_edition(db_session)
    policy = await current_policy(db_session, edition.id)
    event = await _dedicated_event(db_session, edition, capacity=5)

    alice = await _user_by_email(db_session, "participant@parallax.local")
    await _grant_pass(db_session, alice.id, edition.id, policy)

    quote = await pricing.build_quote(
        db_session, user_id=alice.id, edition=edition, policy=policy,
        event_ids=[event.id],
    )
    # The event closes after the basket was built: the checkout must
    # refuse instead of confirming a seat on a closed event.
    event.status = "closed"
    await db_session.flush()

    from app.core.errors import Conflict

    with pytest.raises(Conflict):
        await pricing.consume_quote(
            db_session, user_id=alice.id, quote=quote
        )
