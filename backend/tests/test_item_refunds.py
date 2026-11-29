"""Phase D: item-based refunds link to one seat/stay and cannot be repeated."""

from __future__ import annotations

import uuid

import pytest
from httpx import AsyncClient

from app.models.commerce import Registration
from tests.lifecycle_helpers import (
    edition_ctx,
    login_admin,
    register_paid,
    registration_row,
)

pytestmark = pytest.mark.asyncio

BASE = "/api/v1/editions"


async def _refund(client, edition_id, reg_id, amount, item_id=None, note="item refund"):
    payload = {
        "action": "initiate",
        "amountPaise": amount,
        "note": note,
        "reasonCode": "customer_request",
    }
    if item_id:
        payload["itemId"] = item_id
    return await client.post(
        f"{BASE}/{edition_id}/admin/registration/{reg_id}/refund", json=payload
    )


async def _seat(db, ctx, user_id, fee_paise=5_000) -> Registration:
    reg = Registration(
        edition_id=uuid.UUID(ctx.edition_id),
        event_id=ctx.events[0].id,
        user_id=user_id,
        kind="addon",
        fee_paise=fee_paise,
        status="confirmed",
        registration_number=f"T-{uuid.uuid4().hex[:8]}",
    )
    db.add(reg)
    await db.commit()
    return reg


async def test_second_refund_for_same_item_rejected(client: AsyncClient, db_session):
    ctx = await edition_ctx(client, db_session)
    email = "item.twice@test.local"
    await register_paid(client, ctx, email)
    row = await registration_row(db_session, ctx, email)
    assert row is not None
    seat = await _seat(db_session, ctx, row.user_id)
    await login_admin(client)

    first = await _refund(client, ctx.edition_id, row.id, 3_000, f"event:{seat.id}")
    assert first.status_code == 200, first.text
    rf = first.json()["data"]["refund"]
    assert rf["itemId"] == f"event:{seat.id}"
    processed = await client.post(
        f"{BASE}/{ctx.edition_id}/admin/refunds/{rf['id']}/process", json={}
    )
    assert processed.status_code == 200, processed.text
    second = await _refund(client, ctx.edition_id, row.id, 3_000, f"event:{seat.id}")
    assert second.status_code == 422, second.text
    assert "still refundable" in second.text


async def test_item_refund_capped_at_item_paid(client: AsyncClient, db_session):
    ctx = await edition_ctx(client, db_session)
    email = "item.cap@test.local"
    await register_paid(client, ctx, email)
    row = await registration_row(db_session, ctx, email)
    assert row is not None
    seat = await _seat(db_session, ctx, row.user_id, fee_paise=5_000)
    await login_admin(client)

    resp = await _refund(client, ctx.edition_id, row.id, 6_000, f"event:{seat.id}")
    assert resp.status_code == 422, resp.text


async def test_amount_refund_unaffected(client: AsyncClient, db_session):
    ctx = await edition_ctx(client, db_session)
    email = "item.amount@test.local"
    await register_paid(client, ctx, email)
    row = await registration_row(db_session, ctx, email)
    assert row is not None
    await login_admin(client)

    resp = await _refund(client, ctx.edition_id, row.id, 1_000)
    assert resp.status_code == 200, resp.text
    detail = resp.json()["data"]
    assert detail["refunds"][0]["itemId"] is None


async def test_stay_item_and_history(client: AsyncClient, db_session):
    ctx = await edition_ctx(client, db_session)
    email = "item.stay@test.local"
    await register_paid(client, ctx, email)
    row = await registration_row(db_session, ctx, email)
    assert row is not None
    reg_id = row.id
    db_session.expire_all()
    row = await db_session.get(type(row), reg_id)
    await db_session.refresh(row)
    row.stay_fee_paise = 2_000
    await db_session.commit()
    await login_admin(client)

    first = await _refund(client, ctx.edition_id, reg_id, 1_000, "stay")
    assert first.status_code == 200, first.text
    assert first.json()["data"]["refunds"][0]["itemId"] == "stay"
    rf = first.json()["data"]["refund"]
    assert (
        await client.post(
            f"{BASE}/{ctx.edition_id}/admin/refunds/{rf['id']}/process", json={}
        )
    ).status_code == 200
    second = await _refund(client, ctx.edition_id, reg_id, 2_000, "stay")
    assert second.status_code == 422, second.text