"""Tests for the WARNER.md audit fixes (B1, B2, B5, B7)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.models.commerce import PaymentOrder, PaymentTransaction, Refund, Registration
from app.models.edition import Event
from app.models.registration import CollegeRegistration, RegistrationNotification
from tests.test_compliance_deadlines import (
    ADMIN,
    _add_paid_seat,
    _edition,
    _fresh_event,
    _login,
    _paid_registration,
)


@pytest.mark.asyncio
async def test_force_cancel_within_24h_requires_force(
    client: AsyncClient, db_session
):
    """B2: force remove inside 24h fails without force, works with force."""
    email = "warner.force@test.local"
    await _login(client, email)
    edition = await _edition(client)
    edition_id = edition["id"]
    await _paid_registration(client, edition_id, email)
    event = await _fresh_event(db_session, uuid.UUID(edition_id), title="Soon Event")
    now = datetime.now(UTC)
    event.starts_at = now + timedelta(hours=1)
    event.ends_at = now + timedelta(hours=2)
    event.registration_closes_at = now + timedelta(minutes=30)
    await db_session.commit()
    seat_id = await _add_paid_seat(client, edition_id, event.id)

    await _login(client, ADMIN, role="admin")
    blocked = await client.post(
        f"/api/v1/editions/{edition_id}/admin/registrations/{seat_id}/force-cancel",
        json={"reason": "Rule violation"},
    )
    assert blocked.status_code == 409, blocked.text
    assert blocked.json()["error"]["code"] == "CANCELLATION_CLOSED"

    ok = await client.post(
        f"/api/v1/editions/{edition_id}/admin/registrations/{seat_id}/force-cancel",
        json={"reason": "Rule violation", "force": True},
    )
    assert ok.status_code == 200, ok.text


@pytest.mark.asyncio
async def test_reject_with_refund_queues_pending_refund(
    client: AsyncClient, db_session
):
    """B1 backend: reject with refund ticked queues a pending refund, no gateway."""
    email = "warner.reject@test.local"
    await _login(client, email)
    edition = await _edition(client)
    edition_id = edition["id"]
    registration = await _paid_registration(client, edition_id, email)

    await _login(client, ADMIN, role="admin")
    decided = await client.post(
        f"/api/v1/editions/{edition_id}/admin/registration/{registration['id']}/decision",
        json={
            "decision": "rejected",
            "reasonCode": "invalid_college_id",
            "initiateRefund": True,
            "refundEvents": False,
        },
    )
    assert decided.status_code == 200, decided.text
    data = decided.json()["data"]
    assert data["verificationStatus"] == "rejected"
    assert data["refundStatus"] == "initiated"

    db_session.expire_all()
    row = await db_session.get(CollegeRegistration, uuid.UUID(registration["id"]))
    assert row is not None
    refunds = list(
        (
            await db_session.execute(
                select(Refund).where(Refund.order_id == row.order_id)
            )
        ).scalars()
    )
    assert len(refunds) == 1
    assert refunds[0].status == "pending"


@pytest.mark.asyncio
async def test_event_date_change_notifies_attendee(
    client: AsyncClient, db_session
):
    """B5: a date change after a seat is sold notifies the attendee."""
    email = "warner.update@test.local"
    await _login(client, email)
    edition = await _edition(client)
    edition_id = edition["id"]
    await _paid_registration(client, edition_id, email)
    event = await _fresh_event(db_session, uuid.UUID(edition_id), title="Move Event")
    await _add_paid_seat(client, edition_id, event.id)

    from app.services import events as event_service

    new_start = event.starts_at + timedelta(days=1)
    new_end = event.ends_at + timedelta(days=1)
    await event_service.upsert_event(
        db_session,
        None,
        uuid.UUID(edition_id),
        {
            "starts_at": new_start,
            "ends_at": new_end,
            "change_reason": "date moved",
        },
        event_id=event.id,
        actor_id=None,
        actor_role="admin",
    )
    await db_session.commit()

    rows = list(
        (
            await db_session.execute(
                select(RegistrationNotification).where(
                    RegistrationNotification.kind == "event_updated"
                )
            )
        ).scalars()
    )
    assert rows, "attendee must be notified when the event date changes"


@pytest.mark.asyncio
async def test_refund_order_sends_idempotency_key(db_session):
    """B7: the gateway refund call carries an idempotency key."""
    from unittest.mock import patch

    from app.services import payments

    user_id = uuid.uuid4()
    edition_id = uuid.uuid4()
    order = PaymentOrder(
        edition_id=edition_id,
        user_id=user_id,
        purpose="event_addon",
        amount_paise=50000,
        status="paid",
    )
    db_session.add(order)
    await db_session.flush()
    db_session.add(
        PaymentTransaction(
            order_id=order.id,
            gateway_payment_id=f"pay_{uuid.uuid4().hex[:12]}",
            amount_paise=50000,
            status="captured",
        )
    )
    await db_session.flush()

    seen = {}

    def _capture(payment_id, amount_paise, idempotency_key=None):
        seen["key"] = idempotency_key
        return "rfnd_test"

    with patch("app.services.payments._gateway_refund_sync", side_effect=_capture):
        await payments.refund_order(db_session, order, 50000, "test")

    assert seen.get("key"), "an idempotency key must be sent"
    assert seen["key"].startswith("rfnd-")
    assert len(seen["key"]) >= 10