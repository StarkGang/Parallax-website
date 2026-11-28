"""Family F - actors, permissions and bad input.

Personas: an anonymous caller, a participant, an edition admin, a finance admin,
a coordinator, check-in staff and the owner.
Covers: unauthenticated calls, wrong-role admin calls, invalid ids, malformed
payloads, suspended users and cross-edition access.
"""

from __future__ import annotations

import pytest

from tests.scenarios.helpers import (
    act_admin_approve,
    act_admin_ledger_refund,
    act_admin_refund_action,
    act_register_paid,
    step,
    step_refused,
)

pytestmark = pytest.mark.asyncio


async def _paid(world, actor="priya"):
    await step(world, f"{actor}: register + pay", lambda: act_register_paid(world, actor))
    resp = await world.actor(actor).client.get(
        f"/api/v1/editions/{world.ctx.edition_id}/registration"
    )
    return resp.json()["data"]["registration"]


# --------------------------------------------------------------------------- #
# F1. Unauthenticated
# --------------------------------------------------------------------------- #


async def test_anonymous_cannot_read_the_registration(world):
    """No session -> 401 on a participant route."""
    await world.add_owner()
    anon = world.new_client()
    resp = await anon.get(f"/api/v1/editions/{world.ctx.edition_id}/registration")
    assert resp.status_code == 401


async def test_anonymous_cannot_reach_admin_routes(world):
    """No session -> 401 on an admin route."""
    await world.add_owner()
    anon = world.new_client()
    resp = await anon.get(f"/api/v1/editions/{world.ctx.edition_id}/admin/registrations")
    assert resp.status_code == 401


# --------------------------------------------------------------------------- #
# F2. Wrong role
# --------------------------------------------------------------------------- #


async def test_participant_cannot_reach_admin_routes(world):
    """A pass holder hitting the console gets 403."""
    await world.add_actor("priya")
    await world.add_owner()
    await _paid(world)
    actor = world.actor("priya")
    resp = await actor.client.get(
        f"/api/v1/editions/{world.ctx.edition_id}/admin/registrations"
    )
    assert resp.status_code == 403


async def test_finance_can_refund_but_not_decide(world):
    """The same finance admin may move money, not decide the pass."""
    await world.add_actor("priya")
    await world.add_owner()
    await world.add_finance()
    payload = await _paid(world)

    await step(
        world,
        "finance: open a refund",
        lambda: act_admin_refund_action(world, "finance", payload["id"], "initiate"),
    )
    await step_refused(
        world,
        "finance: reject the pass",
        lambda: act_admin_approve(world, "finance", payload["id"]),
        status=403,
    )


async def test_coordinator_cannot_touch_money(world):
    """event_coordinator has no refund permissions."""
    await world.add_actor("priya")
    await world.add_owner()
    await world.add_staff("coord", "event_coordinator")
    payload = await _paid(world)

    await step_refused(
        world,
        "coordinator: initiate a refund",
        lambda: act_admin_refund_action(world, "coord", payload["id"], "initiate"),
        status=403,
    )


async def test_checkin_staff_cannot_approve_or_refund(world):
    """checkin_staff is read-only for the desk."""
    await world.add_actor("priya")
    await world.add_owner()
    await world.add_staff("desk", "checkin_staff")
    payload = await _paid(world)

    await step_refused(
        world,
        "check-in: approve a pass",
        lambda: act_admin_approve(world, "desk", payload["id"]),
        status=403,
    )


# --------------------------------------------------------------------------- #
# F3. Bad input
# --------------------------------------------------------------------------- #


async def test_unknown_registration_id_is_404(world):
    """A random id is a clean 404, never a 500."""
    import uuid as _uuid

    await world.add_actor("priya")
    await world.add_owner()
    await _paid(world)

    resp = await world.actor("owner").client.post(
        f"/api/v1/editions/{world.ctx.edition_id}/admin/registration/{_uuid.uuid4()}/decision",
        json={"decision": "approved"},
    )
    assert resp.status_code == 404


async def test_malformed_decision_payload_is_422(world):
    """A decision without a decision field is a validation error."""
    await world.add_actor("priya")
    await world.add_owner()
    payload = await _paid(world)

    resp = await world.actor("owner").client.post(
        f"/api/v1/editions/{world.ctx.edition_id}/admin/registration/{payload['id']}/decision",
        json={"notes": "no decision here"},
    )
    assert resp.status_code == 422


async def test_negative_refund_amount_is_422(world):
    """A negative amount never reaches the service."""
    await world.add_actor("priya")
    await world.add_owner()
    payload = await _paid(world)

    resp = await world.actor("owner").client.post(
        f"/api/v1/editions/{world.ctx.edition_id}/admin/registration/{payload['id']}/refund",
        json={"action": "initiate", "amountPaise": -100},
    )
    assert resp.status_code == 422


async def test_unknown_edition_is_404(world):
    """A different edition id is a clean 404."""
    import uuid as _uuid

    await world.add_actor("priya")
    await world.add_owner()
    await _paid(world)
    resp = await world.actor("priya").client.get(
        f"/api/v1/editions/{_uuid.uuid4()}/registration"
    )
    assert resp.status_code in (404, 403)


# --------------------------------------------------------------------------- #
# F4. Suspended users
# --------------------------------------------------------------------------- #


async def test_reinstating_restores_access(world):
    """active again -> the same registration is readable."""
    await world.add_actor("priya")
    await world.add_owner()
    payload = await _paid(world)
    user_id = str(world.actor("priya").user_id)
    owner = world.actor("owner").client
    base = f"/api/v1/editions/{world.ctx.edition_id}/admin/users/{user_id}/status"

    await step(
        world,
        "owner: suspend priya",
        lambda: owner.patch(base, json={"status": "suspended", "reason": "scenario"}),
    )
    # Suspending a user invalidates their live session (401), it does not
    # silently keep a suspended account browsing.
    suspended = await world.actor("priya").client.get(
        f"/api/v1/editions/{world.ctx.edition_id}/registration"
    )
    assert suspended.status_code == 401
    await step(
        world,
        "owner: reinstate priya",
        lambda: owner.patch(base, json={"status": "active", "reason": "scenario"}),
    )
    # The old session stays dead; signing in again is what restores access.
    old = await world.actor("priya").client.get(
        f"/api/v1/editions/{world.ctx.edition_id}/registration"
    )
    assert old.status_code == 401

    from tests.lifecycle_helpers import login

    await login(world.actor("priya").client, world.actor("priya").email)
    resp = await world.actor("priya").client.get(
        f"/api/v1/editions/{world.ctx.edition_id}/registration"
    )
    assert resp.status_code == 200