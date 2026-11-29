"""Refunds move money in exactly one place: approving a queued request.

Every other trigger - an attendee cancelling a seat, an admin force-cancel with
any amount typed, a cancelled event or edition, a rejected pass, a document
window expiring, the desk's refund button - may only *record* the request. A
pending request leaves the seat, the pass and the tickets alone, and the gateway
is not touched until finance approves it from the Refunds section.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select

from app.models.commerce import (
    ConventionPass,
    PaymentOrder,
    PaymentTransaction,
    Refund,
    Registration,
    Ticket,
)
from app.models.edition import Event
from app.services import payments as payment_service
from tests.lifecycle_helpers import (
    edition_ctx,
    enable_payments,
    login_admin,
    login_as_user,
    make_user_with_role,
    register_paid,
    registration_row,
)

pytestmark = pytest.mark.asyncio

BASE = "/api/v1/editions"


class GatewaySpy:
    """Records every refund the payment gateway is asked to make."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, int]] = []

    def __call__(self, payment_id, amount_paise, idempotency_key=None):
        self.calls.append((payment_id, int(amount_paise)))
        # Unique per call: the gateway refund id is unique across the ledger.
        return f"rfnd_spy_{uuid.uuid4().hex[:12]}"


@pytest.fixture
def gateway(monkeypatch):
    enable_payments(monkeypatch)
    spy = GatewaySpy()
    monkeypatch.setattr(payment_service, "_gateway_refund_sync", spy)
    # ``refund_order`` also reports to telegram; keep the suite offline.
    monkeypatch.setattr(
        payment_service, "dispatch_payment_telegram_alert", lambda *a, **k: None,
        raising=False,
    )
    return spy


async def _seat_order(
    db_session, edition_id, user_id, amount_paise: int = 20000
) -> PaymentOrder:
    order = PaymentOrder(
        edition_id=uuid.UUID(str(edition_id)),
        user_id=user_id,
        purpose="registration",
        amount_paise=amount_paise,
        status="paid",
        paid_at=datetime.now(UTC),
    )
    db_session.add(order)
    await db_session.flush()
    db_session.add(
        PaymentTransaction(
            order_id=order.id,
            gateway_payment_id=f"pay_spy_{order.id.hex[:10]}",
            amount_paise=amount_paise,
            status="captured",
        )
    )
    await db_session.flush()
    return order


async def _seat(db_session, edition_id, event_id, user_id, order: PaymentOrder):
    reg = Registration(
        edition_id=uuid.UUID(str(edition_id)),
        event_id=uuid.UUID(str(event_id)),
        user_id=user_id,
        kind="addon",
        fee_paise=order.amount_paise,
        order_id=order.id,
        status="confirmed",
        registration_number=f"PX-SPY-{uuid.uuid4().hex[:6].upper()}",
    )
    db_session.add(reg)
    await db_session.flush()
    return reg


async def _open_event(db_session, edition_id) -> Event:
    """An event far enough out that an attendee cancellation is refundable."""
    template = (await db_session.execute(select(Event).limit(1))).scalars().first()
    assert template is not None
    starts = datetime.now(UTC) + timedelta(days=40)
    event = Event(
        edition_id=uuid.UUID(str(edition_id)),
        category_id=template.category_id,
        slug=f"spy-open-{uuid.uuid4().hex[:8]}",
        title="Spy open event",
        summary="",
        status="published",
        venue_room="Hall",
        capacity=50,
        addon_price_paise=20000,
        included_eligible=False,
        starts_at=starts,
        ends_at=starts + timedelta(hours=3),
        registration_opens_at=datetime.now(UTC) - timedelta(days=1),
        registration_closes_at=starts,
    )
    db_session.add(event)
    await db_session.flush()
    return event


async def _first_event(client: AsyncClient, edition_id) -> dict:
    resp = await client.get(f"{BASE}/{edition_id}/admin/events")
    assert resp.status_code == 200, resp.text
    return resp.json()["data"][0]


async def _refund_rows(client: AsyncClient, edition_id, order_id) -> list[dict]:
    resp = await client.get(f"{BASE}/{edition_id}/admin/refunds")
    assert resp.status_code == 200, resp.text
    return [r for r in resp.json()["data"] if r["orderId"] == str(order_id)]


async def _approve(client: AsyncClient, edition_id, refund_id) -> dict:
    resp = await client.post(
        f"{BASE}/{edition_id}/admin/refunds/{refund_id}/process", json={}
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


# --------------------------------------------------------------------------- #
# The trigger list: request only, never money
# --------------------------------------------------------------------------- #


async def test_attendee_cancellation_queues_without_calling_the_gateway(
    client: AsyncClient, db_session, gateway
):
    """A participant dropping a paid seat files a request; no money moves."""
    ctx = await edition_ctx(client, db_session)
    attendee = await make_user_with_role(db_session, ctx, "participant")
    await login_as_user(client, db_session, attendee)
    edition_id = ctx.edition_id
    event = await _open_event(db_session, edition_id)

    order = await _seat_order(db_session, edition_id, attendee.id, 20000)
    seat = await _seat(db_session, edition_id, event.id, attendee.id, order)
    seat_id, order_id = seat.id, order.id
    await db_session.commit()

    cancelled = await client.delete(
        f"{BASE}/{edition_id}/registrations/{seat_id}",
        params={"reason": "Cannot attend"},
    )
    assert cancelled.status_code == 409, cancelled.text
    assert cancelled.json()["error"]["code"] == "CANCELLATION_REQUIRES_REQUEST"
    assert gateway.calls == [], "a cancellation must never reach the gateway"

    # The outdated client is told to file a request; it does, and only the
    # desk's approval moves any money.
    filed = await client.post(
        f"{BASE}/{edition_id}/registrations/{seat_id}/cancellation-request",
        json={"reason": "Cannot attend"},
    )
    assert filed.status_code in (200, 201), filed.text

    from app.models.cancellation import CancellationRequest

    db_session.expire_all()
    req = (
        await db_session.execute(
            select(CancellationRequest).where(
                CancellationRequest.registration_id == seat_id
            )
        )
    ).scalars().first()
    assert req is not None and req.status == "pending"
    assert (await db_session.get(Registration, seat_id)).status != "cancelled"

    await login_admin(client)
    approved = await client.post(
        f"{BASE}/{edition_id}/admin/registration/cancellation-requests/{req.id}/approve",
        json={"note": "ok"},
    )
    assert approved.status_code == 200, approved.text
    rows = await _refund_rows(client, edition_id, order_id)
    assert [r["status"] for r in rows] == ["pending"]

    # And the desk is the one who sends it.
    await _approve(client, edition_id, rows[0]["id"])
    assert gateway.calls == [(f"pay_spy_{order_id.hex[:10]}", 20000)]


async def test_admin_force_cancel_queues_any_amount_then_approval_pays(
    admin_client: AsyncClient, db_session, gateway
):
    """Whatever the operator types, force-cancel only queues the request."""
    edition_id = (await admin_client.get("/api/v1/public/editions/current")).json()["data"]["id"]
    event = await _first_event(admin_client, edition_id)

    from app.models.user import User

    payer = (await db_session.execute(select(User).limit(1))).scalars().first()
    order = await _seat_order(db_session, edition_id, payer.id, 40000)
    seat = await _seat(db_session, edition_id, event["id"], payer.id, order)
    seat_id, order_id, payment_ref = seat.id, order.id, f"pay_spy_{order.id.hex[:10]}"
    await db_session.commit()

    # Half back, half kept: a number the operator typed, not one we computed.
    forced = await admin_client.post(
        f"{BASE}/{edition_id}/admin/registrations/{seat_id}/force-cancel",
        json={
            "reason": "Rule violation",
            "force": True,
            "issueRefund": True,
            "refundAmountPaise": 17500,
            "refundReasonNote": "Half returned",
        },
    )
    assert forced.status_code == 200, forced.text
    payload = forced.json()["data"]["refund"]
    assert payload["amountPaise"] == 17500
    assert payload["status"] == "pending"
    assert gateway.calls == [], "force-cancel must not reach the gateway"

    db_session.expire_all()
    stored = await db_session.get(PaymentOrder, order_id)
    assert stored.status == "paid"
    assert int(stored.amount_paise) == 40000

    # The single point of contact sends exactly that amount, once.
    approved = await _approve(admin_client, edition_id, payload["refundId"])
    assert approved["status"] == "processing"
    assert gateway.calls == [(payment_ref, 17500)]

    ledger = await _refund_rows(admin_client, edition_id, order_id)
    assert len(ledger) == 1
    assert ledger[0]["status"] == "processing"


async def test_desk_refund_button_queues_until_approved(
    admin_client: AsyncClient, db_session, gateway
):
    edition_id = (await admin_client.get("/api/v1/public/editions/current")).json()["data"]["id"]
    event = await _first_event(admin_client, edition_id)
    from app.models.user import User

    payer = (await db_session.execute(select(User).limit(1))).scalars().first()
    order = await _seat_order(db_session, edition_id, payer.id, 30000)
    seat = await _seat(db_session, edition_id, event["id"], payer.id, order)
    seat.status = "cancelled"
    await db_session.commit()

    requested = await admin_client.post(
        f"{BASE}/{edition_id}/admin/registrations/{seat.id}/refund",
        json={"amountPaise": 12000, "reasonNote": "Goodwill"},
    )
    assert requested.status_code == 200, requested.text
    assert requested.json()["data"]["status"] == "pending"
    assert gateway.calls == []

    await _approve(admin_client, edition_id, requested.json()["data"]["refundId"])
    assert gateway.calls == [(f"pay_spy_{order.id.hex[:10]}", 12000)]


async def test_finance_refund_form_queues_until_approved(
    admin_client: AsyncClient, db_session, gateway
):
    edition_id = (await admin_client.get("/api/v1/public/editions/current")).json()["data"]["id"]
    from app.models.user import User

    payer = (await db_session.execute(select(User).limit(1))).scalars().first()
    order = await _seat_order(db_session, edition_id, payer.id, 25000)
    await db_session.commit()

    requested = await admin_client.post(
        f"{BASE}/{edition_id}/admin/refunds",
        json={
            "orderId": str(order.id),
            "amountPaise": 25000,
            "reasonCode": "requested_by_participant",
        },
    )
    assert requested.status_code in (200, 201), requested.text
    body = requested.json()["data"]
    assert body["status"] == "pending"
    assert gateway.calls == []

    # Nobody may approve more than was asked for.
    too_much = await admin_client.post(
        f"{BASE}/{edition_id}/admin/refunds/{body['refundId']}/process",
        json={"amountPaise": 25001},
    )
    assert too_much.status_code == 422, too_much.text
    assert gateway.calls == []

    await _approve(admin_client, edition_id, body["refundId"])
    assert gateway.calls == [(f"pay_spy_{order.id.hex[:10]}", 25000)]

    # A second approval cannot pay the same money again.
    again = await admin_client.post(
        f"{BASE}/{edition_id}/admin/refunds/{body['refundId']}/process", json={}
    )
    assert again.status_code == 404, again.text
    assert len(gateway.calls) == 1


async def test_cancelled_event_queues_a_request_per_order(
    admin_client: AsyncClient, db_session, gateway
):
    edition_id = (await admin_client.get("/api/v1/public/editions/current")).json()["data"]["id"]
    from app.models.user import User

    payer = (await db_session.execute(select(User).limit(1))).scalars().first()
    event = (
        await db_session.execute(
            select(Event).where(Event.edition_id == uuid.UUID(str(edition_id))).limit(1)
        )
    ).scalars().first()
    assert event is not None
    order = await _seat_order(db_session, edition_id, payer.id, 15000)
    await _seat(db_session, edition_id, event.id, payer.id, order)
    await db_session.commit()

    from app.services.events import close_event

    await close_event(
        db_session, None, event, reason="Venue cancelled the room"
    )
    await db_session.commit()
    assert gateway.calls == [], "cancelling an event must not move money"

    ledger = await _refund_rows(admin_client, edition_id, order.id)
    pending = [r for r in ledger if r["status"] == "pending"]
    assert pending, "a cancelled event must queue its refund request"
    await _approve(admin_client, edition_id, pending[0]["id"])
    assert gateway.calls == [(f"pay_spy_{order.id.hex[:10]}", 15000)]


async def test_pass_rejection_queues_and_approval_is_the_only_gateway_call(
    client: AsyncClient, db_session, gateway
):
    ctx = await edition_ctx(client, db_session)
    email = f"single.point.{uuid.uuid4().hex[:6]}@test.local"
    await register_paid(client, ctx, email)
    row = await registration_row(db_session, ctx, email)
    assert row is not None and row.order_id is not None
    reg_id, order_id = row.id, row.order_id
    collected = int(row.fee_paise)

    await login_admin(client)
    rejected = await client.post(
        f"{BASE}/{ctx.edition_id}/admin/registration/{reg_id}/decision",
        json={
            "decision": "rejected",
            "reasonCode": "invalid_college_id",
            "reason": "Unreadable ID",
            "initiateRefund": True,
        },
    )
    assert rejected.status_code == 200, rejected.text
    detail = rejected.json()["data"]
    assert detail["refund"]["status"] == "pending"
    assert gateway.calls == [], "a rejection must not reach the gateway"

    approved = await _approve(client, ctx.edition_id, detail["refund"]["id"])
    assert approved["status"] == "processing"
    assert gateway.calls and gateway.calls[0][1] == collected


async def test_processing_row_without_a_gateway_id_can_still_be_approved(
    admin_client: AsyncClient, db_session, gateway
):
    """A desk that ticked "processing" by hand must not strand the money."""
    edition_id = (await admin_client.get("/api/v1/public/editions/current")).json()["data"]["id"]
    from app.models.user import User

    payer = (await db_session.execute(select(User).limit(1))).scalars().first()
    order = await _seat_order(db_session, edition_id, payer.id, 9000)
    db_session.add(
        Refund(
            order_id=order.id,
            amount_paise=9000,
            reason_code="manual_desk",
            status="processing",
            gateway_refund_id=None,
            requested_by=payer.id,
        )
    )
    await db_session.commit()

    approved = await _approve(admin_client, edition_id, (await db_session.execute(select(Refund).where(Refund.order_id == order.id))).scalars().first().id)
    assert approved["status"] == "processing"
    assert gateway.calls == [(f"pay_spy_{order.id.hex[:10]}", 9000)]


async def test_a_queued_request_keeps_the_pass_and_its_tickets_alive(
    client: AsyncClient, db_session, gateway
):
    ctx = await edition_ctx(client, db_session)
    email = f"single.point.pass.{uuid.uuid4().hex[:6]}@test.local"
    await register_paid(client, ctx, email)
    row = await registration_row(db_session, ctx, email)
    assert row is not None and row.order_id is not None
    reg_id = row.id
    user_id = row.user_id

    await login_admin(client)
    queued = await client.post(
        f"{BASE}/{ctx.edition_id}/admin/refunds",
        json={
            "orderId": str(row.order_id),
            "amountPaise": int(row.fee_paise),
            "reasonCode": "requested_by_participant",
        },
    )
    assert queued.status_code in (200, 201), queued.text
    assert queued.json()["data"]["status"] == "pending"
    assert gateway.calls == []

    db_session.expire_all()
    pass_row = (
        await db_session.execute(
            select(ConventionPass).where(ConventionPass.user_id == user_id)
        )
    ).scalars().first()
    assert pass_row is not None and pass_row.status == "active"
    pass_id = pass_row.id
    tickets = list(
        (
            await db_session.execute(select(Ticket).where(Ticket.pass_id == pass_row.id))
        ).scalars()
    )
    assert tickets and all(t.status == "active" for t in tickets)

    detail = await client.get(
        f"{BASE}/{ctx.edition_id}/admin/registration/{reg_id}"
    )
    assert detail.json()["data"]["state"] == "refund_pending"

    # Approval is what takes the pass away.
    await _approve(client, ctx.edition_id, queued.json()["data"]["refundId"])
    db_session.expire_all()
    pass_row = await db_session.get(ConventionPass, pass_id)
    assert pass_row.status == "refunded"
    tickets = list(
        (
            await db_session.execute(select(Ticket).where(Ticket.pass_id == pass_id))
        ).scalars()
    )
    assert all(t.status == "revoked" for t in tickets)


async def test_a_pending_request_cannot_be_duplicated_for_the_same_money(
    admin_client: AsyncClient, db_session, gateway
):
    edition_id = (await admin_client.get("/api/v1/public/editions/current")).json()["data"]["id"]
    from app.models.user import User

    payer = (await db_session.execute(select(User).limit(1))).scalars().first()
    order = await _seat_order(db_session, edition_id, payer.id, 10000)
    await db_session.commit()

    body = {
        "orderId": str(order.id),
        "amountPaise": 10000,
        "reasonCode": "requested_by_participant",
    }
    first = await admin_client.post(f"{BASE}/{edition_id}/admin/refunds", json=body)
    assert first.status_code in (200, 201), first.text
    second = await admin_client.post(f"{BASE}/{edition_id}/admin/refunds", json=body)
    assert second.status_code == 422, second.text

    committed = (
        await db_session.execute(
            select(func.coalesce(func.sum(Refund.amount_paise), 0)).where(
                Refund.order_id == order.id,
                Refund.status.in_(["pending", "processing", "processed"]),
            )
        )
    ).scalar()
    assert int(committed) == 10000
    assert gateway.calls == []


async def test_cancelling_an_edition_queues_a_request_for_every_paid_order(
    admin_client: AsyncClient, db_session, gateway
):
    """A whole convention going away must leave no live seat and no silent money.

    Built on its own edition: the seeded one is shared by the rest of the suite,
    so cancelling it would take every other test's fixtures with it.
    """
    from app.models.edition import ConventionEdition, EventCategory
    from app.models.registration import RegistrationCategory
    from app.services import editions as edition_service

    now = datetime.now(UTC)
    edition = ConventionEdition(
        slug=f"spy-cancel-{uuid.uuid4().hex[:8]}",
        name="Spy cancelled edition",
        organizer="NSSCE",
        host="NSSCE",
        venue="Main Auditorium",
        city="Palakkad",
        starts_at=now + timedelta(days=30),
        ends_at=now + timedelta(days=32),
        status="published",
        registration_opens_at=now - timedelta(days=5),
        registration_closes_at=now + timedelta(days=20),
    )
    db_session.add(edition)
    await db_session.flush()
    category = EventCategory(
        edition_id=edition.id, name="Technical", slug=f"tech-{uuid.uuid4().hex[:6]}"
    )
    db_session.add(category)
    reg_category = RegistrationCategory(
        edition_id=edition.id,
        code=f"cat-{uuid.uuid4().hex[:6]}",
        name="Delegate",
        fee_paise=50000,
        enabled=True,
        required_documents=[],
    )
    db_session.add(reg_category)
    await db_session.flush()

    starts = now + timedelta(days=25)
    event = Event(
        edition_id=edition.id,
        category_id=category.id,
        slug=f"spy-cancel-event-{uuid.uuid4().hex[:6]}",
        title="Spy cancelled event",
        summary="",
        status="published",
        venue_room="Hall",
        capacity=40,
        addon_price_paise=15000,
        included_eligible=False,
        starts_at=starts,
        ends_at=starts + timedelta(hours=2),
        registration_opens_at=now - timedelta(days=5),
        registration_closes_at=starts,
    )
    db_session.add(event)
    await db_session.flush()

    from app.models.user import User

    payer = (await db_session.execute(select(User).limit(1))).scalars().first()
    order = await _seat_order(db_session, edition.id, payer.id, 15000)
    seat = await _seat(db_session, edition.id, event.id, payer.id, order)
    seat_id, event_id, order_id = seat.id, event.id, order.id
    await db_session.commit()

    await edition_service.cancel_edition(
        db_session, None, edition, reason="Venue flooded"
    )
    await db_session.commit()

    db_session.expire_all()
    assert (await db_session.get(Event, event_id)).status == "cancelled"
    assert (await db_session.get(Registration, seat_id)).status == "cancelled"
    assert gateway.calls == [], "cancelling an edition must not move money"

    rows = list(
        (
            await db_session.execute(select(Refund).where(Refund.order_id == order_id))
        ).scalars()
    )
    assert rows and all(r.status == "pending" for r in rows)
    assert sum(int(r.amount_paise) for r in rows) == 15000


async def test_cancelling_an_edition_takes_every_seat_of_every_kind(
    admin_client: AsyncClient, db_session, gateway
):
    """Included, paid, pending-approval and already-closed seats all go."""
    from app.models.edition import ConventionEdition, EventCategory
    from app.models.registration import RegistrationCategory
    from app.services import editions as edition_service
    from app.services import tickets as ticket_service

    now = datetime.now(UTC)
    edition = ConventionEdition(
        slug=f"spy-kinds-{uuid.uuid4().hex[:8]}",
        name="Spy kinds edition",
        organizer="NSSCE",
        host="NSSCE",
        venue="Main Auditorium",
        city="Palakkad",
        starts_at=now + timedelta(days=30),
        ends_at=now + timedelta(days=32),
        status="published",
        registration_opens_at=now - timedelta(days=5),
        registration_closes_at=now + timedelta(days=20),
    )
    db_session.add(edition)
    await db_session.flush()
    category = EventCategory(
        edition_id=edition.id, name="Technical", slug=f"tech-{uuid.uuid4().hex[:6]}"
    )
    db_session.add(category)
    reg_category = RegistrationCategory(
        edition_id=edition.id,
        code=f"cat-{uuid.uuid4().hex[:6]}",
        name="Delegate",
        fee_paise=50000,
        enabled=True,
        required_documents=[],
    )
    db_session.add(reg_category)
    await db_session.flush()

    def _event(slug: str, status: str = "published", approval: bool = False) -> Event:
        starts = now + timedelta(days=25)
        return Event(
            edition_id=edition.id,
            category_id=category.id,
            slug=f"{slug}-{uuid.uuid4().hex[:6]}",
            title=slug,
            summary="",
            status=status,
            venue_room="Hall",
            capacity=40,
            addon_price_paise=15000,
            included_eligible=True,
            requires_approval=approval,
            starts_at=starts,
            ends_at=starts + timedelta(hours=2),
            registration_opens_at=now - timedelta(days=5),
            registration_closes_at=starts,
        )

    open_event = _event("open-event")
    closed_event = _event("already-closed", status="closed")
    approval_event = _event("needs-approval", approval=True)
    db_session.add_all([open_event, closed_event, approval_event])
    await db_session.flush()

    from app.models.user import User

    payer = (await db_session.execute(select(User).limit(1))).scalars().first()

    # A convention pass with one included seat, plus paid, pending and
    # already-closed add-on seats.
    pass_row = ConventionPass(
        user_id=payer.id,
        edition_id=edition.id,
        status="active",
        price_paise=50000,
        policy_version=1,
        lunch_days=[],
    )
    db_session.add(pass_row)
    await db_session.flush()
    included = Registration(
        edition_id=edition.id,
        event_id=open_event.id,
        user_id=payer.id,
        kind="included",
        fee_paise=0,
        status="confirmed",
        registration_number=f"INC-{uuid.uuid4().hex[:6].upper()}",
    )
    pending_seat = Registration(
        edition_id=edition.id,
        event_id=approval_event.id,
        user_id=payer.id,
        kind="addon",
        fee_paise=0,
        status="pending",
        registration_number=f"REG-{uuid.uuid4().hex[:6].upper()}",
    )
    paid_order = await _seat_order(db_session, edition.id, payer.id, 15000)
    paid_seat = await _seat(db_session, edition.id, open_event.id, payer.id, paid_order)
    # A seat on an event that was already closed before the edition went: the
    # edition cascade used to skip those events and leave the booking live.
    closed_order = await _seat_order(db_session, edition.id, payer.id, 15000)
    closed_seat = await _seat(
        db_session, edition.id, closed_event.id, payer.id, closed_order
    )
    db_session.add_all([included, pending_seat])
    await db_session.flush()

    # An event-only attendee (no pass) holding a seat on a closed event: the
    # pass release never touches them, so the edition cascade has to.
    event_only_email = f"spy-seat-only-{uuid.uuid4().hex[:6]}@test.local"
    event_only = User(
        email=event_only_email,
        email_normalized=event_only_email,
        full_name="Seat Only",
        email_verified=True,
        status="active",
        google_sub=f"spy-{uuid.uuid4().hex[:8]}",
    )
    db_session.add(event_only)
    await db_session.flush()
    orphan_order = await _seat_order(db_session, edition.id, event_only.id, 15000)
    orphan_seat = await _seat(
        db_session, edition.id, closed_event.id, event_only.id, orphan_order
    )
    await db_session.flush()

    seat_ids = [
        included.id,
        pending_seat.id,
        paid_seat.id,
        closed_seat.id,
        orphan_seat.id,
    ]
    pass_id = pass_row.id
    ticket_ids = []
    for reg in (included, pending_seat, paid_seat, closed_seat, orphan_seat):
        ticket = await ticket_service.issue_for_registration(db_session, reg)
        if ticket is not None:
            ticket_ids.append(ticket.id)
    await db_session.commit()

    await edition_service.cancel_edition(
        db_session, None, edition, reason="Venue flooded"
    )
    await db_session.commit()
    db_session.expire_all()

    for seat_id in seat_ids:
        seat_row = await db_session.get(Registration, seat_id)
        assert seat_row.status == "cancelled", f"seat {seat_id} stayed {seat_row.status}"
    for ticket_id in ticket_ids:
        ticket = await db_session.get(Ticket, ticket_id)
        assert ticket.status != "active", f"ticket {ticket_id} stayed usable"
    assert (await db_session.get(ConventionPass, pass_id)).status != "active"
    assert gateway.calls == []


async def test_platform_fee_is_kept_and_never_looks_refundable(db_session):
    """The service charge is charged, but never refundable.

    The checkout says so ("platform and gateway charges are non-refundable once
    settled"). Before this, a pass that collected INR 299 reported INR 304.98 as
    refundable and the API refunded the fee.

    Built on its own edition: the seeded policy is shared with the rest of the
    suite, and flipping its fee mid-run would change every other test's prices.
    """
    from app.models.edition import ConventionEdition, EditionPolicy
    from app.models.registration import CollegeRegistration, RegistrationCategory
    from app.models.user import User
    from app.services import college_registrations as college
    from app.services.payments import calculate_platform_fee, refundable_basis

    now = datetime.now(UTC)
    edition = ConventionEdition(
        slug=f"spy-fee-{uuid.uuid4().hex[:8]}",
        name="Spy fee edition",
        organizer="NSSCE",
        host="NSSCE",
        venue="Main Auditorium",
        city="Palakkad",
        starts_at=now + timedelta(days=30),
        ends_at=now + timedelta(days=32),
        status="published",
        registration_opens_at=now - timedelta(days=5),
        registration_closes_at=now + timedelta(days=20),
    )
    db_session.add(edition)
    await db_session.flush()
    policy = EditionPolicy(
        edition_id=edition.id,
        version=1,
        is_current=True,
        platform_fee_bps=200,
        platform_fee_exempt_under_paise=0,
    )
    db_session.add(policy)
    fee = 29900
    platform_fee, charged = calculate_platform_fee(fee, policy)
    assert platform_fee > 0 and charged == fee + platform_fee

    category = RegistrationCategory(
        edition_id=edition.id,
        code=f"cat-{uuid.uuid4().hex[:6]}",
        name="Delegate",
        fee_paise=fee,
        enabled=True,
        required_documents=[],
    )
    db_session.add(category)
    email = f"spy-fee-{uuid.uuid4().hex[:6]}@test.local"
    payer = User(
        email=email,
        email_normalized=email,
        full_name="Fee Payer",
        email_verified=True,
        status="active",
        google_sub=f"spy-{uuid.uuid4().hex[:8]}",
    )
    db_session.add(payer)
    await db_session.flush()

    order = PaymentOrder(
        edition_id=edition.id,
        user_id=payer.id,
        purpose="college_registration",
        amount_paise=charged,
        platform_fee_paise=platform_fee,
        status="paid",
        paid_at=now,
    )
    db_session.add(order)
    await db_session.flush()
    db_session.add(
        PaymentTransaction(
            order_id=order.id,
            gateway_payment_id=f"pay_fee_{order.id.hex[:10]}",
            amount_paise=charged,
            status="captured",
        )
    )
    row = CollegeRegistration(
        edition_id=edition.id,
        user_id=payer.id,
        category_id=category.id,
        category_code=category.code,
        category_name=category.name,
        full_name=payer.full_name,
        email=email,
        college_name="Test College",
        fee_paise=fee,
        payment_status="paid",
        verification_status="approved",
        refund_status="not_initiated",
        order_id=order.id,
        registration_number=f"CR-{uuid.uuid4().hex[:8].upper()}",
    )
    db_session.add(row)
    await db_session.commit()

    # The pass collected the fee, not the fee plus the service charge.
    assert await college._collected_paise(db_session, row) == fee
    assert refundable_basis(order) == fee
    assert await college._refundable_paise(db_session, row) == fee

    # Asking for the whole charge is refused; asking for the fee goes through.
    from app.core.errors import ValidationFailed

    with pytest.raises(ValidationFailed):
        await college.initiate_refund(
            db_session,
            None,
            row,
            None,
            "system",
            amount_paise=charged,
            note="too much",
        )
    # Nothing was written (the cap is checked before any row is created), so the
    # same session can carry on to the accepted request. Rolling back here would
    # expire ``row`` and the next read would fire lazy IO outside a greenlet.

    refund = await college.initiate_refund(
        db_session,
        None,
        row,
        None,
        "system",
        amount_paise=fee,
        note="service charge kept",
    )
    await db_session.commit()
    assert int(refund.amount_paise) == fee
    assert refund.status == "pending"
    assert refund.gateway_refund_id is None
