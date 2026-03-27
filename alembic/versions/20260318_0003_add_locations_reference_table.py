"""add locations reference table

Revision ID: 20260318_0003
Revises: 20260318_0002
Create Date: 2026-03-18 01:10:00
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "20260318_0003"
down_revision: Union[str, Sequence[str], None] = "20260318_0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "locations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("uq_locations_name", "locations", ["name"], unique=True)


def downgrade() -> None:
    op.drop_index("uq_locations_name", table_name="locations")
    op.drop_table("locations")
