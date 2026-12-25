"""决策工具聚合服务。

为「决策工具」四个展示看板（碳排放 / 进度 / 成本 / 多目标优化结果）提供
跨表聚合计算：

- 指标口径：用量 × 有效单价 / 有效碳因子（周转配置折减与月度报表一致）；
- 用量口径：``ACTUAL`` / ``PLANNED`` / ``ALL``（默认 ALL；同一任务同一资源
  优先取 ACTUAL，缺失时回退 PLANNED，避免实际与计划同时存在时重复累计，
  阶段拆分口径下自然得到并集）；
- 楼栋归属：优先取任务关联楼栋（building_id → building.name），未关联时
  取任务名称的空格前缀（如「1#访客中心」），S 系列前缀归入「场地及室外工程」；
- 机械能源类型：按资源名称关键字归类电动 / 燃油 / 其他（见 ``classify_machinery``）；
- 现值、模式系数、管理运营费率与优化器共享 ``src.utils.optimization_model``
  与 ``src.utils.nsga2_optimizer`` 的口径。
"""

from __future__ import annotations

import calendar
import datetime as dt
import math
import uuid
from collections import defaultdict
from typing import Literal

from sqlmodel import col, func, select
from sqlmodel.ext.asyncio.session import AsyncSession

from src.models.building import Building
from src.models.optimize import OptimizationRun, ParetoSolution
from src.models.progress import TaskProgress
from src.models.project import Project
from src.models.resource import Resource
from src.models.resource_reuse_config import ResourceReuseConfig
from src.models.resource_usage import TaskResourceUsage, UsageType
from src.models.task import Task, TaskDependency
from src.schemas.decision import (
    DecisionCostCompositionResp,
    DecisionIndicatorRow,
    DecisionIndicatorsResp,
    DecisionMachineryResource,
    DecisionMachineryResp,
    DecisionMachineryRow,
    DecisionMonthlyCompareResp,
    DecisionMonthlyRow,
    DecisionMonthlySeries,
    DecisionProgressCompareResp,
    DecisionProgressMonth,
    DecisionProgressTaskRow,
    DecisionSensitivityPoint,
    DecisionSensitivityResp,
    DecisionSliceItem,
    DecisionTaskListResp,
    DecisionTaskRow,
)
from src.schemas.optimize import RunConfig, RunModelVersion, RunStatusEnum, TaskMode
from src.schemas.plan import PlanEstimateRequest
from src.schemas.resource_stats import CarbonGranularity
from src.services.carbon_stats import CarbonStatsService
from src.services.optimization_adapter import (
    OptimizationAdapter,
    load_optimization_data,
)
from src.services.plan_estimate import estimate_plan
from src.services.progress import TaskProgressService
from src.utils.carbon import compute_resource_emission, get_effective_unit_price
from src.utils.nsga2_optimizer import (
    adjusted_duration,
    build_problem,
    calculate_present_value,
    get_adjusted_durations_vectorized,
    get_mode_factors_vectorized,
)
from src.utils.optimization_model import ANNUAL_MANAGEMENT_RATE, DAILY_MANAGEMENT_RATE
from src.utils.plan_scheduler import schedule_plan
from src.utils.query import project_filter

UsageScope = Literal["ACTUAL", "PLANNED", "ALL"]

# 机械能源类型分类关键字（按名称匹配；未命中归入 other）
_ELECTRIC_KEYWORDS = (
    "塔吊",
    "人货梯",
    "电梯",
    "升降机",
    "电焊",
    "电动",
    "水泵",
    "卷扬",
)
_FUEL_KEYWORDS = (
    "挖机",
    "挖掘机",
    "吊车",
    "汽车吊",
    "随车吊",
    "钻机",
    "旋挖",
    "转孔",
    "桩机",
    "装载机",
    "推土机",
    "压路机",
    "搅拌",
    "泵车",
    "洒水车",
    "叉车",
    "运输车",
    "破碎",
    "自卸",
    "临时设备",
)
_MACHINERY_KIND_LABEL = {
    "electric": "电动机械",
    "fuel": "燃油机械",
    "other": "其他机械",
}

# 敏感性分析参数扫描点
# 碳汇价格敏感性扫描区间（元/t）：以全国碳市场常见价格 89 元/t 附近为中心
_CARBON_PRICE_BASELINE = 89.0
_CARBON_PRICE_TICKS = (
    60.0,
    70.0,
    80.0,
    89.0,
    90.0,
    100.0,
    110.0,
    120.0,
)
# 资金利率（年化）敏感性扫描区间：覆盖低利率到高风险项目水平
_IRR_TICKS = (
    0.0,
    0.02,
    0.04,
    0.05,
    0.06,
    0.08,
    0.10,
    0.12,
    0.15,
    0.18,
    0.20,
)
# 运营管理费率按年化百分比扫描；内部除以 365 折算为每日费率
_MANAGEMENT_RATE_TICKS = (
    0.0,
    0.02,
    0.04,
    ANNUAL_MANAGEMENT_RATE,
    0.08,
    0.10,
    0.12,
    0.15,
    0.20,
)


def classify_machinery(name: str) -> str:
    """按机械名称归类能源类型：electric / fuel / other。"""
    if any(kw in name for kw in _ELECTRIC_KEYWORDS):
        return "electric"
    if any(kw in name for kw in _FUEL_KEYWORDS):
        return "fuel"
    return "other"


def _cat_str(category: object) -> str:
    return str(getattr(category, "value", category))


def building_name_of(task: Task | None, building_names: dict[int, str]) -> str:
    """任务所属楼栋/分区。"""
    if task is None:
        return "未分楼栋"
    if task.building_id is not None and task.building_id in building_names:
        return building_names[task.building_id]
    name = (task.name or "").strip()
    prefix = name.split()[0] if name else ""
    if prefix and prefix[0].upper() == "S" and prefix[1:].isdigit():
        return "场地及室外工程"
    return prefix or "未分楼栋"


def process_category_of(task: Task | None) -> str:
    """任务的工序类别（Task.category）；空值统一归入「未分类」。"""
    if task is None:
        return "未分类"
    return (task.category or "").strip() or "未分类"


async def _load_building_names(
    session: AsyncSession, project_id: int
) -> dict[int, str]:
    rows = (
        await session.exec(project_filter(select(Building), Building, project_id))
    ).all()
    return {b.id: b.name for b in rows if b.id is not None}


async def _load_scope_rows(
    session: AsyncSession, project_id: int, scope: str
) -> list[tuple[int, int, float]]:
    """按 (task_id, resource_id) 聚合的用量行，按口径过滤。

    ``ALL`` 不是简单的 ACTUAL + PLANNED 相加：同一工序同一资源如果同时有
    实际与计划用量，二者表示同一消耗的计划值与实际值，相加会重复计算。
    这里按 (task_id, resource_id) 优先取 ACTUAL，缺失时才回退 PLANNED；
    项目按阶段拆分口径（如材料为实际、人工机械为计划）时自然得到并集。
    """
    if scope in ("ACTUAL", "PLANNED"):
        stmt = (
            select(
                TaskResourceUsage.task_id,
                TaskResourceUsage.resource_id,
                func.sum(TaskResourceUsage.quantity).label("total"),
            )
            .where(TaskResourceUsage.project_id == project_id)
            .where(TaskResourceUsage.usage_type == UsageType(scope))
            .group_by(
                col(TaskResourceUsage.task_id), col(TaskResourceUsage.resource_id)
            )
        )
        rows = (await session.exec(stmt)).all()
        return [
            (int(r[0]), int(r[1]), float(r[2]))
            for r in rows
            if r[0] is not None and r[1] is not None
        ]

    stmt = (
        select(
            TaskResourceUsage.task_id,
            TaskResourceUsage.resource_id,
            TaskResourceUsage.usage_type,
            func.sum(TaskResourceUsage.quantity).label("total"),
        )
        .where(TaskResourceUsage.project_id == project_id)
        .group_by(
            col(TaskResourceUsage.task_id),
            col(TaskResourceUsage.resource_id),
            col(TaskResourceUsage.usage_type),
        )
    )
    rows = (await session.exec(stmt)).all()
    combined: dict[tuple[int, int], float] = {}
    actual: dict[tuple[int, int], float] = {}
    planned: dict[tuple[int, int], float] = {}
    for r in rows:
        if r[0] is None or r[1] is None:
            continue
        key = (int(r[0]), int(r[1]))
        usage_type = str(getattr(r[2], "value", r[2]))
        if usage_type == "ACTUAL":
            actual[key] = float(r[3])
        else:
            planned[key] = float(r[3])
    for key, value in planned.items():
        combined[key] = value
    for key, value in actual.items():
        combined[key] = value
    return [(tid, rid, qty) for (tid, rid), qty in combined.items()]


async def _load_project_maps(
    session: AsyncSession, project_id: int
) -> tuple[
    dict[int, Resource],
    dict[int, ResourceReuseConfig],
    dict[int, Task],
    dict[int, str],
]:
    resources = {
        r.id: r
        for r in (
            await session.exec(project_filter(select(Resource), Resource, project_id))
        ).all()
        if r.id is not None
    }
    reuse_rows = (
        await session.exec(
            select(ResourceReuseConfig).where(
                ResourceReuseConfig.project_id == project_id
            )
        )
    ).all()
    reuse_by_rid = {rc.resource_id: rc for rc in reuse_rows}
    tasks = {}
    for t in (await session.exec(project_filter(select(Task), Task, project_id))).all():
        if t.id is not None:
            tasks[t.id] = t
    building_names = await _load_building_names(session, project_id)
    return resources, reuse_by_rid, tasks, building_names


async def compute_tasks(
    session: AsyncSession, project_id: int, scope: str
) -> DecisionTaskListResp:
    """碳排放构成（工序）：按 Task.category 聚合跨楼栋同工序的排放与成本。"""
    rows = await _load_scope_rows(session, project_id, scope)
    resources, reuse_by_rid, tasks, _building_names = await _load_project_maps(
        session, project_id
    )
    task_counts: dict[str, int] = defaultdict(int)
    for task in tasks.values():
        task_counts[process_category_of(task)] += 1

    stats: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])
    for task_id, resource_id, qty in rows:
        res = resources.get(resource_id)
        if res is None:
            continue
        cfg = reuse_by_rid.get(resource_id)
        emission = compute_resource_emission(qty, float(res.carbon_factor), cfg)
        cost = qty * get_effective_unit_price(float(res.unit_price), cfg)
        category = process_category_of(tasks.get(task_id))
        stats[category][0] += emission
        stats[category][1] += cost

    items: list[DecisionTaskRow] = []
    for category, count in task_counts.items():
        emission, cost = stats.get(category, [0.0, 0.0])
        items.append(
            DecisionTaskRow(
                category=category,
                emission=emission,
                cost=cost,
                task_count=count,
            )
        )
    items.sort(key=lambda x: (-x.emission, x.category))
    return DecisionTaskListResp(items=items)


async def compute_cost_composition(
    session: AsyncSession, project_id: int, scope: str
) -> DecisionCostCompositionResp:
    """成本构成：按楼栋 / 按工序 / 按材料 / 按运输。"""
    rows = await _load_scope_rows(session, project_id, scope)
    resources, reuse_by_rid, tasks, building_names = await _load_project_maps(
        session, project_id
    )

    by_building: dict[str, float] = defaultdict(float)
    by_process: dict[str, float] = defaultdict(float)
    by_material: dict[str, float] = defaultdict(float)
    by_transport: dict[str, float] = defaultdict(float)

    for task_id, resource_id, qty in rows:
        res = resources.get(resource_id)
        if res is None:
            continue
        cfg = reuse_by_rid.get(resource_id)
        cost = qty * get_effective_unit_price(float(res.unit_price), cfg)
        if cost == 0:
            continue
        task = tasks.get(task_id)
        by_building[building_name_of(task, building_names)] += cost
        by_process[process_category_of(task)] += cost
        cat = _cat_str(res.category)
        if cat == "material":
            by_material[res.name] += cost
        elif cat == "transport":
            by_transport[res.name] += cost

    def slices_from_map(m: dict[str, float]) -> list[DecisionSliceItem]:
        return [
            DecisionSliceItem(name=k, value=v)
            for k, v in sorted(m.items(), key=lambda kv: -kv[1])
            if v != 0
        ]

    return DecisionCostCompositionResp(
        by_building=slices_from_map(by_building),
        by_process=slices_from_map(by_process),
        by_material=slices_from_map(by_material),
        by_transport=slices_from_map(by_transport),
    )


async def compute_machinery(
    session: AsyncSession, project_id: int, scope: str
) -> DecisionMachineryResp:
    """机械碳排放柱状图：电动机械 / 燃油机械 / 其他机械。"""
    rows = await _load_scope_rows(session, project_id, scope)
    resources, reuse_by_rid, _tasks, _buildings = await _load_project_maps(
        session, project_id
    )
    per_resource: dict[int, float] = defaultdict(float)
    for _task_id, resource_id, qty in rows:
        res = resources.get(resource_id)
        if res is None or _cat_str(res.category) != "machinery":
            continue
        cfg = reuse_by_rid.get(resource_id)
        per_resource[resource_id] += compute_resource_emission(
            qty, float(res.carbon_factor), cfg
        )

    grouped: dict[str, dict[int, float]] = defaultdict(dict)
    for rid, emission in per_resource.items():
        res = resources[rid]
        kind = classify_machinery(res.name)
        grouped[kind][rid] = emission

    items: list[DecisionMachineryRow] = []
    for kind in ("electric", "fuel", "other"):
        detail = grouped.get(kind) or {}
        if not detail:
            continue
        detail_rows = [
            DecisionMachineryResource(name=resources[rid].name, emission=emission)
            for rid, emission in sorted(detail.items(), key=lambda kv: -kv[1])
        ]
        items.append(
            DecisionMachineryRow(
                kind=kind,
                label=_MACHINERY_KIND_LABEL[kind],
                emission=sum(detail.values()),
                resources=detail_rows,
            )
        )
    return DecisionMachineryResp(items=items)


def _building_area_of(project: Project) -> float | None:
    area = project.building_area
    if area is not None and area > 0:
        return float(area)
    above = project.aboveground_building_area or 0.0
    underground = project.underground_building_area or 0.0
    total = float(above) + float(underground)
    return total if total > 0 else None


def _best_equal_weight(solutions: list[ParetoSolution]) -> ParetoSolution | None:
    """等权归一化综合评分最优解（与前端 scoreSolutions 等权口径一致）。"""
    if not solutions:
        return None
    sum_d = sum(float(s.duration) for s in solutions) or 1.0
    sum_c = sum(float(s.cost) for s in solutions) or 1.0
    sum_e = sum(float(s.emission) for s in solutions) or 1.0

    def score(s: ParetoSolution) -> float:
        return (
            float(s.duration) / sum_d
            + float(s.cost) / sum_c
            + float(s.emission) / sum_e
        )

    return min(solutions, key=score)


async def _latest_success_run(
    session: AsyncSession, project_id: int
) -> OptimizationRun | None:
    runs = (
        await session.exec(
            project_filter(select(OptimizationRun), OptimizationRun, project_id)
            .where(col(OptimizationRun.status) == RunStatusEnum.SUCCESS)
            .where(col(OptimizationRun.model_version) == RunModelVersion.CURRENT)
            .order_by(col(OptimizationRun.created_at).desc())
        )
    ).all()
    return runs[0] if runs else None


async def _resolve_run_solution(
    session: AsyncSession,
    project_id: int,
    run_id: str | None,
    solution_id: int | None,
) -> tuple[OptimizationRun | None, ParetoSolution | None]:
    """解析请求指定的运行 / 解；缺省取最新成功运行的等权综合最优解。"""
    run: OptimizationRun | None = None
    solution: ParetoSolution | None = None
    if solution_id is not None:
        solution = (
            await session.exec(
                select(ParetoSolution).where(ParetoSolution.id == solution_id)
            )
        ).first()
        if solution is None:
            raise ValueError(f"优化解 ID {solution_id} 不存在")
        run = (
            await session.exec(
                project_filter(
                    select(OptimizationRun).where(
                        OptimizationRun.id == solution.run_id
                    ),
                    OptimizationRun,
                    project_id,
                )
            )
        ).first()
        if run is None:
            raise ValueError("优化解不属于当前项目")
        if run_id is not None and str(run.id) != str(run_id):
            raise ValueError("优化解与运行不匹配")
    elif run_id is not None:
        try:
            rid = uuid.UUID(str(run_id))
        except ValueError as e:
            raise ValueError(f"无效的运行 ID：{run_id}") from e
        run = (
            await session.exec(
                project_filter(
                    select(OptimizationRun).where(OptimizationRun.id == rid),
                    OptimizationRun,
                    project_id,
                )
            )
        ).first()
        if run is None:
            raise ValueError(f"优化运行 {run_id} 不存在或不属于当前项目")
    else:
        run = await _latest_success_run(session, project_id)

    if run is not None and solution is None:
        sols = list(
            (
                await session.exec(
                    select(ParetoSolution).where(ParetoSolution.run_id == run.id)
                )
            ).all()
        )
        solution = _best_equal_weight(sols)
    return run, solution


async def compute_indicators(
    session: AsyncSession,
    project_id: int,
    scope: str,
    run_id: str | None = None,
    solution_id: int | None = None,
) -> DecisionIndicatorsResp:
    """项目综合指标及横向对比；可选使用优化解口径覆盖当前项目。"""
    run: OptimizationRun | None = None
    solution: ParetoSolution | None = None
    if run_id is not None or solution_id is not None:
        run, solution = await _resolve_run_solution(
            session, project_id, run_id, solution_id
        )
    projects = list(
        (await session.exec(select(Project).order_by(col(Project.id).asc()))).all()
    )
    items: list[DecisionIndicatorRow] = []
    for p in projects:
        if p.id is None:
            continue
        rows = await _load_scope_rows(session, p.id, scope)
        resources, reuse_by_rid, _tasks, _buildings = await _load_project_maps(
            session, p.id
        )
        emission = 0.0
        cost = 0.0
        labor_days = 0.0
        for _task_id, resource_id, qty in rows:
            res = resources.get(resource_id)
            if res is None:
                continue
            cfg = reuse_by_rid.get(resource_id)
            emission += compute_resource_emission(qty, float(res.carbon_factor), cfg)
            cost += qty * get_effective_unit_price(float(res.unit_price), cfg)
            if _cat_str(res.category) == "labor":
                labor_days += qty

        optimized = False
        if p.id == project_id and run is not None and solution is not None:
            emission = float(solution.emission)
            cost = float(solution.cost)
            optimized = True

        area = _building_area_of(p)
        items.append(
            DecisionIndicatorRow(
                project_id=p.id,
                name=p.name,
                is_current=p.id == project_id,
                optimized=optimized,
                building_area=area,
                total_emission=emission,
                total_cost=cost,
                labor_days=labor_days,
                emission_per_area=(emission / area if area else None),
                emission_per_labor=(emission / labor_days if labor_days > 0 else None),
                emission_per_cost=(emission / (cost / 10000.0) if cost > 0 else None),
            )
        )
    return DecisionIndicatorsResp(
        scope=scope,
        run_id=str(run.id) if run is not None else None,
        solution_id=solution.id if solution is not None else None,
        items=items,
    )


async def _resolve_anchor(session: AsyncSession, project: Project) -> dt.date:
    """工期天数换算锚点：项目实际/计划开工日期，缺省取最早进度或用量日期。"""
    if project.actual_start_date is not None:
        return project.actual_start_date
    if project.planned_start_date is not None:
        return project.planned_start_date
    pmin = (
        await session.exec(
            select(func.min(TaskProgress.date)).where(
                TaskProgress.project_id == project.id
            )
        )
    ).one()
    if pmin is not None:
        return pmin if isinstance(pmin, dt.date) else pmin.date()
    umin = (
        await session.exec(
            select(func.min(TaskResourceUsage.usage_date)).where(
                TaskResourceUsage.project_id == project.id
            )
        )
    ).one()
    if umin is not None:
        return umin if isinstance(umin, dt.date) else umin.date()
    return dt.date.today()


def _month_key(d: dt.date) -> str:
    return f"{d.year:04d}-{d.month:02d}"


def _month_end_date(key: str) -> dt.date:
    year, month = (int(x) for x in key.split("-"))
    last = calendar.monthrange(year, month)[1]
    return dt.date(year, month, last)


def _shift_month(d: dt.date, delta_months: int) -> dt.date:
    total = d.year * 12 + (d.month - 1) + delta_months
    year, month0 = divmod(total, 12)
    return dt.date(year, month0 + 1, 1)


def _iter_month_keys(start: dt.date, end: dt.date) -> list[str]:
    keys: list[str] = []
    cursor = dt.date(start.year, start.month, 1)
    last = dt.date(end.year, end.month, 1)
    while cursor <= last:
        keys.append(_month_key(cursor))
        cursor = _shift_month(cursor, 1)
    return keys


def _schedule_fraction(
    schedule: dict[int, tuple[float, float]], task_id: int, day_offset: float
) -> float:
    entry = schedule.get(task_id)
    if entry is None:
        return 0.0
    start, end = entry
    if end <= start:
        return 1.0 if day_offset >= start else 0.0
    if day_offset >= end:
        return 1.0
    if day_offset <= start:
        return 0.0
    return (day_offset - start) / (end - start)


def _series_fraction(points: list[tuple[dt.date, float]], target: dt.date) -> float:
    """按进度时间线线性插值得到 target 日期的完成比例（0-1）。"""
    if not points:
        return 0.0
    if target <= points[0][0]:
        return max(0.0, min(100.0, points[0][1])) / 100.0
    if target >= points[-1][0]:
        return max(0.0, min(100.0, points[-1][1])) / 100.0
    for i in range(len(points) - 1):
        d0, p0 = points[i]
        d1, p1 = points[i + 1]
        if d0 <= target <= d1:
            if d1 == d0:
                return p1 / 100.0
            ratio = (target - d0).days / (d1 - d0).days
            return (p0 + (p1 - p0) * ratio) / 100.0
    return points[-1][1] / 100.0


async def compute_progress_compare(
    session: AsyncSession,
    project_id: int,
    run_id: str | None = None,
    solution_id: int | None = None,
) -> DecisionProgressCompareResp:
    """进度管理展示看板：计划 / 优化 / 实际进度对照。"""
    project = await session.get(Project, project_id)
    if project is None:
        raise ValueError(f"项目 ID {project_id} 不存在")
    tasks = list(
        (await session.exec(project_filter(select(Task), Task, project_id))).all()
    )
    deps = list(
        (
            await session.exec(
                project_filter(select(TaskDependency), TaskDependency, project_id)
            )
        ).all()
    )
    building_names = await _load_building_names(session, project_id)
    anchor = await _resolve_anchor(session, project)

    task_by_id = {t.id: t for t in tasks if t.id is not None}
    durations = {tid: float(t.duration) for tid, t in task_by_id.items()}

    plan_result = schedule_plan(tasks, deps, durations)
    plan_schedule = plan_result.schedule
    plan_duration = float(plan_result.critical_duration)

    run, solution = await _resolve_run_solution(
        session, project_id, run_id, solution_id
    )
    opt_schedule: dict[int, tuple[float, float]] = {}
    optimized_duration: float | None = None
    if run is not None and solution is not None:
        strategies = {s.task_id: s for s in solution.strategies}
        for tid, task in task_by_id.items():
            st = strategies.get(tid)
            if st is None:
                continue
            accelerated = int(st.mode) in (
                int(TaskMode.ACCELERATED),
                int(TaskMode.ACCELERATED_LOW_CARBON),
            )
            dur = adjusted_duration(
                float(task.duration), accelerated, float(run.accelerated_ratio)
            )
            start = float(st.start)
            opt_schedule[tid] = (start, start + dur)
        if opt_schedule:
            optimized_duration = max(end for _s, end in opt_schedule.values())

    progress_service = TaskProgressService(session, project_id)
    summaries = await progress_service.summaries()
    timeline = await progress_service.timeline()
    timeline_by_tid = {item.task_id: item for item in timeline.items}

    today = dt.date.today()
    max_day = plan_duration

    def _set_min(group: dict, key: str, value) -> None:
        if value is None:
            return
        if group[key] is None or value < group[key]:
            group[key] = value

    def _set_max(group: dict, key: str, value) -> None:
        if value is None:
            return
        if group[key] is None or value > group[key]:
            group[key] = value

    # 按 楼栋 × 工序类别（Task.category）聚合：同楼栋同工序的多条任务合并
    groups: dict[tuple[str, str], dict] = {}
    for tid, task in task_by_id.items():
        plan_entry = plan_schedule.get(tid)
        opt_entry = opt_schedule.get(tid)
        summary = summaries.get(tid)
        actual_start = summary.actual_start_date if summary else None
        actual_end = summary.actual_completion_date if summary else None
        if actual_start is not None:
            max_day = max(max_day, float((actual_start - anchor).days))
        if actual_end is not None:
            max_day = max(max_day, float((actual_end - anchor).days))
        elif actual_start is not None and summary and not summary.is_completed:
            max_day = max(max_day, float((today - anchor).days))
        if opt_entry is not None:
            max_day = max(max_day, float(opt_entry[1]))

        building = building_name_of(task, building_names)
        category = process_category_of(task)
        key = (building, category)
        group = groups.get(key)
        if group is None:
            group = groups[key] = {
                "building": building,
                "category": category,
                "task_count": 0,
                "duration": 0.0,
                "sort_order": task.sort_order,
                "plan_start": None,
                "plan_end": None,
                "opt_start": None,
                "opt_end": None,
                "actual_start_date": None,
                "actual_completion_date": None,
                "actual_start_day": None,
                "actual_end_day": None,
                "percent_weighted": 0.0,
                "weight": 0.0,
                "all_completed": True,
            }
        group["task_count"] += 1
        group["duration"] += float(task.duration)
        group["sort_order"] = min(group["sort_order"], task.sort_order)
        if plan_entry:
            _set_min(group, "plan_start", plan_entry[0])
            _set_max(group, "plan_end", plan_entry[1])
        if opt_entry:
            _set_min(group, "opt_start", opt_entry[0])
            _set_max(group, "opt_end", opt_entry[1])
        actual_start_day = (
            float((actual_start - anchor).days) if actual_start is not None else None
        )
        actual_end_day = (
            float((actual_end - anchor).days)
            if actual_end is not None
            else (
                float((today - anchor).days)
                if actual_start is not None and summary and not summary.is_completed
                else None
            )
        )
        _set_min(group, "actual_start_date", actual_start)
        _set_max(group, "actual_completion_date", actual_end)
        _set_min(group, "actual_start_day", actual_start_day)
        _set_max(group, "actual_end_day", actual_end_day)
        group["percent_weighted"] += (
            float(summary.current_percent) if summary else 0.0
        ) * float(task.duration)
        group["weight"] += float(task.duration)
        if not (summary.is_completed if summary else False):
            group["all_completed"] = False

    task_rows: list[DecisionProgressTaskRow] = []
    for group in sorted(
        groups.values(),
        key=lambda g: (g["building"], g["sort_order"], g["category"]),
    ):
        weight = group["weight"] or 1.0
        task_rows.append(
            DecisionProgressTaskRow(
                building=group["building"],
                category=group["category"],
                task_count=group["task_count"],
                duration=float(group["duration"]),
                plan_start_day=group["plan_start"],
                plan_end_day=group["plan_end"],
                opt_start_day=group["opt_start"],
                opt_end_day=group["opt_end"],
                actual_start_date=group["actual_start_date"],
                actual_completion_date=group["actual_completion_date"],
                actual_start_day=group["actual_start_day"],
                actual_end_day=group["actual_end_day"],
                current_percent=group["percent_weighted"] / weight,
                is_completed=bool(group["all_completed"]),
            )
        )

    total_weight = sum(float(t.duration) for t in task_by_id.values()) or 1.0
    end_date = anchor + dt.timedelta(days=int(math.ceil(max_day)))
    month_keys = _iter_month_keys(anchor, end_date)
    months: list[DecisionProgressMonth] = []
    for key in month_keys:
        month_end = _month_end_date(key)
        day_offset = float((month_end - anchor).days)
        plan_prog = 0.0
        opt_prog = 0.0
        actual_prog = 0.0
        for tid, task in task_by_id.items():
            weight = float(task.duration)
            plan_prog += weight * _schedule_fraction(plan_schedule, tid, day_offset)
            if opt_schedule:
                opt_prog += weight * _schedule_fraction(opt_schedule, tid, day_offset)
            tl = timeline_by_tid.get(tid)
            points = (
                [(p.date, float(p.percent)) for p in tl.series]
                if tl is not None
                else []
            )
            actual_prog += weight * _series_fraction(points, month_end)
        months.append(
            DecisionProgressMonth(
                month=key,
                plan_progress=plan_prog / total_weight * 100.0,
                optimized_progress=(
                    opt_prog / total_weight * 100.0 if opt_schedule else None
                ),
                actual_progress=actual_prog / total_weight * 100.0,
            )
        )

    return DecisionProgressCompareResp(
        anchor_date=anchor,
        run_id=str(run.id) if run is not None else None,
        solution_id=solution.id if solution is not None else None,
        plan_duration=plan_duration,
        optimized_duration=optimized_duration,
        tasks=task_rows,
        months=months,
    )


async def compute_sensitivity(
    session: AsyncSession,
    project_id: int,
    kind: str,
    run_id: str | None = None,
) -> DecisionSensitivityResp:
    """碳价 / 资金利率 / 运营管理费率敏感性：参数变化下的综合最优方案选择。"""
    baseline = {
        "carbon_price": _CARBON_PRICE_BASELINE,
        "irr": 0.05,
        "management_rate": ANNUAL_MANAGEMENT_RATE,
    }.get(kind, 0.0)
    run, _solution = await _resolve_run_solution(session, project_id, run_id, None)
    if run is None:
        return DecisionSensitivityResp(
            kind=kind, run_id=None, baseline_value=baseline, points=[]
        )
    solutions = list(
        (
            await session.exec(
                select(ParetoSolution).where(ParetoSolution.run_id == run.id)
            )
        ).all()
    )
    if not solutions:
        return DecisionSensitivityResp(
            kind=kind,
            run_id=str(run.id),
            baseline_value=baseline,
            points=[],
        )
    if kind == "irr":
        baseline = float(run.irr)
    elif kind == "management_rate":
        baseline = ANNUAL_MANAGEMENT_RATE

    usage_type = UsageType(str(getattr(run.usage_type, "value", run.usage_type)))
    data = await load_optimization_data(session, project_id, usage_type)
    config = RunConfig(
        name=run.name,
        pop_size=run.pop_size,
        max_gen=run.max_gen,
        irr=float(run.irr),
        accelerated_ratio=float(run.accelerated_ratio),
        max_offset=run.max_offset,
        usage_type=str(getattr(run.usage_type, "value", run.usage_type)),
        accel_emission_factor=float(run.accel_emission_factor),
        low_carbon_cost_rate=float(run.low_carbon_cost_rate),
        calibration_duration_drop=float(run.calibration_duration_drop),
        calibration_cost_rise=float(run.calibration_cost_rise),
    )
    request = OptimizationAdapter(data, config).to_nsga2_request(str(run.id))
    problem, _cfg = build_problem(request)
    task_ids = list(problem.task_ids)
    base_costs = problem.base_costs_matrix.sum(axis=1)
    base_direct_cost = float(problem.base_costs_matrix.sum())
    anchor = request.anchor_date

    prepared: list[dict] = []
    for sol in solutions:
        st_map = {s.task_id: s for s in sol.strategies}
        modes = [int(st_map[tid].mode) if tid in st_map else 0 for tid in task_ids]
        starts = [
            float(st_map[tid].start) if tid in st_map else 0.0 for tid in task_ids
        ]
        modes_arr = _np_array(modes)
        starts_arr = _np_array(starts)
        t_g = get_adjusted_durations_vectorized(
            problem.base_durations, modes_arr, float(run.accelerated_ratio)
        )
        cost_factors, _ = get_mode_factors_vectorized(
            problem.base_durations, t_g, modes_arr, problem.mode_coefficients
        )
        task_costs = base_costs * cost_factors
        total_time = float((starts_arr + t_g).max()) if len(task_ids) > 0 else 0.0
        prepared.append({
            "solution": sol,
            "starts": starts_arr,
            "t_g": t_g,
            "task_costs": task_costs,
            "total_time": total_time,
        })

    def pv_cost(item: dict, irr: float, daily_mgmt_rate: float) -> float:
        r = irr / 12.0
        pv = 0.0
        starts_arr = item["starts"]
        t_g = item["t_g"]
        task_costs = item["task_costs"]
        for i in range(len(task_ids)):
            es = math.ceil(float(starts_arr[i]))
            ee = math.ceil(float(starts_arr[i] + t_g[i]))
            pv += calculate_present_value(es, ee, float(task_costs[i]), r, anchor)
        daily_mgmt = daily_mgmt_rate * base_direct_cost
        pv += calculate_present_value(
            0,
            math.ceil(item["total_time"]),
            daily_mgmt * item["total_time"],
            r,
            anchor,
        )
        return pv

    if kind == "carbon_price":
        ticks = list(_CARBON_PRICE_TICKS)
    elif kind == "irr":
        ticks = list(_IRR_TICKS)
    else:
        ticks = list(_MANAGEMENT_RATE_TICKS)

    sum_d = sum(float(s["solution"].duration) for s in prepared) or 1.0
    sum_e = sum(float(s["solution"].emission) for s in prepared) or 1.0

    points: list[DecisionSensitivityPoint] = []
    for value in ticks:
        costs: list[float] = []
        for item in prepared:
            sol = item["solution"]
            if kind == "carbon_price":
                cost_val = float(sol.cost) + value * (float(sol.emission) / 1000.0)
            elif kind == "irr":
                cost_val = pv_cost(item, float(value), DAILY_MANAGEMENT_RATE)
            else:
                # 年化费率 → 每日费率
                cost_val = pv_cost(item, float(run.irr), float(value) / 365.0)
            costs.append(cost_val)
        sum_c = sum(costs) or 1.0
        best_idx = min(
            range(len(prepared)),
            key=lambda i: (
                float(prepared[i]["solution"].duration) / sum_d
                + costs[i] / sum_c
                + float(prepared[i]["solution"].emission) / sum_e
            ),
        )
        sol = prepared[best_idx]["solution"]
        points.append(
            DecisionSensitivityPoint(
                value=float(value),
                solution_id=int(sol.id),
                cost=costs[best_idx],
                emission=float(sol.emission),
                duration=float(sol.duration),
            )
        )
    return DecisionSensitivityResp(
        kind=kind,
        run_id=str(run.id),
        baseline_value=float(baseline),
        points=points,
    )


def _np_array(values: list[float]):
    import numpy as np

    return np.array(values, dtype=np.float64)


async def compute_monthly_compare(
    session: AsyncSession,
    project_id: int,
    run_id: str | None = None,
    solution_id: int | None = None,
) -> DecisionMonthlyCompareResp:
    """综合最优成果与计划进度、实际进度下每月的碳排放 / 成本 / 进度对比。"""
    project = await session.get(Project, project_id)
    if project is None:
        raise ValueError(f"项目 ID {project_id} 不存在")
    anchor = await _resolve_anchor(session, project)
    run, solution = await _resolve_run_solution(
        session, project_id, run_id, solution_id
    )
    if run is None or solution is None:
        return DecisionMonthlyCompareResp(
            anchor_date=anchor, run_id=None, solution_id=None, months=[]
        )

    tasks = list(
        (await session.exec(project_filter(select(Task), Task, project_id))).all()
    )
    deps = list(
        (
            await session.exec(
                project_filter(select(TaskDependency), TaskDependency, project_id)
            )
        ).all()
    )
    task_by_id = {t.id: t for t in tasks if t.id is not None}
    total_weight = sum(float(t.duration) for t in task_by_id.values()) or 1.0

    # 综合最优成果月度
    estimate = await estimate_plan(
        session,
        project_id,
        PlanEstimateRequest(source_run_id=run.id, source_solution_id=solution.id),
    )
    est_anchor = (
        project.actual_start_date or project.planned_start_date or dt.date(2000, 1, 1)
    )
    delta_months = (anchor.year - est_anchor.year) * 12 + (
        anchor.month - est_anchor.month
    )
    optimal_emission: dict[str, float] = defaultdict(float)
    optimal_cost: dict[str, float] = defaultdict(float)
    for item in estimate.resp.monthly:
        month_date = _shift_month(item.month, delta_months)
        key = _month_key(month_date)
        optimal_emission[key] += float(item.emission)
        optimal_cost[key] += float(item.cost)
    opt_schedule: dict[int, tuple[float, float]] = {}
    for t in estimate.resp.tasks:
        start = float(t.start)
        opt_schedule[t.task_id] = (start, start + float(t.duration))

    # 计划 / 实际月度用量
    carbon_service = CarbonStatsService(session, project_id)
    planned_stats = await carbon_service.get_stats(
        UsageType.PLANNED, CarbonGranularity.MONTH
    )
    actual_stats = await carbon_service.get_stats(
        UsageType.ACTUAL, CarbonGranularity.MONTH
    )

    def aggregate_by_month(
        items,
    ) -> tuple[dict[str, float], dict[str, float]]:
        emission_map: dict[str, float] = defaultdict(float)
        cost_map: dict[str, float] = defaultdict(float)
        for it in items:
            key = _month_key(it.period)
            emission_map[key] += float(it.emission)
            cost_map[key] += float(it.cost)
        return emission_map, cost_map

    planned_em, planned_cost = aggregate_by_month(planned_stats.items)
    actual_em, actual_cost = aggregate_by_month(actual_stats.items)

    # 进度曲线来源
    plan_result = schedule_plan(
        tasks, deps, {tid: float(t.duration) for tid, t in task_by_id.items()}
    )
    plan_schedule = plan_result.schedule
    progress_service = TaskProgressService(session, project_id)
    timeline = await progress_service.timeline()
    timeline_by_tid = {item.task_id: item for item in timeline.items}

    # 月份范围：三套数据所有出现月份 + 进度曲线覆盖月份
    max_day = float(plan_result.critical_duration)
    if opt_schedule:
        max_day = max(max_day, max(e for _s, e in opt_schedule.values()))
    timeline_max: dt.date | None = None
    for item in timeline.items:
        for p in item.series:
            if timeline_max is None or p.date > timeline_max:
                timeline_max = p.date
    if timeline_max is not None:
        max_day = max(max_day, float((timeline_max - anchor).days))
    end_date = anchor + dt.timedelta(days=int(math.ceil(max_day)))
    month_keys_set = set(_iter_month_keys(anchor, end_date))
    month_keys_set |= set(planned_em) | set(actual_em) | set(optimal_emission)
    month_keys = sorted(month_keys_set)

    months: list[DecisionMonthlyRow] = []
    for key in month_keys:
        month_end = _month_end_date(key)
        day_offset = float((month_end - anchor).days)
        opt_prog = 0.0
        plan_prog = 0.0
        actual_prog = 0.0
        for tid, task in task_by_id.items():
            weight = float(task.duration)
            plan_prog += weight * _schedule_fraction(plan_schedule, tid, day_offset)
            opt_prog += weight * _schedule_fraction(opt_schedule, tid, day_offset)
            tl = timeline_by_tid.get(tid)
            points = (
                [(p.date, float(p.percent)) for p in tl.series]
                if tl is not None
                else []
            )
            actual_prog += weight * _series_fraction(points, month_end)
        months.append(
            DecisionMonthlyRow(
                month=key,
                optimal=DecisionMonthlySeries(
                    emission=optimal_emission.get(key, 0.0),
                    cost=optimal_cost.get(key, 0.0),
                    progress=opt_prog / total_weight * 100.0,
                ),
                planned=DecisionMonthlySeries(
                    emission=planned_em.get(key, 0.0),
                    cost=planned_cost.get(key, 0.0),
                    progress=plan_prog / total_weight * 100.0,
                ),
                actual=DecisionMonthlySeries(
                    emission=actual_em.get(key, 0.0),
                    cost=actual_cost.get(key, 0.0),
                    progress=actual_prog / total_weight * 100.0,
                ),
            )
        )
    return DecisionMonthlyCompareResp(
        anchor_date=anchor,
        run_id=str(run.id),
        solution_id=solution.id,
        months=months,
    )


__all__ = [
    "UsageScope",
    "building_name_of",
    "classify_machinery",
    "compute_cost_composition",
    "compute_indicators",
    "compute_machinery",
    "compute_monthly_compare",
    "compute_progress_compare",
    "compute_sensitivity",
    "compute_tasks",
]
