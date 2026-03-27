"""add unique indexes for reference names

Revision ID: 20260318_0002
Revises: 20260318_0001
Create Date: 2026-03-18 00:30:00
"""

from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = "20260318_0002"
down_revision: Union[str, Sequence[str], None] = "20260318_0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index("uq_job_titles_name", "job_titles", ["name"], unique=True)
    op.create_index("uq_institutions_name", "institutions", ["name"], unique=True)
    op.create_index("uq_majors_name", "majors", ["name"], unique=True)


def downgrade() -> None:
    op.drop_index("uq_majors_name", table_name="majors")
    op.drop_index("uq_institutions_name", table_name="institutions")
    op.drop_index("uq_job_titles_name", table_name="job_titles")
