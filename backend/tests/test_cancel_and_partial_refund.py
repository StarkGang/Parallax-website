"""Cancel a registration and refund only part of the money in one action."""

from __future__ import annotations

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.models.commerce import AuditLog, ConventionPass, Refund
from app.models.registration import (
    CollegeRegistration,
    RegistrationCategory,
    RegistrationNotification,
)
from app.services import college_registrations as svc
from tests.lifecycle_helpers import (
    edition_ctx,
    login,
    login_admin,
    register_paid,
    registration_row,
)

pytestmark = pytest.mark.asyncio

BASE = "/api/v1/editions"


async def _cancel(client: AsyncClient, edition_id: str, reg_id, amount: int, note="cancel partial"):
    return await client.post(
        f"{BASE}/{edition_id}/admin/registration/{reg_id}/refund",
        json={
            "action": "initiate",
            "amountPaise": amount,
            "note": note,
            "reasonCode": "cancellation_fee_retained",
            "cancelRegistration": True,
        },
    )


async def _pending(db, order_id) -> Refund | None:
    db.expire_all()
    return (
        await db.execute(
            select(Refund)
            .where(Refund.order_id == order_id, Refund.status == "pending")
            .order_by(Refund.created_at.desc())
        )
    ).scalars().first()


async def _process(client: AsyncClient, edition_id: str, refund_id, amount=None):
    payload = {} if amount is None else {"amountPaise": amount}
    return await client.post(
        f"{BASE}/{edition_id}/admin/refunds/{refund_id}/process", json=payload
    )


async def _detail(client: AsyncClient, edition_id: str, reg_id):
    resp = await client.get(f"{BASE}/{edition_id}/admin/registration/{reg_id}")
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


async def test_cancel_and_partial_refund(client: AsyncClient, db_session):
    ctx = await edition_ctx(client, db_session)
    email = "cancel.partial@test.local"
    await register_paid(client, ctx, email)
    row = await registration_row(db_session, ctx, email)
    assert row is not None
    reg_id, order_id, user_id = row.id, row.order_id, row.user_id
    edition_id = row.edition_id
    await login_admin(client)
    detail = await _detail(client, ctx.edition_id, reg_id)
    ceiling = detail["money"]["refundablePaise"]
    amount = ceiling - 10_000

    resp = await _cancel(client, ctx.edition_id, reg_id, amount)
    assert resp.status_code == 200, resp.text

    db_session.expire_all()
    row = await db_session.get(CollegeRegistration, reg_id)
    await db_session.refresh(row)
    assert row is not None
    assert row.verification_status == "rejected"
    assert row.rejection_code == "cancelled_partial_refund"
    assert row.payment_status == "paid"
    assert row.cancellation_fee_paise == 10_000
    assert svc.overall_state(row) == "cancelled_partial_refund"

    rf = await _pending(db_session, order_id)
    assert rf is not None and rf.amount_paise == amount
    assert rf.reason_code == "cancellation_fee_retained"

    pass_row = (
        await db_session.execute(
            select(ConventionPass).where(
                ConventionPass.user_id == user_id,
                ConventionPass.edition_id == edition_id,
            )
        )
    ).scalars().first()
    assert pass_row is None or pass_row.status != "active"

    audit = (
        await db_session.execute(
            select(AuditLog).where(
                AuditLog.resource_id == str(reg_id),
                AuditLog.action == "college_registration.cancelled_and_refunded",
            )
        )
    ).scalars().first()
    assert audit is not None

    note = (
        await db_session.execute(
            select(RegistrationNotification).where(
                RegistrationNotification.registration_id == reg_id,
                RegistrationNotification.kind == "cancelled_partial_refund",
            )
        )
    ).scalars().first()
    assert note is not None

    detail = await _detail(client, ctx.edition_id, reg_id)
    assert detail["money"]["cancellationFeeRetainedPaise"] == 10_000
    assert detail["money"]["partialSettlementRetainedPaise"] == 0


async def test_full_amount_has_no_cancellation_fee(client: AsyncClient, db_session):
    ctx = await edition_ctx(client, db_session)
    email = "cancel.full@test.local"
    await register_paid(client, ctx, email)
    row = await registration_row(db_session, ctx, email)
    assert row is not None
    reg_id, order_id = row.id, row.order_id
    await login_admin(client)
    ceiling = (await _detail(client, ctx.edition_id, reg_id))["money"]["refundablePaise"]

    resp = await _cancel(client, ctx.edition_id, reg_id, ceiling)
    assert resp.status_code == 200, resp.text

    db_session.expire_all()
    row = await db_session.get(CollegeRegistration, reg_id)
    await db_session.refresh(row)
    assert row is not None and row.cancellation_fee_paise == 0
    rf = await _pending(db_session, order_id)
    assert rf is not None and rf.amount_paise == ceiling
    detail = await _detail(client, ctx.edition_id, reg_id)
    assert detail["money"]["cancellationFeeRetainedPaise"] == 0


async def test_double_click_is_idempotent(client: AsyncClient, db_session):
    ctx = await edition_ctx(client, db_session)
    email = "cancel.double@test.local"
    await register_paid(client, ctx, email)
    row = await registration_row(db_session, ctx, email)
    assert row is not None
    reg_id, order_id = row.id, row.order_id
    await login_admin(client)
    ceiling = (await _detail(client, ctx.edition_id, reg_id))["money"]["refundablePaise"]

    first = await _cancel(client, ctx.edition_id, reg_id, ceiling - 5_000)
    assert first.status_code == 200, first.text
    second = await _cancel(client, ctx.edition_id, reg_id, ceiling - 5_000)
    assert second.status_code == 409, second.text

    db_session.expire_all()
    refunds = list(
        (
            await db_session.execute(select(Refund).where(Refund.order_id == order_id))
        ).scalars()
    )
    assert len(refunds) == 1


async def test_failed_refund_after_cancel_keeps_cancellation(client: AsyncClient, db_session):
    ctx = await edition_ctx(client, db_session)
    email = "cancel.fail@test.local"
    await register_paid(client, ctx, email)
    row = await registration_row(db_session, ctx, email)
    assert row is not None
    reg_id, order_id = row.id, row.order_id
    await login_admin(client)
    ceiling = (await _detail(client, ctx.edition_id, reg_id))["money"]["refundablePaise"]

    await _cancel(client, ctx.edition_id, reg_id, ceiling - 10_000)
    resp = await client.post(
        f"{BASE}/{ctx.edition_id}/admin/registration/{reg_id}/refund",
        json={"action": "failed", "note": "gateway rejected"},
    )
    assert resp.status_code == 200, resp.text

    db_session.expire_all()
    row = await db_session.get(CollegeRegistration, reg_id)
    await db_session.refresh(row)
    assert row is not None
    assert row.verification_status == "rejected"
    assert row.rejection_code == "cancelled_partial_refund"
    assert row.cancellation_fee_paise == 10_000
    detail = await _detail(client, ctx.edition_id, reg_id)
    assert detail["money"]["cancellationFeeRetainedPaise"] == 10_000
    assert detail["money"]["partialSettlementRetainedPaise"] == 0
    rf = await _pending(db_session, order_id)
    assert rf is None  # the failed row is no longer pending


async def test_finance_partial_settlement_keeps_cancellation_fee(client: AsyncClient, db_session):
    ctx = await edition_ctx(client, db_session)
    email = "cancel.settle@test.local"
    await register_paid(client, ctx, email)
    row = await registration_row(db_session, ctx, email)
    assert row is not None
    reg_id, order_id = row.id, row.order_id
    await login_admin(client)
    ceiling = (await _detail(client, ctx.edition_id, reg_id))["money"]["refundablePaise"]
    queued = ceiling - 10_000

    await _cancel(client, ctx.edition_id, reg_id, queued)
    rf = await _pending(db_session, order_id)
    assert rf is not None
    settled = queued - 4_000
    resp = await client.post(
        f"{BASE}/{ctx.edition_id}/admin/refunds/{rf.id}/process",
        json={"amountPaise": settled},
    )
    assert resp.status_code == 200, resp.text

    detail = await _detail(client, ctx.edition_id, reg_id)
    assert detail["money"]["cancellationFeeRetainedPaise"] == 10_000
    assert detail["money"]["partialSettlementRetainedPaise"] == 4_000
    db_session.expire_all()
    row = await db_session.get(CollegeRegistration, reg_id)
    await db_session.refresh(row)
    assert row is not None and row.cancellation_fee_paise == 10_000
    settled = (
        await db_session.execute(
            select(Refund)
            .where(Refund.order_id == order_id, Refund.status == "processed")
            .order_by(Refund.created_at.desc())
        )
    ).scalars().first()
    assert settled is not None and settled.original_amount_paise == queued


async def test_refund_only_leaves_pass_active(client: AsyncClient, db_session):
    ctx = await edition_ctx(client, db_session)
    email = "cancel.only@test.local"
    await register_paid(client, ctx, email)
    row = await registration_row(db_session, ctx, email)
    assert row is not None
    reg_id, user_id = row.id, row.user_id
    before = row.verification_status
    await login_admin(client)
    ceiling = (await _detail(client, ctx.edition_id, reg_id))["money"]["refundablePaise"]

    resp = await client.post(
        f"{BASE}/{ctx.edition_id}/admin/registration/{reg_id}/refund",
        json={
            "action": "initiate",
            "amountPaise": ceiling - 5_000,
            "note": "refund only",
            "reasonCode": "customer_request",
            "cancelRegistration": False,
        },
    )
    assert resp.status_code == 200, resp.text
    db_session.expire_all()
    row = await db_session.get(CollegeRegistration, reg_id)
    await db_session.refresh(row)
    assert row is not None and row.verification_status == before
    pass_row = (
        await db_session.execute(
            select(ConventionPass).where(
                ConventionPass.user_id == user_id,
                ConventionPass.edition_id == row.edition_id,
            )
        )
    ).scalars().first()
    assert pass_row is not None and pass_row.status == "active"


async def test_cancelled_registration_is_blocked_everywhere(client: AsyncClient, db_session):
    ctx = await edition_ctx(client, db_session)
    email = "cancel.gates@test.local"
    await register_paid(client, ctx, email)
    row = await registration_row(db_session, ctx, email)
    assert row is not None
    reg_id = row.id
    edition_id = row.edition_id
    category_id = row.category_id
    await login_admin(client)
    ceiling = (await _detail(client, ctx.edition_id, reg_id))["money"]["refundablePaise"]
    assert (await _cancel(client, ctx.edition_id, reg_id, ceiling - 5_000)).status_code == 200

    # Approve is blocked.
    resp = await client.post(
        f"{BASE}/{ctx.edition_id}/admin/registration/{reg_id}/decision",
        json={"decision": "approved"},
    )
    assert resp.status_code == 409, resp.text

    # Participant paths are blocked.
    await login(client, email)
    resp = await client.post(f"{BASE}/{ctx.edition_id}/registration/submit")
    assert resp.status_code == 409, resp.text

    other = (
        await db_session.execute(
            select(RegistrationCategory).where(
                RegistrationCategory.edition_id == edition_id,
                RegistrationCategory.id != category_id,
            )
        )
    ).scalars().first()
    assert other is not None
    from unittest.mock import MagicMock

    from app.core.errors import Conflict
    from app.models.user import User

    from app.db.session import get_session_factory

    user = (
        await db_session.execute(select(User).where(User.email == email))
    ).scalars().first()
    assert user is not None
    async with get_session_factory()() as fresh_db:
        fresh = await svc.registration_for_user(fresh_db, user.id, edition_id)
        assert fresh is not None and fresh.verification_status == "rejected"
        assert svc.is_cancelled_with_refund(fresh)
        assert svc._can_replace(fresh, allow_resubmission=True) is False
        assert svc._can_submit_documents(fresh, allow_resubmission=True) is False
        with pytest.raises(Conflict):
            await svc.request_category_change(
                fresh_db, MagicMock(), user, edition_id, other.id, None
            )

    resp = await client.post(
        f"{BASE}/{ctx.edition_id}/registration/resubmit",
        json={"documents": []},
    )
    assert resp.status_code == 409, resp.text


async def test_cancel_rolls_back_when_queueing_fails(
    client: AsyncClient, db_session, monkeypatch
):
    ctx = await edition_ctx(client, db_session)
    email = "cancel.rollback@test.local"
    await register_paid(client, ctx, email)
    row = await registration_row(db_session, ctx, email)
    assert row is not None
    reg_id, order_id = row.id, row.order_id
    before = row.verification_status
    await login_admin(client)
    ceiling = (await _detail(client, ctx.edition_id, reg_id))["money"]["refundablePaise"]

    def boom(*args, **kwargs):
        raise RuntimeError("queue failed")

    monkeypatch.setattr(svc, "_refund_or_park_pass", boom)
    with pytest.raises(RuntimeError):
        await _cancel(client, ctx.edition_id, reg_id, ceiling - 5_000)

    db_session.expire_all()
    row = await db_session.get(CollegeRegistration, reg_id)
    await db_session.refresh(row)
    assert row is not None and row.verification_status == before
    assert row.cancellation_fee_paise is None
    assert await _pending(db_session, order_id) is None


async def test_old_null_original_shows_no_partial_line(client: AsyncClient, db_session):
    ctx = await edition_ctx(client, db_session)
    email = "cancel.oldnull@test.local"
    await register_paid(client, ctx, email)
    row = await registration_row(db_session, ctx, email)
    assert row is not None
    reg_id, order_id = row.id, row.order_id
    await login_admin(client)
    ceiling = (await _detail(client, ctx.edition_id, reg_id))["money"]["refundablePaise"]
    queued = ceiling - 10_000

    await _cancel(client, ctx.edition_id, reg_id, queued)
    rf = await _pending(db_session, order_id)
    assert rf is not None
    resp = await client.post(
        f"{BASE}/{ctx.edition_id}/admin/refunds/{rf.id}/process",
        json={"amountPaise": queued - 4_000},
    )
    assert resp.status_code == 200, resp.text

    settled = (
        await db_session.execute(
            select(Refund)
            .where(Refund.order_id == order_id, Refund.status == "processed")
            .order_by(Refund.created_at.desc())
        )
    ).scalars().first()
    assert settled is not None
    settled.original_amount_paise = None
    await db_session.commit()

    detail = await _detail(client, ctx.edition_id, reg_id)
    assert detail["money"]["partialSettlementRetainedPaise"] == 0
    assert detail["money"]["cancellationFeeRetainedPaise"] == 10_000


async def test_later_goodwill_refund_reduces_cancellation_fee(
    client: AsyncClient, db_session
):
    ctx = await edition_ctx(client, db_session)
    email = "cancel.goodwill@test.local"
    await register_paid(client, ctx, email)
    row = await registration_row(db_session, ctx, email)
    assert row is not None
    reg_id, order_id = row.id, row.order_id
    await login_admin(client)
    ceiling = (await _detail(client, ctx.edition_id, reg_id))["money"]["refundablePaise"]

    await _cancel(client, ctx.edition_id, reg_id, ceiling - 10_000)
    rf = await _pending(db_session, order_id)
    assert rf is not None
    assert (await _process(client, ctx.edition_id, rf.id)).status_code == 200

    resp = await client.post(
        f"{BASE}/{ctx.edition_id}/admin/registration/{reg_id}/refund",
        json={
            "action": "initiate",
            "amountPaise": 3_000,
            "note": "goodwill",
            "reasonCode": "customer_request",
            "cancelRegistration": False,
        },
    )
    assert resp.status_code == 200, resp.text
    rf2 = await _pending(db_session, order_id)
    assert rf2 is not None
    assert (await _process(client, ctx.edition_id, rf2.id)).status_code == 200

    detail = await _detail(client, ctx.edition_id, reg_id)
    assert detail["money"]["cancellationFeeRetainedPaise"] == 7_000
    assert detail["money"]["refundedPaise"] == ceiling - 7_000
    assert detail["money"]["refundablePaise"] == 7_000
    assert detail["money"]["refundedPaise"] <= ceiling


async def test_initiate_requires_reason(client: AsyncClient, db_session):
    ctx = await edition_ctx(client, db_session)
    email = "cancel.noreason@test.local"
    await register_paid(client, ctx, email)
    row = await registration_row(db_session, ctx, email)
    assert row is not None
    reg_id = row.id
    await login_admin(client)
    resp = await client.post(
        f"{BASE}/{ctx.edition_id}/admin/registration/{reg_id}/refund",
        json={"action": "initiate", "amountPaise": 1_000, "reasonCode": "customer_request"},
    )
    assert resp.status_code == 422, resp.text


async def test_failed_refund_after_cancel_reports_status(client: AsyncClient, db_session):
    ctx = await edition_ctx(client, db_session)
    email = "cancel.failedline@test.local"
    await register_paid(client, ctx, email)
    row = await registration_row(db_session, ctx, email)
    assert row is not None
    reg_id = row.id
    await login_admin(client)
    ceiling = (await _detail(client, ctx.edition_id, reg_id))["money"]["refundablePaise"]

    await _cancel(client, ctx.edition_id, reg_id, ceiling - 10_000)
    resp = await client.post(
        f"{BASE}/{ctx.edition_id}/admin/registration/{reg_id}/refund",
        json={"action": "failed", "note": "gateway rejected"},
    )
    assert resp.status_code == 200, resp.text
    detail = await _detail(client, ctx.edition_id, reg_id)
    assert detail["money"]["refundStatus"] == "failed"
    assert detail["money"]["cancellationFeeRetainedPaise"] == 10_000


async def test_refund_on_cancelled_cannot_exceed_ceiling(client: AsyncClient, db_session):
    ctx = await edition_ctx(client, db_session)
    email = "cancel.ceiling@test.local"
    await register_paid(client, ctx, email)
    row = await registration_row(db_session, ctx, email)
    assert row is not None
    reg_id = row.id
    order_id = row.order_id
    await login_admin(client)
    ceiling = (await _detail(client, ctx.edition_id, reg_id))["money"]["refundablePaise"]

    await _cancel(client, ctx.edition_id, reg_id, ceiling - 10_000)
    rf = await _pending(db_session, order_id)
    assert rf is not None
    assert (await _process(client, ctx.edition_id, rf.id)).status_code == 200
    resp = await client.post(
        f"{BASE}/{ctx.edition_id}/admin/registration/{reg_id}/refund",
        json={
            "action": "initiate",
            "amountPaise": ceiling + 1,
            "note": "too much",
            "reasonCode": "customer_request",
        },
    )
    assert resp.status_code == 200, resp.text
    detail = await _detail(client, ctx.edition_id, reg_id)
    assert detail["money"]["refundedPaise"] <= ceiling
    rf2 = await _pending(db_session, order_id)
    assert rf2 is not None and rf2.amount_paise <= ceiling