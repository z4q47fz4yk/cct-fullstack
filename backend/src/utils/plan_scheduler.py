"""计划排程工具：CPM + 显式开始时间 + 依赖校验。"""

from collections import deque
from dataclasses import dataclass, field
from typing import Sequence

from src.models.task import Task, TaskDependency


@dataclass
class PlanScheduleResult:
    """计划排程结果。"""

    schedule: dict[int, tuple[float, float]] = field(default_factory=dict)
    critical_duration: float = 0.0
    violations: list[str] = field(default_factory=list)


def schedule_plan(
    tasks: Sequence[Task],
    dependencies: Sequence[TaskDependency],
    durations: dict[int, float],
    fixed_starts: dict[int, float] | None = None,
    window_days: dict[int, list[int]] | None = None,
) -> PlanScheduleResult:
    """按依赖关系计算任务开始/结束时间。

    与 ``critical_path_method.calculate_critical_path`` 口径一致（支持
    FS/SS/FF 及有符号 lag）；额外支持显式开始时间：显式 start 早于依赖约束时
    记录冲突并取 max(约束, 显式)，由调用方决定是否报错。
    带验收窗口的任务在依赖推导后取整到首个窗口日。

    负 lag 允许后继提前/重叠；若推导出的开始时间小于 0，统一截断到 0。

    Args:
        tasks: 项目任务列表
        dependencies: 依赖关系列表
        durations: task_id -> 调整后工期
        fixed_starts: task_id -> 显式开始时间（天）
        window_days: task_id -> 验收窗口日列表（项目第几天）

    Returns:
        PlanScheduleResult：schedule 为 {task_id: (start, end)}。
    """
    fixed_starts = fixed_starts or {}
    windows: dict[int, list[int]] = {
        cast_id(t.id): list(t.window_days)
        for t in tasks
        if t.id is not None and t.window_days
    }
    if window_days:
        windows.update(window_days)
    task_ids = {t.id for t in tasks if t.id is not None}
    if not task_ids:
        return PlanScheduleResult()

    duration_map: dict[int, float] = {
        cast_id(t.id): durations.get(cast_id(t.id), t.duration)
        for t in tasks
        if t.id is not None
    }
    task_codes: dict[int, str] = {
        cast_id(t.id): t.code for t in tasks if t.id is not None
    }

    predecessors: dict[int, list[tuple[int, str, int]]] = {t: [] for t in task_ids}
    successors: dict[int, list[tuple[int, str, int]]] = {t: [] for t in task_ids}
    for dep in dependencies:
        if dep.task_id in task_ids and dep.predecessor_id in task_ids:
            dep_type = dep.type.value if hasattr(dep.type, "value") else str(dep.type)
            dep_lag = getattr(dep, "lag", 0)
            predecessors[dep.task_id].append((dep.predecessor_id, dep_type, dep_lag))
            successors[dep.predecessor_id].append((dep.task_id, dep_type, dep_lag))

    # Kahn 拓扑排序
    in_degree = {t: len(predecessors[t]) for t in task_ids}
    queue: deque[int] = deque([t for t in task_ids if in_degree[t] == 0])
    topo_order: list[int] = []
    while queue:
        current = queue.popleft()
        topo_order.append(current)
        for succ, _, _ in successors[current]:
            in_degree[succ] -= 1
            if in_degree[succ] == 0:
                queue.append(succ)
    if len(topo_order) != len(task_ids):
        raise ValueError("依赖关系存在循环，无法计算施工计划")

    start: dict[int, float] = {}
    end: dict[int, float] = {}
    violations: list[str] = []
    for tid in topo_order:
        computed = 0.0
        duration = duration_map[tid]
        for pred, dep_type, dep_lag in predecessors[tid]:
            pred_start = start[pred]
            pred_end = end[pred]
            if dep_type == "SS":
                computed = max(computed, pred_start + dep_lag)
            elif dep_type == "FF":
                computed = max(computed, pred_end + dep_lag - duration)
            else:  # FS / 未知类型
                computed = max(computed, pred_end + dep_lag)

        fixed = fixed_starts.get(tid)
        if fixed is not None:
            if fixed + 1e-9 < computed:
                violations.append(
                    f"工序 {task_codes.get(tid, tid)} 的开始时间早于依赖约束"
                )
            start[tid] = max(computed, fixed)
        else:
            start[tid] = computed
        task_windows = windows.get(tid)
        if task_windows:
            start[tid] = _snap_to_window(start[tid], task_windows)
        end[tid] = start[tid] + duration

    critical_duration = max(end.values()) if end else 0.0
    return PlanScheduleResult(
        schedule={tid: (start[tid], end[tid]) for tid in task_ids},
        critical_duration=critical_duration,
        violations=violations,
    )


def cast_id(value: int | None) -> int:
    """把可能为 None 的主键断言为 int（工具内部使用）。"""
    assert value is not None
    return value


def _snap_to_window(start: float, windows: Sequence[int]) -> float:
    """把开始时间取整到首个不早于它的验收窗口；无匹配窗口时原样返回。"""
    for day in windows:
        if day >= start:
            return float(day)
    return start


__all__ = ["PlanScheduleResult", "schedule_plan"]
