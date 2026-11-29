"""Amount-mismatch refunds: the captured money can always be settled.

A capture that does not match the order is never fulfilled. The money is real,
so the webhook queues a refund for exactly what the gateway captured. Finance
must be able to settle it without the registration pool (derived from the
ordered amount) standing in the way, and the order must only become ``refunded``
once the gateway confirms the money moved.
"""

from __future__ import annotations

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.models.commerce import (
    ConventionPass,
    PaymentOrder,
    PaymentTransaction,
    Refund,
)
from app.services import payments as payment_service
from tests.lifecycle_helpers import (
    cheapest_category,
    edition_ctx,
    enable_payments,
    fill_profile,
    login,
    login_admin,
    post_webhook,
    payment_captured_event,
    refund_event,
    registration_row,
    upload_documents,
)

pytestmark = pytest.mark.asyncio

BASE = "/api/v1/editions"


class GatewaySpy:
    """Records every refund the gateway is asked to make."""

    def __init__(self, fail_times: int = 0) -> None:
        self.calls: list[tuple[str, int]] = []
        self.fail_times = fail_times

    def __call__(self, payment_id, amount_paise, idempotency_key=None):
        self.calls.append((payment_id, int(amount_paise)))
        if self.fail_times > 0:
            self.fail_times -= 1
            raise RuntimeError("gateway unavailable")
        return f"rfnd_spy_{uuid.uuid4().hex[:12]}"


@pytest.fixture
def gateway(monkeypatch):
    enable_payments(monkeypatch)
    spy = GatewaySpy()
    monkeypatch.setattr(payment_service, "_gateway_refund_sync", spy)
    monkeypatch.setattr(
        payment_service,
        "dispatch_payment_telegram_alert",
        lambda *a, **k: None,
        raising=False,
    )
    return spy


async def _submit_unpaid(client: AsyncClient, ctx, email: str) -> tuple[dict, dict]:
    """A real registration with a payable order that has not been captured."""
    await login(client, email)
    category = cheapest_category(ctx)
    await fill_profile(client, ctx.edition_id, category, email)
    await upload_documents(client, ctx.edition_id, category)
    resp = await client.post(f"{BASE}/{ctx.edition_id}/registration/submit")
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    return data["registration"], data["payment"]


async def _mismatch(client: AsyncClient, payment: dict, amount_paise: int) -> None:
    resp = await post_webhook(
        client,
        payment_captured_event(
            payment["gatewayOrderId"], f"pay_mm_{uuid.uuid4().hex[:10]}", amount_paise
        ),
    )
    assert resp.status_code == 200, resp.text


async def _rows(db, order_id: str) -> tuple[PaymentOrder | None, list[Refund], list[PaymentTransaction]]:
    db.expire_all()
    order = await db.get(PaymentOrder, uuid.UUID(order_id))
    refunds = list(
        (
            await db.execute(
                select(Refund).where(Refund.order_id == uuid.UUID(order_id))
            )
        ).scalars()
    )
    txs = list(
        (
            await db.execute(
                select(PaymentTransaction).where(
                    PaymentTransaction.order_id == uuid.UUID(order_id)
                )
            )
        ).scalars()
    )
    return order, refunds, txs


async def _process(client: AsyncClient, edition_id: str, refund_id) -> dict:
    resp = await client.post(
        f"{BASE}/{edition_id}/admin/refunds/{refund_id}/process", json={}
    )
    return resp


# --------------------------------------------------------------------------- #
# Captured more than ordered (live gateway)
# --------------------------------------------------------------------------- #


async def test_captured_above_order_settles_and_refunds_only_after_webhook(
    client: AsyncClient, db_session, gateway
):
    ctx = await edition_ctx(client, db_session)
    email = "mm.above@test.local"
    _, payment = await _submit_unpaid(client, ctx, email)
    order_id = payment["orderId"]
    ordered = int(payment["amountPaise"])
    captured = ordered + 10_000

    await _mismatch(client, payment, captured)
    order, refunds, txs = await _rows(db_session, order_id)
    assert order is not None and order.status == "created"
    assert len(refunds) == 1
    assert refunds[0].amount_paise == captured
    assert refunds[0].reason_code == "amount_mismatch"
    assert refunds[0].status == "pending"
    assert refunds[0].transaction_id is not None
    assert len(txs) == 1 and txs[0].amount_paise == captured

    await login_admin(client)
    resp = await _process(client, ctx.edition_id, refunds[0].id)
    assert resp.status_code == 200, resp.text
    assert gateway.calls == [(txs[0].gateway_payment_id, captured)]

    order, refunds, _ = await _rows(db_session, order_id)
    assert order is not None and order.status == "created", "not refunded before confirmation"
    assert len(refunds) == 1 and refunds[0].status == "processing"

    # The gateway confirms the money left.
    resp = await post_webhook(client, refund_event(refunds[0].gateway_refund_id))
    assert resp.status_code == 200, resp.text
    order, refunds, _ = await _rows(db_session, order_id)
    assert order is not None and order.status == "refunded"
    assert refunds[0].status == "processed"

    # Never fulfilled: no pass, registration still unpaid, no entitlement torn down.
    row = await registration_row(db_session, ctx, email)
    assert row is not None and row.payment_status != "paid"
    assert (
        await db_session.execute(
            select(ConventionPass).where(
                ConventionPass.user_id == row.user_id,
                ConventionPass.edition_id == row.edition_id,
            )
        )
    ).scalars().first() is None


# --------------------------------------------------------------------------- #
# Captured less than ordered (mock mode)
# --------------------------------------------------------------------------- #


async def test_captured_below_order_settles_in_mock_mode(client: AsyncClient, db_session):
    ctx = await edition_ctx(client, db_session)
    email = "mm.below@test.local"
    _, payment = await _submit_unpaid(client, ctx, email)
    order_id = payment["orderId"]
    captured = int(payment["amountPaise"]) - 10_000

    await _mismatch(client, payment, captured)
    _, refunds, txs = await _rows(db_session, order_id)
    assert len(refunds) == 1 and refunds[0].amount_paise == captured
    assert len(txs) == 1 and txs[0].amount_paise == captured

    await login_admin(client)
    resp = await _process(client, ctx.edition_id, refunds[0].id)
    assert resp.status_code == 200, resp.text

    order, refunds, _ = await _rows(db_session, order_id)
    assert order is not None and order.status == "refunded"
    assert len(refunds) == 1 and refunds[0].status == "processed"
    assert refunds[0].amount_paise == captured

    row = await registration_row(db_session, ctx, email)
    assert row is not None and row.payment_status != "paid"


# --------------------------------------------------------------------------- #
# Double settle and over-capture
# --------------------------------------------------------------------------- #


async def test_double_settle_creates_one_refund(client: AsyncClient, db_session):
    ctx = await edition_ctx(client, db_session)
    email = "mm.double@test.local"
    _, payment = await _submit_unpaid(client, ctx, email)
    order_id = payment["orderId"]
    captured = int(payment["amountPaise"]) + 5_000

    await _mismatch(client, payment, captured)
    _, refunds, txs = await _rows(db_session, order_id)
    refund_id = refunds[0].id

    await login_admin(client)
    first = await _process(client, ctx.edition_id, refund_id)
    assert first.status_code == 200, first.text
    second = await _process(client, ctx.edition_id, refund_id)
    assert second.status_code == 404, second.text

    order, refunds, txs = await _rows(db_session, order_id)
    assert order is not None and order.status == "refunded"
    assert len(refunds) == 1 and refunds[0].status == "processed"
    assert sum(r.amount_paise for r in refunds) == captured
    assert len(txs) == 1


async def test_refund_above_captured_is_rejected(client: AsyncClient, db_session):
    ctx = await edition_ctx(client, db_session)
    email = "mm.over@test.local"
    _, payment = await _submit_unpaid(client, ctx, email)
    order_id = payment["orderId"]
    captured = int(payment["amountPaise"]) + 5_000

    await _mismatch(client, payment, captured)
    order, refunds, txs = await _rows(db_session, order_id)
    # A second request for more than the gateway captured must be refused.
    db_session.add(
        Refund(
            order_id=order.id,
            transaction_id=txs[0].id,
            amount_paise=captured + 1,
            reason_code="amount_mismatch",
            reason_note="over-capture attempt",
            status="pending",
        )
    )
    await db_session.commit()

    await login_admin(client)
    resp = await _process(client, ctx.edition_id, refunds[0].id)
    assert resp.status_code == 422, resp.text
    assert resp.json()["error"]["code"] == "REFUND_EXCEEDS_COLLECTED"

    order, refunds, _ = await _rows(db_session, order_id)
    assert order is not None and order.status == "created"
    pending = [r for r in refunds if r.status == "pending"]
    assert len(pending) == 2, "nothing was settled"


# --------------------------------------------------------------------------- #
# Gateway failure then retry (live gateway)
# --------------------------------------------------------------------------- #


async def test_gateway_failure_then_retry_settles_once(
    client: AsyncClient, db_session, gateway
):
    gateway.fail_times = 1
    ctx = await edition_ctx(client, db_session)
    email = "mm.retry@test.local"
    _, payment = await _submit_unpaid(client, ctx, email)
    order_id = payment["orderId"]
    captured = int(payment["amountPaise"]) + 5_000

    await _mismatch(client, payment, captured)
    _, refunds, _ = await _rows(db_session, order_id)
    refund_id = refunds[0].id

    await login_admin(client)
    failed = await _process(client, ctx.edition_id, refund_id)
    assert failed.status_code == 502, failed.text
    order, refunds, _ = await _rows(db_session, order_id)
    assert order is not None and order.status == "created"
    assert len(refunds) == 1 and refunds[0].status == "pending"
    assert len(gateway.calls) == 1

    retried = await _process(client, ctx.edition_id, refund_id)
    assert retried.status_code == 200, retried.text
    assert len(gateway.calls) == 2

    order, refunds, _ = await _rows(db_session, order_id)
    assert order is not None and order.status == "created"
    assert len(refunds) == 1 and refunds[0].status == "processing"

    resp = await post_webhook(client, refund_event(refunds[0].gateway_refund_id))
    assert resp.status_code == 200, resp.text
    order, refunds, _ = await _rows(db_session, order_id)
    assert order is not None and order.status == "refunded"
    assert len(refunds) == 1 and refunds[0].status == "processed"


# --------------------------------------------------------------------------- #
# Webhook replay
# --------------------------------------------------------------------------- #


async def test_webhook_replay_creates_one_transaction_and_one_refund(
    client: AsyncClient, db_session
):
    ctx = await edition_ctx(client, db_session)
    email = "mm.replay@test.local"
    _, payment = await _submit_unpaid(client, ctx, email)
    order_id = payment["orderId"]
    captured = int(payment["amountPaise"]) + 5_000
    payment_id = f"pay_replay_{uuid.uuid4().hex[:10]}"

    body = payment_captured_event(payment["gatewayOrderId"], payment_id, captured)
    first = await post_webhook(client, body)
    assert first.status_code == 200, first.text
    # Same payment, brand-new event id: the insert must be idempotent.
    second = await post_webhook(client, body)
    assert second.status_code == 200, second.text

    order, refunds, txs = await _rows(db_session, order_id)
    assert order is not None and order.status == "created"
    assert len(txs) == 1 and txs[0].gateway_payment_id == payment_id
    assert len(refunds) == 1 and refunds[0].amount_paise == captured


# --------------------------------------------------------------------------- #
# A normal refund is unaffected
# --------------------------------------------------------------------------- #


async def test_normal_refund_still_excludes_platform_fee(client: AsyncClient, db_session):
    from tests.lifecycle_helpers import register_paid

    ctx = await edition_ctx(client, db_session)
    email = "mm.normal@test.local"
    await register_paid(client, ctx, email)
    row = await registration_row(db_session, ctx, email)
    assert row is not None
    user_id = row.user_id
    db_session.expire_all()
    order = (
        await db_session.execute(
            select(PaymentOrder).where(PaymentOrder.user_id == user_id)
        )
    ).scalars().first()
    assert order is not None and order.status == "paid"

    refund = await payment_service.refund_order(
        db_session,
        order,
        amount_paise=payment_service.refundable_basis(order),
        reason_code="customer_request",
        requested_by_id=None,
        execute=True,
    )
    await db_session.commit()
    assert refund.status == "processed"
    assert refund.amount_paise == payment_service.refundable_basis(order)
    # The platform fee is excluded by definition, whatever the policy rate is.
    assert refund.amount_paise == order.amount_paise - order.platform_fee_paise
    assert refund.amount_paise <= order.amount_paise
    order_id = order.id
    db_session.expire_all()
    order = await db_session.get(PaymentOrder, order_id)
    assert order is not None and order.status == "refunded"


# --------------------------------------------------------------------------- #
# Phase A: any mismatch row blocks fulfilment; mismatch never touches the
# registration, fulfilled or not.
# --------------------------------------------------------------------------- #


async def test_failed_mismatch_still_blocks_mark_order_paid(
    client: AsyncClient, db_session, gateway
):
    gateway.fail_times = 1
    ctx = await edition_ctx(client, db_session)
    email = "mm.failed-block@test.local"
    _, payment = await _submit_unpaid(client, ctx, email)
    order_id = payment["orderId"]
    captured = int(payment["amountPaise"]) + 5_000

    await _mismatch(client, payment, captured)
    _, refunds, _ = await _rows(db_session, order_id)
    await login_admin(client)
    resp = await _process(client, ctx.edition_id, refunds[0].id)
    assert resp.status_code == 502, resp.text

    # The gateway accepted then failed (or finance marked it failed): the row
    # is failed, and the order must still never be fulfilled.
    _, refunds, txs = await _rows(db_session, order_id)
    refunds[0].status = "failed"
    await db_session.commit()
    before = len(txs)

    order, _, _ = await _rows(db_session, order_id)
    assert order is not None
    await payment_service.mark_order_paid(
        db_session, order, transaction_id="pay_should_not_exist"
    )
    await db_session.commit()

    order, _, txs = await _rows(db_session, order_id)
    assert order is not None and order.status == "created"
    assert len(txs) == before, "a blocked fulfilment must not add a transaction"


async def test_failed_mismatch_blocks_mock_pay(client: AsyncClient, db_session):
    ctx = await edition_ctx(client, db_session)
    email = "mm.failed-mock@test.local"
    _, payment = await _submit_unpaid(client, ctx, email)
    order_id = payment["orderId"]
    captured = int(payment["amountPaise"]) + 5_000

    await _mismatch(client, payment, captured)
    _, refunds, _ = await _rows(db_session, order_id)
    refunds[0].status = "failed"
    await db_session.commit()

    resp = await client.post(
        f"{BASE}/{ctx.edition_id}/payments/{order_id}/mock"
    )
    assert resp.status_code == 200, resp.text
    order, _, _ = await _rows(db_session, order_id)
    assert order is not None and order.status == "created"
    row = await registration_row(db_session, ctx, email)
    assert row is not None and row.payment_status != "paid"


async def test_mismatch_on_fulfilled_order_leaves_registration_and_normal_refund_works(
    client: AsyncClient, db_session
):
    from tests.lifecycle_helpers import register_paid

    ctx = await edition_ctx(client, db_session)
    email = "mm.fulfilled@test.local"
    await register_paid(client, ctx, email)
    row = await registration_row(db_session, ctx, email)
    assert row is not None and row.payment_status == "paid"
    user_id = row.user_id
    db_session.expire_all()
    order = (
        await db_session.execute(
            select(PaymentOrder).where(PaymentOrder.user_id == user_id)
        )
    ).scalars().first()
    assert order is not None and order.status == "paid"
    gateway_order_id = order.gateway_order_id
    order_id = order.id
    amount = order.amount_paise

    # A stray mismatch capture on a legitimately paid order.
    await _mismatch(client, {"gatewayOrderId": gateway_order_id}, amount + 5_000)
    _, refunds, _ = await _rows(db_session, str(order_id))
    assert len(refunds) == 1 and refunds[0].reason_code == "amount_mismatch"
    await login_admin(client)
    resp = await _process(client, ctx.edition_id, refunds[0].id)
    assert resp.status_code == 200, resp.text

    order, refunds, _ = await _rows(db_session, str(order_id))
    assert order is not None and order.status == "paid", "fulfilled order stays paid"
    assert refunds[0].status == "processed"
    db_session.expire_all()
    row = await registration_row(db_session, ctx, email)
    assert row is not None and row.payment_status == "paid"
    assert (
        await db_session.execute(
            select(ConventionPass).where(
                ConventionPass.user_id == user_id,
                ConventionPass.edition_id == row.edition_id,
            )
        )
    ).scalars().first() is not None

    # The normal refund path still works and is capped at amount - platform fee.
    order, _, _ = await _rows(db_session, str(order_id))
    assert order is not None
    refund = await payment_service.refund_order(
        db_session,
        order,
        amount_paise=payment_service.refundable_basis(order),
        reason_code="customer_request",
        requested_by_id=None,
        execute=True,
    )
    await db_session.commit()
    assert refund.status == "processed"
    assert refund.amount_paise == order.amount_paise - order.platform_fee_paise
    order, _, _ = await _rows(db_session, str(order_id))
    assert order is not None and order.status == "refunded"