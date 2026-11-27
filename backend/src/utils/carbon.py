"""碳排放计算共享工具。

提供资源周转折减后的碳排放因子计算，供优化器和月度报表共用。
"""

from src.models.resource_reuse_config import ResourceReuseConfig


def _reuse_share(reuse_cfg: ResourceReuseConfig) -> float:
    """返回本工程承担的摊销份额：实际周转次数 / 最大周转次数。

    可周转物品全寿命共可使用 max_reuses 次，本工程施工过程中实际周转
    reuse_count 次，本工程承担的份额为 reuse_count / max_reuses。
    """
    return max(1, reuse_cfg.reuse_count) / max(1, reuse_cfg.max_reuses)


def get_effective_carbon_factor(
    resource_cf: float,
    reuse_cfg: ResourceReuseConfig | None,
) -> float:
    """根据周转配置返回修正后的碳排放因子。

    修正公式：effective_cf = raw_cf * reuse_count / max_reuses
    （施工只消耗物品全寿命周转能力中的一份，等效因子按摊销份额折减）
    无周转配置时直接返回原始值。
    """
    if reuse_cfg is None:
        return resource_cf
    return resource_cf * _reuse_share(reuse_cfg)


def compute_resource_emission(
    quantity: float,
    resource_cf: float,
    reuse_cfg: ResourceReuseConfig | None,
) -> float:
    """单条资源用量 × 修正后碳排放因子 = 碳排放量。"""
    return quantity * get_effective_carbon_factor(resource_cf, reuse_cfg)


def get_effective_unit_price(
    unit_price: float,
    reuse_cfg: ResourceReuseConfig | None,
) -> float:
    """根据周转配置返回修正后的单价（仅 affect_cost=True 时修正）。

    修正公式与碳因子相同：effective_price = raw_price * reuse_count / max_reuses。
    """
    if reuse_cfg is None or not reuse_cfg.affect_cost:
        return unit_price
    return unit_price * _reuse_share(reuse_cfg)
