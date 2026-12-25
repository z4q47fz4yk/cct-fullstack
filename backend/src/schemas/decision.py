"""决策工具看板相关 schemas。

覆盖「碳排放 / 进度 / 成本 / 多目标优化结果」四个展示看板所需的聚合响应。
所有字段 snake_case，经 ``CamelCaseRespMixin`` 以 camelCase 输出。
"""

from __future__ import annotations

import datetime as dt

# 必须从 pydantic 导入 Field，使用 sqlmodel 的 Field 会导致 description 丢失
from pydantic import Field

from src.schemas.public.mixin import CamelCaseRespMixin


class DecisionTaskRow(CamelCaseRespMixin):
    """按工序（Task.category）聚合的碳排放与成本汇总。"""

    category: str = Field(description="工序类别（Task.category；空值归入「未分类」）")
    emission: float = Field(description="碳排放量（kgCO2e，可为负）")
    cost: float = Field(description="成本（元）")
    task_count: int = Field(description="该工序类别下的任务数（跨楼栋）")


class DecisionTaskListResp(CamelCaseRespMixin):
    """工序维度碳排放构成响应。"""

    items: list[DecisionTaskRow] = Field(description="按工序聚合的排放与成本")


class DecisionSliceItem(CamelCaseRespMixin):
    """成本构成饼图切片。"""

    name: str = Field(description="维度名称（楼栋/工序/材料/运输资源）")
    value: float = Field(description="成本（元）")


class DecisionCostCompositionResp(CamelCaseRespMixin):
    """成本构成（按楼栋、按工序、按材料、按运输）。"""

    by_building: list[DecisionSliceItem] = Field(description="按楼栋")
    by_process: list[DecisionSliceItem] = Field(
        description="按工序类别（Task.category）"
    )
    by_material: list[DecisionSliceItem] = Field(description="按材料资源")
    by_transport: list[DecisionSliceItem] = Field(description="按运输资源")


class DecisionIndicatorRow(CamelCaseRespMixin):
    """单个项目的综合指标。"""

    project_id: int = Field(description="项目ID")
    name: str = Field(description="项目名称")
    is_current: bool = Field(default=False, description="是否为当前请求项目")
    optimized: bool = Field(default=False, description="是否采用优化解口径")
    building_area: float | None = Field(default=None, description="建筑面积（m²）")
    total_emission: float = Field(description="总碳排放量（kgCO2e）")
    total_cost: float = Field(description="总成本（元）")
    labor_days: float = Field(description="总人工投入（工日）")
    emission_per_area: float | None = Field(
        default=None, description="单位建筑面积碳排放强度（kgCO2e/m²）"
    )
    emission_per_labor: float | None = Field(
        default=None, description="单位人员碳排放强度（kgCO2e/工日）"
    )
    emission_per_cost: float | None = Field(
        default=None, description="单位成本碳排放强度（kgCO2e/万元）"
    )


class DecisionIndicatorsResp(CamelCaseRespMixin):
    """项目综合指标及项目横向对比响应。"""

    scope: str = Field(description="用量口径：ACTUAL/PLANNED/ALL")
    run_id: str | None = Field(default=None, description="采用的优化运行ID")
    solution_id: int | None = Field(default=None, description="采用的帕累托解ID")
    items: list[DecisionIndicatorRow] = Field(description="各项目指标（含当前项目）")


class DecisionMachineryResource(CamelCaseRespMixin):
    """机械资源排放明细。"""

    name: str = Field(description="机械资源名称")
    emission: float = Field(description="碳排放量（kgCO2e）")


class DecisionMachineryRow(CamelCaseRespMixin):
    """按能源类型归类的机械碳排放。"""

    kind: str = Field(description="能源类型：electric/fuel/other")
    label: str = Field(description="展示名称：电动机械/燃油机械/其他机械")
    emission: float = Field(description="碳排放量（kgCO2e）")
    resources: list[DecisionMachineryResource] = Field(description="该类型机械明细")


class DecisionMachineryResp(CamelCaseRespMixin):
    """机械碳排放柱状图响应。"""

    items: list[DecisionMachineryRow] = Field(description="按能源类型汇总的机械碳排放")


class DecisionProgressTaskRow(CamelCaseRespMixin):
    """楼栋 × 工序（Task.category）的计划/优化/实际进度对照。"""

    building: str = Field(description="楼栋名称")
    category: str = Field(description="工序类别（Task.category；空值归入「未分类」）")
    task_count: int = Field(description="聚合的任务数（同楼栋同工序多条任务时合并）")
    duration: float = Field(description="名义工期合计（天）")
    plan_start_day: float | None = Field(
        default=None, description="计划开始（相对锚点天）"
    )
    plan_end_day: float | None = Field(
        default=None, description="计划完成（相对锚点天）"
    )
    opt_start_day: float | None = Field(
        default=None, description="优化开始（相对锚点天）"
    )
    opt_end_day: float | None = Field(
        default=None, description="优化完成（相对锚点天）"
    )
    actual_start_date: dt.date | None = Field(default=None, description="实际开始日期")
    actual_completion_date: dt.date | None = Field(
        default=None, description="实际完成日期"
    )
    actual_start_day: float | None = Field(
        default=None, description="实际开始（相对锚点天）"
    )
    actual_end_day: float | None = Field(
        default=None, description="实际完成/最新状态（相对锚点天）"
    )
    current_percent: float = Field(default=0.0, description="当前完成百分比")
    is_completed: bool = Field(default=False, description="是否完成")


class DecisionProgressMonth(CamelCaseRespMixin):
    """月末累计进度对比点（百分比 0-100）。"""

    month: str = Field(description="月份 YYYY-MM")
    plan_progress: float = Field(description="计划累计进度（%）")
    optimized_progress: float | None = Field(
        default=None, description="优化累计进度（%）"
    )
    actual_progress: float = Field(description="实际累计进度（%）")


class DecisionProgressCompareResp(CamelCaseRespMixin):
    """进度管理展示看板响应。"""

    anchor_date: dt.date = Field(description="工期天数换算锚点日期")
    run_id: str | None = Field(default=None, description="采用的优化运行ID")
    solution_id: int | None = Field(default=None, description="采用的帕累托解ID")
    plan_duration: float = Field(description="计划总工期（天）")
    optimized_duration: float | None = Field(
        default=None, description="优化总工期（天）"
    )
    tasks: list[DecisionProgressTaskRow] = Field(description="逐工序对照")
    months: list[DecisionProgressMonth] = Field(description="月度累计进度曲线")


class DecisionSensitivityPoint(CamelCaseRespMixin):
    """敏感性分析单个参数取值下的方案选择结果。"""

    value: float = Field(
        description="参数取值（碳价元/t / 利率小数 / 年化管理费率小数）"
    )
    solution_id: int = Field(description="选中的帕累托解ID")
    cost: float = Field(description="调整后的成本目标值（元）")
    emission: float = Field(description="碳排放（kgCO2e）")
    duration: float = Field(description="工期（天）")


class DecisionSensitivityResp(CamelCaseRespMixin):
    """敏感性分析响应（碳价 / 利率 / 运营管理费率）。"""

    kind: str = Field(description="参数类型：carbon_price/irr/management_rate（年化）")
    run_id: str | None = Field(default=None, description="采用的优化运行ID")
    baseline_value: float = Field(description="基准参数取值")
    points: list[DecisionSensitivityPoint] = Field(description="各参数取值下的选择结果")


class DecisionMonthlySeries(CamelCaseRespMixin):
    """月度对比序列点。"""

    emission: float = Field(description="当月碳排放（kgCO2e）")
    cost: float = Field(description="当月成本（元）")
    progress: float = Field(description="月末累计进度（%）")


class DecisionMonthlyRow(CamelCaseRespMixin):
    """单月三序列（综合最优/计划/实际）对比。"""

    month: str = Field(description="月份 YYYY-MM")
    optimal: DecisionMonthlySeries = Field(description="综合最优成果")
    planned: DecisionMonthlySeries = Field(description="计划进度口径")
    actual: DecisionMonthlySeries = Field(description="实际进度口径")


class DecisionMonthlyCompareResp(CamelCaseRespMixin):
    """多目标优化结果看板·月度对比响应。"""

    anchor_date: dt.date = Field(description="月度序列锚点日期")
    run_id: str | None = Field(default=None, description="采用的优化运行ID")
    solution_id: int | None = Field(default=None, description="采用的帕累托解ID")
    months: list[DecisionMonthlyRow] = Field(description="按月对比序列")


__all__ = [
    "DecisionCostCompositionResp",
    "DecisionIndicatorRow",
    "DecisionIndicatorsResp",
    "DecisionMachineryResp",
    "DecisionMachineryResource",
    "DecisionMachineryRow",
    "DecisionMonthlyCompareResp",
    "DecisionMonthlyRow",
    "DecisionMonthlySeries",
    "DecisionProgressCompareResp",
    "DecisionProgressMonth",
    "DecisionProgressTaskRow",
    "DecisionSensitivityPoint",
    "DecisionSensitivityResp",
    "DecisionSliceItem",
    "DecisionTaskListResp",
    "DecisionTaskRow",
]
