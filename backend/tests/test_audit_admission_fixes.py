"""Door-control regressions: linked studio cards, credential admission, manual marks.

Three defects from the read-only audit are pinned here:

* a rejected (or awaiting-resubmission) registration could still be admitted by
  scanning the studio card that was built from it, because the guard compared
  ``verification_status`` to ``"cancelled"`` - a value the column never holds;
* ``_admit_custom_credential`` wrote an audit row but no ``AttendanceRecord``, so
  admitted card holders never appeared in attendance and a repeat scan was
  always "admitted" instead of "already checked in";
* the manual-attendance pre-check ignored ``scope``, so a participant with both
  a gate scan and a lunch scan on the same day made the query return two rows
  and ``scalar_one_or_none()`` raised ``MultipleResultsFound`` (HTTP 500).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.models.commerce import AttendanceRecord, ConventionPass
from app.models.registration import CollegeRegistration
from app.models.user import User
from tests.lifecycle_helpers import (
    admin_reject,
    edition_ctx,
    login_admin,
    register_paid,
)

pytestmark = pytest.mark.asyncio


async def _card_for(admin_client: AsyncClient, edition_id: str, registration: dict) -> dict:
    resp = await admin_client.post(
        f"/api/v1/editions/{edition_id}/admin/custom-credentials",
        json={
            "name": registration["fullName"].upper(),
            "role": "College Student",
            "registrationId": registration["id"],
        },
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


async def _scan(admin_client: AsyncClient, edition_id: str, token: str) -> tuple[int, dict]:
    resp = await admin_client.post(
        f"/api/v1/editions/{edition_id}/admin/checkin",
        json={"token": token, "day": "2026-03-14"},
    )
    return resp.status_code, resp.json()


async def test_rejected_registration_is_denied_through_its_linked_card(
    admin_client: AsyncClient, db_session
) -> None:
    """A rejection without a refund leaves payment_status "paid" - the door must still shut."""
    ctx = await edition_ctx(admin_client, db_session)
    email = "card.rejected@test.local"
    registration = await register_paid(admin_client, ctx, email)

    await login_admin(admin_client)
    # initiate_refund=False is the path that leaves no refund row, so
    # refund_in_flight() cannot save us here.
    await admin_reject(admin_client, ctx, registration["id"], initiate_refund=False)
    card = await _card_for(admin_client, str(ctx.edition_id), registration)

    db_session.expire_all()
    row = await db_session.get(CollegeRegistration, uuid.UUID(registration["id"]))
    assert row is not None
    assert row.verification_status == "rejected"
    assert row.refund_status == "not_initiated"
    assert row.payment_status in ("paid", "completed")

    status, body = await _scan(admin_client, str(ctx.edition_id), card["token"])
    assert status == 409, body
    assert body["error"]["code"] == "PASS_NOT_ACTIVE"

    # The typed printed ID takes the same path and must be refused too.
    status, body = await _scan(admin_client, str(ctx.edition_id), card["code"])
    assert status == 409, body
    assert body["error"]["code"] == "PASS_NOT_ACTIVE"


async def test_registration_awaiting_resubmission_is_denied_through_its_linked_card(
    admin_client: AsyncClient, db_session
) -> None:
    ctx = await edition_ctx(admin_client, db_session)
    email = "card.resubmit@test.local"
    registration = await register_paid(admin_client, ctx, email)

    await login_admin(admin_client)
    asked = await admin_client.post(
        f"/api/v1/editions/{ctx.edition_id}/admin/registration/"
        f"{registration['id']}/request-documents",
        json={"documents": ["college_id"], "message": "College ID is unreadable."},
    )
    assert asked.status_code == 200, asked.text

    db_session.expire_all()
    row = await db_session.get(CollegeRegistration, uuid.UUID(registration["id"]))
    assert row is not None and row.verification_status == "resubmission_required"

    card = await _card_for(admin_client, str(ctx.edition_id), registration)
    status, body = await _scan(admin_client, str(ctx.edition_id), card["token"])
    assert status == 409, body
    assert body["error"]["code"] == "PASS_NOT_ACTIVE"


async def test_cancelled_pass_stops_its_linked_card(
    admin_client: AsyncClient, db_session
) -> None:
    """Rejection is not the only way a pass dies; a cancelled pass blocks the card."""
    ctx = await edition_ctx(admin_client, db_session)
    email = "card.cancelled.pass@test.local"
    registration = await register_paid(admin_client, ctx, email)

    await login_admin(admin_client)
    card = await _card_for(admin_client, str(ctx.edition_id), registration)

    user_pass = (
        await db_session.execute(
            select(ConventionPass).where(
                ConventionPass.edition_id == ctx.edition_uuid,
                ConventionPass.user_id
                == (
                    await db_session.execute(
                        select(CollegeRegistration.user_id).where(
                            CollegeRegistration.id == uuid.UUID(registration["id"])
                        )
                    )
                ).scalar_one(),
            )
        )
    ).scalars().first()
    assert user_pass is not None
    user_pass.status = "cancelled"
    await db_session.commit()

    status, body = await _scan(admin_client, str(ctx.edition_id), card["token"])
    assert status == 409, body
    assert body["error"]["code"] == "PASS_NOT_ACTIVE"


async def test_linked_card_scan_records_attendance_and_repeats_are_duplicates(
    admin_client: AsyncClient, db_session
) -> None:
    """An admitted card holder belongs in attendance_records, keyed by their user."""
    ctx = await edition_ctx(admin_client, db_session)
    email = "card.attendance@test.local"
    registration = await register_paid(admin_client, ctx, email)

    await login_admin(admin_client)
    card = await _card_for(admin_client, str(ctx.edition_id), registration)

    day = "2026-03-14"
    status, body = await _scan(admin_client, str(ctx.edition_id), card["token"])
    assert status == 200, body
    assert body["data"]["result"] == "admitted"
    first_seen = body["data"]["checkedInAt"]

    db_session.expire_all()
    reg_row = await db_session.get(CollegeRegistration, uuid.UUID(registration["id"]))
    assert reg_row is not None
    rows = list(
        (
            await db_session.execute(
                select(AttendanceRecord).where(
                    AttendanceRecord.user_id == reg_row.user_id,
                    AttendanceRecord.edition_id == ctx.edition_uuid,
                    AttendanceRecord.day == day,
                    AttendanceRecord.event_id.is_(None),
                    AttendanceRecord.scope == "pass",
                )
            )
        ).scalars()
    )
    assert len(rows) == 1, "the card admission must write exactly one attendance row"
    stored = rows[0]
    assert stored.result == "admitted"
    assert stored.ticket_id is None
    assert stored.checked_in_by is not None

    # A second scan of the same card is "already checked in", and it reports the
    # stored time rather than the current clock.
    status, body = await _scan(admin_client, str(ctx.edition_id), card["token"])
    assert status == 200, body
    assert body["data"]["result"] == "duplicate"
    assert body["data"]["checkedInAt"] == first_seen


def _new_user(email: str) -> User:
    return User(
        email=email,
        email_normalized=email,
        full_name="Door Test",
        email_verified=True,
        status="active",
        google_sub=f"door-{uuid.uuid4().hex[:12]}",
    )


async def test_manual_attendance_survives_a_pass_and_a_lunch_row(
    admin_client: AsyncClient, db_session
) -> None:
    """Gate + lunch scans both store event_id NULL; the manual mark must not 500."""
    ctx = await edition_ctx(admin_client, db_session)
    user = _new_user("manual.attendance@test.local")
    db_session.add(user)
    await db_session.commit()

    day = "2026-03-15"
    for scope in ("pass", "lunch"):
        db_session.add(
            AttendanceRecord(
                edition_id=ctx.edition_uuid,
                user_id=user.id,
                event_id=None,
                scope=scope,
                day=day,
                result="admitted",
                checked_in_at=datetime.now(UTC),
            )
        )
    await db_session.commit()

    await login_admin(admin_client)
    resp = await admin_client.post(
        f"/api/v1/editions/{ctx.edition_id}/admin/attendance/mark",
        json={"userId": str(user.id), "day": day},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["data"]["result"] == "duplicate"

    # And the "pass" row is the one it matched, not the lunch row.
    db_session.expire_all()
    returned_id = resp.json()["data"]["id"]
    matched = await db_session.get(AttendanceRecord, uuid.UUID(returned_id))
    assert matched is not None and matched.scope == "pass"

    # A different, genuinely absent person still gets a new row.
    other = _new_user("manual.attendance.other@test.local")
    db_session.add(other)
    await db_session.commit()
    resp = await admin_client.post(
        f"/api/v1/editions/{ctx.edition_id}/admin/attendance/mark",
        json={"userId": str(other.id), "day": day},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["data"]["result"] == "admitted"
