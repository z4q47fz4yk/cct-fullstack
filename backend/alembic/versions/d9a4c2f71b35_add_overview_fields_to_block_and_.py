"""add overview fields to block and building

区块（地块）/ 楼栋补充概况字段，对标项目概况：
- block：占地面积、地下/地上建筑面积
- building：地下/地上建筑面积、地上/地下层数、建筑高度、结构形式

Revision ID: d9a4c2f71b35
Revises: b3e7a1c90d12
Create Date: 2026-12-01 16:00:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d9a4c2f71b35"
down_revision: Union[str, Sequence[str], None] = "b3e7a1c90d12"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("block", sa.Column("land_area", sa.Float(), nullable=True))
    op.add_column(
        "block", sa.Column("underground_building_area", sa.Float(), nullable=True)
    )
    op.add_column(
        "block", sa.Column("aboveground_building_area", sa.Float(), nullable=True)
    )

    op.add_column(
        "building", sa.Column("underground_building_area", sa.Float(), nullable=True)
    )
    op.add_column(
        "building", sa.Column("aboveground_building_area", sa.Float(), nullable=True)
    )
    op.add_column(
        "building", sa.Column("aboveground_floors", sa.Integer(), nullable=True)
    )
    op.add_column(
        "building", sa.Column("underground_floors", sa.Integer(), nullable=True)
    )
    op.add_column("building", sa.Column("building_height", sa.Float(), nullable=True))
    op.add_column(
        "building",
        sa.Column("structure_type", sa.String(length=50), nullable=True),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("building", "structure_type")
    op.drop_column("building", "building_height")
    op.drop_column("building", "underground_floors")
    op.drop_column("building", "aboveground_floors")
    op.drop_column("building", "aboveground_building_area")
    op.drop_column("building", "underground_building_area")

    op.drop_column("block", "aboveground_building_area")
    op.drop_column("block", "underground_building_area")
    op.drop_column("block", "land_area")
