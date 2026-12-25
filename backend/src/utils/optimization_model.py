"""施工模式的直接成本与碳排放系数（多目标优化数学模型口径）。

总碳排放由三部分组成：

    E_total = E + E_M + E_T

其中 E 为施工过程碳排放：

    E = (μ - 2.5λ)·E_P + (E_S + E_L)·T_G/T_0 + E_R

E_P 为用电机械碳排，E_S 为施工区除用电机械以外的水电碳排，E_L 为施工区
生活水电碳排（人员生活），E_R 为可复用材料的碳排；E_M 为建材隐含碳，
E_T 为运输碳排。E_M、E_T、E_R 由工程量决定，不随施工模式变化。

四个施工模式（0 标准 / 1 加速 / 2 低碳 / 3 加速且低碳）对直接成本与上述
各项碳排的影响只在本模块实现，优化器与计划估算共用同一组函数。

直接成本系数：

加速施工假设直接成本与工期满足 ``C_D(T) = A + B/T``。以「工期缩短 r、
直接成本增加 p」为标定点，代入

    A + B/T_0 = C_0
    A + B/((1-r)·T_0) = (1+p)·C_0

解得

    B/(C_0·T_0) = p·(1-r)/r
    A/C_0 = 1 - p·(1-r)/r

即 ``C_D/C_0 = 截距 + 斜率·T_0/T``，截距与斜率由标定参数推导。默认
r = 10%、p = 5%，得到 0.55 与 0.45。低碳施工在该曲线之上叠加 λ，
默认 λ = 0.10。工期未实际缩短（四舍五入后与名义工期相同）时乘数退化为 1。

碳排放系数按成本矩阵的列序组织：

- ``material``：建材隐含碳 E_M 与可复用材料碳排 E_R，乘数 1；
- ``mechanical``：用电机械碳排 E_P，加速乘 μ（默认 1.20），低碳乘
  ``1 - 2.5λ``（λ = 0.10 时为 0.75），两种模式同时采用时取 μ - 2.5λ；
  工期未实际缩短时 μ 不生效；
- ``personnel_construction``：人员施工碳排（labor 资源自身碳因子 × 工日），
  由工作量决定，乘数 1；
- ``personnel_living``：人员生活碳排 E_L，乘 T_G/T_N；
- ``transport``：运输碳排 E_T，乘数 1；
- ``site_utilities``：施工区水电碳排 E_S，乘 T_G/T_N。

每日管理运营费为基准直接成本（标准模式下全部直接成本之和）的 0.018%，
按项目总工期计取，由优化器与计划估算共同使用。
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

# 成本矩阵列序
COLUMN_MATERIAL = 0
COLUMN_MECHANICAL = 1
COLUMN_PERSONNEL_CONSTRUCTION = 2
COLUMN_PERSONNEL_LIVING = 3
COLUMN_TRANSPORT = 4
COLUMN_SITE_UTILITIES = 5
COST_EMISSION_COLUMNS = 6

# 标定参数默认值：工期缩短 10%、直接成本增加 5%
DEFAULT_CALIBRATION_DURATION_DROP = 0.10
DEFAULT_CALIBRATION_COST_RISE = 0.05

# 低碳施工直接成本增加系数 λ 的默认值
DEFAULT_LOW_CARBON_COST_RATE = 0.10

# 加速施工机械碳排调整系数 μ 的默认值
DEFAULT_ACCEL_EMISSION_FACTOR = 1.20

# 低碳施工机械碳排折减倍数：折减 2.5λ
LOW_CARBON_EMISSION_RATIO = 2.5

# 每日管理运营费占基准直接成本的比例（0.018%/天）
DAILY_MANAGEMENT_RATE = 0.00018

# 年化管理运营费率（小数）：每日费率折算为 365 天口径，敏感性分析对外使用年化费率
DAYS_PER_YEAR = 365.0
ANNUAL_MANAGEMENT_RATE = DAILY_MANAGEMENT_RATE * DAYS_PER_YEAR


@dataclass(frozen=True)
class ModeCoefficients:
    """施工模式成本与碳排系数。

    Attributes:
        accel_cost_intercept: 加速直接成本曲线的截距（相对基准直接成本）
        accel_cost_slope: 加速直接成本曲线的斜率（乘 T_N/T_G）
        low_carbon_cost_rate: 低碳施工直接成本增加比例 λ
        accel_emission_factor: 加速施工机械碳排调整系数 μ
    """

    accel_cost_intercept: float
    accel_cost_slope: float
    low_carbon_cost_rate: float = DEFAULT_LOW_CARBON_COST_RATE
    accel_emission_factor: float = DEFAULT_ACCEL_EMISSION_FACTOR

    @classmethod
    def from_calibration(
        cls,
        duration_drop: float = DEFAULT_CALIBRATION_DURATION_DROP,
        cost_rise: float = DEFAULT_CALIBRATION_COST_RISE,
        low_carbon_cost_rate: float = DEFAULT_LOW_CARBON_COST_RATE,
        accel_emission_factor: float = DEFAULT_ACCEL_EMISSION_FACTOR,
    ) -> ModeCoefficients:
        """由标定点求加速直接成本曲线的截距与斜率。

        Args:
            duration_drop: 标定点的工期缩短比例 r，取值 (0, 1)
            cost_rise: 标定点的直接成本增加比例 p，取值 (0, 1]
            low_carbon_cost_rate: 低碳施工直接成本增加比例 λ
            accel_emission_factor: 加速施工机械碳排调整系数 μ

        Returns:
            ModeCoefficients

        Raises:
            ValueError: 标定点不能给出正截距时抛出
        """
        if not 0 < duration_drop < 1:
            raise ValueError("标定工期缩短比例需在 (0, 1) 区间")
        if cost_rise <= 0:
            raise ValueError("标定直接成本增加比例需大于 0")

        slope = cost_rise * (1.0 - duration_drop) / duration_drop
        intercept = 1.0 - slope
        if intercept <= 0:
            raise ValueError(
                "标定参数不成立：直接成本增加比例需小于 r/(1-r)，保证曲线截距为正"
            )

        return cls(
            accel_cost_intercept=intercept,
            accel_cost_slope=slope,
            low_carbon_cost_rate=low_carbon_cost_rate,
            accel_emission_factor=accel_emission_factor,
        )


DEFAULT_MODE_COEFFICIENTS = ModeCoefficients.from_calibration()


def _is_accelerated(mode: int) -> bool:
    """模式 1 与模式 3 采用加速施工。"""
    return int(mode) in (1, 3)


def _is_low_carbon(mode: int) -> bool:
    """模式 2 与模式 3 采用低碳施工。"""
    return int(mode) in (2, 3)


def mode_cost_factor(
    t_n: float,
    t_g: float,
    mode: int,
    coefficients: ModeCoefficients = DEFAULT_MODE_COEFFICIENTS,
) -> float:
    """单个工序在给定模式下的直接成本乘数。

    标准模式不加成；加速模式按 ``截距 + 斜率·T_N/T_G`` 取值，工期没有实际
    缩短时退化为 1；低碳模式在该结果上叠加 ``λ``。

    Args:
        t_n: 名义工期（天）
        t_g: 调整后工期（天）
        mode: 施工模式（0-3）
        coefficients: 模式系数

    Returns:
        直接成本乘数
    """
    factor = 1.0
    if _is_accelerated(mode) and t_n > 0 and 0 < t_g < t_n:
        factor = coefficients.accel_cost_intercept + (
            coefficients.accel_cost_slope * t_n / t_g
        )
    if _is_low_carbon(mode):
        factor += coefficients.low_carbon_cost_rate
    return factor


def mode_emission_factors(
    t_n: float,
    t_g: float,
    mode: int,
    coefficients: ModeCoefficients = DEFAULT_MODE_COEFFICIENTS,
) -> np.ndarray:
    """单个工序在给定模式下的分类碳排乘数。

    Args:
        t_n: 名义工期（天）
        t_g: 调整后工期（天）
        mode: 施工模式（0-3）
        coefficients: 模式系数

    Returns:
        长度为 6 的数组，列序与成本矩阵一致
    """
    factors = np.ones(COST_EMISSION_COLUMNS, dtype=np.float64)
    if _is_accelerated(mode) and t_g < t_n:
        factors[COLUMN_MECHANICAL] = coefficients.accel_emission_factor
    if _is_low_carbon(mode):
        factors[COLUMN_MECHANICAL] -= (
            LOW_CARBON_EMISSION_RATIO * coefficients.low_carbon_cost_rate
        )
    if t_n > 0:
        factors[COLUMN_PERSONNEL_LIVING] = t_g / t_n
        factors[COLUMN_SITE_UTILITIES] = t_g / t_n
    return factors


def get_mode_factors_vectorized(
    t_n: np.ndarray,
    t_g: np.ndarray,
    modes: np.ndarray,
    coefficients: ModeCoefficients = DEFAULT_MODE_COEFFICIENTS,
) -> tuple[np.ndarray, np.ndarray]:
    """向量化版的模式系数，供优化器逐代评估使用。

    Args:
        t_n: 名义工期数组 (n_tasks,)
        t_g: 调整后工期数组 (n_tasks,)
        modes: 模式数组 (n_tasks,)
        coefficients: 模式系数

    Returns:
        (cost_factors, emission_factors)
        - cost_factors: 每个工序的直接成本乘数 (n_tasks,)
        - emission_factors: 每个工序的分类碳排乘数 (n_tasks, 6)
    """
    accelerated = (modes % 2) == 1
    low_carbon = modes >= 2
    shrunk = accelerated & (t_g < t_n) & (t_g > 0)

    ratio = np.divide(t_n, t_g, out=np.ones_like(t_n), where=shrunk)
    cost_factors = np.where(
        shrunk,
        coefficients.accel_cost_intercept + coefficients.accel_cost_slope * ratio,
        1.0,
    ) + np.where(low_carbon, coefficients.low_carbon_cost_rate, 0.0)

    emission_factors = np.ones((len(modes), COST_EMISSION_COLUMNS), dtype=np.float64)
    emission_factors[:, COLUMN_MECHANICAL] = np.where(
        shrunk, coefficients.accel_emission_factor, 1.0
    ) - np.where(
        low_carbon,
        LOW_CARBON_EMISSION_RATIO * coefficients.low_carbon_cost_rate,
        0.0,
    )
    duration_ratio = np.divide(t_g, t_n, out=np.ones_like(t_n), where=t_n > 0)
    emission_factors[:, COLUMN_PERSONNEL_LIVING] = duration_ratio
    emission_factors[:, COLUMN_SITE_UTILITIES] = duration_ratio

    return cost_factors, emission_factors


__all__ = [
    "COLUMN_MATERIAL",
    "COLUMN_MECHANICAL",
    "COLUMN_PERSONNEL_CONSTRUCTION",
    "COLUMN_PERSONNEL_LIVING",
    "COLUMN_SITE_UTILITIES",
    "COLUMN_TRANSPORT",
    "COST_EMISSION_COLUMNS",
    "ANNUAL_MANAGEMENT_RATE",
    "DAILY_MANAGEMENT_RATE",
    "DAYS_PER_YEAR",
    "DEFAULT_ACCEL_EMISSION_FACTOR",
    "DEFAULT_CALIBRATION_COST_RISE",
    "DEFAULT_CALIBRATION_DURATION_DROP",
    "DEFAULT_LOW_CARBON_COST_RATE",
    "DEFAULT_MODE_COEFFICIENTS",
    "LOW_CARBON_EMISSION_RATIO",
    "ModeCoefficients",
    "get_mode_factors_vectorized",
    "mode_cost_factor",
    "mode_emission_factors",
]
