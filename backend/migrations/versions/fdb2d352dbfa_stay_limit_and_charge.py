"""hostel stay limit, charge and refund policy

The registration form can offer a hostel stay. An organiser decides whether the
option appears at all, how many beds exist (``stay_limit``), what a bed costs
(``stay_fee_paise``) and whether that money is returned when a pass is
cancelled (``stay_refundable``). The per-registration ``stay_fee_paise`` records
what was actually added to a bill so refunds can honour the policy without
touching the pass fee.

Revision ID: fdb2d352dbfa
Revises: fdb2d352dbf9
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "fdb2d352dbfa"
down_revision: str | None = "fdb2d352dbf9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "registration_settings",
        sa.Column(
            "stay_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )
    op.add_column(
        "registration_settings",
        sa.Column(
            "stay_limit",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
    )
    op.add_column(
        "registration_settings",
        sa.Column(
            "stay_fee_paise",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
    )
    op.add_column(
        "registration_settings",
        sa.Column(
            "stay_refundable",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
    )
    op.add_column(
        "registration_settings",
        sa.Column(
            "platform_fee_on_stay",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )
    op.add_column(
        "registration_settings",
        sa.Column(
            "stay_hold_minutes",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("30"),
        ),
    )
    op.add_column(
        "college_registrations",
        sa.Column(
            "stay_fee_paise",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
    )
    op.add_column(
        "refunds",
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
    )
    op.create_index(
        "uq_refund_idempotency",
        "refunds",
        ["idempotency_key"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("uq_refund_idempotency", table_name="refunds")
    op.drop_column("refunds", "idempotency_key")
    op.drop_column("college_registrations", "stay_fee_paise")
    op.drop_column("registration_settings", "stay_hold_minutes")
    op.drop_column("registration_settings", "platform_fee_on_stay")
    op.drop_column("registration_settings", "stay_refundable")
    op.drop_column("registration_settings", "stay_fee_paise")
    op.drop_column("registration_settings", "stay_limit")
    op.drop_column("registration_settings", "stay_enabled")