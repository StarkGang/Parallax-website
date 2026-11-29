"""participant cancellation requests

Participant cancellation is no longer instant. Two switches decide whether a
participant may ask at all (the edition-wide ``registration_settings`` switch
and a per-event toggle, both on by default so existing editions behave exactly
as before), and the ask itself is a ``cancellation_requests`` row the desk
approves or rejects. Approving hands the seat to the existing cancellation and
refund-queue code; this migration adds no refund arithmetic and changes no
existing column.

Revision ID: fdb2d352dbff
Revises: fdb2d352dbfe
Create Date: 2026-12-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "fdb2d352dbff"
down_revision: str | None = "fdb2d352dbfe"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "registration_settings",
        sa.Column(
            "allow_participant_cancellation",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
    )
    op.add_column(
        "events",
        sa.Column(
            "allow_participant_cancellation",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
    )
    op.create_table(
        "cancellation_requests",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column(
            "edition_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("convention_editions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "registration_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("registrations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "event_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("events.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column(
            "status",
            sa.String(length=20),
            nullable=False,
            server_default=sa.text("'pending'"),
        ),
        sa.Column(
            "requested_amount_paise",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "decided_by",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decision_note", sa.Text(), nullable=True),
        sa.Column(
            "refund_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("refunds.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_cancellation_requests_edition_id",
        "cancellation_requests",
        ["edition_id"],
    )
    op.create_index(
        "ix_cancellation_requests_user_id",
        "cancellation_requests",
        ["user_id"],
    )
    op.create_index(
        "ix_cancellation_requests_registration_id",
        "cancellation_requests",
        ["registration_id"],
    )
    op.create_index(
        "ix_cancellation_requests_event_id",
        "cancellation_requests",
        ["event_id"],
    )
    op.create_index(
        "ix_cancellation_requests_queue",
        "cancellation_requests",
        ["edition_id", "status"],
    )
    op.create_index(
        "uq_cancellation_request_open_seat",
        "cancellation_requests",
        ["registration_id"],
        unique=True,
        postgresql_where=sa.text("status = 'pending'"),
        sqlite_where=sa.text("status = 'pending'"),
    )


def downgrade() -> None:
    op.drop_index("uq_cancellation_request_open_seat", table_name="cancellation_requests")
    op.drop_index("ix_cancellation_requests_queue", table_name="cancellation_requests")
    op.drop_index("ix_cancellation_requests_event_id", table_name="cancellation_requests")
    op.drop_index("ix_cancellation_requests_registration_id", table_name="cancellation_requests")
    op.drop_index("ix_cancellation_requests_user_id", table_name="cancellation_requests")
    op.drop_index("ix_cancellation_requests_edition_id", table_name="cancellation_requests")
    op.drop_table("cancellation_requests")
    op.drop_column("events", "allow_participant_cancellation")
    op.drop_column("registration_settings", "allow_participant_cancellation")
