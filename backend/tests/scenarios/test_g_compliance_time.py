"""Family G - time control.

The clock is frozen and moved explicitly; nothing sleeps. The exact deadline
instant, late uploads, repeated windows, a double sweep and a sweep that runs
after the user already answered are covered here; the 23:59:59 / 24:00:01
boundary sweeps live in family A.
"""

from __future__ import annotations

import pytest

from tests.scenarios.helpers import (
    act_admin_request_documents,
    act_enforce_compliance,
    act_register_paid,
    act_resubmit,
    act_upload_documents,
    act_upload_raw,
    step,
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


async def _open_window(world, actor, reg_id, **kw):
    return await step(
        world,
        "owner: request corrected documents",
        lambda: act_admin_request_documents(world, "owner", reg_id, ["photo"], **kw),
    )


# --------------------------------------------------------------------------- #
# G1. Exact boundaries
# --------------------------------------------------------------------------- #


async def test_the_deadline_instant_itself_is_enforced(world, clock):
    """24:00:00 exactly -> the sweep rejects (deadline <= now)."""
    await world.add_actor("priya")
    await world.add_owner()
    payload = await _paid(world)
    await _open_window(world, "priya", payload["id"])

    clock.advance(hours=24)
    await step(world, "system: sweep at the deadline", lambda: act_enforce_compliance(world))

    reg = await world.row("priya")
    assert reg.verification_status == "rejected"
    assert reg.compliance_enforced_at is not None


async def test_uploading_after_the_deadline_is_refused(world, clock):
    """A late upload is refused outright; the window cannot be revived."""
    await world.add_actor("priya")
    await world.add_owner()
    payload = await _paid(world)
    await _open_window(world, "priya", payload["id"])
    clock.advance(hours=25)

    # Accepting the file left the portal claiming success for a document the
    # next sweep would never review. The endpoint now answers
    # COMPLIANCE_WINDOW_CLOSED and stores nothing.
    late = await step(
        world,
        "priya: upload after the window lapsed",
        lambda: act_upload_raw(world, "priya", "photo"),
    )
    assert late.status_code == 409, late.text
    assert late.json()["error"]["code"] == "COMPLIANCE_WINDOW_CLOSED"
    assert (await world.row("priya")).verification_status == "resubmission_required"

    await step(world, "system: sweep", lambda: act_enforce_compliance(world))
    assert (await world.row("priya")).verification_status == "rejected"


# --------------------------------------------------------------------------- #
# G2. Repeated windows and repeated sweeps
# --------------------------------------------------------------------------- #


async def test_two_windows_in_a_row_each_get_a_fresh_24h(world, clock):
    """A second request re-arms the clock from the moment it is made."""
    await world.add_actor("priya")
    await world.add_owner()
    payload = await _paid(world)
    await _open_window(world, "priya", payload["id"])
    first = (await world.row("priya")).compliance_deadline_at

    clock.advance(hours=6)
    await _open_window(world, "priya", payload["id"])
    second = (await world.row("priya")).compliance_deadline_at
    assert second is not None and first is not None and second > first

    # 23:59:59 after the *second* request: still inside.
    clock.advance(hours=23, minutes=59, seconds=53)
    await step(world, "priya: resubmit inside the second window", lambda: act_resubmit(world, "priya"))
    assert (await world.row("priya")).compliance_kind is None


async def test_sweeping_twice_is_idempotent(world, clock):
    """The second sweep finds nothing and writes nothing."""
    await world.add_actor("priya")
    await world.add_owner()
    payload = await _paid(world)
    await _open_window(world, "priya", payload["id"])
    clock.advance(hours=25)

    await step(world, "system: first sweep", lambda: act_enforce_compliance(world))
    enforced_at = (await world.row("priya")).compliance_enforced_at
    refunds = await world.refunds("priya")

    await step(world, "system: second sweep", lambda: act_enforce_compliance(world))
    reg = await world.row("priya")
    assert reg.compliance_enforced_at == enforced_at
    assert len(await world.refunds("priya")) == len(refunds)


async def test_sweep_after_the_user_answered_does_nothing(world, clock):
    """Answering first closes the window, so a later sweep is a no-op."""
    await world.add_actor("priya")
    await world.add_owner()
    payload = await _paid(world)
    await _open_window(world, "priya", payload["id"])

    await step(world, "priya: upload", lambda: act_upload_documents(world, "priya"))
    await step(world, "priya: resubmit", lambda: act_resubmit(world, "priya"))
    clock.advance(hours=48)
    await step(world, "system: sweep long after the answer", lambda: act_enforce_compliance(world))

    reg = await world.row("priya")
    assert reg.verification_status == "pending_verification"
    assert reg.compliance_enforced_at is None


async def test_expiry_does_not_touch_an_approved_pass(world, clock):
    """An approved registration has no window, so time passing is harmless."""
    from tests.scenarios.helpers import act_admin_approve

    await world.add_actor("priya")
    await world.add_owner()
    payload = await _paid(world)
    await step(
        world,
        "owner: approve",
        lambda: act_admin_approve(world, "owner", payload["id"]),
    )
    clock.advance(days=3)
    await step(world, "system: sweep days later", lambda: act_enforce_compliance(world))

    reg = await world.row("priya")
    assert reg.verification_status == "approved"
    assert reg.compliance_enforced_at is None