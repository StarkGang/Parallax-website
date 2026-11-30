"""Everything that decides *what* a transactional email says.

The email module renders; this module collects. Keeping the two apart means a
service never has to know the shape of a template, and a template can never
reach into an ORM row.

Design rules:

* A notification is queued from the same transaction as the write it describes,
  so an attendee can see the row in their portal before the outbox dispatcher
  picks it up.
* Payloads are flat and JSON-safe (the outbox stores them), which is why only
  strings and integers go in.
* Anything missing is omitted rather than rendered as "None", ``:`` or a blank
  line: an email that says "Refund reference:" and stops is worse than one that
  does not mention it.
"""

from __future__ import annotations

import uuid
from typing import Any, Iterable, Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.integrations import email as email_outbox
from app.models.commerce import ConventionPass, Registration, Ticket
from app.models.edition import ConventionEdition
from app.models.registration import CollegeRegistration
from app.models.user import User
from app.services.tickets import ticket_token_for

logger = get_logger("notifications")


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
async def _edition_context(db: AsyncSession, edition_id: uuid.UUID) -> dict[str, str]:
    edition = await db.get(ConventionEdition, edition_id)
    if edition is None:
        return {}
    out: dict[str, str] = {}
    if edition.venue:
        city = f", {edition.city}" if getattr(edition, "city", None) else ""
        out["venue"] = f"{edition.venue}{city}"
    starts = getattr(edition, "starts_at", None)
    ends = getattr(edition, "ends_at", None)
    if starts and ends:
        out["editionDates"] = f"{starts:%d %b %Y} – {ends:%d %b %Y}"
    elif starts:
        out["editionDates"] = f"{starts:%d %b %Y}"
    if getattr(edition, "name", None):
        out["editionName"] = edition.name
    return out


async def _pass_token(db: AsyncSession, user_id: uuid.UUID) -> str | None:
    """The attendee's live pass QR payload, or None when no ticket exists yet.

    The token is derived from the ticket id, so it can always be regenerated —
    nothing secret needs to be stored to email a QR.
    """
    ticket = (
        (
            await db.execute(
                select(Ticket)
                .where(
                    Ticket.user_id == user_id,
                    Ticket.pass_id.is_not(None),
                    Ticket.status.in_(("active", "valid")),
                )
                .order_by(Ticket.issued_at.desc())
                .limit(1)
            )
        )
        .scalars()
        .first()
    )
    return ticket_token_for(ticket.id) if ticket else None


async def _seat_token(db: AsyncSession, registration_id: uuid.UUID) -> str | None:
    ticket = (
        (
            await db.execute(
                select(Ticket)
                .where(
                    Ticket.registration_id == registration_id,
                    Ticket.status.in_(("active", "valid")),
                )
                .order_by(Ticket.issued_at.desc())
                .limit(1)
            )
        )
        .scalars()
        .first()
    )
    return ticket_token_for(ticket.id) if ticket else None


async def _recipient(db: AsyncSession, user_id: uuid.UUID, fallback: str | None = None) -> str | None:
    if fallback:
        return fallback
    user = await db.get(User, user_id)
    return user.email if user else None


async def queue(
    db: AsyncSession,
    *,
    recipient: str | None,
    template: str,
    payload: dict[str, Any],
) -> None:
    """Queue one email, never raising into the caller's transaction."""
    if not recipient:
        logger.info("email_no_recipient", template=template)
        return
    try:
        await email_outbox.enqueue(db, recipient=recipient, template=template, payload=payload)
    except Exception as exc:  # noqa: BLE001 - notification must not fail the write
        logger.warning("email_enqueue_failed", template=template, error=str(exc)[:200])


# --------------------------------------------------------------------------- #
# Pass (college registration) payloads
# --------------------------------------------------------------------------- #
async def pass_payload(
    db: AsyncSession,
    row: CollegeRegistration,
    values: dict[str, Any] | None = None,
    *,
    include_qr: bool = False,
) -> dict[str, Any]:
    """The full data set a pass email can use, merged over caller values."""
    payload: dict[str, Any] = {
        "registration": row.registration_number,
        "participant": row.full_name,
        "category": row.category_name,
        "passFeePaise": int(row.fee_paise or 0),
        "stayFeePaise": int(row.stay_fee_paise or 0),
        "totalPaise": int(row.fee_paise or 0)
        + int(row.additional_paid_paise or 0)
        + int(row.stay_fee_paise or 0),
    }
    if row.additional_paid_paise:
        payload["additionalPaidPaise"] = int(row.additional_paid_paise)
    payload.update(await _edition_context(db, row.edition_id))
    payload.update({key: value for key, value in (values or {}).items() if value not in (None, "")})

    if include_qr:
        token = await _pass_token(db, row.user_id)
        if token:
            payload["token"] = token
    return payload


# --------------------------------------------------------------------------- #
# Event seats
# --------------------------------------------------------------------------- #
async def seat_confirmation(
    db: AsyncSession,
    *,
    order_id: uuid.UUID,
    user_id: uuid.UUID,
    edition_id: uuid.UUID,
    seats: Sequence[Registration],
    amount_paise: int,
    order_short_id: str | None = None,
) -> None:
    """Confirm an event booking with a room-entry QR per confirmed seat."""
    if not seats:
        return
    recipient = await _recipient(db, user_id)
    if not recipient:
        return

    titles: list[str] = []
    qr_tokens: list[tuple[str, str]] = []
    for seat in seats:
        title = await _event_title(db, seat.event_id) or "Event"
        state = "" if seat.status == "confirmed" else f" ({seat.status})"
        titles.append(f"{title}{state}")
        if seat.status == "confirmed":
            token = await _seat_token(db, seat.id)
            if token:
                qr_tokens.append((title, token))

    user = await db.get(User, user_id)
    payload: dict[str, Any] = {
        "participant": user.full_name if user else None,
        "registration": seats[0].registration_number,
        "order": order_short_id or str(order_id)[:8],
        "seatList": titles,
        "totalPaise": int(amount_paise or 0),
    }
    payload.update(await _edition_context(db, edition_id))
    if qr_tokens:
        payload["token"] = qr_tokens[0][1]
        payload["seatLabel"] = qr_tokens[0][0]
    await queue(db, recipient=recipient, template="seat_order_paid", payload=payload)


async def _event_title(db: AsyncSession, event_id: uuid.UUID) -> str | None:
    from app.models.edition import Event  # local import: models module is heavy

    event = await db.get(Event, event_id)
    return event.title if event else None


async def seat_cancelled(
    db: AsyncSession,
    seat: Registration,
    *,
    cancelled_by: str,
    reason: str | None,
    refund_paise: int | None,
    refund_pending: bool,
) -> None:
    recipient = await _recipient(db, seat.user_id)
    if not recipient:
        return
    by = {"user": "you", "admin": "the organisers", "system": "the system"}.get(
        cancelled_by, cancelled_by or "the organisers"
    )
    payload: dict[str, Any] = {
        "registration": seat.registration_number,
        "event": await _event_title(db, seat.event_id),
        "cancelledBy": by,
        "reason": reason,
    }
    if refund_paise:
        payload["amountPaise"] = int(refund_paise)
    if refund_pending:
        payload["message"] = "The refund is queued with the finance desk. Nothing has left yet."
    payload.update(await _edition_context(db, seat.edition_id))
    await queue(db, recipient=recipient, template="seat_cancelled", payload=payload)


# --------------------------------------------------------------------------- #
# Teams
# --------------------------------------------------------------------------- #
async def team_membership(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    team_name: str,
    event_title: str | None,
    leader_name: str | None,
    invite_code: str | None,
    edition_id: uuid.UUID,
) -> None:
    recipient = await _recipient(db, user_id)
    if not recipient:
        return
    payload: dict[str, Any] = {
        "team": team_name,
        "event": event_title,
        "leader": leader_name,
        "inviteCode": invite_code,
    }
    payload.update(await _edition_context(db, edition_id))
    await queue(db, recipient=recipient, template="team_membership", payload=payload)


__all__ = [
    "pass_payload",
    "queue",
    "seat_cancelled",
    "seat_confirmation",
    "team_membership",
]
