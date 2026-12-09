from datetime import date
from typing import Annotated

# 必须从 pydantic 导入 Field，使用 sqlmodel 的 Field 会导致 description 丢失
from pydantic import Field, field_validator

from src.schemas.public.mixin import CamelCaseRespMixin, TimeStampRespMixin
from src.schemas.public.validators import reject_explicit_none


class BlockFields:
    """区块（施工分区）字段定义命名空间（仅约束 + 中文 description）。

    不放 default / ``| None``。
    """

    Name = Annotated[str, Field(min_length=1, max_length=100, description="区块名称")]
    Description = Annotated[str, Field(max_length=500, description="区块详细描述")]

    # 施工分区概况字段
    Code = Annotated[str, Field(max_length=50, description="分区编号，如 A区")]
    Manager = Annotated[str, Field(max_length=50, description="分区负责人")]
    LandArea = Annotated[float, Field(ge=0, description="占地面积（m²）")]
    UndergroundBuildingArea = Annotated[
        float, Field(ge=0, description="地下建筑面积（m²）")
    ]
    AbovegroundBuildingArea = Annotated[
        float, Field(ge=0, description="地上建筑面积（m²）")
    ]
    PlannedStartDate = Annotated[date, Field(description="计划开始日期")]
    PlannedCompletionDate = Annotated[date, Field(description="计划完成日期")]
    AbovegroundWorkload = Annotated[float, Field(ge=0, description="地上工程量（m²）")]
    UndergroundWorkload = Annotated[float, Field(ge=0, description="地下工程量（m²）")]


class BlockCreate(CamelCaseRespMixin):
    """创建区块请求 Schema"""

    name: BlockFields.Name
    description: BlockFields.Description | None = Field(default=None)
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


class BlockUpdate(CamelCaseRespMixin):
    """更新区块请求 Schema。

    name 为 NOT NULL 数据库字段，使用 ``Annotated[T, Field(default=None)]`` 并
    通过 ``reject_explicit_none`` 拒绝显式 null；
    其余字段为 DB nullable，显式 null 表示清空。
    """

    name: Annotated[BlockFields.Name, Field(default=None)]
    description: BlockFields.Description | None = Field(default=None)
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

    @field_validator("name", mode="before")
    @classmethod
    def validate_not_null_fields(cls, value: object, info):
        """拒绝数据库非空字段收到显式 null。"""
        return reject_explicit_none(value, info)


class BlockResp(CamelCaseRespMixin, TimeStampRespMixin):
    """区块响应 Schema"""

    id: int = Field(description="区块ID")
    name: str = Field(description="区块名称")
    description: str | None = Field(description="区块详细描述")
    code: str | None = Field(description="分区编号，如 A区")
    manager: str | None = Field(description="分区负责人")
    land_area: float | None = Field(description="占地面积（m²）")
    underground_building_area: float | None = Field(description="地下建筑面积（m²）")
    aboveground_building_area: float | None = Field(description="地上建筑面积（m²）")
    planned_start_date: date | None = Field(description="计划开始日期")
    planned_completion_date: date | None = Field(description="计划完成日期")
    aboveground_workload: float | None = Field(description="地上工程量（m²）")
    underground_workload: float | None = Field(description="地下工程量（m²）")


__all__ = [
    "BlockFields",
    "BlockCreate",
    "BlockUpdate",
    "BlockResp",
]
