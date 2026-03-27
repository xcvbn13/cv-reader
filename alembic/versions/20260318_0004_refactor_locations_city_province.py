"""refactor locations table to city/province

Revision ID: 20260318_0004
Revises: 20260318_0003
Create Date: 2026-03-18 10:45:00
"""

from typing import Sequence
from typing import Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "20260318_0004"
down_revision: Union[str, Sequence[str], None] = "20260318_0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _column_exists(table_name: str, column_name: str) -> bool:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    return any(column.get("name") == column_name for column in inspector.get_columns(table_name))


def _index_exists(table_name: str, index_name: str) -> bool:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    indexes = inspector.get_indexes(table_name)
    return any(index.get("name") == index_name for index in indexes)


def upgrade() -> None:
    if not _column_exists("locations", "city"):
        op.add_column("locations", sa.Column("city", sa.String(length=255), nullable=True))

    if not _column_exists("locations", "province"):
        op.add_column("locations", sa.Column("province", sa.String(length=255), nullable=True))

    if _column_exists("locations", "name"):
        op.execute("UPDATE locations SET city = name WHERE city IS NULL OR city = ''")

    op.execute("UPDATE locations SET province = '' WHERE province IS NULL")

    op.alter_column("locations", "city", existing_type=sa.String(length=255), nullable=False)
    op.alter_column("locations", "province", existing_type=sa.String(length=255), nullable=False)

    if _index_exists("locations", "uq_locations_name"):
        op.drop_index("uq_locations_name", table_name="locations")

    if not _index_exists("locations", "uq_locations_city_province"):
        op.create_index("uq_locations_city_province", "locations", ["city", "province"], unique=True)

    if _column_exists("locations", "name"):
        op.drop_column("locations", "name")


def downgrade() -> None:
    if not _column_exists("locations", "name"):
        op.add_column("locations", sa.Column("name", sa.String(length=255), nullable=True))

    if _column_exists("locations", "city"):
        op.execute("UPDATE locations SET name = city WHERE name IS NULL OR name = ''")

    op.alter_column("locations", "name", existing_type=sa.String(length=255), nullable=False)

    if _index_exists("locations", "uq_locations_city_province"):
        op.drop_index("uq_locations_city_province", table_name="locations")

    if not _index_exists("locations", "uq_locations_name"):
        op.create_index("uq_locations_name", "locations", ["name"], unique=True)

    if _column_exists("locations", "province"):
        op.drop_column("locations", "province")

    if _column_exists("locations", "city"):
        op.drop_column("locations", "city")
