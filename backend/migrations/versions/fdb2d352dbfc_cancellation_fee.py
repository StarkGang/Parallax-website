"""cancellation fee retained on a cancel-and-partial-refund

When an admin cancels a registration and refunds only part of the refundable
pool, the unrefunded remainder is a cancellation fee. It is stored on the
registration so the money card can show it without recomputing policy.

Revision ID: fdb2d352dbfc
Revises: fdb2d352dbfa
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "fdb2d352dbfc"
down_revision: str | None = "fdb2d352dbfa"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "college_registrations",
        sa.Column("cancellation_fee_paise", sa.Integer(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("college_registrations", "cancellation_fee_paise")