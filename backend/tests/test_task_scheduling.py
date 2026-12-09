import pytest

from src.models.task import Task, TaskDependency
from src.schemas.task import DependencyType
from src.utils.critical_path_method import calculate_critical_path
from src.utils.nsga2_optimizer import (
    DependencyInput,
    OptimizationRequest,
    TaskInput,
    build_problem,
    compute_total_time,
)
from src.utils.plan_scheduler import schedule_plan


def _task(task_id: int, duration: float) -> Task:
    return Task(
        id=task_id,
        project_id=1,
        code=f"T-{task_id}",
        name=f"任务{task_id}",
        duration=duration,
    )


def _dependency(
    task_id: int,
    predecessor_id: int,
    dependency_type: DependencyType,
    lag: int = 0,
) -> TaskDependency:
    return TaskDependency(
        task_id=task_id,
        predecessor_id=predecessor_id,
        project_id=1,
        type=dependency_type,
        lag=lag,
    )


def test_critical_path_ss_uses_successor_latest_start():
    """SS 关系的反向传递应使用后继任务的 LS。"""
    tasks = [_task(1, 2.0), _task(2, 2.0), _task(3, 10.0)]
    dependencies = [_dependency(2, 1, DependencyType.SS)]

    result = calculate_critical_path(tasks, dependencies)

    assert result["critical_duration"] == 10.0
    assert result["critical_task_ids"] == {3}
    assert result["task_schedules"][1]["es"] == 0.0
    assert result["task_schedules"][2]["es"] == 0.0
    assert result["task_schedules"][1]["ls"] == 8.0
    assert result["task_schedules"][2]["ls"] == 8.0


def test_nsga2_compute_total_time_supports_ss():
    """NSGA-II 中 SS 关系不应把后继任务推迟到前置任务结束后。"""
    total_time, starts = compute_total_time(
        durations=[10.0, 3.0],
        start_offsets=[0, 0],
        in_degree={1: 0, 2: 1},
        graph={1: [(2, "SS", 0)], 2: []},
        task_ids=[1, 2],
        task_id_to_idx={1: 0, 2: 1},
    )

    assert starts == {1: 0, 2: 0}
    assert total_time == 10.0


def test_nsga2_compute_total_time_keeps_fs_behavior():
    """FS 关系仍按前置任务完成后才能开始计算。"""
    total_time, starts = compute_total_time(
        durations=[10.0, 3.0],
        start_offsets=[0, 0],
        in_degree={1: 0, 2: 1},
        graph={1: [(2, "FS", 0)], 2: []},
        task_ids=[1, 2],
        task_id_to_idx={1: 0, 2: 1},
    )

    assert starts == {1: 0, 2: 10.0}
    assert total_time == 13.0


@pytest.mark.parametrize(
    ("dep_type", "lag", "expected_start", "expected_total"),
    [
        pytest.param("FS", 2, 12.0, 15.0, id="fs-positive"),
        pytest.param("FS", -4, 6.0, 10.0, id="fs-negative-overlap"),
        pytest.param("SS", 3, 3.0, 10.0, id="ss-positive"),
        pytest.param("SS", -2, 0.0, 10.0, id="ss-negative-clamped"),
        pytest.param("FF", 2, 9.0, 12.0, id="ff-positive"),
        pytest.param("FF", -5, 2.0, 10.0, id="ff-negative"),
    ],
)
def test_nsga2_compute_total_time_applies_signed_lag(
    dep_type: str, lag: int, expected_start: float, expected_total: float
):
    """FS/SS/FF 均应消费有符号 lag，负开始时间截断到 0。"""
    total_time, starts = compute_total_time(
        durations=[10.0, 3.0],
        start_offsets=[0, 0],
        in_degree={1: 0, 2: 1},
        graph={1: [(2, dep_type, lag)], 2: []},
        task_ids=[1, 2],
        task_id_to_idx={1: 0, 2: 1},
    )

    assert starts[2] == expected_start
    assert total_time == expected_total


@pytest.mark.parametrize(
    ("dep_type", "lag", "expected_start", "expected_total"),
    [
        pytest.param(DependencyType.FS, 2, 12.0, 15.0, id="fs-positive"),
        pytest.param(DependencyType.FS, -4, 6.0, 10.0, id="fs-negative-overlap"),
        pytest.param(DependencyType.SS, 3, 3.0, 10.0, id="ss-positive"),
        pytest.param(DependencyType.SS, -2, 0.0, 10.0, id="ss-negative-clamped"),
        pytest.param(DependencyType.FF, 2, 9.0, 12.0, id="ff-positive"),
        pytest.param(DependencyType.FF, -5, 2.0, 10.0, id="ff-negative"),
    ],
)
def test_three_schedulers_agree_on_signed_lag(
    dep_type: DependencyType,
    lag: int,
    expected_start: float,
    expected_total: float,
):
    """优化器、计划排程与 CPM 对同一条依赖必须给出相同结果。"""
    tasks = [_task(1, 10.0), _task(2, 3.0)]
    dependencies = [_dependency(2, 1, dep_type, lag)]

    _, nsga_starts = compute_total_time(
        durations=[10.0, 3.0],
        start_offsets=[0, 0],
        in_degree={1: 0, 2: 1},
        graph={1: [(2, dep_type.value, lag)], 2: []},
        task_ids=[1, 2],
        task_id_to_idx={1: 0, 2: 1},
    )
    plan_result = schedule_plan(tasks, dependencies, {1: 10.0, 2: 3.0})
    cpm_result = calculate_critical_path(tasks, dependencies)

    assert nsga_starts[2] == expected_start
    assert plan_result.schedule[2] == (expected_start, expected_start + 3.0)
    assert plan_result.critical_duration == expected_total
    assert cpm_result["task_schedules"][2]["es"] == expected_start
    assert cpm_result["critical_duration"] == expected_total


def test_build_problem_preserves_dependency_type_and_lag():
    """构建优化问题时应保留数据库中的依赖类型与 lag。"""
    request = OptimizationRequest(
        session_id="test-session",
        tasks=[
            TaskInput(id=1, code="T-1", duration=10.0),
            TaskInput(id=2, code="T-2", duration=3.0),
        ],
        dependencies=[DependencyInput(predecessor_id=1, task_id=2, type="SS", lag=-2)],
        resource_usages=[],
        resource_costs={},
        resource_constraints={},
        personnel_living_carbon_factor=0.0,
    )

    problem, _ = build_problem(request)

    assert problem.graph[1] == [(2, "SS", -2)]
