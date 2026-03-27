"""add hard_skills and soft_skills reference tables

Revision ID: 20260326_0007
Revises: 20260318_0006
Create Date: 2026-03-26 10:00:00
"""

from typing import Sequence
from typing import Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "20260326_0007"
down_revision: Union[str, Sequence[str], None] = "20260318_0006"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "hard_skills",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("uq_hard_skills_name", "hard_skills", ["name"], unique=True)

    op.create_table(
        "soft_skills",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("uq_soft_skills_name", "soft_skills", ["name"], unique=True)


def downgrade() -> None:
    op.drop_index("uq_soft_skills_name", table_name="soft_skills")
    op.drop_table("soft_skills")

    op.drop_index("uq_hard_skills_name", table_name="hard_skills")
    op.drop_table("hard_skills")
