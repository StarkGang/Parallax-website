"""Participant cancellation requests: approve, reject, withdraw and edge cases.

The money rules are not re-tested here: approval must go through the existing
cancellation/refund-queue code, so these tests assert the hand-off (pending
refund, reason code, untouched pass) rather than recomputing amounts.
"""

from __future__ import annotations

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.models.cancellation import CancellationRequest
from app.models.commerce import AuditLog, Refund, Registration, Ticket
from app.models.registration import CollegeRegistration, RegistrationNotification
from app.models.user import User
from tests.test_compliance_deadlines import (
    ADMIN,
    _edition,
    _fresh_event,
    _login,
    _paid_registration,
)

REASON = "I have a clashing university examination on that morning."


async def _seat(
    client: AsyncClient,
    db_session,
    *,
    email: str,
    price_paise: int = 30000,
    title: str = "Cancellation Workflow Event",
):
    """A paid event seat owned by ``email``, plus its order id."""
    await _login(client, email)
    edition = await _edition(client)
    edition_id = edition["id"]
    await _paid_registration(client, edition_id, email)
    event = await _fresh_event(
        db_session, uuid.UUID(edition_id), title=title, price_paise=price_paise
    )
    added = await client.post(
        f"/api/v1/editions/{edition_id}/registrations",
        json={"eventIds": [str(event.id)]},
    )
    assert added.status_code in (200, 201), added.text
    registration_id = uuid.UUID(added.json()["data"]["registrations"][0]["id"])
    order_id = uuid.UUID(added.json()["data"]["order"]["orderId"])
    paid = await client.post(
        f"/api/v1/editions/{edition_id}/payments/{order_id}/mock"
    )
    assert paid.status_code == 200, paid.text
    return edition_id, event, registration_id, order_id


async def _request(client: AsyncClient, edition_id: str, registration_id, reason=REASON):
    return await client.post(
        f"/api/v1/editions/{edition_id}/registrations/{registration_id}/cancellation-request",
        json={"reason": reason},
    )


@pytest.mark.asyncio
async def test_request_creates_pending_and_keeps_seat_and_pass(
    client: AsyncClient, db_session
):
    email = "cancel.request@test.local"
    edition_id, _event, reg_id, _order_id = await _seat(
        client, db_session, email=email
    )

    # A reason is required and must say something.
    short = await _request(client, edition_id, reg_id, reason="exam")
    assert short.status_code in (400, 422), short.text

    first = await _request(client, edition_id, reg_id)
    assert first.status_code == 200, first.text
    body = first.json()["data"]
    assert body["status"] == "pending"
    assert body["reason"] == REASON
    assert body["amountPaise"] == 30000

    db_session.expire_all()
    seat = await db_session.get(Registration, reg_id)
    assert seat.status == "confirmed", "a pending request must not release the seat"
    assert seat.cancelled_at is None
    ticket = (
        await db_session.execute(
            select(Ticket).where(Ticket.registration_id == reg_id)
        )
    ).scalars().first()
    assert ticket is not None and ticket.status in ("active", "valid")
    user = (
        await db_session.execute(select(User).where(User.email == email))
    ).scalars().first()
    pass_row = (
        await db_session.execute(
            select(CollegeRegistration).where(CollegeRegistration.user_id == user.id)
        )
    ).scalars().first()
    assert pass_row is not None
    assert pass_row.verification_status != "rejected"
    assert pass_row.payment_status in ("paid", "completed")

    # Only one open request per seat.
    duplicate = await _request(client, edition_id, reg_id)
    assert duplicate.status_code == 409, duplicate.text
    assert "REQUEST_ALREADY_OPEN" in duplicate.text

    # The participant is told it is a request, not a cancellation.
    notice = (
        await db_session.execute(
            select(RegistrationNotification).where(
                RegistrationNotification.kind == "cancellation_request_received"
            )
        )
    ).scalars().all()
    assert notice, "the participant must be notified when a request is received"

    # The list exposes the pending state and blocks a second offer.
    listed = await client.get(f"/api/v1/editions/{edition_id}/registrations")
    assert listed.status_code == 200, listed.text
    row = next(r for r in listed.json()["data"] if r["id"] == str(reg_id))
    assert row["cancellationRequest"]["status"] == "pending"
    assert row["canRequestCancellation"] is False


@pytest.mark.asyncio
async def test_admin_approve_queues_refund_and_releases_seat(
    client: AsyncClient, db_session
):
    email = "cancel.approve@test.local"
    edition_id, _event, reg_id, order_id = await _seat(
        client, db_session, email=email
    )
    assert (await _request(client, edition_id, reg_id)).status_code == 200
    request_id = (
        await db_session.execute(
            select(CancellationRequest).where(
                CancellationRequest.registration_id == reg_id
            )
        )
    ).scalars().first().id

    await _login(client, ADMIN, role="admin")
    queue = await client.get(
        f"/api/v1/editions/{edition_id}/admin/registration/cancellation-requests"
    )
    assert queue.status_code == 200, queue.text
    rows = queue.json()["data"]
    assert any(row["id"] == str(request_id) for row in rows)
    row = next(r for r in rows if r["id"] == str(request_id))
    assert row["participant"]["email"] == email
    assert row["amountPaise"] == 30000

    approved = await client.post(
        f"/api/v1/editions/{edition_id}/admin/registration/cancellation-requests/"
        f"{request_id}/approve",
        json={"note": "Approved by the desk."},
    )
    assert approved.status_code == 200, approved.text
    result = approved.json()["data"]
    assert result["status"] == "approved"
    assert result["cancelled"] is True
    assert result["refundId"], "approval must hand off to the refund queue"

    db_session.expire_all()
    seat = await db_session.get(Registration, reg_id)
    assert seat.status == "cancelled"
    assert seat.cancelled_by == "admin"
    refund = (
        await db_session.execute(
            select(Refund).where(Refund.order_id == order_id)
        )
    ).scalars().first()
    assert refund is not None
    assert refund.status == "pending", "approval queues money; it never pays out"
    assert refund.reason_code == "user_cancellation"

    request_row = await db_session.get(CancellationRequest, request_id)
    assert request_row.status == "approved"
    assert request_row.decided_by is not None
    assert request_row.refund_id == refund.id

    audit = (
        await db_session.execute(
            select(AuditLog).where(
                AuditLog.action == "cancellation.approved",
                # Other tests approve requests too; only this request's row
                # speaks for this approval.
                AuditLog.resource_id == str(request_id),
            )
        )
    ).scalars().all()
    assert audit, "the approval must be audited"

    notice = (
        await db_session.execute(
            select(RegistrationNotification).where(
                RegistrationNotification.kind == "cancellation_request_approved"
            )
        )
    ).scalars().all()
    assert notice

    # The pass itself is untouched: this flow only cancels event seats.
    user = (
        await db_session.execute(select(User).where(User.email == email))
    ).scalars().first()
    pass_row = (
        await db_session.execute(
            select(CollegeRegistration).where(CollegeRegistration.user_id == user.id)
        )
    ).scalars().first()
    assert pass_row.verification_status != "rejected"

    # A second click cannot cancel or refund twice.
    again = await client.post(
        f"/api/v1/editions/{edition_id}/admin/registration/cancellation-requests/"
        f"{request_id}/approve",
        json={},
    )
    assert again.status_code == 409, again.text
    assert "ALREADY_DECIDED" in again.text
    db_session.expire_all()
    refunds = (
        await db_session.execute(select(Refund).where(Refund.order_id == order_id))
    ).scalars().all()
    assert len(refunds) == 1


@pytest.mark.asyncio
async def test_reject_needs_note_and_leaves_registration_untouched(
    client: AsyncClient, db_session
):
    email = "cancel.reject@test.local"
    edition_id, _event, reg_id, _order_id = await _seat(
        client, db_session, email=email
    )
    assert (await _request(client, edition_id, reg_id)).status_code == 200
    request_id = (
        await db_session.execute(
            select(CancellationRequest).where(
                CancellationRequest.registration_id == reg_id
            )
        )
    ).scalars().first().id

    await _login(client, ADMIN, role="admin")
    missing = await client.post(
        f"/api/v1/editions/{edition_id}/admin/registration/cancellation-requests/"
        f"{request_id}/reject",
        json={"note": ""},
    )
    assert missing.status_code in (400, 422), missing.text

    rejected = await client.post(
        f"/api/v1/editions/{edition_id}/admin/registration/cancellation-requests/"
        f"{request_id}/reject",
        json={"note": "Your team depends on this seat."},
    )
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["data"]["status"] == "rejected"

    db_session.expire_all()
    seat = await db_session.get(Registration, reg_id)
    assert seat.status == "confirmed"
    assert (
        await db_session.execute(select(Refund).where(Refund.order_id == _order_id))
    ).scalars().first() is None

    notice = (
        await db_session.execute(
            select(RegistrationNotification).where(
                RegistrationNotification.kind == "cancellation_request_rejected"
            )
        )
    ).scalars().all()
    assert notice
    assert "expected to attend" in notice[0].body
    assert "Your team depends on this seat." in notice[0].body

    # A rejected item can be asked about again; only a pending one cannot.
    await _login(client, email)
    again = await _request(client, edition_id, reg_id)
    assert again.status_code == 200, again.text


@pytest.mark.asyncio
async def test_participant_can_withdraw_and_pass_stays_active(
    client: AsyncClient, db_session
):
    email = "cancel.withdraw@test.local"
    edition_id, _event, reg_id, _order_id = await _seat(
        client, db_session, email=email
    )
    created = await _request(client, edition_id, reg_id)
    request_id = created.json()["data"]["id"]

    withdrawn = await client.delete(
        f"/api/v1/editions/{edition_id}/cancellation-requests/{request_id}"
    )
    assert withdrawn.status_code == 200, withdrawn.text
    assert withdrawn.json()["data"]["status"] == "withdrawn"

    db_session.expire_all()
    seat = await db_session.get(Registration, reg_id)
    assert seat.status == "confirmed"
    notice = (
        await db_session.execute(
            select(RegistrationNotification).where(
                RegistrationNotification.kind == "cancellation_request_withdrawn"
            )
        )
    ).scalars().all()
    assert notice

    # Withdrawing twice is refused: only a pending request can be withdrawn.
    twice = await client.delete(
        f"/api/v1/editions/{edition_id}/cancellation-requests/{request_id}"
    )
    assert twice.status_code == 409, twice.text


@pytest.mark.asyncio
async def test_approval_after_seat_refunded_closes_request_instead_of_refunding_twice(
    client: AsyncClient, db_session
):
    email = "cancel.race@test.local"
    edition_id, _event, reg_id, order_id = await _seat(
        client, db_session, email=email
    )
    assert (await _request(client, edition_id, reg_id)).status_code == 200
    request_id = (
        await db_session.execute(
            select(CancellationRequest).where(
                CancellationRequest.registration_id == reg_id
            )
        )
    ).scalars().first().id

    # The desk cancels the seat directly (mirrors the admin force-cancel path).
    await _login(client, ADMIN, role="admin")
    forced = await client.post(
        f"/api/v1/editions/{edition_id}/admin/registrations/{reg_id}/force-cancel",
        json={"reason": "Removed for a rules violation", "issueRefund": True, "force": True},
    )
    assert forced.status_code == 200, forced.text

    db_session.expire_all()
    pending = await db_session.get(CancellationRequest, request_id)
    assert pending.status == "superseded", "a direct cancel closes the open request"

    # If another path already refunded the seat, approving must not refund again.
    refunds_before = (
        await db_session.execute(select(Refund).where(Refund.order_id == order_id))
    ).scalars().all()
    assert refunds_before, "force-cancel with a refund should have queued one"
    approved = await client.post(
        f"/api/v1/editions/{edition_id}/admin/registration/cancellation-requests/"
        f"{request_id}/approve",
        json={},
    )
    assert approved.status_code == 409, approved.text
    db_session.expire_all()
    refunds_after = (
        await db_session.execute(select(Refund).where(Refund.order_id == order_id))
    ).scalars().all()
    assert len(refunds_after) == len(refunds_before)


@pytest.mark.asyncio
async def test_event_cancel_supersedes_pending_request(client: AsyncClient, db_session):
    email = "cancel.eventclosed@test.local"
    edition_id, event, reg_id, _order_id = await _seat(
        client, db_session, email=email, title="Cancelled By Organisers"
    )
    assert (await _request(client, edition_id, reg_id)).status_code == 200

    await _login(client, ADMIN, role="admin")
    closed = await client.patch(
        f"/api/v1/editions/{edition_id}/admin/events/{event.id}",
        json={
            "categoryId": str(event.category_id),
            "slug": event.slug,
            "title": event.title,
            "summary": event.summary,
            "format": event.format,
            "baseValuePaise": event.base_value_paise,
            "addonPricePaise": event.addon_price_paise,
            "startsAt": event.starts_at.isoformat(),
            "endsAt": event.ends_at.isoformat(),
            "status": "cancelled",
        },
    )
    assert closed.status_code == 200, closed.text

    db_session.expire_all()
    row = (
        await db_session.execute(
            select(CancellationRequest).where(
                CancellationRequest.registration_id == reg_id
            )
        )
    ).scalars().first()
    assert row.status == "superseded"
    assert row.decision_note
