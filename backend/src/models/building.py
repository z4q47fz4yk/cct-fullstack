"""楼栋数据库模型

字段约束（max_length / description）来自 ``src.schemas.building.BuildingFields``。
本文件仅保留 SQLModel / SQLAlchemy 特有的 DB 配置（PK / 唯一约束 / 索引）。
"""

import sqlalchemy as sa
from sqlmodel import Field, SQLModel

from src.schemas.building import BuildingFields

from .mixin import ProjectScopeMixin, TimeStampMixin


class Building(TimeStampMixin, ProjectScopeMixin, SQLModel, table=True):
    """楼栋数据库模型（隶属于项目，可选关联到项目下的某个区块）"""

    __tablename__ = "building"  # pyright: ignore[reportAssignmentType]
    __table_args__ = (
        # 唯一约束：项目内楼栋名称唯一
        sa.UniqueConstraint("project_id", "name", name="uix_building_project_name"),
    )

    id: int | None = Field(default=None, primary_key=True)

    name: BuildingFields.Name
    description: BuildingFields.Description | None = Field(default=None)

    # 可选关联区块；区块删除时楼栋保留并解除关联
    block_id: int | None = Field(
        default=None,
        foreign_key="block.id",
        ondelete="SET NULL",
        index=True,
        description="所属区块ID",
    )

    # 建筑概况
    land_area: BuildingFields.LandArea | None = Field(default=None)
    building_area: BuildingFields.BuildingArea | None = Field(default=None)
    underground_building_area: BuildingFields.UndergroundBuildingArea | None = Field(
        default=None
    )
    aboveground_building_area: BuildingFields.AbovegroundBuildingArea | None = Field(
        default=None
    )
    building_type: BuildingFields.BuildingType | None = Field(default=None)
    building_category: BuildingFields.BuildingCategory | None = Field(default=None)

    # 结构概况
    structure_type: BuildingFields.StructureType | None = Field(default=None)
    structural_safety_level: BuildingFields.StructuralSafetyLevel | None = Field(
        default=None
    )
    foundation_design_level: BuildingFields.FoundationDesignLevel | None = Field(
        default=None
    )
    pile_foundation_design_level: BuildingFields.PileFoundationDesignLevel | None = (
        Field(default=None)
    )
    fire_resistance_level: BuildingFields.FireResistanceLevel | None = Field(
        default=None
    )
    seismic_fortification_intensity: (
        BuildingFields.SeismicFortificationIntensity | None
    ) = Field(default=None)
    underground_waterproof_level: BuildingFields.UndergroundWaterproofLevel | None = (
        Field(default=None)
    )
    prefabrication_rate: BuildingFields.PrefabricationRate | None = Field(default=None)
    design_service_life: BuildingFields.DesignServiceLife | None = Field(default=None)
    aboveground_floors: BuildingFields.AbovegroundFloors | None = Field(default=None)
    underground_floors: BuildingFields.UndergroundFloors | None = Field(default=None)
    building_height: BuildingFields.BuildingHeight | None = Field(default=None)

    # 碳排放指标（tCO₂e）
    construction_carbon_emission_limit: (
        BuildingFields.ConstructionCarbonEmissionLimit | None
    ) = Field(default=None)
    carbon_emission_limit_production: (
        BuildingFields.CarbonEmissionLimitProduction | None
    ) = Field(default=None)
    carbon_emission_limit_transport: (
        BuildingFields.CarbonEmissionLimitTransport | None
    ) = Field(default=None)
    carbon_emission_limit_construction: (
        BuildingFields.CarbonEmissionLimitConstruction | None
    ) = Field(default=None)

    # 成本指标
    total_cost_limit: BuildingFields.TotalCostLimit | None = Field(default=None)


__all__ = ["Building"]
