"""add quantity fields to task and plan_task

为多楼栋并行施工的分配猜测增加工程量信号所需的字段：
- quantity / quantity_unit：分阶段工程量 Q 与单位（m³/m²/延米）；
- area_factor：每平方米含量系数 α（未填工程量时，工程量 = 楼栋建筑面积 × α）。
同一工序类别（Task.category）、填写了工程量的不同楼栋共享单位工程量强度估计，
无需新增阶段字段。

实际工序（task）与计划工序（plan_task）同步增加同样的列。

Revision ID: e2f3a4b5c6d7
Revises: a7f3c9e1d2b4
Create Date: 2026-12-22 15:35:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa
import sqlmodel.sql.sqltypes

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e2f3a4b5c6d7"
down_revision: Union[str, Sequence[str], None] = "a7f3c9e1d2b4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TABLES = ("task", "plan_task")


def upgrade() -> None:
    """Upgrade schema."""
    for table in _TABLES:
        op.add_column(
            table,
            sa.Column("quantity", sa.Float(), nullable=True),
        )
        op.add_column(
            table,
            sa.Column(
                "quantity_unit",
                sqlmodel.sql.sqltypes.AutoString(length=20),
                server_default="",
                nullable=False,
            ),
        )
        op.add_column(
            table,
            sa.Column("area_factor", sa.Float(), nullable=True),
        )
        op.create_check_constraint(
            f"ck_{table}_quantity_nonneg",
            table,
            "quantity IS NULL OR quantity >= 0",
        )
        op.create_check_constraint(
            f"ck_{table}_area_factor_nonneg",
            table,
            "area_factor IS NULL OR area_factor >= 0",
        )


def downgrade() -> None:
    """Downgrade schema."""
    for table in _TABLES:
        op.drop_constraint(f"ck_{table}_area_factor_nonneg", table, type_="check")
        op.drop_constraint(f"ck_{table}_quantity_nonneg", table, type_="check")
        op.drop_column(table, "area_factor")
        op.drop_column(table, "quantity_unit")
        op.drop_column(table, "quantity")
