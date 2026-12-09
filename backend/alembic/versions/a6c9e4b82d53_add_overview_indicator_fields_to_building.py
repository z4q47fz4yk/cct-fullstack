"""add overview indicator fields to building

楼栋清单承载建筑概况 / 结构概况 / 碳排放指标 / 成本指标字段（自项目级下沉）：
- 建筑概况：占地面积、建筑面积、建筑类型、建筑分类
- 结构概况：结构安全等级、基础设计等级、桩基设计等级、建筑耐火等级、
  抗震设防烈度、地下工程防水等级、装配率、设计使用年限
- 碳排放指标：施工总量 + 生产/运输/建造三阶段指标
- 成本指标：施工阶段总成本指标

Revision ID: a6c9e4b82d53
Revises: e5b8d3a61c47
Create Date: 2026-12-01 18:00:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa
import sqlmodel.sql.sqltypes

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a6c9e4b82d53"
down_revision: Union[str, Sequence[str], None] = "e5b8d3a61c47"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_STR20 = sqlmodel.sql.sqltypes.AutoString(length=20)

# (列名, 类型)；全部可空
_NEW_COLUMNS: list[tuple[str, sa.types.TypeEngine]] = [
    ("land_area", sa.Float()),
    ("building_area", sa.Float()),
    ("building_type", _STR20),
    ("building_category", _STR20),
    ("structural_safety_level", _STR20),
    ("foundation_design_level", _STR20),
    ("pile_foundation_design_level", _STR20),
    ("fire_resistance_level", _STR20),
    ("seismic_fortification_intensity", _STR20),
    ("underground_waterproof_level", _STR20),
    ("prefabrication_rate", sa.Float()),
    ("design_service_life", sa.Integer()),
    ("construction_carbon_emission_limit", sa.Float()),
    ("carbon_emission_limit_production", sa.Float()),
    ("carbon_emission_limit_transport", sa.Float()),
    ("carbon_emission_limit_construction", sa.Float()),
    ("total_cost_limit", sa.Float()),
]


def upgrade() -> None:
    """Upgrade schema."""
    for name, col_type in _NEW_COLUMNS:
        op.add_column("building", sa.Column(name, col_type, nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    for name, _ in reversed(_NEW_COLUMNS):
        op.drop_column("building", name)
