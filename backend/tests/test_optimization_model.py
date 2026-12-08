"""施工模式成本与碳排系数、每日管理运营费的回归测试。

覆盖数学模型的标定点与退化情形：
- 加速直接成本曲线由标定点 (r, p) 推导，默认值给出 0.55 + 0.45·T_N/T_G；
- 工期没有实际缩短时加速不产生成本溢价，也不增加机械碳排；
- 低碳与加速低碳的机械碳排分别为 0.75 与 0.95；
- 施工区水电与人员生活碳排按工期比例缩放；
- 向量化系数与单任务系数一致；
- 每日管理运营费按基准直接成本的 0.018% 计入现值成本；
- 资源类别映射覆盖全部类别，others 计入施工区水电碳排。
"""

import datetime as dt

import numpy as np
import pytest
from pydantic import ValidationError

from src.schemas.optimize import RunConfig
from src.services.optimization_merger import validate_coefficient_consistency
from src.utils.nsga2_optimizer import (
    ConstructionProblem,
    calculate_present_value,
)
from src.utils.optimization_model import (
    COLUMN_MECHANICAL,
    COLUMN_PERSONNEL_LIVING,
    COLUMN_SITE_UTILITIES,
    COST_EMISSION_COLUMNS,
    DAILY_MANAGEMENT_RATE,
    ModeCoefficients,
    get_mode_factors_vectorized,
    mode_cost_factor,
    mode_emission_factors,
)


class TestCostFactor:
    """直接成本乘数。"""

    def test_accel_curve_hits_calibration_point(self):
        """工期缩短 10% → 直接成本增加 5%。"""
        assert mode_cost_factor(10.0, 9.0, 1) == pytest.approx(1.05)
        assert mode_cost_factor(10.0, 8.0, 1) == pytest.approx(1.1125)

    def test_standard_mode_has_no_premium(self):
        assert mode_cost_factor(10.0, 10.0, 0) == pytest.approx(1.0)

    def test_low_carbon_adds_ten_percent(self):
        assert mode_cost_factor(10.0, 10.0, 2) == pytest.approx(1.10)

    def test_accel_low_carbon_sums_both_effects(self):
        assert mode_cost_factor(10.0, 8.0, 3) == pytest.approx(1.2125)

    def test_accel_without_duration_reduction_has_no_premium(self):
        """四舍五入后工期不变时，加速模式不产生成本溢价。"""
        assert mode_cost_factor(2.0, 2.0, 1) == pytest.approx(1.0)
        assert mode_cost_factor(2.0, 2.0, 3) == pytest.approx(1.10)


class TestEmissionFactors:
    """分类碳排乘数。"""

    def test_standard_mode_keeps_every_category(self):
        factors = mode_emission_factors(10.0, 10.0, 0)
        assert factors == pytest.approx(np.ones(COST_EMISSION_COLUMNS))

    def test_accel_raises_mechanical_emission(self):
        factors = mode_emission_factors(10.0, 8.0, 1)
        assert factors[COLUMN_MECHANICAL] == pytest.approx(1.20)
        assert factors[COLUMN_PERSONNEL_LIVING] == pytest.approx(0.8)
        assert factors[COLUMN_SITE_UTILITIES] == pytest.approx(0.8)

    def test_low_carbon_cuts_mechanical_emission_by_quarter(self):
        factors = mode_emission_factors(10.0, 10.0, 2)
        assert factors[COLUMN_MECHANICAL] == pytest.approx(0.75)
        assert factors[COLUMN_PERSONNEL_LIVING] == pytest.approx(1.0)
        assert factors[COLUMN_SITE_UTILITIES] == pytest.approx(1.0)

    def test_accel_low_carbon_adds_effects_on_same_base(self):
        factors = mode_emission_factors(10.0, 8.0, 3)
        assert factors[COLUMN_MECHANICAL] == pytest.approx(0.95)
        assert factors[COLUMN_PERSONNEL_LIVING] == pytest.approx(0.8)
        assert factors[COLUMN_SITE_UTILITIES] == pytest.approx(0.8)

    def test_accel_without_duration_reduction_keeps_mechanical(self):
        factors = mode_emission_factors(2.0, 2.0, 1)
        assert factors[COLUMN_MECHANICAL] == pytest.approx(1.0)
        assert factors[COLUMN_SITE_UTILITIES] == pytest.approx(1.0)


def test_vectorized_factors_match_scalar():
    """逐代评估使用的向量化系数与单任务口径一致。"""
    t_n = np.array([10.0, 2.0, 5.0, 4.0, 3.0, 8.0])
    modes = np.array([0, 1, 2, 3, 1, 3])
    t_g = np.array([10.0, 2.0, 5.0, 3.0, 3.0, 8.0])

    cost, emission = get_mode_factors_vectorized(t_n, t_g, modes)

    for i in range(len(modes)):
        assert cost[i] == pytest.approx(mode_cost_factor(t_n[i], t_g[i], int(modes[i])))
        assert emission[i] == pytest.approx(
            mode_emission_factors(t_n[i], t_g[i], int(modes[i]))
        )


def _single_task_problem(base_cost: float) -> ConstructionProblem:
    """单个 10 天工序、无依赖、无资源约束的最小问题。"""
    costs = np.zeros((1, COST_EMISSION_COLUMNS))
    costs[0, 0] = base_cost
    return ConstructionProblem(
        n_tasks=1,
        task_ids=[1],
        base_costs_matrix=costs,
        base_emissions_matrix=np.zeros((1, COST_EMISSION_COLUMNS)),
        task_id_to_duration={1: 10.0},
        base_resource_usage_matrix=np.zeros((1, 0)),
        resource_constraints=np.array([]),
        in_degree={1: 0},
        graph={1: []},
        task_id_to_idx={1: 0},
        max_start_offset=30,
        anchor_date=dt.date(2026, 1, 1),
    )


def test_daily_management_cost_uses_base_direct_cost():
    problem = _single_task_problem(1000.0)
    assert problem.daily_management_cost == pytest.approx(
        DAILY_MANAGEMENT_RATE * 1000.0
    )


def test_evaluate_includes_management_cost_present_value():
    """单工序标准模式的成本 = 工序现值 + 按总工期计取的管理费现值。"""
    problem = _single_task_problem(1000.0)
    out: dict = {}
    problem._evaluate(np.array([[0, 0]]), out)

    rate = 0.05 / 12
    anchor = dt.date(2026, 1, 1)
    expected_task = calculate_present_value(0, 10, 1000.0, rate, anchor)
    expected_management = calculate_present_value(
        0,
        10,
        DAILY_MANAGEMENT_RATE * 1000.0 * 10,
        rate,
        anchor,
    )

    assert out["F"][0, 0] == pytest.approx(expected_task + expected_management)
    assert out["F"][0, 0] > expected_task


def test_category_map_covers_all_resource_categories():
    """资源类别映射不遗漏任何类别，others 计入施工区水电碳排。"""
    from src.models.resource import ResourceCategory
    from src.services.optimization_adapter import CATEGORY_MAP

    assert set(CATEGORY_MAP) == {category.value for category in ResourceCategory}
    assert CATEGORY_MAP["others"] == "site_utilities"


def test_site_utilities_scale_with_duration_material_does_not():
    """施工区水电随工期缩放，建材隐含碳与运输碳排保持不变。"""
    from src.utils.nsga2_optimizer import (
        OptimizationRequest,
        ResourceCostInfo,
        ResourceUsageInput,
        TaskInput,
        build_problem,
    )

    request = OptimizationRequest(
        session_id="emission-scope",
        tasks=[TaskInput(id=1, code="A", duration=10.0)],
        dependencies=[],
        resource_usages=[
            ResourceUsageInput(task_id=1, resource_id=1, quantity=100.0),
            ResourceUsageInput(task_id=1, resource_id=2, quantity=50.0),
            ResourceUsageInput(task_id=1, resource_id=3, quantity=30.0),
        ],
        resource_costs={
            1: ResourceCostInfo(
                category="material", unit_price=10.0, carbon_factor=2.0
            ),
            2: ResourceCostInfo(
                category="site_utilities", unit_price=0.0, carbon_factor=0.5
            ),
            3: ResourceCostInfo(
                category="transport", unit_price=1.0, carbon_factor=0.1
            ),
        },
        resource_constraints={},
        personnel_living_carbon_factor=0.0,
        accelerated_ratio=0.8,
        max_offset=0,
    )
    problem, _ = build_problem(request)

    x = np.array([[0, 0], [1, 0]])
    out: dict = {}
    problem._evaluate(x, out)

    material = 100.0 * 2.0
    site_utilities = 50.0 * 0.5
    transport = 30.0 * 0.1

    # 标准模式：三类都取基准值
    assert out["F"][0, 1] == pytest.approx(material + site_utilities + transport)
    # 加速 10 → 8 天：只有施工区水电乘 0.8
    assert out["F"][1, 1] == pytest.approx(material + site_utilities * 0.8 + transport)


class TestCalibration:
    """由标定参数推导加速直接成本曲线。"""

    def test_default_calibration_reproduces_055_045(self):
        coefficients = ModeCoefficients.from_calibration()
        assert coefficients.accel_cost_intercept == pytest.approx(0.55)
        assert coefficients.accel_cost_slope == pytest.approx(0.45)

    def test_curve_passes_through_calibration_points(self):
        coefficients = ModeCoefficients.from_calibration(
            duration_drop=0.2, cost_rise=0.1
        )
        assert coefficients.accel_cost_intercept == pytest.approx(0.6)
        assert coefficients.accel_cost_slope == pytest.approx(0.4)
        # T_G = 0.8·T_N 处乘数为 1 + p
        assert coefficients.accel_cost_intercept + (
            coefficients.accel_cost_slope / 0.8
        ) == pytest.approx(1.1)

    def test_rejects_negative_intercept(self):
        with pytest.raises(ValueError):
            ModeCoefficients.from_calibration(duration_drop=0.1, cost_rise=0.2)

    def test_run_config_rejects_invalid_calibration(self):
        with pytest.raises(ValidationError):
            RunConfig(calibration_duration_drop=0.1, calibration_cost_rise=0.2)

    def test_run_config_defaults_match_model_defaults(self):
        config = RunConfig()
        assert config.accel_emission_factor == pytest.approx(1.2)
        assert config.low_carbon_cost_rate == pytest.approx(0.1)
        assert config.calibration_duration_drop == pytest.approx(0.1)
        assert config.calibration_cost_rise == pytest.approx(0.05)


def test_custom_coefficients_change_mode_factors():
    """μ、λ 改变后成本与碳排乘数随之变化。"""
    coefficients = ModeCoefficients.from_calibration(
        low_carbon_cost_rate=0.2,
        accel_emission_factor=1.5,
    )

    assert mode_cost_factor(10.0, 10.0, 2, coefficients) == pytest.approx(1.2)

    factors = mode_emission_factors(10.0, 8.0, 3, coefficients)
    assert factors[COLUMN_MECHANICAL] == pytest.approx(1.0)  # 1.5 - 2.5×0.2
    assert factors[COLUMN_PERSONNEL_LIVING] == pytest.approx(0.8)


def test_build_problem_carries_custom_coefficients():
    from src.utils.nsga2_optimizer import (
        OptimizationRequest,
        TaskInput,
        build_problem,
    )

    coefficients = ModeCoefficients.from_calibration(accel_emission_factor=1.5)
    request = OptimizationRequest(
        session_id="coefficients",
        tasks=[TaskInput(id=1, code="A", duration=10.0)],
        dependencies=[],
        resource_usages=[],
        resource_costs={},
        resource_constraints={},
        personnel_living_carbon_factor=0.0,
        max_offset=0,
        mode_coefficients=coefficients,
    )

    problem, _ = build_problem(request)
    assert problem.mode_coefficients == coefficients


def test_coefficient_consistency_accepts_identical_runs():
    validate_coefficient_consistency({
        1: (1.2, 0.1, 0.1, 0.05),
        2: (1.2, 0.1, 0.1, 0.05),
    })


def test_coefficient_consistency_rejects_mixed_runs():
    with pytest.raises(ValueError):
        validate_coefficient_consistency({
            1: (1.2, 0.1, 0.1, 0.05),
            2: (1.5, 0.1, 0.1, 0.05),
        })
