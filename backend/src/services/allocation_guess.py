"""分配猜测服务：把日报总量自动归属到工序。

实现《施工日报资源消耗的工序归属》报告的方法：
- 估计层：进度由人工隔几天填报一次累计值，差分是脉冲序列，
  按天回归没有信号，因此在区间尺度上聚合；
  区间长度取填报间隔的 80% 分位数，并检验方程数量 N=T/h >= 3K'。
  数据不足时退到均匀参考值（总量 / 总增量，分配等价于按进度增量等比分摊）。
- 分配层：归属比例 M ∝ 强度 × 区间增量 × 区间展开权重，
  无填报的日子也获得份额，守恒、非负、时间窗自动满足。
- 工程量信号（多楼栋并行）：工序填写了分阶段工程量（或关联楼栋有建筑面积）
  时，进度增量按 Q/100 换算为工程量增量；同一工序类别（Task.category）的
  多栋楼共享类别级单位工程量强度 e_{r,s}（参数共享定理）。未填写工程量时
  回退为百分点信号。

强度档案（历史参考值）存于 allocation_profile / allocation_profile_entry，
“重建历史参考值”写入新档案；猜测批次时读取最新档案（按档案的区间长度
重建当日的区间划分与展开权重），档案不存在时用当前数据即时估计。
"""

import datetime as dt
import math
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from typing import cast

import numpy as np
from scipy.optimize import lsq_linear
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from src.models.allocation_profile import AllocationProfile, AllocationProfileEntry
from src.models.building import Building
from src.models.daily_report import ImportBatch, ImportBatchStatus
from src.models.progress import TaskProgress
from src.models.resource import Resource
from src.models.resource_usage import TaskResourceUsage
from src.models.task import Task
from src.schemas.allocation_guess import (
    AllocationDiagnosticsResp,
    AllocationGuessItem,
    AllocationGuessResp,
    AllocationProfileResp,
    AllocationSignalUnit,
    AllocationStrategy,
)
from src.schemas.daily_report import ImportBatchDetail
from src.schemas.resource_usage import UsageSource, UsageType
from src.utils.query import project_filter

# 强度占位下限：进度全为零时均匀参考值无定义，用极小值保证权重非零，
# 使分配退化为“活跃工序均分”。
_EPS_STRENGTH = 1e-9

# 方程数量的冗余系数：估计要求 N = T/h >= 3K'（K' 个强度参数之外，
# 方程还需吸收非工序消耗与共同波动），不满足时使用均匀参考值。
_EQUATION_REDUNDANCY = 3


class BatchNotFoundError(ValueError):
    """日报批次不存在（路由层映射为 404）。"""

    pass


@dataclass
class _TaskSignalSpec:
    """工序的估计信号配置：工程量或百分点、换算比例、工序类别与单位。"""

    scale: float = 1.0
    mode: AllocationSignalUnit = AllocationSignalUnit.PERCENT
    category: str = ""
    unit: str = ""


@dataclass
class _TaskAxis:
    """单个工序的进度轴：每日最后一条累计值与差分出的增量。"""

    task_id: int
    latest_by_date: dict[dt.date, float]
    delta_by_date: dict[dt.date, float]  # 脉冲记在填报日
    first_record_date: dt.date | None = None
    last_record_date: dt.date | None = None
    latest_percent: float = 0.0
    signal_scale: float = 1.0
    signal_mode: AllocationSignalUnit = AllocationSignalUnit.PERCENT
    category: str = ""


@dataclass
class _Estimation:
    """一次强度估计的全部结果（强度 + 区间结构 + 诊断）。"""

    strategy: AllocationStrategy
    interval_days: int
    sample_days: int
    intervals: list[tuple[dt.date, dt.date]]
    interval_index: dict[dt.date, int]
    task_axes: dict[int, _TaskAxis]
    strength: dict[int, dict[int, float]]  # resource_id → task_id → 强度
    diagnostics: AllocationDiagnosticsResp
    interval_task_delta: dict[int, dict[int, float]] = field(default_factory=dict)


class AllocationGuessService:
    """分配猜测服务（stateful，构造时注入 session 与 project_id）。"""

    def __init__(self, session: AsyncSession, project_id: int) -> None:
        self.session = session
        self.project_id = project_id

    # ------------------------------------------------------------------
    # 数据加载
    # ------------------------------------------------------------------

    async def _load_tasks(self) -> dict[int, Task]:
        rows = (
            await self.session.exec(project_filter(select(Task), Task, self.project_id))
        ).all()
        return {t.id: t for t in rows if t.id is not None}

    async def _load_progress(self) -> dict[int, list[TaskProgress]]:
        rows = (
            await self.session.exec(
                project_filter(select(TaskProgress), TaskProgress, self.project_id)
            )
        ).all()
        by_task: dict[int, list[TaskProgress]] = defaultdict(list)
        for r in rows:
            by_task[r.task_id].append(r)
        return by_task

    async def _load_actual_usage(self) -> list[TaskResourceUsage]:
        rows = (
            await self.session.exec(
                project_filter(
                    select(TaskResourceUsage).where(
                        TaskResourceUsage.usage_type == UsageType.ACTUAL
                    ),
                    TaskResourceUsage,
                    self.project_id,
                )
            )
        ).all()
        return list(rows)

    async def _load_resources(self) -> dict[int, Resource]:
        rows = (
            await self.session.exec(
                project_filter(select(Resource), Resource, self.project_id)
            )
        ).all()
        return {r.id: r for r in rows if r.id is not None}

    async def _load_buildings(self) -> dict[int, Building]:
        rows = (
            await self.session.exec(
                project_filter(select(Building), Building, self.project_id)
            )
        ).all()
        return {b.id: b for b in rows if b.id is not None}

    @staticmethod
    def _building_area(building: Building | None) -> float:
        """楼栋建筑面积（m²）：优先 building_area，其次地上+地下面积之和。"""
        if building is None:
            return 0.0
        area = float(building.building_area) if building.building_area else 0.0
        if area > 0:
            return area
        total = float(building.aboveground_building_area or 0.0) + float(
            building.underground_building_area or 0.0
        )
        return total if total > 0 else 0.0

    @classmethod
    def _task_signal_spec(
        cls, task: Task, buildings: dict[int, Building]
    ) -> _TaskSignalSpec:
        """确定单个工序的估计信号。

        量纲说明：进度记录为 0-100 的百分点，100 个百分点对应工程量 Q，
        因此 1 个百分点的工程量增量为 Q/100。信号比例
        ``scale = Q/100``（量纲为工程量单位/百分点）；强度 e 的单位为
        “资源量/工程量单位”。无工程量时 scale=1、模式 PERCENT，
        保持原有百分点口径。
        """
        # Task.category 即“工序”概念（与决策看板按工序聚合口径一致）
        category = (getattr(task, "category", "") or "").strip()
        raw_quantity = task.quantity
        quantity = (
            float(raw_quantity)
            if raw_quantity is not None and raw_quantity > 0
            else 0.0
        )
        if quantity > 0:
            return _TaskSignalSpec(
                scale=quantity / 100.0,
                mode=AllocationSignalUnit.QUANTITY,
                category=category,
            )
        building = buildings.get(task.building_id) if task.building_id else None
        area = cls._building_area(building)
        if area > 0:
            raw_factor = task.area_factor
            factor = (
                float(raw_factor) if raw_factor is not None and raw_factor > 0 else 1.0
            )
            return _TaskSignalSpec(
                scale=area * factor / 100.0,
                mode=AllocationSignalUnit.QUANTITY,
                category=category,
            )
        return _TaskSignalSpec(
            scale=1.0, mode=AllocationSignalUnit.PERCENT, category=category
        )

    # ------------------------------------------------------------------
    # 进度轴：每日最后一条 → 差分（负增量按纠错合并为非负）
    # ------------------------------------------------------------------

    @staticmethod
    def _build_task_axis(
        task_id: int,
        rows: list[TaskProgress],
        spec: _TaskSignalSpec | None = None,
    ) -> _TaskAxis:
        ordered = sorted(
            rows,
            key=lambda r: (
                r.date,
                r.created_at or dt.datetime.min,
                r.id or 0,
            ),
        )
        latest_by_date: dict[dt.date, float] = {}
        for r in ordered:
            latest_by_date[r.date] = r.percent
        dates = sorted(latest_by_date)

        # 差分：脉冲记在填报日；负增量（补录纠错）并入最近一次非负增量，
        # 保持累计总量守恒。
        delta_by_date: dict[dt.date, float] = {}
        pending_negative = 0.0
        for i, d in enumerate(dates):
            delta = (
                latest_by_date[d]
                if i == 0
                else (latest_by_date[d] - latest_by_date[dates[i - 1]])
            )
            if delta < 0:
                pending_negative += delta
                continue
            if pending_negative:
                delta += pending_negative
                pending_negative = 0.0
            delta_by_date[d] = delta
        if pending_negative < 0 and dates:
            # 极端情形：全部记录都在纠错，净值挂在最后一天
            last = dates[-1]
            net = latest_by_date[last] - latest_by_date[dates[0]]
            delta_by_date[last] = max(delta_by_date.get(last, 0.0) + net, 0.0)

        signal = spec or _TaskSignalSpec()
        return _TaskAxis(
            task_id=task_id,
            latest_by_date=latest_by_date,
            delta_by_date=delta_by_date,
            first_record_date=dates[0] if dates else None,
            last_record_date=dates[-1] if dates else None,
            latest_percent=latest_by_date[dates[-1]] if dates else 0.0,
            signal_scale=signal.scale,
            signal_mode=signal.mode,
            category=signal.category,
        )

    # ------------------------------------------------------------------
    # 区间结构（估计与猜测共用）
    # ------------------------------------------------------------------

    @staticmethod
    def _report_intervals(axes: dict[int, _TaskAxis]) -> list[float]:
        """全部工序相邻两次填报的日期差（跨工序合并统计）。"""
        gaps: list[float] = []
        for axis in axes.values():
            dates = sorted(axis.latest_by_date)
            gaps.extend(
                float((b - a).days) for a, b in zip(dates[:-1], dates[1:], strict=True)
            )
        return gaps

    @staticmethod
    def _percentile(sorted_values: list[float], q: float) -> float:
        """线性插值分位数。"""
        if not sorted_values:
            return 0.0
        pos = q * (len(sorted_values) - 1)
        lo = math.floor(pos)
        hi = math.ceil(pos)
        if lo == hi:
            return sorted_values[int(pos)]
        return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (pos - lo)

    @staticmethod
    def _make_intervals(
        start: dt.date, end: dt.date, h: int
    ) -> list[tuple[dt.date, dt.date]]:
        """从轴起点连续切 h 天区间；尾部不足 h 的并入最后一段。"""
        intervals: list[tuple[dt.date, dt.date]] = []
        cur = start
        while cur <= end:
            seg_end = min(cur + dt.timedelta(days=h - 1), end)
            # 尾段（与轴末端重合且长度不足 h）并入前一段
            if intervals and seg_end == end and (seg_end - cur).days + 1 < h:
                intervals[-1] = (intervals[-1][0], seg_end)
            else:
                intervals.append((cur, seg_end))
            cur = seg_end + dt.timedelta(days=1)
        return intervals

    def _build_interval_structure(
        self,
        *,
        h: int,
        axes: dict[int, _TaskAxis],
        usage_rows: list[TaskResourceUsage],
    ) -> (
        tuple[
            list[tuple[dt.date, dt.date]],
            dict[dt.date, int],
            dict[int, dict[int, float]],
            dict[int, dict[int, float]],
        ]
        | None
    ):
        """区间划分与两套区间聚合：工序增量 D[n,k]、资源消耗 Y[r,n]。

        返回 (intervals, interval_index, interval_task_delta, interval_usage)；
        无进度且无用量时返回 None。
        """
        all_progress_dates = [d for axis in axes.values() for d in axis.latest_by_date]
        usage_dates = [u.usage_date for u in usage_rows]
        axis_dates = sorted(set(all_progress_dates + usage_dates))
        if not axis_dates:
            return None
        start, end = axis_dates[0], axis_dates[-1]
        intervals = self._make_intervals(start, end, h)
        interval_index: dict[dt.date, int] = {}
        for n, (a, b) in enumerate(intervals):
            cur = a
            while cur <= b:
                interval_index[cur] = n
                cur += dt.timedelta(days=1)

        # interval_task_delta 存放的是信号增量：工程量模式为工程量增量
        # （百分点增量 × Q/100），百分点模式即百分点增量本身。
        interval_task_delta: dict[int, dict[int, float]] = defaultdict(dict)
        for task_id, axis in axes.items():
            per_interval: dict[int, float] = defaultdict(float)
            scale = axis.signal_scale
            for d, delta in axis.delta_by_date.items():
                n = interval_index.get(d)
                if n is not None:
                    per_interval[n] += delta * scale
            for n, v in per_interval.items():
                interval_task_delta[n][task_id] = v

        usage_by_resource_day: dict[int, dict[dt.date, float]] = defaultdict(dict)
        for u in usage_rows:
            usage_by_resource_day[u.resource_id][u.usage_date] = (
                usage_by_resource_day[u.resource_id].get(u.usage_date, 0.0) + u.quantity
            )
        interval_usage: dict[int, dict[int, float]] = defaultdict(dict)
        for rid, by_day in usage_by_resource_day.items():
            per_interval: dict[int, float] = defaultdict(float)
            for d, qty in by_day.items():
                n = interval_index.get(d)
                if n is None:
                    # 轴外用量（早于首条/晚于末条）就近归入首/末区间
                    n = 0 if d < start else len(intervals) - 1
                per_interval[n] += qty
            for n, v in per_interval.items():
                interval_usage[rid][n] = v
        return (
            intervals,
            interval_index,
            dict(interval_task_delta),
            dict(interval_usage),
        )

    # ------------------------------------------------------------------
    # 估计
    # ------------------------------------------------------------------

    @staticmethod
    def _build_task_groups(
        task_ids: list[int], axes: dict[int, _TaskAxis]
    ) -> tuple[list[tuple[str, object]], dict[int, int], int]:
        """构造回归列的分组：同工序类别且工程量模式的工序合并为一列。

        背景（多楼栋并行报告·参数共享定理）：按楼栋拆分且同步推进的工序，
        其百分点进度列成比例，单独强度不可辨识；在工程量信号下把同工序类别的
        多栋楼合并为一列，共享类别级单位工程量强度 e_{r,s}。

        - 工程量模式且填写了 category：按 ("category", 工序类别) 分组（多楼栋共享）；
        - 其他（百分点回退、category 为空、无工程量）：按 ("task", task_id) 独立成列。
        """
        group_index: dict[tuple[str, object], int] = {}
        group_keys: list[tuple[str, object]] = []
        task_group: dict[int, int] = {}
        category_names: set[str] = set()
        for tid in task_ids:
            axis = axes.get(tid)
            mode = axis.signal_mode if axis else AllocationSignalUnit.PERCENT
            category = axis.category if axis else ""
            if mode == AllocationSignalUnit.QUANTITY and category:
                key: tuple[str, object] = ("category", category)
                category_names.add(category)
            else:
                key = ("task", tid)
            idx = group_index.get(key)
            if idx is None:
                idx = len(group_keys)
                group_index[key] = idx
                group_keys.append(key)
            task_group[tid] = idx
        return group_keys, task_group, len(category_names)

    @staticmethod
    def _signal_summary(
        task_ids: list[int], axes: dict[int, _TaskAxis]
    ) -> tuple[AllocationSignalUnit, int, int]:
        """统计各工序信号口径，返回 (总体信号单位, 工程量工序数, 百分点工序数)。"""
        quantity_count = sum(
            1
            for tid in task_ids
            if axes.get(tid) is not None
            and axes[tid].signal_mode == AllocationSignalUnit.QUANTITY
        )
        percent_count = len(task_ids) - quantity_count
        if quantity_count and percent_count:
            unit = AllocationSignalUnit.MIXED
        elif quantity_count:
            unit = AllocationSignalUnit.QUANTITY
        else:
            unit = AllocationSignalUnit.PERCENT
        return unit, quantity_count, percent_count

    async def estimate(self) -> _Estimation:
        """强度估计：诊断 → 均匀参考值 →（方程数足够时）区间回归。"""
        tasks = await self._load_tasks()
        buildings = await self._load_buildings()
        progress_rows = await self._load_progress()
        usage_rows = await self._load_actual_usage()

        task_ids = sorted(tasks)
        specs = {
            tid: self._task_signal_spec(task, buildings) for tid, task in tasks.items()
        }
        axes: dict[int, _TaskAxis] = {
            tid: self._build_task_axis(tid, progress_rows.get(tid, []), specs.get(tid))
            for tid in task_ids
        }

        signal_unit, quantity_task_count, percent_task_count = self._signal_summary(
            task_ids, axes
        )

        warnings: list[str] = []
        if signal_unit == AllocationSignalUnit.MIXED:
            warnings.append(
                f"部分工序按工程量信号估计（{quantity_task_count} 个），"
                f"部分按进度百分点估计（{percent_task_count} 个），参考强度单位混合；"
                "建议为全部工序填写工程量或关联楼栋面积"
            )
        category_no_quantity = sorted(
            tasks[tid].code
            for tid in task_ids
            if specs[tid].category and specs[tid].mode == AllocationSignalUnit.PERCENT
        )
        if category_no_quantity:
            preview = "、".join(category_no_quantity[:5])
            if len(category_no_quantity) > 5:
                preview += " 等"
            warnings.append(
                f"以下工序设置了工序类别但未填写工程量且关联楼栋缺少建筑面积，"
                f"不会按工序类别共享强度：{preview}"
            )
        empty_category = sorted(
            tasks[tid].code
            for tid in task_ids
            if specs[tid].mode == AllocationSignalUnit.QUANTITY
            and not specs[tid].category
        )
        if empty_category:
            preview = "、".join(empty_category[:5])
            if len(empty_category) > 5:
                preview += " 等"
            warnings.append(
                "以下工序填写了工程量但未填写工序类别（Task.category），"
                f"按单工序独立估计，不跨楼栋共享强度：{preview}"
            )
        category_units: dict[str, set[str]] = defaultdict(set)
        for tid in task_ids:
            spec = specs[tid]
            if (
                spec.mode == AllocationSignalUnit.QUANTITY
                and spec.category
                and spec.unit
            ):
                category_units[spec.category].add(spec.unit)
        for category, units in sorted(category_units.items()):
            if len(units) > 1:
                joined = "、".join(sorted(units))
                warnings.append(
                    f"工序类别「{category}」存在多种工程量单位（{joined}），"
                    "共享类别参数会混合量纲，请统一单位"
                )
        if quantity_task_count > 0:
            lacking = sorted(
                tasks[tid].code
                for tid in task_ids
                if specs[tid].mode == AllocationSignalUnit.PERCENT
            )
            if lacking:
                preview = "、".join(lacking[:5])
                if len(lacking) > 5:
                    preview += " 等"
                warnings.append(
                    f"以下工序按百分点信号回退（未填写工程量且楼栋无建筑面积）：{preview}"
                )

        gaps_sorted = sorted(self._report_intervals(axes))
        l50 = self._percentile(gaps_sorted, 0.5)
        l80 = self._percentile(gaps_sorted, 0.8)
        h = max(1, math.ceil(l80))

        structure = self._build_interval_structure(
            h=h, axes=axes, usage_rows=usage_rows
        )
        if structure is None:
            return _Estimation(
                strategy=AllocationStrategy.UNIFORM,
                interval_days=h,
                sample_days=0,
                intervals=[],
                interval_index={},
                task_axes=axes,
                strength={},
                diagnostics=AllocationDiagnosticsResp(
                    report_interval_median_days=0.0,
                    report_interval_p80_days=0.0,
                    interval_days=h,
                    interval_count=0,
                    effective_task_count=len(task_ids),
                    equation_count_ok=False,
                    progress_coverage_days=0,
                    usage_record_days=0,
                    signal_unit=signal_unit,
                    quantity_task_count=quantity_task_count,
                    percent_task_count=percent_task_count,
                    category_group_count=0,
                    warnings=["项目尚无进度与用量记录，猜测按未完工工序均分"],
                ),
            )
        intervals, interval_index, interval_task_delta, interval_usage = structure

        n_intervals = len(intervals)
        group_keys, task_group, category_group_count = self._build_task_groups(
            task_ids, axes
        )
        group_count = len(group_keys)
        d_matrix = np.zeros((n_intervals, group_count))
        for n, per_task in interval_task_delta.items():
            for tid, v in per_task.items():
                d_matrix[n, task_group[tid]] += v
        effective_task_count = (
            int(np.linalg.matrix_rank(d_matrix)) if n_intervals else 0
        )
        d_total = float(d_matrix.sum())
        equation_need = _EQUATION_REDUNDANCY * max(effective_task_count, 1)
        equation_count_ok = n_intervals >= equation_need
        has_usage = any(interval_usage.values())
        coverage_days = len({d for axis in axes.values() for d in axis.latest_by_date})

        # 均匀参考值：总量 / 总工程量（或总百分点增量），作为冷启动强度
        # 与回归的中心。
        uniform_scalar: dict[int, float] = {}
        for rid in interval_usage:
            total_usage = sum(interval_usage[rid].values())
            uniform_scalar[rid] = (
                total_usage / d_total if d_total > 0 else _EPS_STRENGTH
            )
        uniform_strength: dict[int, dict[int, float]] = {
            rid: dict.fromkeys(task_ids, val) for rid, val in uniform_scalar.items()
        }

        strategy = AllocationStrategy.UNIFORM
        strength: dict[int, dict[int, float]] = dict(uniform_strength)

        if not has_usage:
            warnings.append("尚无实际用量记录，均匀参考值退化为按进度增量分摊")
        elif d_total <= 0:
            warnings.append("进度增量总量为零，无法估计强度，按当日工序均分")
        elif not equation_count_ok:
            warnings.append(
                f"方程数不足（N={n_intervals} < {equation_need}），"
                "使用均匀参考值，累积更多日报后可重建历史参考值"
            )
        else:
            strategy = AllocationStrategy.REGRESSION
            interval_days_arr = np.array(
                [(b - a).days + 1 for a, b in intervals], dtype=float
            )
            group_strength = self._regress(
                interval_days_arr=interval_days_arr,
                d_matrix=d_matrix,
                interval_usage=interval_usage,
                uniform_center={
                    rid: [uniform_scalar[rid]] * group_count for rid in interval_usage
                },
            )
            # 工序类别共享参数展开到组内每道工序：profile 仍按 (资源, 工序) 存档
            strength = {
                rid: {tid: group_strength[rid][task_group[tid]] for tid in task_ids}
                for rid in group_strength
            }

        diagnostics = AllocationDiagnosticsResp(
            report_interval_median_days=l50,
            report_interval_p80_days=l80,
            interval_days=h,
            interval_count=n_intervals,
            effective_task_count=effective_task_count,
            equation_count_ok=equation_count_ok,
            progress_coverage_days=coverage_days,
            usage_record_days=len({u.usage_date for u in usage_rows}),
            signal_unit=signal_unit,
            quantity_task_count=quantity_task_count,
            percent_task_count=percent_task_count,
            category_group_count=category_group_count,
            warnings=warnings,
        )
        return _Estimation(
            strategy=strategy,
            interval_days=h,
            sample_days=(intervals[-1][1] - intervals[0][0]).days + 1,
            intervals=intervals,
            interval_index=interval_index,
            task_axes=axes,
            strength=strength,
            diagnostics=diagnostics,
            interval_task_delta=dict(interval_task_delta),
        )

    def _regress(
        self,
        *,
        interval_days_arr: np.ndarray,
        d_matrix: np.ndarray,
        interval_usage: dict[int, dict[int, float]],
        uniform_center: dict[int, list[float]],
    ) -> dict[int, list[float]]:
        """非负最小二乘（以均匀参考值为中心的正则化）逐资源估计强度。

        参数向量 β = [e_1..e_G, s]；设计矩阵 X = [D, h]（末列吸收非工序消耗）；
        正则化 λ||e - ē||² 只作用于强度分量（增广行 [√(λ·scale) I_G, 0]）。
        λ 用后段检验选择：区间数 ≥ 6 时按 80/20 切分取后段误差最小者，
        否则用默认档 λ=0.1×scale。

        返回 {resource_id: [各列强度]}，列对应 _build_task_groups 的分组
        （工序类别组或独立工序）。
        """
        n_intervals, k = d_matrix.shape
        x_full = np.hstack([d_matrix, interval_days_arr.reshape(-1, 1)])
        d_scale = float(np.mean(d_matrix**2)) if k else 0.0
        if d_scale <= 0:
            d_scale = 1.0
        lambda_grid = [0.0, 0.01, 0.1, 1.0, 10.0]
        default_lam = 0.1

        def solve(lam: float, y: np.ndarray, center: np.ndarray) -> np.ndarray:
            if lam > 0:
                root = math.sqrt(lam * d_scale)
                reg = np.zeros((k, k + 1))
                reg[:, :k] = root * np.eye(k)
                x_aug = np.vstack([x_full, reg])
                y_aug = np.concatenate([y, root * center])
            else:
                x_aug, y_aug = x_full, y
            result = lsq_linear(x_aug, y_aug, bounds=(0.0, np.inf), max_iter=200)
            return np.asarray(result.x, dtype=float)

        strength: dict[int, list[float]] = {}
        for rid, per_interval in interval_usage.items():
            y = np.zeros(n_intervals)
            for n, qty in per_interval.items():
                y[n] += qty
            center = np.array(uniform_center.get(rid, [0.0] * k))
            if n_intervals >= 6:
                split = max(int(n_intervals * 0.8), 1)
                best_lam, best_err = default_lam, math.inf
                for lam in lambda_grid:
                    beta = solve(lam, y, center)
                    pred = x_full[split:] @ beta
                    err = float(np.mean((y[split:] - pred) ** 2))
                    if err < best_err:
                        best_err, best_lam = err, lam
                beta = solve(best_lam, y, center)
            else:
                beta = solve(default_lam, y, center)
            strength[rid] = [max(float(beta[j]), _EPS_STRENGTH) for j in range(k)]
        return strength

    # ------------------------------------------------------------------
    # 历史参考值档案
    # ------------------------------------------------------------------

    async def rebuild_profile(self) -> AllocationProfileResp:
        """用全部历史数据重新估计强度并写入新档案。"""
        est = await self.estimate()
        tasks = await self._load_tasks()
        resources = await self._load_resources()

        profile = AllocationProfile(
            project_id=self.project_id,
            strategy=est.strategy,
            interval_days=est.interval_days,
            sample_days=est.sample_days,
            diagnostics=est.diagnostics.model_dump(mode="json"),
        )
        self.session.add(profile)
        await self.session.flush()

        entries = [
            AllocationProfileEntry(
                project_id=self.project_id,
                profile_id=cast(int, profile.id),
                resource_id=rid,
                task_id=tid,
                strength=value,
            )
            for rid, per_task in est.strength.items()
            if rid in resources
            for tid, value in per_task.items()
            if tid in tasks
        ]
        self.session.add_all(entries)
        await self.session.commit()
        await self.session.refresh(profile)
        return await self._profile_to_resp(profile)

    async def get_profile(self) -> AllocationProfileResp | None:
        """读取最新强度档案（无档案时返回 None）。"""
        profile = (
            await self.session.exec(
                project_filter(
                    select(AllocationProfile).order_by(
                        col(AllocationProfile.id).desc()
                    ),
                    AllocationProfile,
                    self.project_id,
                )
            )
        ).first()
        if profile is None:
            return None
        return await self._profile_to_resp(profile)

    async def _profile_to_resp(
        self, profile: AllocationProfile
    ) -> AllocationProfileResp:
        tasks = await self._load_tasks()
        resources = await self._load_resources()
        entries = (
            await self.session.exec(
                project_filter(
                    select(AllocationProfileEntry).where(
                        AllocationProfileEntry.profile_id == profile.id
                    ),
                    AllocationProfileEntry,
                    self.project_id,
                )
            )
        ).all()
        items = [
            {
                "resource_id": e.resource_id,
                "resource_name": resources[e.resource_id].name
                if e.resource_id in resources
                else f"#{e.resource_id}",
                "task_id": e.task_id,
                "task_code": tasks[e.task_id].code if e.task_id in tasks else "-",
                "task_name": tasks[e.task_id].name
                if e.task_id in tasks
                else f"#{e.task_id}",
                "strength": e.strength,
            }
            for e in entries
        ]
        diagnostics = AllocationDiagnosticsResp.model_validate(
            profile.diagnostics or {}
        )
        return AllocationProfileResp(
            id=profile.id or 0,
            strategy=profile.strategy,
            interval_days=profile.interval_days,
            diagnostics=diagnostics,
            entries=items,  # type: ignore[arg-type]
            created_at=cast(dt.datetime, profile.created_at),
            updated_at=cast(dt.datetime, profile.updated_at),
        )

    async def _estimation_from_profile(
        self, profile: AllocationProfileResp
    ) -> _Estimation:
        """按档案的强度与区间长度重建估计结构（猜测时使用同一划分）。"""
        tasks = await self._load_tasks()
        buildings = await self._load_buildings()
        progress_rows = await self._load_progress()
        usage_rows = await self._load_actual_usage()
        task_ids = sorted(tasks)
        specs = {
            tid: self._task_signal_spec(task, buildings) for tid, task in tasks.items()
        }
        axes: dict[int, _TaskAxis] = {
            tid: self._build_task_axis(tid, progress_rows.get(tid, []), specs.get(tid))
            for tid in task_ids
        }
        h = profile.interval_days
        structure = self._build_interval_structure(
            h=h, axes=axes, usage_rows=usage_rows
        )
        if structure is None:
            intervals: list[tuple[dt.date, dt.date]] = []
            interval_index: dict[dt.date, int] = {}
            interval_task_delta: dict[int, dict[int, float]] = {}
        else:
            intervals, interval_index, interval_task_delta, _ = structure

        profile_unit = profile.diagnostics.signal_unit
        strength: dict[int, dict[int, float]] = defaultdict(dict)
        converted = False
        for entry in profile.entries:
            axis = axes.get(entry.task_id)
            value = max(entry.strength, _EPS_STRENGTH)
            # 旧档案建立在百分点口径、当前工序已填写工程量/楼栋面积：
            # 把“每百分点强度”换算为“每工程量单位强度”：
            # e = a / (Q/100) = a / axis.signal_scale。
            if (
                profile_unit == AllocationSignalUnit.PERCENT
                and axis is not None
                and axis.signal_mode == AllocationSignalUnit.QUANTITY
                and axis.signal_scale > 0
            ):
                value = value / axis.signal_scale
                converted = True
            strength[entry.resource_id][entry.task_id] = max(value, _EPS_STRENGTH)

        # 猜测使用的信号口径按当前任务配置如实反映（含旧档案换算后的口径）
        unit, qty_count, pct_count = self._signal_summary(task_ids, axes)
        _, _, category_group_count = self._build_task_groups(task_ids, axes)
        diagnostics = profile.diagnostics.model_copy(
            update={
                "signal_unit": unit,
                "quantity_task_count": qty_count,
                "percent_task_count": pct_count,
                "category_group_count": category_group_count,
            }
        )
        if converted and profile_unit != unit:
            diagnostics = diagnostics.model_copy(
                update={
                    "warnings": [
                        *diagnostics.warnings,
                        "历史参考值档案为百分点口径，已按当前工序工程量换算为工程量口径",
                    ]
                }
            )
        return _Estimation(
            strategy=profile.strategy,
            interval_days=h,
            sample_days=(intervals[-1][1] - intervals[0][0]).days + 1
            if intervals
            else 0,
            intervals=intervals,
            interval_index=interval_index,
            task_axes=axes,
            strength=dict(strength),
            diagnostics=diagnostics,
            interval_task_delta=dict(interval_task_delta),
        )

    # ------------------------------------------------------------------
    # 猜测日报批次
    # ------------------------------------------------------------------

    async def guess_batch(self, batch_id: uuid.UUID) -> AllocationGuessResp:
        """对已确认映射的日报批次生成猜测分配。

        输出与 AllocationCreateItem 同构的条目（source=MODEL），
        前端可直接回填到分配表并走现有 allocate → submit 流程。
        """
        batch = (
            await self.session.exec(
                project_filter(
                    select(ImportBatch).where(ImportBatch.id == batch_id),
                    ImportBatch,
                    self.project_id,
                )
            )
        ).first()
        if batch is None:
            raise BatchNotFoundError(f"批次 {batch_id} 不存在")
        detail = ImportBatchDetail.model_validate(batch)
        if detail.status not in (
            ImportBatchStatus.MAPPING,
            ImportBatchStatus.ALLOCATING,
        ):
            raise ValueError(
                f"批次 {batch_id} 当前状态为 {detail.status}，"
                f"需先完成资源映射（MAPPING/ALLOCATING）后才能猜测分配"
            )
        confirmed = detail.confirmed_items
        if not confirmed:
            raise ValueError("批次尚无确认映射的资源条目，请先完成映射确认")
        usage_date = detail.usage_date

        # 优先使用最新档案；无档案时用当前数据即时估计（不落库）
        profile = await self.get_profile()
        est: _Estimation
        profile_id: int | None
        if profile is not None:
            est = await self._estimation_from_profile(profile)
            assert profile.id is not None
            profile_id = profile.id
        else:
            est = await self.estimate()
            profile_id = None

        tasks = await self._load_tasks()
        if not tasks:
            raise ValueError("项目无工序可供分配，请先创建工序后再导入日报")
        warnings: list[str] = list(est.diagnostics.warnings)
        items: list[AllocationGuessItem] = []
        target = usage_date

        # 每工序当日权重：区间展开（无填报的日子也获得份额）
        weights = self._daily_weights(est, target, sorted(tasks))

        for item in confirmed:
            resource_name = item.resource.name
            total = item.quantity
            if resource_name is None or total <= 0:
                continue
            # 强度行按确认条目的 resource_id 匹配；
            # 新资源（CREATE_NEW，id 为空）或无用量的资源无强度行，
            # 按当日权重分摊（均匀参考值语义）。
            per_task_strength: dict[int, float] = (
                est.strength.get(item.resource.id, {})  # type: ignore[arg-type]
                if item.resource.id is not None
                else {}
            )
            task_weight: dict[int, float] = {}
            for tid, w in weights.items():
                if per_task_strength:
                    # 强度为 0：该工序不消耗该资源，权重为 0
                    a = per_task_strength.get(tid, 0.0)
                    task_weight[tid] = a * w if a > 0 else 0.0
                else:
                    task_weight[tid] = w
            task_weight = {tid: v for tid, v in task_weight.items() if v > 0}
            if not task_weight:
                active = [tid for tid, w in weights.items() if w > 0]
                if active:
                    task_weight = dict.fromkeys(active, 1.0)
                    warnings.append(
                        f"资源 '{resource_name}' 当日无进度权重可用，按活跃工序均分"
                    )
                else:
                    unfinished = [tid for tid, t in tasks.items() if t.completed < 1.0]
                    candidates = unfinished or sorted(tasks)
                    task_weight = dict.fromkeys(candidates, 1.0)
                    warnings.append(
                        f"资源 '{resource_name}' 当日无活跃工序，按未完工工序均分"
                    )
            weight_sum = sum(task_weight.values())
            for tid, qty in self._integer_split(total=total, weights=task_weight):
                items.append(
                    AllocationGuessItem(
                        resource_name=resource_name,
                        task_id=tid,
                        quantity=qty,
                        cargo=item.cargo,
                        source=UsageSource.MODEL,
                        weight=task_weight[tid] / weight_sum,
                    )
                )
        return AllocationGuessResp(
            strategy=est.strategy,
            signal_unit=est.diagnostics.signal_unit,
            profile_id=profile_id,
            warnings=warnings,
            items=items,
        )

    def _daily_weights(
        self, est: _Estimation, target: dt.date, task_ids: list[int]
    ) -> dict[int, float]:
        """区间展开权重 w[k, t]：工序在区间内施工窗口的日度展开。

        规则（报告第 5.1 节）：
        - t 所在区间 n(t) 取该工序的区间增量 D[k,n]；
        - 区间内该工序的施工窗口（首次记录日 ~ 末次记录日，未完工则延伸到 t）
          与区间取交集，窗口内每天等权；
        - t 不在窗口内：w=0（时间窗约束）。
        轴外日期（早于轴起点）按首区间处理，晚于终点按末区间处理。
        """
        if est.intervals:
            n = est.interval_index.get(target)
            if n is None:
                n = 0 if target <= est.intervals[0][0] else len(est.intervals) - 1
            seg_start, seg_end = est.intervals[n]
        else:
            n, seg_start, seg_end = 0, target, target

        weights: dict[int, float] = {}
        for tid in task_ids:
            axis = est.task_axes.get(tid)
            if axis is None:
                weights[tid] = 0.0
                continue
            first = axis.first_record_date
            last = axis.last_record_date
            if first is None or last is None:
                weights[tid] = 0.0
                continue
            # 未完工工序的窗口延伸到区间末端（区间展开语义：区间内的
            # 每一天都可能施工，日报日期常晚于末次记录日）；已完工工序
            # 的窗口止于末次记录日（时间窗约束）。
            if axis.latest_percent >= 100:
                effective_last = min(seg_end, last)
            else:
                effective_last = seg_end
            window_start = max(seg_start, first)
            window_end = effective_last
            days = (window_end - window_start).days + 1
            if days <= 0:
                weights[tid] = 0.0
                continue
            d_seg = est.interval_task_delta.get(n, {}).get(tid, 0.0)
            if d_seg > 0:
                weights[tid] = d_seg / days
            else:
                # 区间内无增量（脉冲未落在该区间）：窗口覆盖目标日时
                # 仍视为在施工，给最小正权重参与分摊
                weights[tid] = _EPS_STRENGTH / days
        return weights

    @staticmethod
    def _integer_split(
        *, total: int, weights: dict[int, float]
    ) -> list[tuple[int, int]]:
        """最大余数法整数分配：和恰好等于 total，每项为正整数。

        整数部分直接保留；剩余量按小数部分降序补 1。
        全零权重时均分给参与工序。
        """
        if total <= 0 or not weights:
            return []
        wsum = sum(weights.values())
        if wsum <= 0:
            ids = sorted(weights)
            base, rem = divmod(total, len(ids))
            return [
                (tid, base + (1 if i < rem else 0))
                for i, tid in enumerate(ids)
                if base + (1 if i < rem else 0) > 0
            ]
        shares = {tid: total * w / wsum for tid, w in weights.items()}
        result = {tid: math.floor(s) for tid, s in shares.items()}
        remaining = total - sum(result.values())
        # 剩余量给小数部分最大的项（最大余数法）
        by_frac = sorted(
            shares, key=lambda t: shares[t] - math.floor(shares[t]), reverse=True
        )
        for tid in by_frac:
            if remaining <= 0:
                break
            result[tid] += 1
            remaining -= 1
        # 防御：浮点合计误差导致仍有剩余，按份额降序补齐
        if remaining > 0:
            for tid in sorted(shares, key=lambda t: shares[t], reverse=True):
                if remaining <= 0:
                    break
                result[tid] += 1
                remaining -= 1
        return [(tid, q) for tid, q in sorted(result.items()) if q > 0]


__all__ = ["AllocationGuessService", "BatchNotFoundError"]
