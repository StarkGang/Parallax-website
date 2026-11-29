"""refund.original_amount_paise

Keeps the amount the desk queued on the settled refund row, so a partial
settlement's retained remainder is computed from data instead of parsing the
free-text reason note. Old rows stay null and show no line.

Revision ID: fdb2d352dbfd
Revises: fdb2d352dbfc
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "fdb2d352dbfd"
down_revision: str | None = "fdb2d352dbfc"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "refunds",
        sa.Column("original_amount_paise", sa.Integer(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("refunds", "original_amount_paise")