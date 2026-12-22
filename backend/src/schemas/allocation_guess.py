"""分配猜测（资源归属到工序）相关的 schemas。

实现《施工日报资源消耗的工序归属》报告中的两层方法：
参数层估计工序强度（历史参考值），分配层按归属比例把日报总量分摊到工序。
"""

import enum

from pydantic import Field

from src.schemas.public.mixin import CamelCaseRespMixin, TimeStampRespMixin
from src.schemas.resource_usage import UsageSource


class AllocationStrategy(enum.StrEnum):
    """强度估计方式。

    UNIFORM：均匀参考值。历史数据不足（无用量记录、方程数不够）时的冷启动
    方式，强度取“总量 / 总进度增量”，分配结果等于按进度增量等比分摊。
    REGRESSION：区间回归。历史数据满足方程数量下限后，用非负最小二乘
    （以均匀参考值为中心的正则化）从区间聚合数据估计强度。
    """

    UNIFORM = "UNIFORM"
    REGRESSION = "REGRESSION"


class AllocationSignalUnit(enum.StrEnum):
    """估计所用信号单位。

    PERCENT：进度百分点增量（未填写工程量且无楼栋面积时的回退口径）；
    QUANTITY：工程量增量（进度百分点 × 分阶段工程量，或楼栋面积×含量系数）；
    MIXED：项目内同时存在两种口径的工序。
    """

    PERCENT = "PERCENT"
    QUANTITY = "QUANTITY"
    MIXED = "MIXED"


class AllocationDiagnosticsResp(CamelCaseRespMixin):
    """估计的诊断信息（对应报告第 3/4 章的诊断指标）。"""

    report_interval_median_days: float = Field(
        ge=0, description="填报间隔中位数（天），0 表示无进度记录"
    )
    report_interval_p80_days: float = Field(
        ge=0, description="填报间隔 80% 分位数（天），区间长度的选取依据"
    )
    interval_days: int = Field(ge=1, description="估计所用区间长度（天）")
    interval_count: int = Field(ge=0, description="区间数量（方程数 N=T/h）")
    effective_task_count: int = Field(
        ge=0, description="进度矩阵的有效维度 K'（秩诊断）"
    )
    equation_count_ok: bool = Field(description="方程数是否达到下限 N>=3K'")
    progress_coverage_days: int = Field(ge=0, description="有进度记录的天数")
    usage_record_days: int = Field(ge=0, description="有实际用量的天数")
    signal_unit: AllocationSignalUnit = Field(
        default=AllocationSignalUnit.PERCENT,
        description="强度估计所用信号单位：PERCENT=百分点, QUANTITY=工程量, MIXED=混合",
    )
    quantity_task_count: int = Field(
        default=0, ge=0, description="按工程量信号估计的工序数"
    )
    percent_task_count: int = Field(
        default=0, ge=0, description="按进度百分点信号估计的工序数"
    )
    category_group_count: int = Field(
        default=0,
        ge=0,
        description="共享工序类别参数的类别组数（同工序类别多楼栋合并估计）",
    )
    warnings: list[str] = Field(
        default_factory=list, description="诊断告警（方程不足、数据覆盖不足等）"
    )


class AllocationProfileEntryResp(CamelCaseRespMixin):
    """强度档案的单条记录：资源 × 工序的强度值。"""

    resource_id: int = Field(description="资源ID")
    resource_name: str = Field(description="资源名称")
    task_id: int = Field(description="工序ID")
    task_code: str = Field(description="工序编码")
    task_name: str = Field(description="工序名称")
    strength: float = Field(
        ge=0,
        description=(
            "强度：工程量模式下为工序每推进 1 个工程量单位消耗该资源的量；"
            "百分点模式下为每推进 1 个百分点消耗的资源量"
        ),
    )


class AllocationProfileResp(CamelCaseRespMixin, TimeStampRespMixin):
    """当前历史参考值（强度档案）。"""

    id: int = Field(description="档案ID")
    strategy: AllocationStrategy = Field(description="强度估计方式")
    interval_days: int = Field(ge=1, description="估计所用区间长度（天）")
    diagnostics: AllocationDiagnosticsResp = Field(description="估计诊断信息")
    entries: list[AllocationProfileEntryResp] = Field(
        default_factory=list, description="强度矩阵（资源 × 工序）"
    )


class AllocationProfileRebuildResp(CamelCaseRespMixin):
    """重建历史参考值的结果。"""

    profile: AllocationProfileResp = Field(description="新建的强度档案")


class AllocationGuessItem(CamelCaseRespMixin):
    """单条猜测分配（与 AllocationCreateItem 同构，附带归属份额）。"""

    resource_name: str = Field(description="资源名称")
    task_id: int = Field(description="工序ID")
    quantity: int = Field(gt=0, description="分配数量")
    cargo: str | None = Field(default=None, description="货物类别（运输类条目）")
    source: UsageSource = Field(
        default=UsageSource.MODEL, description="分配来源，猜测结果恒为 MODEL"
    )
    weight: float = Field(
        ge=0, le=1, description="归属比例 M（0-1），用于前端展示可信程度"
    )


class AllocationGuessResp(CamelCaseRespMixin):
    """日报批次的猜测分配结果。"""

    strategy: AllocationStrategy = Field(description="本次猜测使用的强度估计方式")
    signal_unit: AllocationSignalUnit = Field(
        default=AllocationSignalUnit.PERCENT,
        description=(
            "本次猜测使用的信号单位：PERCENT=百分点, QUANTITY=工程量, MIXED=混合"
        ),
    )
    profile_id: int | None = Field(
        default=None, description="使用的强度档案ID；冷启动即时估计时为空"
    )
    warnings: list[str] = Field(default_factory=list, description="猜测告警")
    items: list[AllocationGuessItem] = Field(description="猜测的分配条目")


__all__ = [
    "AllocationStrategy",
    "AllocationSignalUnit",
    "AllocationDiagnosticsResp",
    "AllocationProfileEntryResp",
    "AllocationProfileResp",
    "AllocationProfileRebuildResp",
    "AllocationGuessItem",
    "AllocationGuessResp",
]
