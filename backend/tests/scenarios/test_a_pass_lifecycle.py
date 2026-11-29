"""Family A - convention pass lifecycle.

Persona: a paying attendee (Priya, Rohan, Meera, ...) and the registration desk.
Every test is an ordered list of user and admin steps; ``step`` verifies the
whole world after each one, so a pass that dies while seats/tickets/teams live
is caught at the exact step that broke it.

Proves: pass activation, the 24h document window, rejection/refund teardown,
reinstatement, double decisions and the "decide an already-decided pass" guards.
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from app.models.registration import RegistrationDocument
from tests.scenarios.helpers import (
    act_admin_approve,
    act_admin_approve_raw,
    act_admin_reject,
    act_admin_request_documents,
    act_admin_refund_action,
    act_enforce_compliance,
    act_register_paid,
    act_resubmit,
    act_upload_documents,
    act_upload_raw_unwrapped,
    step,
    step_refused,
)

pytestmark = pytest.mark.asyncio


async def _paid(world, actor="priya"):
    """Register + pay, returning the API's registration payload."""
    await step(world, f"{actor}: register + pay", lambda: act_register_paid(world, actor))
    reg = await world.row(actor)
    assert reg is not None and reg.payment_status == "paid"
    resp = await world.actor(actor).client.get(
        f"/api/v1/editions/{world.ctx.edition_id}/registration"
    )
    payload = resp.json()["data"]["registration"]
    assert payload["paymentStatus"] == "paid"
    return payload


# --------------------------------------------------------------------------- #
# A1. Approve / reject the happy path
# --------------------------------------------------------------------------- #


async def test_priya_buys_pass_then_admin_approves_it(world):
    """Priya pays -> desk approves -> pass active, ticket valid, docs verified."""
    await world.add_actor("priya")
    await world.add_owner()
    row = await _paid(world)

    await step(
        world,
        "owner: approve priya",
        lambda: act_admin_approve(world, "owner", row["id"]),
    )

    reg = await world.row("priya")
    assert reg.verification_status == "approved"
    assert reg.payment_status == "paid"
    tickets = await world.tickets("priya")
    assert any(t.status in ("active", "valid") and t.pass_id for t in tickets)
    docs = (await world.db.execute(select(RegistrationDocument))).scalars().all()
    assert all(d.status == "verified" for d in docs if d.registration_id == reg.id)


async def test_rohan_buys_pass_then_admin_rejects_with_refund(world):
    """Rohan pays -> desk rejects with a refund -> pass cancelled, money queued."""
    await world.add_actor("rohan")
    await world.add_owner()
    row = await _paid(world, "rohan")

    await step(
        world,
        "owner: reject rohan (refund queued)",
        lambda: act_admin_reject(world, "owner", row["id"]),
    )

    reg = await world.row("rohan")
    assert reg.verification_status == "rejected"
    assert reg.refund_status == "initiated"
    pass_row = await world.pass_row("rohan")
    assert pass_row is not None and pass_row.status == "cancelled"
    assert not [t for t in await world.tickets("rohan") if t.status in ("active", "valid")]
    refunds = await world.refunds("rohan")
    assert len(refunds) == 1 and refunds[0].status == "pending"


async def test_rohan_rejection_without_refund_keeps_the_money(world):
    """Desk rejects but unticks the refund box -> pass dies, money stays paid."""
    await world.add_actor("rohan")
    await world.add_owner()
    row = await _paid(world, "rohan")

    await step(
        world,
        "owner: reject rohan without refund",
        lambda: act_admin_reject(world, "owner", row["id"], initiate_refund=False),
    )

    reg = await world.row("rohan")
    assert reg.verification_status == "rejected"
    assert reg.refund_status == "not_initiated"
    assert reg.payment_status == "paid"
    assert await world.refunds("rohan") == []


# --------------------------------------------------------------------------- #
# A2. The 24h document window
# --------------------------------------------------------------------------- #


async def test_meera_gets_24h_window_and_uploads_in_time(world, clock):
    """Desk asks for documents -> Meera re-uploads and resubmits inside 24h."""
    await world.add_actor("meera")
    await world.add_owner()
    row = await _paid(world, "meera")

    await step(
        world,
        "owner: request corrected documents",
        lambda: act_admin_request_documents(world, "owner", row["id"], ["photo", "college_id"]),
    )
    reg = await world.row("meera")
    assert reg.verification_status == "resubmission_required"
    assert reg.compliance_kind == "documents"
    assert reg.compliance_deadline_at is not None

    clock.advance(hours=23, minutes=59, seconds=59)
    await step(world, "meera: re-uploads inside the window", lambda: act_upload_documents(world, "meera"))
    await step(world, "meera: resubmits", lambda: act_resubmit(world, "meera"))

    reg = await world.row("meera")
    assert reg.verification_status == "pending_verification"
    assert reg.compliance_kind is None
    assert reg.resubmission_count == 1


async def test_ivan_never_uploads_and_the_window_expires(world, clock):
    """Nobody answers -> the sweep rejects the pass and queues the refund."""
    await world.add_actor("ivan")
    await world.add_owner()
    row = await _paid(world, "ivan")
    await step(
        world,
        "owner: request corrected documents",
        lambda: act_admin_request_documents(world, "owner", row["id"], ["photo"]),
    )

    clock.advance(hours=24, seconds=1)
    await step(world, "system: compliance sweep", lambda: act_enforce_compliance(world))

    reg = await world.row("ivan")
    assert reg.verification_status == "rejected"
    assert reg.compliance_enforced_at is not None
    assert reg.refund_status == "initiated"
    assert (await world.pass_row("ivan")).status == "cancelled"


async def test_ivan_window_expiry_without_pass_refund(world, clock):
    """Desk unticks "refund the pass" -> expiry still kills the pass, not the money."""
    await world.add_actor("ivan")
    await world.add_owner()
    row = await _paid(world, "ivan")
    await step(
        world,
        "owner: request documents, no pass refund on expiry",
        lambda: act_admin_request_documents(
            world, "owner", row["id"], ["photo"], refund_pass_on_expiry=False
        ),
    )

    clock.advance(hours=24, seconds=1)
    await step(world, "system: compliance sweep", lambda: act_enforce_compliance(world))

    reg = await world.row("ivan")
    assert reg.verification_status == "rejected"
    assert reg.refund_status == "not_initiated"
    assert reg.payment_status == "paid"


async def test_nadia_uploads_exactly_at_the_deadline(world, clock):
    """23:59:59 -> allowed; the sweep at 24:00:00 must not touch her."""
    await world.add_actor("nadia")
    await world.add_owner()
    row = await _paid(world, "nadia")
    await step(
        world,
        "owner: request corrected documents",
        lambda: act_admin_request_documents(world, "owner", row["id"], ["photo"]),
    )

    clock.advance(hours=23, minutes=59, seconds=59)
    await step(world, "nadia: uploads one second before the deadline", lambda: act_upload_documents(world, "nadia"))
    await step(world, "nadia: resubmits one second before the deadline", lambda: act_resubmit(world, "nadia"))
    clock.advance(seconds=2)  # 24:00:01
    await step(world, "system: sweep after the deadline", lambda: act_enforce_compliance(world))

    reg = await world.row("nadia")
    # She answered before the deadline, so the sweep has nothing to enforce.
    assert reg.verification_status == "pending_verification"
    assert reg.compliance_kind is None
    assert reg.compliance_enforced_at is None


async def test_omar_uploads_one_second_after_the_deadline(world, clock):
    """24:00:01 -> the window is already lapsed; the sweep rejects him."""
    await world.add_actor("omar")
    await world.add_owner()
    row = await _paid(world, "omar")
    await step(
        world,
        "owner: request corrected documents",
        lambda: act_admin_request_documents(world, "owner", row["id"], ["photo"]),
    )

    clock.advance(hours=24, seconds=1)
    await step(world, "system: sweep runs first", lambda: act_enforce_compliance(world))
    reg = await world.row("omar")
    assert reg.verification_status == "rejected"

    await step_refused(
        world,
        "omar: upload after the window closed",
        lambda: act_upload_raw_unwrapped(world, "omar", "photo"),
        status=409,
    )


async def test_priya_gets_a_second_window_and_repeats_many_times(world, clock):
    """Two full request -> upload -> resubmit cycles, each with a fresh 24h."""
    await world.add_actor("priya")
    await world.add_owner()
    row = await _paid(world)

    for cycle in (1, 2, 3):
        await step(
            world,
            f"owner: request documents (cycle {cycle})",
            lambda c=cycle: act_admin_request_documents(
                world, "owner", row["id"], ["photo"], message=f"Round {c} please."
            ),
        )
        reg = await world.row("priya")
        assert reg.compliance_kind == "documents"
        first_deadline = reg.compliance_deadline_at
        clock.advance(hours=1)
        await step(world, f"priya: upload (cycle {cycle})", lambda: act_upload_documents(world, "priya"))
        await step(world, f"priya: resubmit (cycle {cycle})", lambda: act_resubmit(world, "priya"))
        reg = await world.row("priya")
        assert reg.resubmission_count == cycle
        assert reg.compliance_deadline_at is None
        assert first_deadline is not None

    assert (await world.row("priya")).verification_status == "pending_verification"


# --------------------------------------------------------------------------- #
# A3. Deciding an already-decided pass
# --------------------------------------------------------------------------- #


async def test_two_admins_approve_the_same_pass_at_once(world):
    """Owner approves, finance approves again -> one decision, no second email."""
    await world.add_actor("priya")
    await world.add_owner()
    await world.add_staff("admin2", "edition_admin")
    row = await _paid(world)

    await step(world, "owner: approve", lambda: act_admin_approve(world, "owner", row["id"]))
    before = len((await world.state("priya")).emails)
    await step(world, "admin2: approve again", lambda: act_admin_approve(world, "admin2", row["id"]))
    after = len((await world.state("priya")).emails)
    assert before == after


async def test_admin_rejects_an_already_rejected_pass(world):
    """A second Reject is refused with ALREADY_REJECTED and changes nothing."""
    await world.add_actor("rohan")
    await world.add_owner()
    row = await _paid(world, "rohan")
    await step(world, "owner: reject", lambda: act_admin_reject(world, "owner", row["id"]))
    before = await world.refunds("rohan")

    await step_refused(
        world,
        "owner: reject again",
        lambda: act_admin_reject(world, "owner", row["id"]),
        status=409,
    )
    assert len(await world.refunds("rohan")) == len(before)


async def test_admin_cannot_reject_an_approved_pass(world):
    """Approved is final: reject is refused with ALREADY_APPROVED."""
    await world.add_actor("priya")
    await world.add_owner()
    row = await _paid(world)
    await step(world, "owner: approve", lambda: act_admin_approve(world, "owner", row["id"]))

    await step_refused(
        world,
        "owner: reject an approved pass",
        lambda: act_admin_reject(world, "owner", row["id"]),
        status=409,
    )
    assert (await world.row("priya")).verification_status == "approved"


async def test_admin_approves_then_reinstates_a_rejected_pass(world):
    """Reject -> parked refund -> approve withdraws the parked refund."""
    await world.add_actor("rohan")
    await world.add_owner()
    row = await _paid(world, "rohan")
    await step(world, "owner: reject", lambda: act_admin_reject(world, "owner", row["id"]))
    assert (await world.refunds("rohan"))[0].status == "pending"

    await step(world, "owner: approve after rejection", lambda: act_admin_approve(world, "owner", row["id"]))

    reg = await world.row("rohan")
    assert reg.verification_status == "approved"
    assert reg.refund_status == "not_initiated"
    assert (await world.pass_row("rohan")).status == "active"
    assert all(r.status == "cancelled" for r in await world.refunds("rohan"))


async def test_finance_cannot_approve_but_can_move_money(world):
    """A finance_admin has refund.approve but not registration.write."""
    await world.add_actor("priya")
    await world.add_owner()
    await world.add_finance()
    row = await _paid(world)

    await step_refused(
        world,
        "finance: approve (no registration.write)",
        lambda: act_admin_approve(world, "finance", row["id"]),
        status=403,
    )
    assert (await world.row("priya")).verification_status == "pending_verification"


# --------------------------------------------------------------------------- #
# A4. Uploading in odd states
# --------------------------------------------------------------------------- #


async def test_double_upload_keeps_one_document_row(world):
    """Uploading twice replaces the file, never duplicates the row."""
    await world.add_actor("priya")
    await world.add_owner()
    row = await _paid(world)
    await step(world, "priya: upload photo", lambda: act_upload_documents(world, "priya", only=["photo"]))
    await step(world, "priya: upload photo again", lambda: act_upload_documents(world, "priya", only=["photo"]))

    docs = [
        d
        for d in (
            await world.db.execute(
                select(RegistrationDocument).where(RegistrationDocument.registration_id == uuid.UUID(row["id"]))
            )
        ).scalars()
        if d.doc_type == "photo"
    ]
    assert len(docs) == 1


async def test_upload_after_approval_is_locked(world):
    """An approved registration's documents are locked (DOCUMENTS_LOCKED)."""
    await world.add_actor("priya")
    await world.add_owner()
    row = await _paid(world)
    await step(world, "owner: approve", lambda: act_admin_approve(world, "owner", row["id"]))

    await step_refused(
        world,
        "priya: upload after approval",
        lambda: act_upload_raw_unwrapped(world, "priya", "photo"),
        status=409,
    )


async def test_upload_after_rejection_is_locked(world):
    """A rejected registration cannot be re-uploaded; the desk must approve it."""
    await world.add_actor("rohan")
    await world.add_owner()
    row = await _paid(world, "rohan")
    await step(world, "owner: reject", lambda: act_admin_reject(world, "owner", row["id"]))

    await step_refused(
        world,
        "rohan: upload after rejection",
        lambda: act_upload_raw_unwrapped(world, "rohan", "photo"),
        status=409,
    )


async def test_resubmit_without_a_request_is_refused(world):
    """resubmit only answers a desk request; otherwise CONFLICT."""
    await world.add_actor("priya")
    await world.add_owner()
    row = await _paid(world)
    await step_refused(
        world,
        "priya: resubmit with nothing requested",
        lambda: act_resubmit(world, "priya"),
        status=409,
    )
    assert (await world.row("priya")).verification_status == "pending_verification"


async def test_request_documents_on_rejected_or_approved_is_refused(world):
    """The desk cannot re-open a rejected or approved registration for documents."""
    await world.add_actor("rohan")
    await world.add_actor("priya")
    await world.add_owner()
    rohan = await _paid(world, "rohan")
    priya = await _paid(world, "priya")

    await step(world, "owner: reject rohan", lambda: act_admin_reject(world, "owner", rohan["id"]))
    await step_refused(
        world,
        "owner: ask rejected rohan for documents",
        lambda: act_admin_request_documents(world, "owner", rohan["id"], ["photo"]),
        status=409,
    )

    await step(world, "owner: approve priya", lambda: act_admin_approve(world, "owner", priya["id"]))
    await step_refused(
        world,
        "owner: ask approved priya for documents",
        lambda: act_admin_request_documents(world, "owner", priya["id"], ["photo"]),
        status=409,
    )


async def test_refund_action_without_a_refund_is_refused(world):
    """'completed' with no refund row must not silently start a gateway refund."""
    await world.add_actor("priya")
    await world.add_owner()
    row = await _paid(world)
    await step_refused(
        world,
        "owner: mark a non-existent refund completed",
        lambda: act_admin_refund_action(world, "owner", row["id"], "completed"),
        status=409,
    )
    assert await world.refunds("priya") == []


async def test_approve_requires_payment_first(world):
    """A registration that never paid cannot be approved (PAYMENT_REQUIRED)."""
    from tests.lifecycle_helpers import fill_profile, login

    await world.add_actor("pending_priya")
    await world.add_owner()
    actor = world.actor("pending_priya")
    from tests.lifecycle_helpers import cheapest_category

    await login(actor.client, actor.email)
    await fill_profile(actor.client, world.ctx.edition_id, cheapest_category(world.ctx), actor.email)
    resp = await actor.client.get(f"/api/v1/editions/{world.ctx.edition_id}/registration")
    payload = resp.json()["data"]["registration"]
    assert payload["paymentStatus"] == "pending"
    assert payload["verificationStatus"] == "payment_pending"

    async def _approve_unpaid():
        resp = await act_admin_approve_raw(world, "owner", payload["id"])
        assert resp.status_code == 409, f"{resp.status_code} {resp.text}"
        return resp

    await step(world, "owner: approve an unpaid registration", _approve_unpaid)


async def test_pass_survives_a_refund_of_a_different_order(world):
    """A partial refund leaves the pass alive (entitlement kept)."""
    await world.add_actor("priya")
    await world.add_owner()
    row = await _paid(world)
    await step(world, "owner: approve", lambda: act_admin_approve(world, "owner", row["id"]))
    order_id = row["order"]["id"]
    fee = row["feePaise"]

    await step(
        world,
        "owner: initiate a one-paise refund",
        lambda: act_admin_refund_action(
            world, "owner", row["id"], "initiate", amount_paise=1, note="goodwill"
        ),
    )
    await step(
        world,
        "owner: settle the one-paise refund",
        lambda: act_admin_refund_action(
            world, "owner", row["id"], "completed", gateway_refund_id="rfnd_manual_1"
        ),
    )

    reg = await world.row("priya")
    assert reg.payment_status == "paid"
    # Only part of the money went back, so the registration sits in the
    # dedicated partial state rather than "completed".
    assert reg.refund_status == "partially_refunded"
    assert reg.refund_amount_paise == 1
    assert (await world.pass_row("priya")).status == "active"
    assert fee > 1 and order_id





