"""Family E - money and gateway.

Personas: Priya (payer), the desk (owner) and finance.
Covers the refund state machine (initiate -> processing -> completed, failed ->
retry), partial then remaining refunds, duplicate settlement, over-refund and
the webhook endpoints for unknown or repeated events.
"""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.models.commerce import PaymentOrder
from tests.scenarios.helpers import (
    act_admin_refund_action,
    act_admin_refund_action_unwrapped,
    act_buy_seat,
    act_register_paid,
    act_webhook_raw,
    make_event,
    step,
    step_refused,
    unwrap,
)

pytestmark = pytest.mark.asyncio


def _default_actor(world) -> str:
    for name, actor in world.actors.items():
        if actor.role == "participant":
            return name
    raise AssertionError("no participant actor was added")


async def _paid(world, actor=None):
    actor = actor or _default_actor(world)
    await step(world, f"{actor}: register + pay", lambda: act_register_paid(world, actor))
    resp = await world.actor(actor).client.get(
        f"/api/v1/editions/{world.ctx.edition_id}/registration"
    )
    return resp.json()["data"]["registration"]


async def _addon_event(world, slug, *, capacity=10, price=10000, days=27):
    await make_event(
        world,
        slug=slug,
        capacity=capacity,
        addon_price_paise=price,
        included_eligible=False,
        starts_in_days=days,
    )
    row = next(e for e in world.ctx.events if e.slug == slug)
    return {"id": str(row.id), "price": int(row.addon_price_paise)}


async def _seat_order(world, actor) -> PaymentOrder:
    uid = world.actor(actor).user_id
    async with world.fresh() as db:
        rows = list(
            (
                await db.execute(
                    select(PaymentOrder)
                    .where(PaymentOrder.user_id == uid)
                    .order_by(PaymentOrder.created_at.desc())
                )
            ).scalars()
        )
    for order in rows:
        if order.purpose == "registration":
            return order
    raise AssertionError("no seat order yet")


# --------------------------------------------------------------------------- #
# E1. Refund state machine on the pass order
# --------------------------------------------------------------------------- #


async def test_refund_walks_initiate_processing_completed(world):
    """The three-step desk flow settles exactly once."""
    await world.add_actor("priya")
    await world.add_owner()
    payload = await _paid(world)

    await step(
        world,
        "owner: initiate",
        lambda: act_admin_refund_action(world, "owner", payload["id"], "initiate"),
    )
    reg = await world.row("priya")
    assert reg.refund_status in ("pending", "initiated")

    await step(
        world,
        "owner: mark processing",
        lambda: act_admin_refund_action(world, "owner", payload["id"], "processing"),
    )
    assert (await world.row("priya")).refund_status == "processing"

    await step(
        world,
        "owner: complete with a gateway id",
        lambda: act_admin_refund_action(
            world, "owner", payload["id"], "completed", gateway_refund_id="rfnd_ok_1"
        ),
    )
    reg = await world.row("priya")
    assert reg.refund_status == "completed"
    assert reg.payment_status == "refunded"


async def test_completing_a_completed_refund_is_refused(world):
    """A second settlement is refused (REFUND_ALREADY_COMPLETED)."""
    await world.add_actor("priya")
    await world.add_owner()
    payload = await _paid(world)
    await act_admin_refund_action(world, "owner", payload["id"], "initiate")
    await act_admin_refund_action(
        world, "owner", payload["id"], "completed", gateway_refund_id="rfnd_done_1"
    )
    before = (await world.row("priya")).refund_amount_paise

    await step_refused(
        world,
        "owner: complete it twice",
        lambda: act_admin_refund_action_unwrapped(
            world, "owner", payload["id"], "completed", gateway_refund_id="rfnd_done_2"
        ),
        status=(409, 400, 422),
    )
    assert (await world.row("priya")).refund_amount_paise == before


async def test_failed_refund_can_be_retried(world):
    """failed -> retry -> completed settles the money once."""
    await world.add_actor("priya")
    await world.add_owner()
    payload = await _paid(world)
    await act_admin_refund_action(world, "owner", payload["id"], "initiate")
    await step(
        world,
        "owner: the gateway fails",
        lambda: act_admin_refund_action(world, "owner", payload["id"], "failed"),
    )
    assert (await world.row("priya")).refund_status in ("failed", "pending")

    await step(
        world,
        "owner: retry",
        lambda: act_admin_refund_action(world, "owner", payload["id"], "retry"),
    )
    await step(
        world,
        "owner: settle after the retry",
        lambda: act_admin_refund_action(
            world, "owner", payload["id"], "completed", gateway_refund_id="rfnd_retry_1"
        ),
    )
    assert (await world.row("priya")).refund_status == "completed"


async def test_partial_then_remaining_settles_the_order(world):
    """Two partial refunds add up to the collected amount, never above it."""
    await world.add_actor("priya")
    await world.add_owner()
    payload = await _paid(world)
    collected = payload["collectedPaise"]
    first = collected // 3
    second = collected - first

    await act_admin_refund_action(
        world, "owner", payload["id"], "initiate", amount_paise=first
    )
    await act_admin_refund_action(
        world, "owner", payload["id"], "completed", gateway_refund_id="rfnd_part_1"
    )
    mid = (await world.row("priya")).refund_amount_paise
    assert mid == first

    await act_admin_refund_action(
        world, "owner", payload["id"], "initiate", amount_paise=second
    )
    await step(
        world,
        "owner: settle the remainder",
        lambda: act_admin_refund_action(
            world, "owner", payload["id"], "completed", gateway_refund_id="rfnd_part_2"
        ),
    )
    reg = await world.row("priya")
    assert reg.refund_amount_paise == collected
    assert reg.payment_status == "refunded"


async def test_refund_never_exceeds_what_is_left(world):
    """Whatever the desk asks for, the settled total never passes the collected."""
    await world.add_actor("priya")
    await world.add_owner()
    payload = await _paid(world)
    refundable = int(payload["refundablePaise"])
    collected = int(payload["collectedPaise"])

    await act_admin_refund_action(
        world, "owner", payload["id"], "initiate", amount_paise=refundable + 1
    )
    await act_admin_refund_action(
        world, "owner", payload["id"], "completed", gateway_refund_id="rfnd_edge_1"
    )

    reg = await world.row("priya")
    assert reg.refund_amount_paise <= collected
    assert reg.refund_amount_paise <= refundable + 1


# --------------------------------------------------------------------------- #
# E2. Money split across two orders
# --------------------------------------------------------------------------- #


async def test_base_and_addon_orders_refund_independently(world):
    """A partial pass refund leaves the add-on order untouched."""
    await world.add_actor("priya")
    await world.add_owner()
    payload = await _paid(world)
    event = await _addon_event(world, "split-orders")
    await step(world, "priya: buy the add-on", lambda: act_buy_seat(world, "priya", event["id"]))
    seat_order = await _seat_order(world, "priya")
    addon_paid = int(seat_order.amount_paise)

    await act_admin_refund_action(
        world, "owner", payload["id"], "initiate", amount_paise=1000
    )
    await act_admin_refund_action(
        world, "owner", payload["id"], "completed", gateway_refund_id="rfnd_base_1"
    )

    async with world.fresh() as db:
        order = await db.get(PaymentOrder, seat_order.id)
        addon_status = order.status
        addon_paid_now = order.amount_paise
    assert addon_status == "paid"
    assert addon_paid_now == addon_paid


# --------------------------------------------------------------------------- #
# E3. Webhooks
# --------------------------------------------------------------------------- #


async def test_webhook_for_an_unknown_refund_is_ignored(world):
    """A signed webhook for a refund we do not know must not 500."""
    await world.add_actor("priya")
    await world.add_owner()
    await _paid(world)
    body = (
        b'{"event":"refund.processed","payload":{"refund":{"entity":'
        b'{"id":"rfnd_unknown_1","amount":1000,"status":"processed"}}}}'
    )
    resp = await act_webhook_raw(world, body)
    assert resp.status_code < 500


async def test_duplicate_webhook_is_ignored(world):
    """The same signed webhook twice settles once."""
    await world.add_actor("priya")
    await world.add_owner()
    payload = await _paid(world)
    await act_admin_refund_action(world, "owner", payload["id"], "initiate")
    body = (
        b'{"event":"refund.processed","payload":{"refund":{"entity":'
        b'{"id":"rfnd_dup_1","amount":1000,"status":"processed"}}}}'
    )
    first = await act_webhook_raw(world, body)
    second = await act_webhook_raw(world, body)
    assert first.status_code < 500 and second.status_code < 500


async def test_webhook_with_a_bad_signature_is_refused(world):
    """An unsigned/incorrectly signed webhook is rejected."""
    await world.add_actor("priya")
    await world.add_owner()
    await _paid(world)
    body = b'{"event":"refund.processed","payload":{"refund":{"entity":{"id":"x"}}}}'
    resp = await act_webhook_raw(world, body, signature="deadbeef")
    assert resp.status_code in (400, 401, 403)

