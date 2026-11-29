"""Partial settlement keeps the registration state and refund_id consistent."""

from __future__ import annotations

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.models.commerce import ConventionPass, Refund
from app.models.registration import CollegeRegistration
from app.services import payments as payment_service
from tests.lifecycle_helpers import (
    edition_ctx,
    enable_payments,
    login_admin,
    post_webhook,
    refund_event,
    register_paid,
    registration_row,
)

pytestmark = pytest.mark.asyncio

BASE = "/api/v1/editions"


async def _initiate(client: AsyncClient, edition_id: str, reg_id, amount: int, note: str):
    return await client.post(
        f"{BASE}/{edition_id}/admin/registration/{reg_id}/refund",
        json={
            "action": "initiate",
            "amountPaise": amount,
            "reasonCode": "requested_by_participant",
            "note": note,
        },
    )


async def _pending_refund(db, order_id) -> Refund:
    db.expire_all()
    return (
        await db.execute(
            select(Refund)
            .where(Refund.order_id == order_id, Refund.status == "pending")
            .order_by(Refund.created_at.desc())
        )
    ).scalars().first()


async def _processed_refunds(db, order_id) -> list[Refund]:
    db.expire_all()
    return list(
        (
            await db.execute(
                select(Refund)
                .where(Refund.order_id == order_id, Refund.status == "processed")
                .order_by(Refund.created_at)
            )
        ).scalars()
    )


async def _process(client: AsyncClient, edition_id: str, refund_id, amount=None):
    payload = {} if amount is None else {"amountPaise": amount}
    return await client.post(
        f"{BASE}/{edition_id}/admin/refunds/{refund_id}/process", json=payload
    )


async def test_partial_settlement_updates_refund_id_and_state(client: AsyncClient, db_session):
    ctx = await edition_ctx(client, db_session)
    email = "partial.one@test.local"
    await register_paid(client, ctx, email)
    row = await registration_row(db_session, ctx, email)
    assert row is not None
    reg_id, order_id = row.id, row.order_id
    await login_admin(client)

    first = await _initiate(client, ctx.edition_id, reg_id, 10_000, "first partial")
    assert first.status_code == 200, first.text
    rf = await _pending_refund(db_session, order_id)
    assert rf is not None
    rf_id = rf.id
    resp = await _process(client, ctx.edition_id, rf_id)
    assert resp.status_code == 200, resp.text

    processed = await _processed_refunds(db_session, order_id)
    row = await db_session.get(CollegeRegistration, reg_id)
    await db_session.refresh(row)
    assert row is not None and row.refund_status == "partially_refunded"
    assert row.payment_status == "paid"
    assert row.refund_id == processed[-1].id
    assert row.refund_amount_paise == 10_000

    second = await _initiate(client, ctx.edition_id, reg_id, 10_000, "second partial")
    assert second.status_code == 200, second.text
    rf2 = await _pending_refund(db_session, order_id)
    assert rf2 is not None and rf2.id != rf_id
    resp = await _process(client, ctx.edition_id, rf2.id)
    assert resp.status_code == 200, resp.text

    processed = await _processed_refunds(db_session, order_id)
    row = await db_session.get(CollegeRegistration, reg_id)
    await db_session.refresh(row)
    assert row is not None and row.refund_status == "partially_refunded"
    assert row.refund_id == processed[-1].id
    assert row.refund_amount_paise == 20_000


async def test_final_partial_behaves_like_full_refund(client: AsyncClient, db_session):
    ctx = await edition_ctx(client, db_session)
    email = "partial.final@test.local"
    await register_paid(client, ctx, email)
    row = await registration_row(db_session, ctx, email)
    assert row is not None
    reg_id, order_id = row.id, row.order_id
    user_id = row.user_id
    await login_admin(client)

    await _initiate(client, ctx.edition_id, reg_id, 10_000, "first")
    rf = await _pending_refund(db_session, order_id)
    assert rf is not None
    await _process(client, ctx.edition_id, rf.id)

    row = await db_session.get(CollegeRegistration, reg_id)
    await db_session.refresh(row)
    detail = await client.get(f"{BASE}/{ctx.edition_id}/admin/registration/{reg_id}")
    assert detail.status_code == 200, detail.text
    remaining = detail.json()["data"]["refundablePaise"]
    assert remaining > 0
    await _initiate(client, ctx.edition_id, reg_id, remaining, "final")
    rf2 = await _pending_refund(db_session, order_id)
    assert rf2 is not None
    resp = await _process(client, ctx.edition_id, rf2.id)
    assert resp.status_code == 200, resp.text

    row = await db_session.get(CollegeRegistration, reg_id)
    await db_session.refresh(row)
    assert row is not None and row.refund_status == "completed"
    assert row.payment_status == "refunded"
    restored_pass = (
        await db_session.execute(
            select(ConventionPass).where(
                ConventionPass.user_id == user_id,
                ConventionPass.edition_id == row.edition_id,
            )
        )
    ).scalars().first()
    assert restored_pass is None or restored_pass.status != "active"


async def test_failed_first_partial_restores_previous_state(client: AsyncClient, db_session):
    ctx = await edition_ctx(client, db_session)
    email = "partial.fail@test.local"
    await register_paid(client, ctx, email)
    row = await registration_row(db_session, ctx, email)
    assert row is not None
    reg_id, order_id = row.id, row.order_id
    await login_admin(client)

    await _initiate(client, ctx.edition_id, reg_id, 10_000, "will fail")
    rf = await _pending_refund(db_session, order_id)
    resp = await client.post(
        f"{BASE}/{ctx.edition_id}/admin/registration/{reg_id}/refund",
        json={"action": "failed", "note": "gateway rejected"},
    )
    assert resp.status_code == 200, resp.text

    row = await db_session.get(CollegeRegistration, reg_id)
    await db_session.refresh(row)
    assert row is not None and row.refund_status == "not_initiated"
    assert row.refund_id is None
    assert row.refund_amount_paise == 0
    stored = await db_session.get(Refund, rf.id)
    await db_session.refresh(stored)
    assert stored.status == "failed"


async def test_late_failed_partial_keeps_partial_state(client: AsyncClient, db_session):
    ctx = await edition_ctx(client, db_session)
    email = "partial.latefail@test.local"
    await register_paid(client, ctx, email)
    row = await registration_row(db_session, ctx, email)
    assert row is not None
    reg_id, order_id = row.id, row.order_id
    await login_admin(client)

    await _initiate(client, ctx.edition_id, reg_id, 10_000, "first")
    rf = await _pending_refund(db_session, order_id)
    await _process(client, ctx.edition_id, rf.id)
    processed = await _processed_refunds(db_session, order_id)

    await _initiate(client, ctx.edition_id, reg_id, 10_000, "second")
    resp = await client.post(
        f"{BASE}/{ctx.edition_id}/admin/registration/{reg_id}/refund",
        json={"action": "failed", "note": "gateway rejected"},
    )
    assert resp.status_code == 200, resp.text

    row = await db_session.get(CollegeRegistration, reg_id)
    await db_session.refresh(row)
    assert row is not None and row.refund_status == "partially_refunded"
    assert row.refund_id == processed[-1].id
    assert row.refund_amount_paise == 10_000


async def test_webhook_partial_sync_and_replay(client: AsyncClient, db_session, monkeypatch):
    ctx = await edition_ctx(client, db_session)
    email = "partial.webhook@test.local"
    await register_paid(client, ctx, email)
    row = await registration_row(db_session, ctx, email)
    assert row is not None
    reg_id, order_id = row.id, row.order_id
    user_id = row.user_id

    enable_payments(monkeypatch)
    spy_calls: list[tuple[str, int]] = []

    def spy(payment_id, amount_paise, idempotency_key=None):
        spy_calls.append((payment_id, int(amount_paise)))
        return "rfnd_partial_1"

    monkeypatch.setattr(payment_service, "_gateway_refund_sync", spy)
    monkeypatch.setattr(
        payment_service,
        "dispatch_payment_telegram_alert",
        lambda *a, **k: None,
        raising=False,
    )

    await login_admin(client)
    await _initiate(client, ctx.edition_id, reg_id, 10_000, "live partial")
    rf = await _pending_refund(db_session, order_id)
    resp = await _process(client, ctx.edition_id, rf.id)
    assert resp.status_code == 200, resp.text
    row = await db_session.get(CollegeRegistration, reg_id)
    await db_session.refresh(row)
    assert row is not None and row.refund_status == "processing"

    body = refund_event("rfnd_partial_1")
    assert (await post_webhook(client, body)).status_code == 200
    assert (await post_webhook(client, body)).status_code == 200  # replay

    processed = await _processed_refunds(db_session, order_id)
    row = await db_session.get(CollegeRegistration, reg_id)
    await db_session.refresh(row)
    assert row is not None and row.refund_status == "partially_refunded"
    assert row.refund_id == processed[-1].id
    assert row.payment_status == "paid"
    assert len(spy_calls) == 1
    assert (
        await db_session.execute(
            select(ConventionPass).where(ConventionPass.user_id == user_id)
        )
    ).scalars().first() is not None


async def test_partial_settlement_note_shows_dropped_amount(client: AsyncClient, db_session):
    ctx = await edition_ctx(client, db_session)
    email = "partial.note@test.local"
    await register_paid(client, ctx, email)
    row = await registration_row(db_session, ctx, email)
    assert row is not None
    reg_id, order_id = row.id, row.order_id
    await login_admin(client)

    await _initiate(client, ctx.edition_id, reg_id, 10_000, "desk queued ten")
    rf = await _pending_refund(db_session, order_id)
    resp = await _process(client, ctx.edition_id, rf.id, amount=4_000)
    assert resp.status_code == 200, resp.text

    processed = await _processed_refunds(db_session, order_id)
    assert len(processed) == 1
    note = processed[0].reason_note or ""
    assert "Partial settlement" in note
    assert "60.00" in note