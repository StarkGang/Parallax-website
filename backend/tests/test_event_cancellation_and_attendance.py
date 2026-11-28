import uuid
from datetime import UTC, datetime

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.models.commerce import PaymentOrder, PaymentTransaction, Registration
from app.models.edition import Event
from app.models.user import User


async def _current_edition(client: AsyncClient) -> dict:
    resp = await client.get("/api/v1/public/editions/current")
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


@pytest.mark.asyncio
async def test_admin_force_cancel_and_refund_and_roster(
    admin_client: AsyncClient, db_session
):
    edition = await _current_edition(admin_client)
    edition_id = edition["id"]

    # 1. Look up or create a test event registration
    events_resp = await admin_client.get(f"/api/v1/editions/{edition_id}/admin/events")
    assert events_resp.status_code == 200, events_resp.text
    events = events_resp.json()["data"]
    assert len(events) > 0
    test_event = events[0]
    test_event_id = test_event["id"]

    # Get a test user
    test_user = (await db_session.execute(select(User).limit(1))).scalars().first()
    assert test_user is not None
    user_id = test_user.id

    # Create a paid PaymentOrder
    order = PaymentOrder(
        edition_id=uuid.UUID(edition_id),
        user_id=user_id,
        purpose="registration",
        amount_paise=50000,
        status="paid",
    )
    db_session.add(order)
    await db_session.flush()
    db_session.add(
        PaymentTransaction(
            order_id=order.id,
            gateway_payment_id=f"pay_test_{order.id.hex[:10]}",
            amount_paise=order.amount_paise,
            status="captured",
        )
    )
    await db_session.flush()

    # Create a test registration for this user linked to the order
    reg = Registration(
        edition_id=uuid.UUID(edition_id),
        event_id=uuid.UUID(test_event_id),
        user_id=user_id,
        kind="addon",
        fee_paise=50000,
        order_id=order.id,
        status="confirmed",
        registration_number=f"PX-TEST-{uuid.uuid4().hex[:6].upper()}",
    )
    db_session.add(reg)
    await db_session.commit()
    reg_id = str(reg.id)

    # 2. Check event roster endpoint
    roster_resp = await admin_client.get(
        f"/api/v1/editions/{edition_id}/admin/events/{test_event_id}/roster"
    )
    assert roster_resp.status_code == 200, roster_resp.text
    roster_data = roster_resp.json()["data"]
    assert "roster" in roster_data
    assert roster_data["totalRegistered"] >= 1

    # 3. Test Manual Checkin from Roster
    mark_resp = await admin_client.post(
        f"/api/v1/editions/{edition_id}/admin/attendance/mark",
        json={"userId": str(user_id), "eventId": test_event_id},
    )
    assert mark_resp.status_code == 200, mark_resp.text
    att_rec = mark_resp.json()["data"]
    assert att_rec["result"] == "admitted"
    attendance_id = att_rec["id"]

    # Duplicate check
    dup_resp = await admin_client.post(
        f"/api/v1/editions/{edition_id}/admin/attendance/mark",
        json={"userId": str(user_id), "eventId": test_event_id},
    )
    assert dup_resp.status_code == 200, dup_resp.text
    assert dup_resp.json()["data"]["result"] == "duplicate"

    # Revoke / Undo attendance
    del_resp = await admin_client.delete(
        f"/api/v1/editions/{edition_id}/admin/attendance/{attendance_id}"
    )
    assert del_resp.status_code == 200, del_resp.text
    assert del_resp.json()["data"]["revoked"] is True

    # 4. Test Force Cancel with validation: Refund cannot exceed paid fee
    fail_cancel = await admin_client.post(
        f"/api/v1/editions/{edition_id}/admin/registrations/{reg_id}/force-cancel",
        json={
            "reason": "Removed due to violation",
            # The fixture event starts within the cancellation window.
            "force": True,
            "issueRefund": True,
            "refundAmountPaise": 60000,  # Exceeds 50000 fee
        },
    )
    # Should fail validation because refund amount exceeds paid fee
    assert fail_cancel.status_code in (400, 422)

    # Cancel with valid partial refund (e.g. 25000 paise = ₹250)
    ok_cancel = await admin_client.post(
        f"/api/v1/editions/{edition_id}/admin/registrations/{reg_id}/force-cancel",
        json={
            "reason": "Removed from event by administration: Rule violation",
            "force": True,
            "issueRefund": True,
            "refundAmountPaise": 25000,
            "refundReasonNote": "Partial refund on removal",
        },
    )
    assert ok_cancel.status_code == 200, ok_cancel.text
    res = ok_cancel.json()["data"]
    assert res["status"] == "cancelled"
    assert res["cancelledBy"] == "admin"
    assert "Rule violation" in res["cancellationReason"]
    # Force-cancel only queues the request, whatever amount was typed.
    assert res["refund"]["amountPaise"] == 25000
    assert res["refund"]["status"] == "pending"

    queue = (
        await admin_client.get(f"/api/v1/editions/{edition_id}/admin/refunds")
    ).json()["data"]
    first_request = next(
        row for row in queue if row["id"] == res["refund"]["refundId"]
    )
    assert first_request["status"] == "pending"

    # 5. Finance approves the queued request, then a second tranche is asked for.
    settle = await admin_client.post(
        f"/api/v1/editions/{edition_id}/admin/refunds/{res['refund']['refundId']}/process",
        json={},
    )
    assert settle.status_code == 200, settle.text

    refund_more = await admin_client.post(
        f"/api/v1/editions/{edition_id}/admin/registrations/{reg_id}/refund",
        json={"amountPaise": 25000, "reasonNote": "Second tranche refund"},
    )
    assert refund_more.status_code == 200, refund_more.text
    assert refund_more.json()["data"]["amountPaise"] == 25000
    assert refund_more.json()["data"]["status"] == "pending"
    assert refund_more.json()["data"]["remainingRefundablePaise"] == 0
    second_settle = await admin_client.post(
        f"/api/v1/editions/{edition_id}/admin/refunds/"
        f"{refund_more.json()['data']['refundId']}/process",
        json={},
    )
    assert second_settle.status_code == 200, second_settle.text

    # 6. Test GET /registrations with status=cancelled
    list_cancelled = await admin_client.get(
        f"/api/v1/editions/{edition_id}/admin/registrations?status=cancelled"
    )
    assert list_cancelled.status_code == 200, list_cancelled.text
    cancelled_data = list_cancelled.json()["data"]
    assert len(cancelled_data) >= 1
    target_row = next(r for r in cancelled_data if r["id"] == reg_id)
    assert target_row["status"] == "cancelled"
    assert target_row["cancelledBy"] == "admin"
    assert target_row["refundedAmountPaise"] == 50000
    # A cancelled seat that had its money returned must say so: the old row
    # looked identical to one the attendee simply dropped.
    assert target_row["refundStatus"] == "refunded"

    # 7. The ledger row has to explain itself: whose money, what was bought and
    # a readable reason. An order UUID alone is not actionable.
    ledger = await admin_client.get(f"/api/v1/editions/{edition_id}/admin/refunds")
    assert ledger.status_code == 200, ledger.text
    refund_rows = [
        row for row in ledger.json()["data"] if row["orderId"] == str(order.id)
    ]
    assert len(refund_rows) == 2
    assert all(row["userName"] == test_user.full_name for row in refund_rows)
    assert all(row["userEmail"] == test_user.email for row in refund_rows)
    assert all(row["purposeLabel"] == "Event registration" for row in refund_rows)
    assert all(row["contextTitle"] == test_event["title"] for row in refund_rows)
    assert all(row["orderAmountPaise"] == 50000 for row in refund_rows)
    assert all(row["orderRemainingPaise"] == 0 for row in refund_rows)
    assert all(row["reasonLabel"] for row in refund_rows)
    assert any(row["reasonLabel"] == "Force-removed by admin" for row in refund_rows)
    assert all(row["gatewayRefundId"] for row in refund_rows)
    assert all(row["canProcess"] is False for row in refund_rows)

    # 8. The payments table must not call a fully refunded order "paid".
    payments = await admin_client.get(f"/api/v1/editions/{edition_id}/admin/payments")
    assert payments.status_code == 200, payments.text
    order_row = next(
        row for row in payments.json()["data"] if row["id"] == str(order.id)
    )
    assert order_row["refundedPaise"] == 50000
    assert order_row["refundablePaise"] == 0
    assert order_row["displayStatus"] == "refunded"
    assert order_row["liveSeatCount"] == 0


@pytest.mark.asyncio
async def test_multi_seat_order_refund_story_is_consistent(
    admin_client: AsyncClient, db_session
):
    """One order, two seats: refund one seat, then the other.

    The finance panel used to keep saying "paid" after the first refund and then
    offer to refund the rest with no hint that it would take the still-live seat
    with it. This pins the money and the wording both.
    """
    edition = await _current_edition(admin_client)
    edition_id = edition["id"]

    events = (
        await admin_client.get(f"/api/v1/editions/{edition_id}/admin/events")
    ).json()["data"]
    assert len(events) >= 2
    first_event, second_event = events[0], events[1]

    user = (await db_session.execute(select(User).limit(1))).scalars().first()
    assert user is not None

    order = PaymentOrder(
        edition_id=uuid.UUID(edition_id),
        user_id=user.id,
        purpose="registration",
        amount_paise=35000,
        status="paid",
    )
    db_session.add(order)
    await db_session.flush()
    db_session.add(
        PaymentTransaction(
            order_id=order.id,
            gateway_payment_id=f"pay_test_{order.id.hex[:10]}",
            amount_paise=35000,
            status="captured",
        )
    )

    regs = []
    for event, fee in ((first_event, 20000), (second_event, 15000)):
        reg = Registration(
            edition_id=uuid.UUID(edition_id),
            event_id=uuid.UUID(event["id"]),
            user_id=user.id,
            kind="addon",
            fee_paise=fee,
            order_id=order.id,
            status="confirmed",
            registration_number=f"PX-MULTI-{uuid.uuid4().hex[:6].upper()}",
        )
        db_session.add(reg)
        regs.append(reg)
    await db_session.commit()
    first_id, second_id = str(regs[0].id), str(regs[1].id)

    # 1. Remove the first seat with its full fee refunded.
    cancel = await admin_client.post(
        f"/api/v1/editions/{edition_id}/admin/registrations/{first_id}/force-cancel",
        json={
            "reason": "Seat 1 removed by administration",
            "force": True,
            "issueRefund": True,
        },
    )
    assert cancel.status_code == 200, cancel.text
    assert cancel.json()["data"]["refund"]["amountPaise"] == 20000
    assert cancel.json()["data"]["refund"]["status"] == "pending"
    settle_first = await admin_client.post(
        f"/api/v1/editions/{edition_id}/admin/refunds/"
        f"{cancel.json()['data']['refund']['refundId']}/process",
        json={},
    )
    assert settle_first.status_code == 200, settle_first.text

    payments = (
        await admin_client.get(f"/api/v1/editions/{edition_id}/admin/payments")
    ).json()["data"]
    row = next(r for r in payments if r["id"] == str(order.id))
    assert row["refundedPaise"] == 20000
    assert row["refundablePaise"] == 15000
    assert row["displayStatus"] == "partially_refunded"
    assert row["liveSeatCount"] == 1

    # 2. The live seat cannot have its whole fee handed back while it is held.
    blocked = await admin_client.post(
        f"/api/v1/editions/{edition_id}/admin/registrations/{second_id}/refund",
        json={"amountPaise": 15000},
    )
    assert blocked.status_code == 409, blocked.text
    assert blocked.json()["error"]["code"] == "REGISTRATION_STILL_LIVE"

    # A partial goodwill refund on a live seat is still allowed.
    partial = await admin_client.post(
        f"/api/v1/editions/{edition_id}/admin/registrations/{second_id}/refund",
        json={"amountPaise": 5000, "reasonNote": "Service recovery"},
    )
    assert partial.status_code == 200, partial.text
    assert partial.json()["data"]["status"] == "pending"
    settle_partial = await admin_client.post(
        f"/api/v1/editions/{edition_id}/admin/refunds/"
        f"{partial.json()['data']['refundId']}/process",
        json={},
    )
    assert settle_partial.status_code == 200, settle_partial.text

    # 3. Removing the second seat returns the rest, and the order is now closed.
    cancel_second = await admin_client.post(
        f"/api/v1/editions/{edition_id}/admin/registrations/{second_id}/force-cancel",
        json={
            "reason": "Seat 2 removed by administration",
            "force": True,
            "issueRefund": True,
        },
    )
    assert cancel_second.status_code == 200, cancel_second.text
    assert cancel_second.json()["data"]["refund"]["amountPaise"] == 10000
    assert cancel_second.json()["data"]["refund"]["status"] == "pending"
    settle_second = await admin_client.post(
        f"/api/v1/editions/{edition_id}/admin/refunds/"
        f"{cancel_second.json()['data']['refund']['refundId']}/process",
        json={},
    )
    assert settle_second.status_code == 200, settle_second.text

    payments = (
        await admin_client.get(f"/api/v1/editions/{edition_id}/admin/payments")
    ).json()["data"]
    row = next(r for r in payments if r["id"] == str(order.id))
    assert row["refundedPaise"] == 35000
    assert row["refundablePaise"] == 0
    assert row["displayStatus"] == "refunded"
    assert row["liveSeatCount"] == 0

    ledger = (
        await admin_client.get(f"/api/v1/editions/{edition_id}/admin/refunds")
    ).json()["data"]
    rows = [r for r in ledger if r["orderId"] == str(order.id)]
    assert sum(int(r["amountPaise"]) for r in rows) == 35000
    assert all(r["orderRemainingPaise"] == 0 for r in rows)

    cancelled = (
        await admin_client.get(
            f"/api/v1/editions/{edition_id}/admin/registrations?status=cancelled"
        )
    ).json()["data"]
    for reg_id in (first_id, second_id):
        reg_row = next(r for r in cancelled if r["id"] == reg_id)
        assert reg_row["refundStatus"] == "refunded"
