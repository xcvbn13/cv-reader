"""add certifications reference table

Revision ID: 20260318_0006
Revises: 20260318_0005
Create Date: 2026-03-18 14:20:00
"""

from typing import Sequence
from typing import Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "20260318_0006"
down_revision: Union[str, Sequence[str], None] = "20260318_0005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "certifications",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("uq_certifications_name", "certifications", ["name"], unique=True)


def downgrade() -> None:
    op.drop_index("uq_certifications_name", table_name="certifications")
    op.drop_table("certifications")
