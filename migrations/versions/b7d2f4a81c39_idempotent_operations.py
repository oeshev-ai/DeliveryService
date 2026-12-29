"""idempotent operations table

Revision ID: b7d2f4a81c39
Revises: e6b1c0a4d2f3
Create Date: 2026-12-29 15:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b7d2f4a81c39"
down_revision: str | Sequence[str] | None = "e6b1c0a4d2f3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Журнал выполненных операций для повторов с тем же ключом."""
    op.create_table(
        "idempotent_operations",
        sa.Column("key", sa.String(length=128), nullable=False),
        sa.Column("order_id", sa.String(length=32), nullable=False),
        sa.Column("payment_id", sa.String(length=64), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("key"),
    )
    op.create_index(
        op.f("ix_idempotent_operations_order_id"),
        "idempotent_operations",
        ["order_id"],
        unique=False,
    )


def downgrade() -> None:
    """Убирает журнал операций."""
    op.drop_index(op.f("ix_idempotent_operations_order_id"), table_name="idempotent_operations")
    op.drop_table("idempotent_operations")
