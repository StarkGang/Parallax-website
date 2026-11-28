"""Every way an admin can move refund money, and what each path must undo.

The finance panel has four entry points (create a refund, settle a pending one,
force-cancel a seat with a refund, refund a cancelled seat) plus system cascades
(event/edition cancellation, rejection, compliance expiry) that queue pending
rows for the desk. All of them end in ``payment_service.refund_order`` or
``college_registrations.initiate_refund``, and all of them must leave the same
facts behind: money returned once, the entitlement that was paid for removed,
the order status matching the money, and a ledger row someone can act on.
"""

import uuid
from datetime import UTC, datetime

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select

from app.models.commerce import (
    PaymentOrder,
    PaymentTransaction,
    Refund,
    Registration,
    Ticket,
)
from app.models.registration import CollegeRegistration
from app.models.user import User

from tests.lifecycle_helpers import enable_payments


async def _edition(client: AsyncClient) -> dict:
    resp = await client.get("/api/v1/public/editions/current")
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


async def _event(client: AsyncClient, edition_id: str) -> dict:
    rows = (
        await client.get(f"/api/v1/editions/{edition_id}/admin/events")
    ).json()["data"]
    assert rows
    return rows[0]


async def _user(db, tag: str) -> User:
    email = f"{tag}.{uuid.uuid4().hex[:6]}@test.local"
    row = User(
        email=email,
        email_normalized=email,
        full_name=f"{tag} attendee",
        status="active",
        email_verified=True,
    )
    db.add(row)
    await db.flush()
    return row


async def _order(
    db,
    edition_id: str,
    user_id: uuid.UUID,
    amount_paise: int,
    *,
    purpose: str = "registration",
    status: str = "paid",
) -> PaymentOrder:
    order = PaymentOrder(
        edition_id=uuid.UUID(str(edition_id)),
        user_id=user_id,
        purpose=purpose,
        amount_paise=amount_paise,
        status=status,
        paid_at=datetime.now(UTC),
    )
    db.add(order)
    await db.flush()
    db.add(
        PaymentTransaction(
            order_id=order.id,
            gateway_payment_id=f"pay_{uuid.uuid4().hex[:12]}",
            amount_paise=amount_paise,
            status="captured",
            captured_at=datetime.now(UTC),
        )
    )
    await db.flush()
    return order


async def _seat(
    db,
    edition_id: str,
    user_id: uuid.UUID,
    event_id: str,
    fee_paise: int,
    order_id: uuid.UUID,
    *,
    kind: str = "addon",
) -> Registration:
    reg = Registration(
        edition_id=uuid.UUID(str(edition_id)),
        event_id=uuid.UUID(str(event_id)),
        user_id=user_id,
        kind=kind,
        fee_paise=fee_paise,
        order_id=order_id,
        status="confirmed",
        registration_number=f"PX-{uuid.uuid4().hex[:8].upper()}",
    )
    db.add(reg)
    await db.flush()
    return reg


async def _refund_rows(client: AsyncClient, edition_id: str, order_id: uuid.UUID) -> list[dict]:
    resp = await client.get(f"/api/v1/editions/{edition_id}/admin/refunds")
    assert resp.status_code == 200, resp.text
    return [r for r in resp.json()["data"] if r["orderId"] == str(order_id)]


async def _payment_row(client: AsyncClient, edition_id: str, order_id: uuid.UUID) -> dict:
    resp = await client.get(f"/api/v1/editions/{edition_id}/admin/payments")
    assert resp.status_code == 200, resp.text
    return next(r for r in resp.json()["data"] if r["id"] == str(order_id))


async def _approve(
    client: AsyncClient, edition_id: str, refund_id, amount_paise: int | None = None
) -> dict:
    """Approve a queued refund - the one place in the system money moves."""
    body = {} if amount_paise is None else {"amountPaise": amount_paise}
    resp = await client.post(
        f"/api/v1/editions/{edition_id}/admin/refunds/{refund_id}/process", json=body
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


@pytest.mark.asyncio
async def test_ledger_full_refund_reports_actual_amount_and_tears_down_the_seat(
    admin_client: AsyncClient, db_session
):
    """The finance sheet's "Refund" button, full amount."""
    edition = await _edition(admin_client)
    eid = edition["id"]
    event = await _event(admin_client, eid)
    user = await _user(db_session, "refund.full")
    order = await _order(db_session, eid, user.id, 20000)
    order_id = order.id

    seat = await _seat(db_session, eid, user.id, event["id"], 20000, order.id)
    seat_id = seat.id

    await db_session.commit()

    resp = await admin_client.post(
        f"/api/v1/editions/{eid}/admin/refunds",
        json={
            "orderId": str(order_id),
            "amountPaise": 20000,
            "reasonCode": "requested_by_participant",
            "reasonNote": "Attendee asked to withdraw",
        },
    )
    assert resp.status_code in (200, 201), resp.text
    requested = resp.json()["data"]
    # Typing an amount only queues the request: no money has moved yet.
    assert requested["status"] == "pending"
    assert requested["amountPaise"] == 20000
    db_session.expire_all()
    assert (await db_session.get(PaymentOrder, order_id)).status == "paid"

    settled = await _approve(admin_client, eid, requested["refundId"])
    assert settled["status"] == "processed"

    db_session.expire_all()
    assert (await db_session.get(PaymentOrder, order_id)).status == "refunded"
    assert (await db_session.get(Registration, seat_id)).status == "cancelled"

    row = await _payment_row(admin_client, eid, order_id)
    assert row["displayStatus"] == "refunded"
    assert row["refundablePaise"] == 0

    ledger = await _refund_rows(admin_client, eid, order_id)
    assert len(ledger) == 1
    assert ledger[0]["status"] == "processed"
    assert ledger[0]["amountPaise"] == 20000
    assert ledger[0]["reasonLabel"] == "Requested by participant"
    assert ledger[0]["requestedByName"]
    assert ledger[0]["gatewayRefundId"]


@pytest.mark.asyncio
async def test_ledger_partial_then_remainder_keeps_the_seat_until_the_end(
    admin_client: AsyncClient, db_session
):
    edition = await _edition(admin_client)
    eid = edition["id"]
    event = await _event(admin_client, eid)
    user = await _user(db_session, "refund.partial")
    order = await _order(db_session, eid, user.id, 35000)
    order_id = order.id

    seat = await _seat(db_session, eid, user.id, event["id"], 35000, order.id)
    seat_id = seat.id

    await db_session.commit()

    first = await admin_client.post(
        f"/api/v1/editions/{eid}/admin/refunds",
        json={
            "orderId": str(order_id),
            "amountPaise": 10000,
            "reasonCode": "requested_by_participant",
        },
    )
    assert first.status_code in (200, 201), first.text
    assert first.json()["data"]["amountPaise"] == 10000
    assert first.json()["data"]["status"] == "pending"
    await _approve(admin_client, eid, first.json()["data"]["refundId"])

    db_session.expire_all()
    assert (await db_session.get(PaymentOrder, order_id)).status == "paid"
    assert (await db_session.get(Registration, seat_id)).status == "confirmed"
    row = await _payment_row(admin_client, eid, order_id)
    assert row["displayStatus"] == "partially_refunded"
    assert row["refundablePaise"] == 25000

    second = await admin_client.post(
        f"/api/v1/editions/{eid}/admin/refunds",
        json={
            "orderId": str(order_id),
            "amountPaise": 25000,
            "reasonCode": "requested_by_participant",
        },
    )
    assert second.status_code in (200, 201), second.text
    await _approve(admin_client, eid, second.json()["data"]["refundId"])

    db_session.expire_all()
    assert (await db_session.get(PaymentOrder, order_id)).status == "refunded"
    assert (await db_session.get(Registration, seat_id)).status == "cancelled"
    ledger = await _refund_rows(admin_client, eid, order_id)
    assert sum(int(r["amountPaise"]) for r in ledger) == 35000
    assert all(r["orderRemainingPaise"] == 0 for r in ledger)


@pytest.mark.asyncio
async def test_ledger_refund_is_capped_by_the_order_and_says_so(
    admin_client: AsyncClient, db_session
):
    """A college registration may own two orders; one order can only return its own money.

    The desk asked for INR 200 on an order that holds INR 100 while the
    registration as a whole still holds INR 300. The gateway can only refund the
    order, so the response must report the smaller real amount.
    """
    edition = await _edition(admin_client)
    eid = edition["id"]
    user = await _user(db_session, "refund.cap")
    category_id = uuid.uuid4()
    base = await _order(db_session, eid, user.id, 10000, purpose="college_registration")
    base_id = base.id

    delta = await _order(db_session, eid, user.id, 20000, purpose="college_registration_delta")
    delta_id = delta.id

    # A college registration ties both orders to one desk record.
    reg = CollegeRegistration(
        edition_id=uuid.UUID(str(eid)),
        user_id=user.id,
        category_id=category_id,
        category_code="test",
        category_name="Test category",
        full_name=user.full_name,
        email=user.email,
        college_name="Test College",
        fee_paise=30000,
        payment_status="paid",
        verification_status="approved",
        order_id=base.id,
        registration_number=f"CR-{uuid.uuid4().hex[:8].upper()}",
    )
    db_session.add(reg)
    await db_session.flush()
    delta.linked_record_id = reg.id
    await db_session.commit()

    resp = await admin_client.post(
        f"/api/v1/editions/{eid}/admin/refunds",
        json={
            "orderId": str(base_id),
            "amountPaise": 20000,
            "reasonCode": "requested_by_participant",
        },
    )
    assert resp.status_code in (200, 201), resp.text
    assert resp.json()["data"]["amountPaise"] == 10000
    assert resp.json()["data"]["remainingPaise"] == 0
    await _approve(admin_client, eid, resp.json()["data"]["refundId"])

    db_session.expire_all()
    assert (await db_session.get(PaymentOrder, base_id)).status == "refunded"
    assert (await db_session.get(PaymentOrder, delta_id)).status == "paid"


@pytest.mark.asyncio
async def test_settling_a_pending_request_keeps_who_asked_and_who_approved(
    admin_client: AsyncClient, db_session
):
    """A queued cascade refund names the requester; the approver is separate."""
    edition = await _edition(admin_client)
    eid = edition["id"]
    event = await _event(admin_client, eid)
    user = await _user(db_session, "refund.requester")
    cashier = await _user(db_session, "refund.cashier")
    order = await _order(db_session, eid, user.id, 50000)
    order_id = order.id

    seat = await _seat(db_session, eid, user.id, event["id"], 50000, order.id)
    seat_id = seat.id

    pending = Refund(
        order_id=order.id,
        amount_paise=50000,
        reason_code="booking_cancelled",
        reason_note="Booking cancelled by the venue",
        status="pending",
        requested_by=cashier.id,
    )
    db_session.add(pending)
    await db_session.commit()
    pending_id = pending.id

    settled = await admin_client.post(
        f"/api/v1/editions/{eid}/admin/refunds/{pending_id}/process",
        json={},
    )
    assert settled.status_code == 200, settled.text
    assert settled.json()["data"]["status"] == "processed"

    ledger = await _refund_rows(admin_client, eid, order_id)
    assert len(ledger) == 1
    row = ledger[0]
    assert row["status"] == "processed"
    assert row["requestedByName"] == cashier.full_name
    assert row["approvedByName"] is not None
    assert row["approvedByName"] != cashier.full_name

    db_session.expire_all()
    assert (await db_session.get(PaymentOrder, order_id)).status == "refunded"
    assert (await db_session.get(Registration, seat_id)).status == "cancelled"


@pytest.mark.asyncio
async def test_partial_settlement_drops_the_remainder_and_leaves_it_refundable(
    admin_client: AsyncClient, db_session
):
    edition = await _edition(admin_client)
    eid = edition["id"]
    event = await _event(admin_client, eid)
    user = await _user(db_session, "refund.slice")
    order = await _order(db_session, eid, user.id, 50000)
    order_id = order.id

    seat = await _seat(db_session, eid, user.id, event["id"], 50000, order.id)
    seat_id = seat.id

    pending = Refund(
        order_id=order.id,
        amount_paise=50000,
        reason_code="attendee_cancelled",
        reason_note="Asked to withdraw",
        status="pending",
        requested_by=user.id,
    )
    db_session.add(pending)
    await db_session.commit()
    pending_id = pending.id

    slice_resp = await admin_client.post(
        f"/api/v1/editions/{eid}/admin/refunds/{pending_id}/process",
        json={"amountPaise": 20000},
    )
    assert slice_resp.status_code == 200, slice_resp.text
    assert slice_resp.json()["data"]["amountPaise"] == 20000

    db_session.expire_all()
    assert (await db_session.get(PaymentOrder, order_id)).status == "paid"
    assert (await db_session.get(Registration, seat_id)).status == "confirmed"
    row = await _payment_row(admin_client, eid, order_id)
    assert row["refundablePaise"] == 30000
    ledger = await _refund_rows(admin_client, eid, order_id)
    assert len(ledger) == 1
    assert ledger[0]["amountPaise"] == 20000

    # The remainder is still reachable from the finance sheet.
    rest = await admin_client.post(
        f"/api/v1/editions/{eid}/admin/refunds",
        json={
            "orderId": str(order_id),
            "amountPaise": 30000,
            "reasonCode": "requested_by_participant",
        },
    )
    assert rest.status_code in (200, 201), rest.text
    await _approve(admin_client, eid, rest.json()["data"]["refundId"])
    db_session.expire_all()
    assert (await db_session.get(PaymentOrder, order_id)).status == "refunded"
    assert (await db_session.get(Registration, seat_id)).status == "cancelled"


@pytest.mark.asyncio
async def test_settling_more_than_the_request_is_refused_and_changes_nothing(
    admin_client: AsyncClient, db_session
):
    edition = await _edition(admin_client)
    eid = edition["id"]
    user = await _user(db_session, "refund.oversettle")
    order = await _order(db_session, eid, user.id, 30000)
    order_id = order.id

    pending = Refund(
        order_id=order.id,
        amount_paise=10000,
        reason_code="other",
        status="pending",
        requested_by=user.id,
    )
    db_session.add(pending)
    await db_session.commit()
    pending_id = pending.id

    resp = await admin_client.post(
        f"/api/v1/editions/{eid}/admin/refunds/{pending_id}/process",
        json={"amountPaise": 20000},
    )
    assert resp.status_code == 422, resp.text

    db_session.expire_all()
    still = await db_session.get(Refund, pending_id)
    assert still is not None and still.status == "pending"
    assert (await db_session.get(PaymentOrder, order_id)).status == "paid"


@pytest.mark.asyncio
async def test_a_failed_gateway_refund_is_retryable_exactly_once(
    admin_client: AsyncClient, db_session
):
    """A failed refund must not count as returned money, and must be retryable."""
    edition = await _edition(admin_client)
    eid = edition["id"]
    event = await _event(admin_client, eid)
    user = await _user(db_session, "refund.retry")
    order = await _order(db_session, eid, user.id, 20000)
    order_id = order.id

    seat = await _seat(db_session, eid, user.id, event["id"], 20000, order.id)
    seat_id = seat.id

    failed = Refund(
        order_id=order.id,
        amount_paise=20000,
        reason_code="requested_by_participant",
        status="failed",
        gateway_refund_id="rfnd_failed_opaque",
        requested_by=user.id,
    )
    db_session.add(failed)
    await db_session.commit()
    failed_id = failed.id

    # The failed attempt did not move money, so the full order is still refundable.
    row = await _payment_row(admin_client, eid, order_id)
    assert row["refundablePaise"] == 20000

    retried = await admin_client.post(
        f"/api/v1/editions/{eid}/admin/refunds/{failed_id}/process",
        json={},
    )
    assert retried.status_code == 200, retried.text
    assert retried.json()["data"]["status"] == "processed"

    db_session.expire_all()
    assert (await db_session.get(PaymentOrder, order_id)).status == "refunded"
    assert (await db_session.get(Registration, seat_id)).status == "cancelled"
    committed = (
        await db_session.execute(
            select(func.coalesce(func.sum(Refund.amount_paise), 0)).where(
                Refund.order_id == order.id,
                Refund.status.in_(["pending", "processing", "processed"]),
            )
        )
    ).scalar()
    assert int(committed) == 20000


@pytest.mark.asyncio
async def test_processing_refund_can_be_synced_to_settled(admin_client: AsyncClient, db_session):
    edition = await _edition(admin_client)
    eid = edition["id"]
    user = await _user(db_session, "refund.sync")
    order = await _order(db_session, eid, user.id, 15000)
    order_id = order.id

    inflight = Refund(
        order_id=order.id,
        amount_paise=15000,
        reason_code="requested_by_participant",
        status="processing",
        gateway_refund_id="rfnd_mock_awaiting",
        requested_by=user.id,
    )
    db_session.add(inflight)
    await db_session.commit()
    inflight_id = inflight.id

    synced = await admin_client.post(
        f"/api/v1/editions/{eid}/admin/refunds/{inflight_id}/process",
        json={},
    )
    assert synced.status_code == 200, synced.text
    assert synced.json()["data"]["status"] == "processed"

    db_session.expire_all()
    stored = await db_session.get(Refund, inflight_id)
    assert stored.status == "processed"
    assert stored.processed_at is not None

    # A settled refund cannot be settled again.
    again = await admin_client.post(
        f"/api/v1/editions/{eid}/admin/refunds/{inflight_id}/process",
        json={},
    )
    assert again.status_code == 409, again.text


@pytest.mark.asyncio
async def test_refund_webhook_failure_restores_the_order_for_a_later_retry(
    admin_client: AsyncClient, db_session, monkeypatch
):
    """A refund.failed webhook for an event seat must not strand the money.

    When a live gateway refund is accepted, the seat is cancelled and the order
    flips to "refunded" immediately. If the gateway then reports failure, the
    order has to go back to "paid" or nobody can ever refund that money again.
    """
    from app.services.college_registrations import sync_gateway_refund

    edition = await _edition(admin_client)
    eid = edition["id"]
    event = await _event(admin_client, eid)
    user = await _user(db_session, "refund.webhook")
    order = await _order(db_session, eid, user.id, 20000)
    order_id = order.id

    seat = await _seat(db_session, eid, user.id, event["id"], 20000, order.id)
    seat_id = seat.id


    # The state refund_order leaves behind when a live gateway accepts the refund
    # and the seat has already been taken back.
    order.status = "refunded"
    seat.status = "cancelled"
    inflight = Refund(
        order_id=order.id,
        amount_paise=20000,
        reason_code="requested_by_participant",
        status="processing",
        gateway_refund_id="rfnd_live_1",
        requested_by=user.id,
    )
    db_session.add(inflight)
    await db_session.commit()
    inflight_id = inflight.id

    await sync_gateway_refund(db_session, "rfnd_live_1", failed=True)
    await db_session.commit()
    db_session.expire_all()

    stored = await db_session.get(Refund, inflight_id)
    assert stored.status == "failed"
    assert (await db_session.get(PaymentOrder, order_id)).status == "paid"

    # And the finance desk can now actually return the money.
    row = await _payment_row(admin_client, eid, order_id)
    assert row["refundablePaise"] == 20000
    retry = await admin_client.post(
        f"/api/v1/editions/{eid}/admin/refunds",
        json={
            "orderId": str(order_id),
            "amountPaise": 20000,
            "reasonCode": "requested_by_participant",
        },
    )
    assert retry.status_code in (200, 201), retry.text
    await _approve(admin_client, eid, retry.json()["data"]["refundId"])
    db_session.expire_all()
    assert (await db_session.get(PaymentOrder, order_id)).status == "refunded"


@pytest.mark.asyncio
async def test_refund_webhook_processed_marks_the_order_settled(
    admin_client: AsyncClient, db_session
):
    from app.services.college_registrations import sync_gateway_refund

    edition = await _edition(admin_client)
    eid = edition["id"]
    event = await _event(admin_client, eid)
    user = await _user(db_session, "refund.webhook.ok")
    order = await _order(db_session, eid, user.id, 12000)
    order_id = order.id

    seat = await _seat(db_session, eid, user.id, event["id"], 12000, order.id)
    seat_id = seat.id
    # ``refund_order`` takes the seat back as soon as a live gateway accepts a
    # full refund, so the seat is already cancelled while the money settles.
    seat.status = "cancelled"

    inflight = Refund(
        order_id=order.id,
        amount_paise=12000,
        reason_code="requested_by_participant",
        status="processing",
        gateway_refund_id="rfnd_live_ok",
        requested_by=user.id,
    )
    db_session.add(inflight)
    await db_session.commit()
    inflight_id = inflight.id

    await sync_gateway_refund(db_session, "rfnd_live_ok")
    await db_session.commit()
    db_session.expire_all()

    assert (await db_session.get(Refund, inflight_id)).status == "processed"
    assert (await db_session.get(PaymentOrder, order_id)).status == "refunded"
    assert (await db_session.get(Registration, seat_id)).status == "cancelled"
    ledger = await _refund_rows(admin_client, eid, order_id)
    assert ledger[0]["status"] == "processed"


@pytest.mark.asyncio
async def test_a_processing_refund_blocks_a_second_one_for_the_same_money(
    admin_client: AsyncClient, db_session
):
    edition = await _edition(admin_client)
    eid = edition["id"]
    user = await _user(db_session, "refund.double")
    order = await _order(db_session, eid, user.id, 40000)
    order_id = order.id

    db_session.add(
        Refund(
            order_id=order.id,
            amount_paise=40000,
            reason_code="requested_by_participant",
            status="processing",
            gateway_refund_id="rfnd_inflight_1",
            requested_by=user.id,
        )
    )
    await db_session.commit()

    resp = await admin_client.post(
        f"/api/v1/editions/{eid}/admin/refunds",
        json={
            "orderId": str(order_id),
            "amountPaise": 40000,
            "reasonCode": "requested_by_participant",
        },
    )
    assert resp.status_code == 422, resp.text
    assert "refundable" in resp.text.lower()


@pytest.mark.asyncio
async def test_refund_endpoints_are_scoped_to_their_edition(admin_client: AsyncClient, db_session):
    edition = await _edition(admin_client)
    eid = edition["id"]
    user = await _user(db_session, "refund.scope")
    order = await _order(db_session, str(uuid.uuid4()), user.id, 10000)
    order_id = order.id

    pending = Refund(
        order_id=order.id,
        amount_paise=10000,
        reason_code="other",
        status="pending",
        requested_by=user.id,
    )
    db_session.add(pending)
    await db_session.commit()
    pending_id = pending.id

    create = await admin_client.post(
        f"/api/v1/editions/{eid}/admin/refunds",
        json={
            "orderId": str(order_id),
            "amountPaise": 10000,
            "reasonCode": "other",
        },
    )
    assert create.status_code == 404, create.text

    settle = await admin_client.post(
        f"/api/v1/editions/{eid}/admin/refunds/{pending_id}/process",
        json={},
    )
    assert settle.status_code == 404, settle.text

    db_session.expire_all()
    still = await db_session.get(Refund, pending_id)
    assert still.status == "pending"
    assert (await db_session.get(PaymentOrder, order_id)).status == "paid"


@pytest.mark.asyncio
async def test_live_gateway_refund_releases_the_seat_at_issuance(
    admin_client: AsyncClient, db_session, monkeypatch
):
    """The bank can take days; the seat cannot wait for it.

    A refund that has been issued is final from the attendee's side: the seat,
    ticket and pass go immediately, exactly like a company that will not let you
    keep using a product while your money is on its way back. The panel says
    "refund in flight" until the gateway confirms the money landed.
    """
    from app.services import payments as payment_service
    from app.services import tickets as ticket_service

    enable_payments(monkeypatch)
    monkeypatch.setattr(
        payment_service,
        "_gateway_refund_sync",
        lambda payment_id, amount, receipt: "rfnd_live_accepted",
    )

    edition = await _edition(admin_client)
    eid = edition["id"]
    event = await _event(admin_client, eid)
    user = await _user(db_session, "refund.live")
    order = await _order(db_session, eid, user.id, 20000)
    order_id = order.id
    seat = await _seat(db_session, eid, user.id, event["id"], 20000, order.id)
    seat_id = seat.id
    ticket = await ticket_service.issue_for_registration(db_session, seat)
    assert ticket is not None
    ticket_id = ticket.id
    ticket_status_before = ticket.status
    await db_session.commit()

    resp = await admin_client.post(
        f"/api/v1/editions/{eid}/admin/refunds",
        json={
            "orderId": str(order_id),
            "amountPaise": 20000,
            "reasonCode": "requested_by_participant",
        },
    )
    assert resp.status_code in (200, 201), resp.text
    # Queued, not issued: the seat and ticket are untouched until approval.
    assert resp.json()["data"]["status"] == "pending"

    db_session.expire_all()
    assert ticket_status_before == "active"
    assert (await db_session.get(Registration, seat_id)).status == "confirmed"

    approved = await _approve(admin_client, eid, resp.json()["data"]["refundId"])
    assert approved["status"] == "processing"

    db_session.expire_all()
    # Seat and ticket are already gone, before the money has settled.
    assert (await db_session.get(Registration, seat_id)).status == "cancelled"
    stored_ticket = await db_session.get(Ticket, ticket_id)
    assert stored_ticket.status == "revoked"

    row = await _payment_row(admin_client, eid, order_id)
    assert row["displayStatus"] == "refund_in_flight"
    assert row["inFlightRefundPaise"] == 20000
    assert row["liveSeatCount"] == 0

    # The door refuses the (now revoked) ticket; the ledger is the only place
    # the money still shows as pending.
    ledger = await _refund_rows(admin_client, eid, order_id)
    assert ledger[0]["status"] == "processing"

    # Settlement only flips the money, not the entitlement, and is idempotent.
    from app.services.college_registrations import sync_gateway_refund

    await sync_gateway_refund(db_session, "rfnd_live_accepted")
    await db_session.commit()
    db_session.expire_all()
    assert (await db_session.get(Refund, uuid.UUID(ledger[0]["id"]))).status == "processed"
    row = await _payment_row(admin_client, eid, order_id)
    assert row["displayStatus"] == "refunded"
    assert row["inFlightRefundPaise"] == 0

    # A duplicate refund.processed does not tear anything down twice.
    cancelled_at = (await db_session.get(Registration, seat_id)).cancelled_at
    await sync_gateway_refund(db_session, "rfnd_live_accepted")
    await db_session.commit()
    db_session.expire_all()
    assert (await db_session.get(Registration, seat_id)).cancelled_at == cancelled_at
    assert (await db_session.get(Ticket, ticket_id)).status == "revoked"
    ledger_after = await _refund_rows(admin_client, eid, order_id)
    assert len(ledger_after) == 1


@pytest.mark.asyncio
async def test_checkin_is_refused_while_a_full_refund_is_in_flight(
    admin_client: AsyncClient, db_session
):
    """A pending refund keeps the seat live for a moment; the door still says no."""
    from app.services import tickets as ticket_service

    edition = await _edition(admin_client)
    eid = edition["id"]
    event = await _event(admin_client, eid)
    user = await _user(db_session, "refund.gate")
    order = await _order(db_session, eid, user.id, 30000)
    order_id = order.id
    seat = await _seat(db_session, eid, user.id, event["id"], 30000, order.id)
    ticket = await ticket_service.issue_for_registration(db_session, seat)
    assert ticket is not None
    db_session.add(
        Refund(
            order_id=order.id,
            amount_paise=30000,
            reason_code="event_cancelled",
            status="pending",
            requested_by=user.id,
        )
    )
    await db_session.commit()

    refused = await admin_client.post(
        f"/api/v1/editions/{eid}/admin/checkin",
        json={
            "token": ticket_service.ticket_token_for(ticket.id),
            "eventId": event["id"],
            "scope": "event",
        },
    )
    assert refused.status_code == 409, refused.text
    assert refused.json()["error"]["code"] == "REFUND_IN_FLIGHT"

    # A partial refund is money back without giving up the seat: entry stands.
    partial_order = await _order(db_session, eid, user.id, 40000)
    partial_seat = await _seat(
        db_session, eid, user.id, event["id"], 40000, partial_order.id
    )
    partial_ticket = await ticket_service.issue_for_registration(db_session, partial_seat)
    assert partial_ticket is not None
    db_session.add(
        Refund(
            order_id=partial_order.id,
            amount_paise=5000,
            reason_code="other",
            status="pending",
            requested_by=user.id,
        )
    )
    await db_session.commit()
    admitted = await admin_client.post(
        f"/api/v1/editions/{eid}/admin/checkin",
        json={
            "token": ticket_service.ticket_token_for(partial_ticket.id),
            "eventId": event["id"],
            "scope": "event",
        },
    )
    assert admitted.status_code == 200, admitted.text
    assert admitted.json()["data"]["result"] in ("admitted", "duplicate")


@pytest.mark.asyncio
async def test_late_cancellation_partial_refund_still_takes_the_seat(
    admin_client: AsyncClient, db_session
):
    """The case the desk actually hits: remove the seat late, keep part of the fee.

    A money-only refund keeps the entitlement (goodwill). A *cancellation* with a
    partial refund must take the seat: force-remove is that path, and the money
    kept back has to stay visibly refundable afterwards.
    """
    from app.services import tickets as ticket_service

    edition = await _edition(admin_client)
    eid = edition["id"]
    event = await _event(admin_client, eid)
    user = await _user(db_session, "refund.latecancel")
    user_email = user.email
    order = await _order(db_session, eid, user.id, 50000)
    order_id = order.id
    seat = await _seat(db_session, eid, user.id, event["id"], 50000, order.id)
    seat_id = seat.id
    ticket = await ticket_service.issue_for_registration(db_session, seat)
    assert ticket is not None
    ticket_id = ticket.id
    await db_session.commit()

    # Late cancellation: half back now, half kept as the cancellation charge.
    cancelled = await admin_client.post(
        f"/api/v1/editions/{eid}/admin/registrations/{seat_id}/force-cancel",
        json={
            "reason": "Late cancellation - 50% charge retained",
            "force": True,
            "issueRefund": True,
            "refundAmountPaise": 25000,
            "refundReasonNote": "Cancelled inside the window",
        },
    )
    assert cancelled.status_code == 200, cancelled.text
    forced = cancelled.json()["data"]["refund"]
    assert forced["amountPaise"] == 25000
    # Whatever amount the operator typed, a force-cancel only queues it.
    assert forced["status"] == "pending"

    db_session.expire_all()
    # The seat is gone even though the refund was partial.
    assert (await db_session.get(Registration, seat_id)).status == "cancelled"
    assert (await db_session.get(Ticket, ticket_id)).status == "revoked"
    # Queued money has not gone back yet.
    row = await _payment_row(admin_client, eid, order_id)
    assert row["status"] == "paid"
    # Committed by the request, but not a paisa paid out yet.
    assert row["refundedPaise"] == 25000
    assert row["settledRefundPaise"] == 0
    assert row["refundablePaise"] == 25000
    assert row["displayStatus"] == "refund_pending"
    assert row["liveSeatCount"] == 0

    await _approve(admin_client, eid, forced["refundId"])
    row = await _payment_row(admin_client, eid, order_id)
    assert row["settledRefundPaise"] == 25000
    assert row["refundablePaise"] == 25000
    assert row["displayStatus"] == "partially_refunded"

    # The suite shares one database, so search rather than paging every row.
    cancelled_rows = (
        await admin_client.get(
            f"/api/v1/editions/{eid}/admin/registrations",
            params={"status": "cancelled", "q": user_email, "page_size": 200},
        )
    ).json()["data"]
    seat_row = next(
        (r for r in cancelled_rows if r["id"] == str(seat_id)), None
    )
    assert seat_row is not None, "the cancelled seat must be listed for the desk"
    assert seat_row["refundStatus"] == "partial"
    assert seat_row["refundedAmountPaise"] == 25000
    assert seat_row["isRefundable"] is True

    # The retained half can still be returned later from the same row.
    rest = await admin_client.post(
        f"/api/v1/editions/{eid}/admin/registrations/{seat_id}/refund",
        json={"amountPaise": 25000, "reasonNote": "Waived the cancellation charge"},
    )
    assert rest.status_code == 200, rest.text
    await _approve(admin_client, eid, rest.json()["data"]["refundId"])
    db_session.expire_all()
    assert (await db_session.get(PaymentOrder, order_id)).status == "refunded"
