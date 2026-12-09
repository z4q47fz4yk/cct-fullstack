"""区块数据库模型

字段约束（max_length / description）来自 ``src.schemas.block.BlockFields``。
本文件仅保留 SQLModel / SQLAlchemy 特有的 DB 配置（PK / 唯一约束 / 索引）。
"""

import sqlalchemy as sa
from sqlmodel import Field, SQLModel

from src.schemas.block import BlockFields

from .mixin import ProjectScopeMixin, TimeStampMixin


class Block(TimeStampMixin, ProjectScopeMixin, SQLModel, table=True):
    """区块数据库模型（项目下的空间分区，可关联楼栋）"""

    __tablename__ = "block"  # pyright: ignore[reportAssignmentType]
    __table_args__ = (
        # 唯一约束：项目内区块名称唯一
        sa.UniqueConstraint("project_id", "name", name="uix_block_project_name"),
    )

    id: int | None = Field(default=None, primary_key=True)

    name: BlockFields.Name
    description: BlockFields.Description | None = Field(default=None)

    # 施工分区概况字段
    code: BlockFields.Code | None = Field(default=None)
    manager: BlockFields.Manager | None = Field(default=None)
    land_area: BlockFields.LandArea | None = Field(default=None)
    underground_building_area: BlockFields.UndergroundBuildingArea | None = Field(
        default=None
    )
    aboveground_building_area: BlockFields.AbovegroundBuildingArea | None = Field(
        default=None
    )
    planned_start_date: BlockFields.PlannedStartDate | None = Field(default=None)
    planned_completion_date: BlockFields.PlannedCompletionDate | None = Field(
        default=None
    )
    aboveground_workload: BlockFields.AbovegroundWorkload | None = Field(default=None)
    underground_workload: BlockFields.UndergroundWorkload | None = Field(default=None)


__all__ = ["Block"]
