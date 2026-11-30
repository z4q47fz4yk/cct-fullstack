"""离散决策空间回归测试：整数采样、整数变异、加速工期取整。

背景：改造前种群在 [0,4]×[0,max_offset] 的连续区间里搜索，整数化只在评估
入口做截断，pymoo 的采样/交叉/变异全部按连续变量执行。本文件覆盖改造后
的离散语义：
- 模式取值 0-3、偏移取值 0-max_offset，采样与变异都在整数域内；
- 加速模式工期四舍五入到整天，并与计划估算共用同一口径。
"""

from typing import cast

import numpy as np
import pytest
from pymoo.core.population import Population
from pymoo.operators.sampling.rnd import IntegerRandomSampling

from src.utils.nsga2_optimizer import (
    ConstructionProblem,
    DependencyInput,
    IntegerMutation,
    NSGA2Config,
    OptimizationRequest,
    ProgressCallback,
    ResourceCostInfo,
    ResourceUsageInput,
    TaskInput,
    adjusted_duration,
    get_adjusted_durations_vectorized,
    run_optimization,
)
from src.utils.optimization_model import COST_EMISSION_COLUMNS


def _problem(n_tasks: int = 3, max_offset: int = 60) -> ConstructionProblem:
    """构造不含资源约束的最小问题对象。"""
    task_ids = list(range(1, n_tasks + 1))
    return ConstructionProblem(
        n_tasks=n_tasks,
        task_ids=task_ids,
        base_costs_matrix=np.zeros((n_tasks, COST_EMISSION_COLUMNS)),
        base_emissions_matrix=np.zeros((n_tasks, COST_EMISSION_COLUMNS)),
        task_id_to_duration=dict.fromkeys(task_ids, 3.0),
        base_resource_usage_matrix=np.zeros((n_tasks, 0)),
        resource_constraints=np.array([]),
        in_degree=dict.fromkeys(task_ids, 0),
        graph={tid: [] for tid in task_ids},
        task_id_to_idx={tid: i for i, tid in enumerate(task_ids)},
        max_start_offset=max_offset,
    )


def _as_population(X: np.ndarray) -> Population:
    """把整数矩阵包装成 pymoo Population。"""
    return Population.new("X", X)


class _CollectingCallback(ProgressCallback):
    def __init__(self) -> None:
        self.result = None

    def on_progress(self, session_id, current_generation, total_generations) -> None:
        pass

    def on_complete(self, result) -> None:
        self.result = result


def _tiny_request() -> OptimizationRequest:
    return OptimizationRequest(
        session_id="discrete-test",
        tasks=[
            TaskInput(id=1, code="A", duration=3.0),
            TaskInput(id=2, code="B", duration=4.0),
        ],
        dependencies=[DependencyInput(predecessor_id=1, task_id=2, type="FS", lag=0)],
        resource_usages=[
            ResourceUsageInput(task_id=1, resource_id=10, quantity=30.0),
            ResourceUsageInput(task_id=2, resource_id=10, quantity=40.0),
        ],
        resource_costs={
            10: ResourceCostInfo(category="labor", unit_price=100.0, carbon_factor=2.0)
        },
        resource_constraints={10: 40.0},
        personnel_living_carbon_factor=0.5,
        max_offset=5,
        nsga2_config=NSGA2Config(pop_size=12, n_generations=8, seed=1),
    )


def test_problem_bounds_are_integer_domains():
    """模式上界是 3（0-3 四个取值），偏移上界是 max_offset，类型字段为 int。"""
    problem = _problem(n_tasks=2, max_offset=60)

    xu = cast(np.ndarray, problem.xu)
    assert list(xu[:2]) == [3.0, 3.0]
    assert list(xu[2:]) == [60.0, 60.0]
    assert problem.vtype is int


@pytest.mark.parametrize(
    ("base", "accelerated", "expected"),
    [
        (3.0, True, 2.0),  # 2.4 四舍五入
        (2.0, True, 2.0),  # 1.6 与名义工期相同，加速不缩短工期
        (10.0, True, 8.0),  # 8.0 精确
        (2.5, True, 2.0),  # 2.0 精确
        (0.5, True, 0.5),  # 0.4 不足 1 天，不超过名义工期
        (3.0, False, 3.0),  # 非加速模式不变
        (0.5, False, 0.5),
    ],
)
def test_adjusted_duration_rounds_to_whole_days(base, accelerated, expected):
    assert adjusted_duration(base, accelerated, 0.8) == expected


def test_adjusted_durations_vectorized_matches_scalar():
    """向量化口径与单任务口径逐项一致。"""
    bases = np.array([0.5, 1.0, 2.0, 2.5, 3.0, 10.0])
    modes = np.array([1, 3, 1, 3, 1, 0])

    vectorized = get_adjusted_durations_vectorized(bases, modes, 0.8)
    scalar = [
        adjusted_duration(float(b), bool(m % 2), 0.8)
        for b, m in zip(bases, modes, strict=True)
    ]

    assert np.allclose(vectorized, scalar)


def test_integer_sampling_covers_domain_including_upper_bound():
    """整数采样覆盖 0-3 与 0-max_offset（含上界），且 dtype 为整数。"""
    problem = _problem(n_tasks=2, max_offset=60)
    pop = IntegerRandomSampling()(problem, 4000)
    X = pop.get("X")

    assert np.issubdtype(X.dtype, np.integer)
    assert X[:, :2].min() == 0 and X[:, :2].max() == 3
    assert X[:, 2:].min() == 0 and X[:, 2:].max() == 60
    assert (X[:, :2] <= 3).all() and (X[:, 2:] <= 60).all()


def test_integer_mutation_changes_values_within_bounds():
    """整数变异触发后一定改变取值，且边界起点（0、上界）不会越界。"""
    problem = _problem(n_tasks=2, max_offset=60)
    op = IntegerMutation(n_tasks=2, max_offset=60)

    for mode_value, offset_value in ((0, 0), (3, 0), (0, 60)):
        X = np.zeros((2000, problem.n_var), dtype=int)
        X[:, :2] = mode_value
        X[:, 2:] = offset_value
        Y = op(problem, _as_population(X)).get("X")

        assert np.issubdtype(Y.dtype, np.integer)
        assert (Y[:, :2] >= 0).all() and (Y[:, :2] <= 3).all()
        assert (Y[:, 2:] >= 0).all() and (Y[:, 2:] <= 60).all()

    # 逐变量触发概率为 min(0.5, 1/n_var)；n_var=4 时为 0.25
    X = np.zeros((4000, problem.n_var), dtype=int)
    Y = op(problem, _as_population(X)).get("X")
    changed = (Y != X).mean()
    assert 0.20 < changed < 0.30

    # 模式位改变时取到另一个模式值，偏移位改变时步长至少 1 天
    mode_changed = Y[:, :2] != X[:, :2]
    offset_changed = Y[:, 2:] != X[:, 2:]
    assert mode_changed.any() and offset_changed.any()
    assert (Y[:, :2][mode_changed] != 0).all()
    assert (np.abs(Y[:, 2:] - X[:, 2:])[offset_changed] >= 1).all()


def test_run_optimization_returns_integer_solutions():
    """端到端：优化结果中的模式、偏移、开始时间与工期都是整数。"""
    request = _tiny_request()
    callback = _CollectingCallback()

    run_optimization(request, callback)

    assert callback.result is not None
    assert callback.result.status == "completed"
    assert callback.result.solutions
    for solution in callback.result.solutions:
        assert all(mode in (0, 1, 2, 3) for mode in solution.modes)
        assert all(0 <= offset <= request.max_offset for offset in solution.offsets)
        assert all(float(start).is_integer() for start in solution.starts)
        assert float(solution.duration).is_integer()
