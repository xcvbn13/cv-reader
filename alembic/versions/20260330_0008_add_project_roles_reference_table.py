"""add project_roles reference table

Revision ID: 20260330_0008
Revises: 20260326_0007
Create Date: 2026-03-30 12:00:00
"""

from typing import Sequence
from typing import Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "20260330_0008"
down_revision: Union[str, Sequence[str], None] = "20260326_0007"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "project_roles",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("uq_project_roles_name", "project_roles", ["name"], unique=True)


def downgrade() -> None:
    op.drop_index("uq_project_roles_name", table_name="project_roles")
    op.drop_table("project_roles")
