"""Participant cancellation requests: ask, withdraw, approve or reject.

A participant never cancels a seat outright any more. They file a request, the
desk decides, and only an approval hands the seat to the existing cancellation
and refund-queue code. That keeps every rule that already existed - refund
basis, ceiling, platform fee, when the pass/QR/seats/bed are revoked - in one
place, and makes this module a workflow on top of it rather than a second
cancellation implementation.

Rules enforced here (never only in the UI):

* the edition master switch and the per-event toggle must both be on,
* the seat must not already be cancelled or refunded,
* one open request per seat (the table has a partial unique index as backstop),
* the 24-hour cutoff is checked when the request is made, not when it is
  approved, so a request cannot be stranded by the clock,
* approval is idempotent: a second click sees ``ALREADY_DECIDED``.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import Request
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import Conflict, NotFound, ValidationFailed
from app.models.cancellation import (
    APPROVED,
    PENDING,
    REJECTED,
    SUPERSEDED,
    WITHDRAWN,
    CancellationRequest,
)
from app.models.commerce import (
    PaymentOrder,
    Refund,
    Registration,
)
from app.models.edition import ConventionEdition, Event
from app.models.registration import CollegeRegistration, RegistrationNotification
from app.models.user import User
from app.services.audit import record

CANCELLATION_CUTOFF_HOURS = 24
MIN_REASON_LENGTH = 10

MSG_CLOSED = "Cancellations are closed. Contact the registration desk."
MSG_EVENT_CLOSED = "This event can't be cancelled online."
MSG_ALREADY = "This registration is already cancelled."
MSG_OPEN = "You already have a cancellation request pending for this registration."
MSG_CUTOFF = (
    f"Registrations cannot be cancelled within {CANCELLATION_CUTOFF_HOURS} hours "
    "of the event start. Contact the helpdesk if you cannot attend."
)


# --------------------------------------------------------------------------- #
# Switches and gates
# --------------------------------------------------------------------------- #
async def _settings(db: AsyncSession, edition_id: uuid.UUID):
    from app.services.college_registrations import settings_for

    return await settings_for(db, edition_id, create=False)


async def edition_allows(db: AsyncSession, edition_id: uuid.UUID) -> bool:
    """The edition master switch. No settings row yet means today's behaviour."""
    settings = await _settings(db, edition_id)
    if settings is None:
        return True
    return bool(getattr(settings, "allow_participant_cancellation", True))


async def event_allows(db: AsyncSession, event_id: uuid.UUID | None) -> bool:
    if event_id is None:
        return True
    event = await db.get(Event, event_id)
    if event is None:
        return False
    return bool(getattr(event, "allow_participant_cancellation", True))


async def is_refunded_or_cancelled(db: AsyncSession, reg: Registration) -> bool:
    if reg.status == "cancelled":
        return True
    if reg.order_id is None:
        return False
    order = await db.get(PaymentOrder, reg.order_id)
    return order is not None and order.status == "refunded"


async def potential_refund_paise(db: AsyncSession, reg: Registration) -> int:
    """What the desk would refund today, for display in the queue.

    Read-only mirror of the seating refund rule: the refundable basis of the
    order minus anything already committed. It is never used as the amount when
    approving - the cancellation service recomputes it.
    """
    if reg.order_id is None or int(reg.fee_paise or 0) <= 0:
        return 0
    order = await db.get(PaymentOrder, reg.order_id)
    if order is None or order.status != "paid":
        return 0
    from app.services.payments import refundable_basis

    committed = int(
        (
            await db.execute(
                select(func.coalesce(func.sum(Refund.amount_paise), 0)).where(
                    Refund.order_id == order.id,
                    Refund.status.in_(["pending", "processing", "processed"]),
                )
            )
        ).scalar()
        or 0
    )
    return max(0, min(int(reg.fee_paise), refundable_basis(order) - committed))


async def open_request_for(
    db: AsyncSession, registration_id: uuid.UUID
) -> CancellationRequest | None:
    return (
        (
            await db.execute(
                select(CancellationRequest)
                .where(
                    CancellationRequest.registration_id == registration_id,
                    CancellationRequest.status == PENDING,
                )
                .order_by(CancellationRequest.created_at.desc())
            )
        )
        .scalars()
        .first()
    )


async def block_reason(
    db: AsyncSession, reg: Registration, *, check_cutoff: bool = True
) -> tuple[str | None, str | None]:
    """Return ``(code, message)`` when this seat cannot be cancelled by its owner."""
    if await is_refunded_or_cancelled(db, reg):
        return "ALREADY_CANCELLED", MSG_ALREADY
    if not await edition_allows(db, reg.edition_id):
        return "CANCELLATIONS_CLOSED", MSG_CLOSED
    if not await event_allows(db, reg.event_id):
        return "EVENT_CANCELLATION_DISABLED", MSG_EVENT_CLOSED
    if await open_request_for(db, reg.id) is not None:
        return "REQUEST_ALREADY_OPEN", MSG_OPEN
    if check_cutoff:
        event = await db.get(Event, reg.event_id)
        entry = event.starts_at if event is not None else None
        if entry is not None:
            if entry.tzinfo is None:
                from app.services.editions import aware

                entry = aware(entry)
            if entry <= datetime.now(UTC) + timedelta(hours=CANCELLATION_CUTOFF_HOURS):
                return "CANCELLATION_CLOSED", MSG_CUTOFF
    return None, None


# --------------------------------------------------------------------------- #
# Notifications
# --------------------------------------------------------------------------- #
async def _notify_participant(
    db: AsyncSession,
    reg: Registration,
    *,
    kind: str,
    title: str,
    body: str,
    template: str,
    values: dict[str, Any] | None = None,
) -> None:
    """In-portal row plus one email, linked to the pass when the attendee has one."""
    college_id = (
        (
            await db.execute(
                select(CollegeRegistration.id)
                .where(
                    CollegeRegistration.user_id == reg.user_id,
                    CollegeRegistration.edition_id == reg.edition_id,
                )
                .order_by(CollegeRegistration.created_at.desc())
            )
        )
        .scalars()
        .first()
    )
    db.add(
        RegistrationNotification(
            edition_id=reg.edition_id,
            user_id=reg.user_id,
            registration_id=college_id,
            kind=kind,
            title=title,
            body=body,
        )
    )
    user = await db.get(User, reg.user_id)
    recipient = user.email if user else None
    if not recipient:
        return
    event = await db.get(Event, reg.event_id)
    edition = await db.get(ConventionEdition, reg.edition_id)
    payload: dict[str, Any] = {
        "participant": user.full_name if user else None,
        "registration": reg.registration_number,
        "event": event.title if event else None,
        "editionName": edition.name if edition else None,
        "message": body,
    }
    payload.update({k: v for k, v in (values or {}).items() if v not in (None, "")})
    try:
        from app.services.notifications import queue

        await queue(db, recipient=recipient, template=template, payload=payload)
    except Exception:  # noqa: BLE001 - mail must never fail the decision
        from app.core.logging import get_logger

        get_logger("cancellation").warning(
            "cancellation_email_failed reg=%s kind=%s", reg.id, kind
        )


async def _notify_desk(
    db: AsyncSession, reg: Registration, req: CancellationRequest
) -> None:
    edition = await db.get(ConventionEdition, reg.edition_id)
    recipient = getattr(edition, "contact_email", None) if edition else None
    if not recipient:
        return
    user = await db.get(User, reg.user_id)
    event = await db.get(Event, reg.event_id)
    try:
        from app.services.notifications import queue

        await queue(
            db,
            recipient=recipient,
            template="cancellation_request_new",
            payload={
                "participant": user.full_name if user else None,
                "email": user.email if user else None,
                "event": event.title if event else None,
                "registration": reg.registration_number,
                "reason": req.reason,
                "amountPaise": int(req.requested_amount_paise or 0),
                "editionName": edition.name if edition else None,
            },
        )
    except Exception:  # noqa: BLE001 - the queue is the source of truth
        from app.core.logging import get_logger

        get_logger("cancellation").warning("desk_notify_failed req=%s", req.id)


# --------------------------------------------------------------------------- #
# Participant actions
# --------------------------------------------------------------------------- #
async def create_request(
    db: AsyncSession,
    request: Request,
    user_id: uuid.UUID,
    edition_id: uuid.UUID,
    registration_id: uuid.UUID,
    reason: str,
) -> CancellationRequest:
    clean_reason = (reason or "").strip()
    if len(clean_reason) < MIN_REASON_LENGTH:
        raise ValidationFailed(
            "Tell the organisers why you need to cancel "
            f"(at least {MIN_REASON_LENGTH} characters)."
        )
    # Lock the seat so two parallel requests cannot both pass the open-request
    # check before either one is written.
    reg = (
        (
            await db.execute(
                select(Registration)
                .where(Registration.id == registration_id)
                .with_for_update()
            )
        )
        .scalars()
        .first()
    )
    if reg is None or reg.user_id != user_id or reg.edition_id != edition_id:
        raise NotFound("Registration not found.")

    code, message = await block_reason(db, reg)
    if code is not None:
        raise Conflict(message or MSG_ALREADY, code=code)

    row = CancellationRequest(
        edition_id=reg.edition_id,
        user_id=user_id,
        registration_id=reg.id,
        event_id=reg.event_id,
        reason=clean_reason,
        status=PENDING,
        requested_amount_paise=await potential_refund_paise(db, reg),
    )
    db.add(row)
    try:
        await db.flush()
    except IntegrityError as exc:
        # The partial unique index caught a request that slipped in between the
        # check and the insert.
        await db.rollback()
        raise Conflict(MSG_OPEN, code="REQUEST_ALREADY_OPEN") from exc

    await _notify_participant(
        db,
        reg,
        kind="cancellation_request_received",
        title="Cancellation request received",
        body=(
            "Your cancellation request is with the organisers. Your registration "
            "stays active until it is approved, and you are expected to attend meanwhile."
        ),
        template="cancellation_request_received",
        values={"reason": clean_reason},
    )
    await _notify_desk(db, reg, row)
    await record(
        db,
        request,
        actor_id=user_id,
        action="cancellation.requested",
        resource_type="cancellation_request",
        resource_id=str(row.id),
        after={
            "registrationId": str(reg.id),
            "eventId": str(reg.event_id),
            "reason": clean_reason,
            "status": PENDING,
        },
    )
    await db.flush()
    return row


async def withdraw(
    db: AsyncSession,
    request: Request,
    user_id: uuid.UUID,
    edition_id: uuid.UUID,
    request_id: uuid.UUID,
) -> CancellationRequest:
    row = (
        (
            await db.execute(
                select(CancellationRequest)
                .where(
                    CancellationRequest.id == request_id,
                    CancellationRequest.edition_id == edition_id,
                    CancellationRequest.user_id == user_id,
                )
                .with_for_update()
            )
        )
        .scalars()
        .first()
    )
    if row is None:
        raise NotFound("Cancellation request not found.")
    if row.status != PENDING:
        raise Conflict(
            "Only a pending request can be withdrawn.", code="ALREADY_DECIDED"
        )
    row.status = WITHDRAWN
    row.decided_at = datetime.now(UTC)
    row.decided_by = user_id
    reg = await db.get(Registration, row.registration_id)
    if reg is not None:
        await _notify_participant(
            db,
            reg,
            kind="cancellation_request_withdrawn",
            title="Cancellation request withdrawn",
            body=(
                "You withdrew your cancellation request. Your registration stays "
                "active and you are expected to attend."
            ),
            template="cancellation_request_withdrawn",
        )
    await record(
        db,
        request,
        actor_id=user_id,
        action="cancellation.withdrawn",
        resource_type="cancellation_request",
        resource_id=str(row.id),
        before={"status": PENDING},
        after={"status": WITHDRAWN},
    )
    await db.flush()
    return row


async def list_for_user(
    db: AsyncSession, user_id: uuid.UUID, edition_id: uuid.UUID
) -> list[CancellationRequest]:
    return list(
        (
            await db.execute(
                select(CancellationRequest)
                .where(
                    CancellationRequest.user_id == user_id,
                    CancellationRequest.edition_id == edition_id,
                )
                .order_by(CancellationRequest.created_at.desc())
            )
        ).scalars()
    )


async def requests_by_registration(
    db: AsyncSession, registration_ids: list[uuid.UUID]
) -> dict[uuid.UUID, CancellationRequest]:
    """Latest request per seat, for the participant's registration list."""
    if not registration_ids:
        return {}
    rows = list(
        (
            await db.execute(
                select(CancellationRequest)
                .where(CancellationRequest.registration_id.in_(registration_ids))
                .order_by(CancellationRequest.created_at.desc())
            )
        ).scalars()
    )
    out: dict[uuid.UUID, CancellationRequest] = {}
    for row in rows:
        # A pending request always wins over an older decision.
        current = out.get(row.registration_id)
        if current is None or (
            current.status != PENDING and row.status == PENDING
        ):
            out[row.registration_id] = row
    return out


# --------------------------------------------------------------------------- #
# Desk actions
# --------------------------------------------------------------------------- #
async def queue(
    db: AsyncSession, edition_id: uuid.UUID, *, status: str = PENDING
) -> list[dict[str, Any]]:
    stmt = (
        select(CancellationRequest)
        .where(CancellationRequest.edition_id == edition_id)
        .order_by(CancellationRequest.created_at.asc())
    )
    if status and status != "all":
        stmt = stmt.where(CancellationRequest.status == status)
    rows = list((await db.execute(stmt)).scalars())
    out: list[dict[str, Any]] = []
    for row in rows:
        reg = await db.get(Registration, row.registration_id)
        if reg is None:
            continue
        event = await db.get(Event, row.event_id) if row.event_id else None
        user = await db.get(User, row.user_id)
        decider = await db.get(User, row.decided_by) if row.decided_by else None
        out.append(
            {
                "id": str(row.id),
                "status": row.status,
                "reason": row.reason,
                "amountPaise": int(row.requested_amount_paise or 0),
                "requestedAt": _iso(row.created_at),
                "decidedAt": _iso(row.decided_at),
                "decisionNote": row.decision_note,
                "decidedBy": decider.full_name if decider else None,
                "participant": {
                    "id": str(user.id) if user else str(row.user_id),
                    "name": user.full_name if user else "Participant",
                    "email": user.email if user else None,
                },
                "event": {
                    "id": str(event.id) if event else None,
                    "title": event.title if event else "Event",
                },
                "registration": {
                    "id": str(reg.id),
                    "number": reg.registration_number,
                    "kind": reg.kind,
                    "feePaise": int(reg.fee_paise or 0),
                    "status": reg.status,
                },
                "refundId": str(row.refund_id) if row.refund_id else None,
            }
        )
    return out


async def approve(
    db: AsyncSession,
    request: Request,
    actor: User,
    actor_role: str | None,
    request_id: uuid.UUID,
    *,
    note: str | None = None,
) -> dict[str, Any]:
    # Row lock: the second click of a double submit waits, then sees the
    # decision already recorded and is refused instead of cancelling twice.
    row = (
        (
            await db.execute(
                select(CancellationRequest)
                .where(CancellationRequest.id == request_id)
                .with_for_update()
            )
        )
        .scalars()
        .first()
    )
    if row is None:
        raise NotFound("Cancellation request not found.")
    if row.status != PENDING:
        raise Conflict(
            "This request has already been decided.", code="ALREADY_DECIDED"
        )
    reg = await db.get(Registration, row.registration_id)
    if reg is None:
        row.status = SUPERSEDED
        row.decided_at = datetime.now(UTC)
        row.decided_by = actor.id
        row.decision_note = "The registration no longer exists."
        return {"status": SUPERSEDED, "cancelled": False}

    if await is_refunded_or_cancelled(db, reg):
        # The seat was cancelled (or refunded) by another path while the
        # request waited. Close the request instead of refunding twice.
        row.status = SUPERSEDED
        row.decided_at = datetime.now(UTC)
        row.decided_by = actor.id
        row.decision_note = "The seat was already cancelled or refunded."
        await record(
            db,
            request,
            actor_id=actor.id,
            actor_role=actor_role,
            action="cancellation.superseded",
            resource_type="cancellation_request",
            resource_id=str(row.id),
            before={"status": PENDING},
            after={"status": SUPERSEDED, "reason": row.decision_note},
        )
        await db.flush()
        return {"status": SUPERSEDED, "cancelled": False}

    from app.services.registrations import cancel_registration

    existing_ids: set[uuid.UUID] = set()
    if reg.order_id is not None:
        existing_ids = set(
            (
                await db.execute(
                    select(Refund.id).where(Refund.order_id == reg.order_id)
                )
            ).scalars()
        )
    decision_reason = f"Approved cancellation request: {row.reason}"
    result = await cancel_registration(
        db,
        request,
        user_id=reg.user_id,
        registration_id=reg.id,
        reason=decision_reason,
        cancelled_by="admin",
        refund_reason_code="user_cancellation",
        actor_id=actor.id,
        desk_approval=True,
        send_email=False,
    )
    new_refund_id = None
    refund_amount = 0
    if reg.order_id is not None:
        rows = list(
            (
                await db.execute(
                    select(Refund)
                    .where(Refund.order_id == reg.order_id)
                    .order_by(Refund.created_at.desc())
                )
            ).scalars()
        )
        for item in rows:
            if item.id not in existing_ids and item.status == "pending":
                new_refund_id = item.id
                refund_amount = int(item.amount_paise or 0)
                break

    row.status = APPROVED
    row.decided_at = datetime.now(UTC)
    row.decided_by = actor.id
    row.decision_note = (note or "").strip() or None
    row.refund_id = new_refund_id
    await _notify_participant(
        db,
        reg,
        kind="cancellation_request_approved",
        title="Cancellation request approved",
        body=(
            "Your cancellation request was approved. Your seat has been released and "
            "any refund is queued with the finance desk. No money has left yet; you will "
            "be told when it is sent."
        ),
        template="cancellation_request_approved",
        values={
            "reason": row.reason,
            "amountPaise": refund_amount,
            "note": row.decision_note,
        },
    )
    await record(
        db,
        request,
        actor_id=actor.id,
        actor_role=actor_role,
        action="cancellation.approved",
        resource_type="cancellation_request",
        resource_id=str(row.id),
        before={"status": PENDING},
        after={
            "status": APPROVED,
            "note": row.decision_note,
            "registrationId": str(reg.id),
            "refundId": str(new_refund_id) if new_refund_id else None,
            "cancelled": bool(result.get("applied")),
        },
    )
    await db.flush()
    return {
        "status": APPROVED,
        "cancelled": bool(result.get("applied")),
        "refundId": str(new_refund_id) if new_refund_id else None,
    }


async def reject(
    db: AsyncSession,
    request: Request,
    actor: User,
    actor_role: str | None,
    request_id: uuid.UUID,
    note: str,
) -> dict[str, Any]:
    clean_note = (note or "").strip()
    if len(clean_note) < 5:
        raise ValidationFailed("Add a short note explaining the decision.")
    row = (
        (
            await db.execute(
                select(CancellationRequest)
                .where(CancellationRequest.id == request_id)
                .with_for_update()
            )
        )
        .scalars()
        .first()
    )
    if row is None:
        raise NotFound("Cancellation request not found.")
    if row.status != PENDING:
        raise Conflict(
            "This request has already been decided.", code="ALREADY_DECIDED"
        )
    reg = await db.get(Registration, row.registration_id)
    row.status = REJECTED
    row.decided_at = datetime.now(UTC)
    row.decided_by = actor.id
    row.decision_note = clean_note
    if reg is not None:
        await _notify_participant(
            db,
            reg,
            kind="cancellation_request_rejected",
            title="Cancellation request not approved",
            body=(
                "Your cancellation request was not approved. You are expected to attend.\n\n"
                f"Organiser note: {clean_note}"
            ),
            template="cancellation_request_rejected",
            values={"reason": row.reason, "note": clean_note},
        )
    await record(
        db,
        request,
        actor_id=actor.id,
        actor_role=actor_role,
        action="cancellation.rejected",
        resource_type="cancellation_request",
        resource_id=str(row.id),
        before={"status": PENDING},
        after={
            "status": REJECTED,
            "note": clean_note,
            "registrationId": str(row.registration_id),
        },
    )
    await db.flush()
    return {"status": REJECTED}


# --------------------------------------------------------------------------- #
# Closed by another cancellation path
# --------------------------------------------------------------------------- #
async def _supersede(
    db: AsyncSession, stmt, *, reason: str, actor_id: uuid.UUID | None = None
) -> int:
    rows = list((await db.execute(stmt)).scalars())
    if not rows:
        return 0
    now = datetime.now(UTC)
    for row in rows:
        row.status = SUPERSEDED
        row.decided_at = now
        row.decided_by = actor_id
        row.decision_note = reason
        await record(
            db,
            None,
            actor_id=actor_id,
            action="cancellation.superseded",
            resource_type="cancellation_request",
            resource_id=str(row.id),
            before={"status": PENDING},
            after={"status": SUPERSEDED, "reason": reason},
        )
    return len(rows)


async def supersede_for_registration(
    db: AsyncSession, registration_id: uuid.UUID, *, reason: str
) -> int:
    return await _supersede(
        db,
        select(CancellationRequest).where(
            CancellationRequest.registration_id == registration_id,
            CancellationRequest.status == PENDING,
        ),
        reason=reason,
    )


async def supersede_for_event(
    db: AsyncSession, event_id: uuid.UUID, *, reason: str, actor_id: uuid.UUID | None = None
) -> int:
    return await _supersede(
        db,
        select(CancellationRequest).where(
            CancellationRequest.event_id == event_id,
            CancellationRequest.status == PENDING,
        ),
        reason=reason,
        actor_id=actor_id,
    )


async def supersede_for_edition(
    db: AsyncSession, edition_id: uuid.UUID, *, reason: str, actor_id: uuid.UUID | None = None
) -> int:
    return await _supersede(
        db,
        select(CancellationRequest).where(
            CancellationRequest.edition_id == edition_id,
            CancellationRequest.status == PENDING,
        ),
        reason=reason,
        actor_id=actor_id,
    )


def request_payload(row: CancellationRequest) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "status": row.status,
        "reason": row.reason,
        "registrationId": str(row.registration_id),
        "eventId": str(row.event_id) if row.event_id else None,
        "amountPaise": int(row.requested_amount_paise or 0),
        "requestedAt": _iso(row.created_at),
        "decidedAt": _iso(row.decided_at),
        "decisionNote": row.decision_note,
        "refundId": str(row.refund_id) if row.refund_id else None,
    }


def _iso(value: Any) -> str | None:
    if value is None:
        return None
    from app.services.editions import aware

    return aware(value).isoformat()


__all__ = [
    "MSG_CLOSED",
    "MSG_EVENT_CLOSED",
    "MSG_CUTOFF",
    "MSG_OPEN",
    "approve",
    "block_reason",
    "create_request",
    "edition_allows",
    "event_allows",
    "is_refunded_or_cancelled",
    "list_for_user",
    "open_request_for",
    "potential_refund_paise",
    "queue",
    "reject",
    "request_payload",
    "requests_by_registration",
    "supersede_for_edition",
    "supersede_for_event",
    "supersede_for_registration",
    "withdraw",
]
