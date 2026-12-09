from typing import Annotated

# 必须从 pydantic 导入 Field，使用 sqlmodel 的 Field 会导致 description 丢失
from pydantic import Field, field_validator

from src.schemas.public.mixin import CamelCaseRespMixin, TimeStampRespMixin
from src.schemas.public.validators import reject_explicit_none


class BuildingFields:
    """楼栋字段定义命名空间（仅约束 + 中文 description，不放 default / | None）。"""

    Name = Annotated[str, Field(min_length=1, max_length=100, description="楼栋名称")]
    Description = Annotated[str, Field(max_length=500, description="楼栋详细描述")]

    # 建筑概况
    LandArea = Annotated[float, Field(ge=0, description="占地面积（m²）")]
    BuildingArea = Annotated[float, Field(ge=0, description="建筑面积（m²）")]
    UndergroundBuildingArea = Annotated[
        float, Field(ge=0, description="地下建筑面积（m²）")
    ]
    AbovegroundBuildingArea = Annotated[
        float, Field(ge=0, description="地上建筑面积（m²）")
    ]
    BuildingType = Annotated[str, Field(max_length=20, description="建筑类型")]
    BuildingCategory = Annotated[
        str, Field(max_length=20, description="建筑分类（多层/高层/超高层）")
    ]

    # 结构概况
    StructureType = Annotated[str, Field(max_length=50, description="结构形式")]
    StructuralSafetyLevel = Annotated[
        str, Field(max_length=20, description="结构安全等级")
    ]
    FoundationDesignLevel = Annotated[
        str, Field(max_length=20, description="基础设计等级")
    ]
    PileFoundationDesignLevel = Annotated[
        str, Field(max_length=20, description="桩基设计等级")
    ]
    FireResistanceLevel = Annotated[
        str, Field(max_length=20, description="建筑耐火等级")
    ]
    SeismicFortificationIntensity = Annotated[
        str, Field(max_length=20, description="抗震设防烈度")
    ]
    UndergroundWaterproofLevel = Annotated[
        str, Field(max_length=20, description="地下工程防水等级")
    ]
    PrefabricationRate = Annotated[
        float, Field(ge=0, le=100, description="装配率（%）")
    ]
    DesignServiceLife = Annotated[int, Field(ge=0, description="设计使用年限（年）")]
    AbovegroundFloors = Annotated[int, Field(ge=0, description="地上层数")]
    UndergroundFloors = Annotated[int, Field(ge=0, description="地下层数")]
    BuildingHeight = Annotated[float, Field(ge=0, description="建筑高度（m）")]

    # 碳排放指标（tCO₂e）
    ConstructionCarbonEmissionLimit = Annotated[
        float, Field(ge=0, description="施工阶段碳排放总量指标（tCO₂e）")
    ]
    CarbonEmissionLimitProduction = Annotated[
        float, Field(ge=0, description="建材生产阶段碳排放量指标（tCO₂e）")
    ]
    CarbonEmissionLimitTransport = Annotated[
        float, Field(ge=0, description="建材运输阶段碳排放量指标（tCO₂e）")
    ]
    CarbonEmissionLimitConstruction = Annotated[
        float, Field(ge=0, description="建筑建造阶段碳排放量指标（tCO₂e）")
    ]

    # 成本指标
    TotalCostLimit = Annotated[
        float, Field(ge=0, description="施工阶段总成本指标（万元）")
    ]


class BuildingCreate(CamelCaseRespMixin):
    """创建楼栋请求 Schema（概况字段全部可选）"""

    name: BuildingFields.Name
    description: BuildingFields.Description | None = Field(default=None)
    block_id: int | None = Field(default=None, description="所属区块ID（可选）")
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
    total_cost_limit: BuildingFields.TotalCostLimit | None = Field(default=None)


class BuildingUpdate(CamelCaseRespMixin):
    """更新楼栋请求 Schema。

    name 为 NOT NULL 数据库字段，使用 ``Annotated[T, Field(default=None)]`` 并
    通过 ``reject_explicit_none`` 拒绝显式 null；
    其余字段为 DB nullable，显式 null 表示清空
    （block_id 传 null 即解除区块关联）。
    """

    name: Annotated[BuildingFields.Name, Field(default=None)]
    description: BuildingFields.Description | None = Field(default=None)
    block_id: int | None = Field(default=None, description="所属区块ID（可选）")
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
    total_cost_limit: BuildingFields.TotalCostLimit | None = Field(default=None)

    @field_validator("name", mode="before")
    @classmethod
    def validate_not_null_fields(cls, value: object, info):
        """拒绝数据库非空字段收到显式 null。"""
        return reject_explicit_none(value, info)


class BuildingResp(CamelCaseRespMixin, TimeStampRespMixin):
    """楼栋响应 Schema"""

    id: int = Field(description="楼栋ID")
    name: str = Field(description="楼栋名称")
    description: str | None = Field(description="楼栋详细描述")
    block_id: int | None = Field(description="所属区块ID（未关联为 null）")
    land_area: float | None = Field(description="占地面积（m²）")
    building_area: float | None = Field(description="建筑面积（m²）")
    underground_building_area: float | None = Field(description="地下建筑面积（m²）")
    aboveground_building_area: float | None = Field(description="地上建筑面积（m²）")
    building_type: str | None = Field(description="建筑类型")
    building_category: str | None = Field(description="建筑分类")
    structure_type: str | None = Field(description="结构形式")
    structural_safety_level: str | None = Field(description="结构安全等级")
    foundation_design_level: str | None = Field(description="基础设计等级")
    pile_foundation_design_level: str | None = Field(description="桩基设计等级")
    fire_resistance_level: str | None = Field(description="建筑耐火等级")
    seismic_fortification_intensity: str | None = Field(description="抗震设防烈度")
    underground_waterproof_level: str | None = Field(description="地下工程防水等级")
    prefabrication_rate: float | None = Field(description="装配率（%）")
    design_service_life: int | None = Field(description="设计使用年限（年）")
    aboveground_floors: int | None = Field(description="地上层数")
    underground_floors: int | None = Field(description="地下层数")
    building_height: float | None = Field(description="建筑高度（m）")
    construction_carbon_emission_limit: float | None = Field(
        description="施工阶段碳排放总量指标（tCO₂e）"
    )
    carbon_emission_limit_production: float | None = Field(
        description="建材生产阶段碳排放量指标（tCO₂e）"
    )
    carbon_emission_limit_transport: float | None = Field(
        description="建材运输阶段碳排放量指标（tCO₂e）"
    )
    carbon_emission_limit_construction: float | None = Field(
        description="建筑建造阶段碳排放量指标（tCO₂e）"
    )
    total_cost_limit: float | None = Field(description="施工阶段总成本指标（万元）")


__all__ = [
    "BuildingFields",
    "BuildingCreate",
    "BuildingUpdate",
    "BuildingResp",
]
