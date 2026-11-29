"""Family C - cancellation, removal and refunds.

Personas: attendees (Priya, Rohan), the desk (owner) and finance.
Covers: attendee cancel, admin force-cancel, ledger refunds (partial / over /
twice / after gateway sync) and the money edges (zero, one paise, exact
remaining). ``check_invariants`` runs after every step.
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from app.models.commerce import PaymentOrder, Refund
from tests.scenarios.helpers import (
    act_admin_cancel_edition,
    act_admin_close_event,
    act_admin_force_cancel,
    act_admin_ledger_refund,
    act_admin_ledger_refund_unwrapped,
    act_admin_process_refund,
    act_admin_process_refund_unwrapped,
    act_admin_refund_action,
    act_admin_refund_action_unwrapped,
    act_admin_request_documents,
    act_basket,
    act_buy_seat,
    act_cancel_seat,
    act_checkout,
    act_register_paid,
    act_release_order,
    act_request_cancellation,
    act_approve_cancellation,
    act_user_cancel_seat_raw,
    act_user_cancel_seat_unwrapped,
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


async def _addon_event(world, slug, *, capacity=10, price=10000, days=27, **kw):
    await make_event(
        world,
        slug=slug,
        capacity=capacity,
        addon_price_paise=price,
        included_eligible=False,
        starts_in_days=days,
        **kw,
    )
    row = next(e for e in world.ctx.events if e.slug == slug)
    return {"id": str(row.id), "slug": row.slug, "price": int(row.addon_price_paise)}


async def _seat(world, actor, event_id):
    await step(world, f"{actor}: buy seat", lambda: act_buy_seat(world, actor, event_id))
    rows = [r for r in await world.event_regs(actor) if str(r.event_id) == str(event_id)]
    assert rows
    return rows[-1]


async def _orders(world, actor) -> list[PaymentOrder]:
    uid = world.actor(actor).user_id
    async with world.fresh() as db:
        return list(
            (
                await db.execute(
                    select(PaymentOrder)
                    .where(PaymentOrder.user_id == uid)
                    .order_by(PaymentOrder.created_at.desc())
                )
            )
            .scalars()
        )


async def _seat_order(world, actor) -> PaymentOrder:
    for order in await _orders(world, actor):
        if order.purpose in ("registration", "college_registration"):
            return order
    raise AssertionError("no seat order yet")


async def _refunds(world, actor) -> list[Refund]:
    uid = world.actor(actor).user_id
    async with world.fresh() as db:
        order_ids = list(
            (
                await db.execute(select(PaymentOrder.id).where(PaymentOrder.user_id == uid))
            ).scalars()
        )
        if not order_ids:
            return []
        return list(
            (
                await db.execute(
                    select(Refund).where(Refund.order_id.in_(order_ids)).order_by(Refund.created_at)
                )
            ).scalars()
        )


def _live_ticket(world_tickets, registration_id) -> bool:
    return any(
        t.registration_id == registration_id and t.status in ("active", "valid")
        for t in world_tickets
    )


# --------------------------------------------------------------------------- #
# C1. Attendee cancels
# --------------------------------------------------------------------------- #


async def test_priya_cancels_a_paid_seat_and_gets_a_refund(world):
    """Request + desk approval -> ticket revoked, refund queued, seat released."""
    await world.add_actor("priya")
    await world.add_owner()
    await _paid(world)
    event = await _addon_event(world, "cancel-paid")
    reg = await _seat(world, "priya", event["id"])
    reg_id = str(reg.id)

    filed = await step(
        world,
        "priya: ask to cancel her seat",
        lambda: act_request_cancellation(world, "priya", reg_id, reason="changed plans"),
    )
    await step(
        world,
        "owner: approve the request",
        lambda: act_approve_cancellation(world, "owner", filed["data"]["id"]),
    )

    reg = [r for r in await world.event_regs("priya") if str(r.event_id) == event["id"]][-1]
    assert reg.status == "cancelled"
    # The desk performs the cancellation on the participant's behalf.
    assert reg.cancelled_by == "admin"
    assert not _live_ticket(await world.tickets("priya"), uuid.UUID(reg_id))
    assert any(r.status == "pending" for r in await _refunds(world, "priya"))


async def test_rohan_cancels_an_unpaid_hold(world):
    """Releasing a reserved (unpaid) seat queues no money."""
    await world.add_actor("rohan")
    await world.add_owner()
    await _paid(world)
    event = await _addon_event(world, "cancel-hold")
    basket = await act_basket(world, "rohan", [event["id"]])
    checkout = await act_checkout(world, "rohan", basket["data"]["quoteId"])
    order_id = checkout["data"]["order"]["orderId"]
    reg = [r for r in await world.event_regs("rohan") if str(r.event_id) == event["id"]][-1]
    assert reg.status == "reserved"

    await step(
        world,
        "rohan: release the unpaid hold",
        lambda: act_release_order(world, "rohan", order_id),
    )
    assert await _refunds(world, "rohan") == []


async def test_cancel_twice_is_idempotent(world):
    """A second request is refused: still one seat, still no double refund."""
    await world.add_actor("priya")
    await world.add_owner()
    await _paid(world)
    event = await _addon_event(world, "cancel-twice")
    reg = await _seat(world, "priya", event["id"])
    reg_id = str(reg.id)
    await step(
        world,
        "priya: request cancellation",
        lambda: act_request_cancellation(world, "priya", reg_id),
    )
    before = len(await _refunds(world, "priya"))

    await step_refused(
        world,
        "priya: request cancellation again",
        lambda: act_request_cancellation(world, "priya", reg_id),
        status=(409,),
    )
    rows = [r for r in await world.event_regs("priya") if str(r.event_id) == event["id"]]
    assert len(rows) == 1
    assert rows[0].status != "cancelled"
    assert len(await _refunds(world, "priya")) == before


# --------------------------------------------------------------------------- #
# C2. Admin force-cancel
# --------------------------------------------------------------------------- #


async def test_admin_force_cancels_a_seat_end_to_end(world):
    """Force-cancel -> ticket revoked, refund queued, seat released."""
    await world.add_actor("priya")
    await world.add_owner()
    await _paid(world)
    event = await _addon_event(world, "force-cancel")
    reg = await _seat(world, "priya", event["id"])
    reg_id = str(reg.id)

    await step(
        world,
        "owner: force-cancel the seat",
        lambda: act_admin_force_cancel(world, "owner", reg_id, reason="duplicate"),
    )

    reg = [r for r in await world.event_regs("priya") if str(r.event_id) == event["id"]][-1]
    assert reg.status == "cancelled"
    assert reg.cancelled_by == "admin"
    assert not _live_ticket(await world.tickets("priya"), uuid.UUID(reg_id))


async def test_user_cannot_act_on_an_admin_cancelled_seat(world):
    """After the desk cancels, the attendee cannot open a request on the seat."""
    await world.add_actor("priya")
    await world.add_owner()
    await _paid(world)
    event = await _addon_event(world, "force-then-user")
    reg = await _seat(world, "priya", event["id"])
    reg_id = str(reg.id)
    await step(
        world,
        "owner: force-cancel",
        lambda: act_admin_force_cancel(world, "owner", reg_id),
    )
    before = len(await _refunds(world, "priya"))

    await step_refused(
        world,
        "priya: request cancellation of the seat the desk already cancelled",
        lambda: act_request_cancellation(world, "priya", reg_id),
        status=(409,),
    )
    assert len(await _refunds(world, "priya")) == before


# --------------------------------------------------------------------------- #
# C3. Ledger refunds
# --------------------------------------------------------------------------- #


async def test_ledger_refund_queues_then_approval_settles_it(world):
    """The ledger form only files a request; approving it sends the money."""
    await world.add_actor("priya")
    await world.add_owner()
    await world.add_finance()
    await _paid(world)
    event = await _addon_event(world, "ledger-live")
    reg = await _seat(world, "priya", event["id"])
    order = await _seat_order(world, "priya")

    created = await step(
        world,
        "finance: request 1000 back on the seat order",
        lambda: act_admin_ledger_refund(world, "finance", str(order.id), 1000),
    )
    # Nothing has left yet, and the seat is untouched.
    assert created["data"]["status"] == "pending"
    assert created["data"]["amountPaise"] == 1000
    await world.verify("after the queued request")

    rows = [r for r in await _refunds(world, "priya") if str(r.order_id) == str(order.id)]
    assert len(rows) == 1 and rows[0].status == "pending"
    # Reading through ``world.verify`` expires the ORM row, so ask the database.
    still_live = [r for r in await world.event_regs("priya") if r.id == reg.id]
    assert still_live and still_live[0].status in ("confirmed", "reserved")

    settled = await step(
        world,
        "finance: approve the request",
        lambda: act_admin_process_refund(world, "finance", str(rows[0].id)),
    )
    assert settled["data"]["status"] == "processed"
    await world.verify("after approval")


async def test_ledger_refund_cannot_exceed_the_order(world):
    """One paise more than the order is refused; nothing is written."""
    await world.add_actor("priya")
    await world.add_owner()
    await world.add_finance()
    await _paid(world)
    event = await _addon_event(world, "over-refund")
    await _seat(world, "priya", event["id"])
    order = await _seat_order(world, "priya")
    before = len(await _refunds(world, "priya"))

    await step_refused(
        world,
        "finance: refund more than the order",
        lambda: act_admin_ledger_refund_unwrapped(
            world, "finance", str(order.id), int(order.amount_paise) + 1
        ),
        status=(409, 400, 422),
    )
    assert len(await _refunds(world, "priya")) == before


async def test_approving_a_processed_refund_twice_is_refused(world):
    """A second approve on a settled refund is refused."""
    await world.add_actor("priya")
    await world.add_owner()
    await world.add_finance()
    await _paid(world)
    event = await _addon_event(world, "approve-twice")
    await _seat(world, "priya", event["id"])
    order = await _seat_order(world, "priya")
    created = await act_admin_ledger_refund(world, "finance", str(order.id), 1000)
    refund_id = created["data"]["refundId"]

    await step(
        world,
        "finance: approve the request once",
        lambda: act_admin_process_refund(world, "finance", refund_id),
    )
    await world.verify("after the first approval")

    # The queued row was retired and replaced by the settled one, so a second
    # approval of the same id has nothing left to pay.
    await step_refused(
        world,
        "finance: approve the settled refund again",
        lambda: act_admin_process_refund_unwrapped(world, "finance", refund_id),
        status=(404, 409, 400, 422),
    )
    rows = [r for r in await _refunds(world, "priya") if str(r.id) == refund_id]
    assert not rows or rows[0].status == "processed"
    settled = [
        r for r in await _refunds(world, "priya") if str(r.order_id) == str(order.id)
    ]
    assert sum(int(r.amount_paise) for r in settled) == 1000


async def test_approve_after_gateway_sync_is_refused(world):
    """Once the gateway settled the money there is nothing left to approve."""
    await world.add_actor("priya")
    await world.add_owner()
    await world.add_finance()
    payload = await _paid(world)
    order = await _seat_order(world, "priya")
    created = await act_admin_ledger_refund(world, "finance", str(order.id), 1000)
    refund_id = created["data"]["refundId"]

    await step(
        world,
        "owner: settle the pass refund from the gateway side",
        lambda: act_admin_refund_action(
            world, "owner", payload["id"], "completed", gateway_refund_id="rfnd_sync_1"
        ),
    )
    await step_refused(
        world,
        "finance: approve the already-settled refund",
        lambda: act_admin_process_refund_unwrapped(world, "finance", refund_id),
        status=(409, 400, 422),
    )
    rows = [r for r in await _refunds(world, "priya") if str(r.id) == refund_id]
    assert rows and rows[0].status in ("processed", "cancelled")


# --------------------------------------------------------------------------- #
# C4. Cascades
# --------------------------------------------------------------------------- #


async def test_event_cancel_cascades_to_a_pending_pass_holder(world):
    """A user whose pass is in a document window still loses the seat cleanly."""
    await world.add_actor("priya")
    await world.add_owner()
    payload = await _paid(world)
    event = await _addon_event(world, "cascade-pending")
    reg = await _seat(world, "priya", event["id"])

    await step(
        world,
        "owner: put the pass into a document window",
        lambda: act_admin_request_documents(world, "owner", payload["id"], ["photo"]),
    )
    await step(
        world,
        "owner: cancel the event",
        lambda: act_admin_close_event(world, "owner", event["id"]),
    )

    reg = [r for r in await world.event_regs("priya") if str(r.event_id) == event["id"]][-1]
    assert reg.status == "cancelled"
    assert not _live_ticket(await world.tickets("priya"), reg.id)


@pytest.mark.skip(
    reason=(
        "Every scenario world shares the one seeded edition, so cancelling it "
        "here would cancel passes, seats and events the rest of the suite "
        "depends on. The cascade itself is covered by "
        "tests/test_refund_single_point.py::"
        "test_cancelling_an_edition_queues_a_request_for_every_paid_order, "
        "which builds its own edition."
    )
)
async def test_edition_cancel_cascades_to_everyone(world):
    """Cancelling the edition must cancel every seat and queue the money."""
    await world.add_actor("priya")
    await world.add_owner()
    await _paid(world)
    event = await _addon_event(world, "edition-cascade", capacity=5)
    await _seat(world, "priya", event["id"])

    await step(
        world,
        "owner: cancel the whole edition",
        lambda: act_admin_cancel_edition(world, "owner", "Venue flooded"),
    )

    rows = [r for r in await world.event_regs("priya") if str(r.event_id) == event["id"]]
    assert rows and rows[-1].status == "cancelled"


# --------------------------------------------------------------------------- #
# C5. Money edges
# --------------------------------------------------------------------------- #


async def test_zero_paise_refund_is_refused(world):
    """A zero refund is not a refund."""
    await world.add_actor("priya")
    await world.add_owner()
    payload = await _paid(world)
    await step_refused(
        world,
        "owner: refund zero paise",
        lambda: act_admin_refund_action_unwrapped(
            world, "owner", payload["id"], "initiate", amount_paise=0
        ),
        status=(409, 400, 422),
    )
    assert await _refunds(world, "priya") == []


async def test_one_paise_refund_is_accepted_and_the_pass_survives(world):
    """The smallest legal refund settles and leaves the entitlement alone."""
    await world.add_actor("priya")
    await world.add_owner()
    payload = await _paid(world)
    await step(
        world,
        "owner: refund one paise",
        lambda: act_admin_refund_action(
            world, "owner", payload["id"], "initiate", amount_paise=1
        ),
    )
    await step(
        world,
        "owner: settle one paise",
        lambda: act_admin_refund_action(
            world, "owner", payload["id"], "completed", gateway_refund_id="rfnd_1ps"
        ),
    )
    reg = await world.row("priya")
    assert reg.refund_amount_paise == 1
    assert reg.payment_status == "paid"


async def test_refund_of_the_exact_remaining_is_full(world):
    """Refunding the exact remaining balance settles the order completely."""
    await world.add_actor("priya")
    await world.add_owner()
    payload = await _paid(world)
    remaining = payload["collectedPaise"] - payload["refundAmountPaise"]

    await step(
        world,
        "owner: refund the exact remaining balance",
        lambda: act_admin_refund_action(
            world, "owner", payload["id"], "initiate", amount_paise=remaining
        ),
    )
    await step(
        world,
        "owner: settle it",
        lambda: act_admin_refund_action(
            world, "owner", payload["id"], "completed", gateway_refund_id="rfnd_exact"
        ),
    )
    reg = await world.row("priya")
    assert reg.payment_status == "refunded"
    assert reg.refund_amount_paise == remaining

