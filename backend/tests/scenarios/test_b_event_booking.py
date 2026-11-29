"""Family B - event booking against a pass.

Personas: pass holders (Priya, Rohan, Meera) and the desk.
Covers: included-seat selection, add-on purchase, capacity, approval-gated
events, double booking, booking a cancelled event, pass status changing after
the booking, and quota exhaustion.

Every step is invariant-checked, so an oversold seat or a ticket without a seat
fails at the step that caused it.
"""

from __future__ import annotations

import uuid
import pytest

from tests.scenarios.helpers import (
    act_admin_approve,
    act_admin_approve_event_reg,
    act_admin_close_event,
    act_admin_refund_action,
    act_admin_reject,
    act_basket,
    act_buy_seat_unwrapped,
    act_buy_seat,
    act_checkout,
    act_register_paid,
    act_release_order,
    make_event,
    step,
    step_refused,
)

pytestmark = pytest.mark.asyncio


def _default_actor(world) -> str:
    """The scenario's participant (the first non-staff actor added)."""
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


async def _addon_event(world, slug: str, *, capacity=10, price=10000, days=27, **kw):
    """A non-included, paid, individual event created for this scenario.

    Returns plain primitives: the ORM row is loaded in another session and would
    raise MissingGreenlet once the world expires its identity map.
    """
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
    return {
        "id": str(row.id),
        "slug": row.slug,
        "addon_price_paise": int(row.addon_price_paise),
        "capacity": int(row.capacity),
        "requires_approval": bool(row.requires_approval),
        "starts_at": row.starts_at,
    }


async def checkout_order_id(world, actor: str) -> str:
    """The newest payment order belonging to an actor (the hold just created)."""
    from sqlalchemy import select

    from app.models.commerce import PaymentOrder

    rows = list(
        (
            await world.db.execute(
                select(PaymentOrder)
                .where(PaymentOrder.user_id == world.actor(actor).user_id)
                .order_by(PaymentOrder.created_at.desc())
            )
        )
        .scalars()
    )
    assert rows, "no payment order yet"
    return str(rows[0].id)


async def _seat(world, actor: str, event_id) -> dict:
    """Buy one seat and return the created registration row."""
    await step(
        world,
        f"{actor}: buy seat for {event_id}",
        lambda: act_buy_seat(world, actor, event_id),
    )
    live = [r for r in await world.event_regs(actor) if str(r.event_id) == str(event_id)]
    assert live, f"no registration row for {event_id}"
    return live[-1]


# --------------------------------------------------------------------------- #
# B1. Included selection vs paid add-on
# --------------------------------------------------------------------------- #


async def test_priya_books_an_included_event_inside_the_allowance(world):
    """An included-eligible event costs nothing and issues a ticket at once."""
    await world.add_actor("priya")
    await world.add_owner()
    await _paid(world)
    row = next(e for e in world.ctx.events if e.included_eligible and e.format == "individual")
    event = {"id": str(row.id), "slug": row.slug}

    reg = await _seat(world, "priya", event["id"])
    assert reg.kind in ("included", "addon")
    assert reg.status in ("confirmed", "pending")
    assert reg.fee_paise == 0


async def test_rohan_books_a_paid_addon_event(world):
    """A non-eligible event is a paid add-on: reserved -> paid -> confirmed."""
    await world.add_actor("rohan")
    await world.add_owner()
    await _paid(world)
    event = await _addon_event(world, "addon-paid")

    reg = await _seat(world, "rohan", event["id"])
    assert reg.status == "confirmed"
    assert reg.fee_paise == event["addon_price_paise"]
    assert any(t.status in ("active", "valid") for t in await world.tickets("rohan"))


async def test_meera_books_the_same_event_twice_is_idempotent(world):
    """A repeat booking is idempotent: 200, still exactly one seat."""
    await world.add_actor("meera")
    await world.add_owner()
    await _paid(world)
    event = await _addon_event(world, "addon-twice")
    await _seat(world, "meera", event["id"])

    await step(
        world,
        "meera: book the same event again",
        lambda: act_buy_seat_unwrapped(world, "meera", event["id"]),
    )
    rows = [r for r in await world.event_regs("meera") if str(r.event_id) == event["id"]]
    assert len(rows) == 1


async def test_priya_books_two_events_that_clash_in_time(world):
    """Overlapping events are allowed by the code; the scenario records it."""
    await world.add_actor("priya")
    await world.add_owner()
    await _paid(world)
    event_a = await _addon_event(world, "clash-a", days=20)
    event_b = await _addon_event(world, "clash-b", days=20)
    assert abs((event_a["starts_at"] - event_b["starts_at"]).total_seconds()) < 3600

    await _seat(world, "priya", event_a["id"])
    await _seat(world, "priya", event_b["id"])
    assert len(await world.event_regs("priya")) >= 2


# --------------------------------------------------------------------------- #
# B2. Capacity
# --------------------------------------------------------------------------- #


async def test_two_users_race_for_the_last_seat(world):
    """capacity=1 -> exactly one confirmed seat, the other is refused."""
    await world.add_actor("priya")
    await world.add_actor("rohan")
    await world.add_owner()
    await _paid(world, "priya")
    await _paid(world, "rohan")
    event = await _addon_event(world, "tiny-capacity", capacity=1, days=21)

    await _seat(world, "priya", event["id"])
    await step_refused(
        world,
        "rohan: take the last seat",
        lambda: act_buy_seat_unwrapped(world, "rohan", event["id"]),
        status=(409, 400, 422),
    )

    confirmed = [
        r
        for r in await world.event_regs("priya") + await world.event_regs("rohan")
        if str(r.event_id) == event["id"] and r.status in ("confirmed", "reserved", "pending")
    ]
    assert len(confirmed) == 1


async def test_abandoned_hold_frees_capacity_for_the_next_buyer(world, clock):
    """An unpaid reservation expires and the seat goes back to the pool."""
    await world.add_actor("priya")
    await world.add_actor("rohan")
    await world.add_owner()
    await _paid(world, "priya")
    await _paid(world, "rohan")
    event = await _addon_event(world, "hold-capacity", capacity=1, days=22)

    basket = await step(
        world,
        "priya: put the last seat in the basket",
        lambda: act_basket(world, "priya", [str(event["id"])]),
    )
    await step(
        world,
        "priya: check out without paying",
        lambda: act_checkout(world, "priya", basket["data"]["quoteId"]),
    )
    held = [r for r in await world.event_regs("priya") if str(r.event_id) == event["id"]]
    assert held and held[-1].status == "reserved"

    clock.advance(minutes=30)
    # The expiry sweep reads the wall clock, so make the hold genuinely stale
    # rather than relying on the frozen clock the sweep cannot see.
    from datetime import UTC, datetime, timedelta

    from app.models.commerce import PaymentOrder
    from tests.scenarios.helpers import act_expire_orders

    order_id = await checkout_order_id(world, "priya")
    order = await world.db.get(PaymentOrder, uuid.UUID(order_id))
    assert order is not None
    order.expires_at = datetime.now(UTC) - timedelta(minutes=1)
    await world.db.commit()

    await step(world, "system: expire stale orders", lambda: act_expire_orders(world))
    await step(world, "rohan: buy after the hold expired", lambda: act_buy_seat(world, "rohan", event["id"]))
    rohan = [r for r in await world.event_regs("rohan") if str(r.event_id) == event["id"]]
    assert rohan and rohan[-1].status == "confirmed"


async def test_attendee_releases_an_unpaid_order(world):
    """The attendee can abandon a checkout; the seat returns to the pool."""
    await world.add_actor("priya")
    await world.add_actor("rohan")
    await world.add_owner()
    await _paid(world, "priya")
    await _paid(world, "rohan")
    event = await _addon_event(world, "release-capacity", capacity=1, days=23)

    basket = await act_basket(world, "priya", [str(event["id"])])
    checkout = await act_checkout(world, "priya", basket["data"]["quoteId"])
    order_id = checkout["data"]["order"]["orderId"]
    await step(
        world,
        "priya: release the unpaid order",
        lambda: act_release_order(world, "priya", order_id),
    )

    await step(world, "rohan: buy the freed seat", lambda: act_buy_seat(world, "rohan", event["id"]))
    assert [r for r in await world.event_regs("rohan") if str(r.event_id) == event["id"]]


# --------------------------------------------------------------------------- #
# B3. Approval-gated and cancelled events
# --------------------------------------------------------------------------- #


async def test_pending_seat_is_approved_by_the_desk(world):
    """requires_approval -> pending seat -> admin approves -> ticket issued."""
    await world.add_actor("priya")
    await world.add_owner()
    await _paid(world)
    event = await _addon_event(
        world, "approval-event", price=0, days=24, requires_approval=True
    )

    reg = await _seat(world, "priya", event["id"])
    assert reg.status == "pending"
    assert not [t for t in await world.tickets("priya") if t.registration_id == reg.id and t.status in ("active", "valid")]

    await step(
        world,
        "owner: approve the pending seat",
        lambda: act_admin_approve_event_reg(world, "owner", str(reg.id)),
    )
    reg = [r for r in await world.event_regs("priya") if str(r.event_id) == event["id"]][-1]
    assert reg.status == "confirmed"
    assert [t for t in await world.tickets("priya") if t.registration_id == reg.id]


async def test_booking_a_cancelled_event_is_refused(world):
    """A cancelled event cannot take a new seat."""
    await world.add_actor("priya")
    await world.add_owner()
    await _paid(world)
    event = await _addon_event(world, "cancelled-event", days=25)
    await step(world, "owner: cancel the event", lambda: act_admin_close_event(world, "owner", event["id"]))

    await step_refused(
        world,
        "priya: book a cancelled event",
        lambda: act_buy_seat_unwrapped(world, "priya", event["id"]),
        status=(409, 400, 422, 404),
    )


async def test_admin_cancels_the_event_after_a_booking(world):
    """Cancel -> seat cancelled, ticket revoked, refund queued."""
    await world.add_actor("priya")
    await world.add_owner()
    await _paid(world)
    event = await _addon_event(world, "closing-event", days=26)
    await _seat(world, "priya", event["id"])

    await step(world, "owner: cancel the event", lambda: act_admin_close_event(world, "owner", event["id"]))

    reg = [r for r in await world.event_regs("priya") if str(r.event_id) == event["id"]][-1]
    assert reg.status == "cancelled"
    assert reg.cancelled_by == "admin"
    assert not [t for t in await world.tickets("priya") if t.registration_id == reg.id and t.status in ("active", "valid")]
    assert len(await world.refunds("priya")) == 1


# --------------------------------------------------------------------------- #
# B4. Pass status changes after the booking
# --------------------------------------------------------------------------- #


async def test_pass_rejected_after_booking_tears_the_seat_down(world):
    """Book -> desk rejects the pass -> seat, ticket and roster all go."""
    await world.add_actor("priya")
    await world.add_owner()
    payload = await _paid(world)
    event = await _addon_event(world, "reject-after-booking")
    await _seat(world, "priya", event["id"])

    await step(
        world,
        "owner: reject the pass after the booking",
        lambda: act_admin_reject(world, "owner", payload["id"]),
    )

    regs = [r for r in await world.event_regs("priya") if str(r.event_id) == event["id"]]
    assert regs[-1].status == "cancelled"
    assert not [t for t in await world.tickets("priya") if t.status in ("active", "valid")]


async def test_pass_refunded_after_booking_tears_the_seat_down(world):
    """A full pass refund after booking removes the seat and settles its money."""
    await world.add_actor("priya")
    await world.add_owner()
    payload = await _paid(world)
    event = await _addon_event(world, "refund-after-booking")
    await _seat(world, "priya", event["id"])

    await step(
        world,
        "owner: initiate a full pass refund",
        lambda: act_admin_refund_action(world, "owner", payload["id"], "initiate"),
    )
    await step(
        world,
        "owner: settle the pass refund",
        lambda: act_admin_refund_action(
            world, "owner", payload["id"], "completed", gateway_refund_id="rfnd_full_1"
        ),
    )

    regs = [r for r in await world.event_regs("priya") if str(r.event_id) == event["id"]]
    assert regs[-1].status == "cancelled"
    assert (await world.pass_row("priya")).status == "refunded"


async def test_pass_approved_after_booking_keeps_the_included_seat(world):
    """Book a free included event, then the desk approves the pass.

    Approval must not cancel the attendee's included seats. The booking flow
    never writes IncludedEventSelection rows, so the approval sync used to read
    an empty selection and cancel every ``kind="included"`` seat (paid add-ons
    survived), which the portal rendered as "Cancelled by User".
    """
    await world.add_actor("priya")
    await world.add_owner()
    payload = await _paid(world)
    row = next(
        e for e in world.ctx.events if e.included_eligible and e.format == "individual"
    )
    event_id = str(row.id)

    reg = await _seat(world, "priya", event_id)
    assert reg.kind == "included"
    assert reg.status in ("confirmed", "pending")

    await step(
        world,
        "owner: approve the pass after the booking",
        lambda: act_admin_approve(world, "owner", payload["id"]),
    )

    regs = [r for r in await world.event_regs("priya") if str(r.event_id) == event_id]
    assert regs, "the included seat disappeared on approval"
    assert regs[-1].status in ("confirmed", "pending"), regs[-1].status
    assert regs[-1].cancelled_by is None


async def test_included_quota_is_never_oversold(world):
    """Included selections never exceed the policy allowance."""
    await world.add_actor("priya")
    await world.add_owner()
    await _paid(world)
    eligible = [e for e in world.ctx.events if e.included_eligible and e.format == "individual"]

    for event in eligible[: min(4, len(eligible))]:
        await act_basket(world, _default_actor(world), [str(event.id)])

    active = [i for i in (await world.state("priya")).included if i["status"] == "active"]
    assert len(active) <= world.ctx.policy.included_event_count














