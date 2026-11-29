"""Participant cancellation requests for event seats.

A participant no longer cancels a seat outright: they ask the desk to. The
request is a real row so the queue, the audit trail and the "only one open
request per seat" rule all have something durable to point at. Nothing here
moves money - approving a request hands the seat to the existing cancellation
and refund-queue code, which is why this table stores no refund arithmetic,
only the amount that was shown to the desk when the request was made.
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Timestamps, UUIDPrimaryKey

PENDING = "pending"
APPROVED = "approved"
REJECTED = "rejected"
WITHDRAWN = "withdrawn"
SUPERSEDED = "superseded"

OPEN_STATUSES = (PENDING,)
DECIDED_STATUSES = (APPROVED, REJECTED, WITHDRAWN, SUPERSEDED)


class CancellationRequest(Base, UUIDPrimaryKey, Timestamps):
    __tablename__ = "cancellation_requests"

    edition_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("convention_editions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # The seat the request is about. A cancelled seat keeps its history, so the
    # row is deleted with the registration rather than left dangling.
    registration_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("registrations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    event_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("events.id", ondelete="SET NULL"), index=True
    )
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), default=PENDING, server_default=text("'pending'"), nullable=False
    )
    # What the desk was shown at request time. Display only: approval always
    # recomputes the refundable amount through the existing refund helpers.
    requested_amount_paise: Mapped[int] = mapped_column(
        Integer, default=0, server_default=text("0"), nullable=False
    )
    decided_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_note: Mapped[str | None] = mapped_column(Text)
    # The refund row approval queued, so the queue can show where the money went
    # instead of inferring it from the order.
    refund_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("refunds.id", ondelete="SET NULL")
    )

    __table_args__ = (
        # One open request per seat, enforced by the database. A double click or
        # a retried POST cannot queue two desks decisions for one seat.
        Index(
            "uq_cancellation_request_open_seat",
            "registration_id",
            unique=True,
            postgresql_where=text("status = 'pending'"),
            sqlite_where=text("status = 'pending'"),
        ),
        Index("ix_cancellation_requests_queue", "edition_id", "status"),
    )


__all__ = [
    "CancellationRequest",
    "APPROVED",
    "DECIDED_STATUSES",
    "OPEN_STATUSES",
    "PENDING",
    "REJECTED",
    "SUPERSEDED",
    "WITHDRAWN",
]
