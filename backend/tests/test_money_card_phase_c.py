"""Phase C: the money card and the refund dialog agree, with no money math in the UI."""

from __future__ import annotations

import pytest
from httpx import AsyncClient

from app.models.commerce import Refund
from app.models.registration import CollegeRegistration
from tests.lifecycle_helpers import (
    edition_ctx,
    login_admin,
    register_paid,
    registration_row,
)

pytestmark = pytest.mark.asyncio

BASE = "/api/v1/editions"


async def _detail(client: AsyncClient, edition_id: str, reg_id):
    resp = await client.get(f"{BASE}/{edition_id}/admin/registration/{reg_id}")
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


async def test_card_and_dialog_ceilings_agree(client: AsyncClient, db_session):
    ctx = await edition_ctx(client, db_session)
    email = "phasec.agree@test.local"
    await register_paid(client, ctx, email)
    row = await registration_row(db_session, ctx, email)
    assert row is not None
    await login_admin(client)
    money = (await _detail(client, ctx.edition_id, row.id))["money"]
    assert money["policyRefundablePaise"] == money["refundablePaise"]
    assert money["adjustmentPaise"] == 0
    assert money["amountMismatchPaise"] == 0


async def test_downgrade_adjustment_line(client: AsyncClient, db_session):
    ctx = await edition_ctx(client, db_session)
    email = "phasec.adjust@test.local"
    await register_paid(client, ctx, email)
    row = await registration_row(db_session, ctx, email)
    assert row is not None
    reg_id = row.id
    await login_admin(client)
    before = (await _detail(client, ctx.edition_id, reg_id))["money"]

    db_session.expire_all()
    row = await db_session.get(CollegeRegistration, reg_id)
    await db_session.refresh(row)
    row.fee_paise = int(row.fee_paise) - 5_000
    await db_session.commit()

    after = (await _detail(client, ctx.edition_id, reg_id))["money"]
    assert after["adjustmentPaise"] == 5_000
    # Charged, refunded and refundable are unchanged by a display-only adjustment.
    assert after["chargedPaise"] == before["chargedPaise"]
    assert after["refundedPaise"] == before["refundedPaise"]
    assert after["refundablePaise"] == before["refundablePaise"]


async def test_mismatch_refund_excluded_from_card(client: AsyncClient, db_session):
    ctx = await edition_ctx(client, db_session)
    email = "phasec.mismatch@test.local"
    await register_paid(client, ctx, email)
    row = await registration_row(db_session, ctx, email)
    assert row is not None
    reg_id, order_id = row.id, row.order_id
    await login_admin(client)
    before = (await _detail(client, ctx.edition_id, reg_id))["money"]

    db_session.add(
        Refund(
            order_id=order_id,
            amount_paise=5_000,
            reason_code="amount_mismatch",
            reason_note="stray capture",
            status="processed",
        )
    )
    await db_session.commit()

    after = (await _detail(client, ctx.edition_id, reg_id))["money"]
    assert after["amountMismatchPaise"] == 5_000
    assert after["refundedPaise"] == before["refundedPaise"]
    assert after["refundablePaise"] == before["refundablePaise"]
    assert after["netRetainedPaise"] == after["chargedPaise"] - after["refundedPaise"]