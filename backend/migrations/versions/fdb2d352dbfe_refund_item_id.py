"""refund.item_id

Links an item-based refund to the specific seat or stay it returns. Nullable;
old rows and amount-based refunds stay null.

Revision ID: fdb2d352dbfe
Revises: fdb2d352dbfd
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "fdb2d352dbfe"
down_revision: str | None = "fdb2d352dbfd"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "refunds",
        sa.Column("item_id", sa.String(length=64), nullable=True),
    )
    op.create_index("ix_refunds_item_id", "refunds", ["item_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_refunds_item_id", table_name="refunds")
    op.drop_column("refunds", "item_id")