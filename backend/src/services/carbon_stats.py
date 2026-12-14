"""资源用量碳排放统计服务（报表端点）。

只对 ``task_resource_usage`` 表按 ``usage_type`` 过滤后的用量做现场聚合，
**不读取计划基线（baseline）快照**——PLANNED / ACTUAL 语义各自独立：
用量 × 修正后 carbon_factor = 碳排放（含材料周转折减），
用量 × 修正后 unit_price = 成本。

SQL 只聚合 SUM(quantity)，Python 层加载 ``ResourceReuseConfig`` 与项目
水电资源指定后计算。粒度通过 ``date_trunc('day'|'week'|'month', usage_date)``
表达；PLANNED 口径业务上按"一天代指一月"录入，仅支持月粒度。
"""

import datetime as dt

from sqlalchemy import Date, cast, or_
from sqlmodel import col, func, select
from sqlmodel.ext.asyncio.session import AsyncSession

from src.models.block import Block
from src.models.building import Building
from src.models.project import Project
from src.models.resource import Resource
from src.models.resource_reuse_config import ResourceReuseConfig
from src.models.resource_usage import TaskResourceUsage, UsageType
from src.models.task import Task, TaskBlock
from src.schemas.resource import ResourceCategory
from src.schemas.resource_stats import (
    CarbonGranularity,
    CarbonScopeStat,
    CarbonScopeStatsResp,
    CarbonStatsResp,
    CarbonUsageStat,
)
from src.utils.carbon import compute_resource_emission, get_effective_unit_price

# usage 粒度 → PG date_trunc 单位（与 CarbonGranularity 一一对应）
_GRAN_UNIT = {
    CarbonGranularity.DAY: "day",
    CarbonGranularity.WEEK: "week",
    CarbonGranularity.MONTH: "month",
}


class CarbonStatsService:
    """按周期 × 资源的用量 / 成本 / 碳排放统计服务。

    stateful：构造时注入 session 与 project_id。
    只聚合 usage 表；PLANNED 仅支持 month（业务语义，见模块 docstring）。
    """

    def __init__(self, session: AsyncSession, project_id: int) -> None:
        self.session = session
        self.project_id = project_id

    async def _load_reuse_and_buckets(
        self,
    ) -> tuple[dict[int, ResourceReuseConfig], dict[int, str]]:
        """加载周转配置与项目水电指定资源映射。"""
        reuse_rows = (
            await self.session.exec(
                select(ResourceReuseConfig).where(
                    ResourceReuseConfig.project_id == self.project_id
                )
            )
        ).all()
        reuse_cfg_by_rid: dict[int, ResourceReuseConfig] = {
            rc.resource_id: rc for rc in reuse_rows
        }

        project = (
            await self.session.exec(
                select(Project).where(Project.id == self.project_id)
            )
        ).first()
        bucket_by_rid: dict[int, str] = {}
        if project is not None:
            if project.water_resource_id is not None:
                bucket_by_rid[project.water_resource_id] = "water"
            if project.electricity_resource_id is not None:
                bucket_by_rid[project.electricity_resource_id] = "electricity"
        return reuse_cfg_by_rid, bucket_by_rid

    def _scope_condition(self, block_id: int | None, building_id: int | None):
        """空间过滤条件：楼栋优先；区块含多区块关联工序 + 其下楼栋的工序。"""
        if building_id is not None:
            return col(Task.building_id) == building_id
        if block_id is not None:
            building_ids = select(Building.id).where(
                Building.block_id == block_id,
                Building.project_id == self.project_id,
            )
            block_task_ids = select(TaskBlock.task_id).where(
                TaskBlock.block_id == block_id,
                TaskBlock.project_id == self.project_id,
            )
            return or_(
                col(Task.id).in_(block_task_ids),
                col(Task.building_id).in_(building_ids),
            )
        return None

    async def get_stats(
        self,
        usage_type: UsageType,
        granularity: CarbonGranularity = CarbonGranularity.MONTH,
        start_date: dt.date | None = None,
        end_date: dt.date | None = None,
        block_id: int | None = None,
        building_id: int | None = None,
    ) -> CarbonStatsResp:
        """聚合周期用量统计。

        Args:
            usage_type: ACTUAL / PLANNED（必填，两者独立聚合、互不合并）
            granularity: day / week / month；PLANNED 仅支持 month
            start_date: 起始日期（含）
            end_date: 结束日期（不包含）
            block_id: 区块ID（含该区块直挂工序及其下楼栋的工序）
            building_id: 楼栋ID（仅该楼栋的工序，优先于 block_id）

        Returns:
            按周期升序、resource_id 升序排列的记录。

        Raises:
            ValueError: PLANNED 搭配 day/week 粒度（计划口径无日/周语义）
        """
        if usage_type == UsageType.PLANNED and granularity != CarbonGranularity.MONTH:
            raise ValueError("计划口径（PLANNED）仅支持月粒度")

        gran_unit = _GRAN_UNIT[granularity]
        reuse_cfg_by_rid, bucket_by_rid = await self._load_reuse_and_buckets()

        # SQL 只聚合 SUM(quantity)，碳排放/成本在 Python 层折算
        period_expr = cast(
            func.date_trunc(gran_unit, TaskResourceUsage.usage_date), Date
        ).label("period")

        filters = [
            TaskResourceUsage.project_id == self.project_id,
            TaskResourceUsage.usage_type == usage_type,
        ]
        if start_date is not None:
            filters.append(TaskResourceUsage.usage_date >= start_date)
        if end_date is not None:
            filters.append(TaskResourceUsage.usage_date < end_date)
        scope_cond = self._scope_condition(block_id, building_id)
        if scope_cond is not None:
            filters.append(scope_cond)

        stmt = (
            select(  # type: ignore[call-overload, ty:no-matching-overload]
                period_expr,
                col(Resource.id).label("resource_id"),
                col(Resource.name).label("resource_name"),
                col(Resource.category).label("category"),
                col(Resource.carbon_factor).label("carbon_factor"),
                col(Resource.unit_price).label("unit_price"),
                func.sum(TaskResourceUsage.quantity).label("total_quantity"),
            )
            .join(
                Resource,
                (col(Resource.id) == TaskResourceUsage.resource_id)
                & (col(Resource.project_id) == TaskResourceUsage.project_id),
            )
            .outerjoin(Task, col(Task.id) == TaskResourceUsage.task_id)
            .where(*filters)
            .group_by(
                period_expr,
                col(Resource.id),
                col(Resource.name),
                col(Resource.category),
                col(Resource.carbon_factor),
                col(Resource.unit_price),
            )
            .order_by(period_expr.asc(), col(Resource.id).asc())
        )

        rows = (await self.session.exec(stmt)).all()

        # 4. Python 层计算修正后碳排放/成本
        raw: list[
            tuple[dt.date, int, str, ResourceCategory, float, float, float, str | None]
        ] = []
        distinct_periods: set[dt.date] = set()
        distinct_resources: set[int] = set()
        for (
            period,
            rid,
            rname,
            category,
            carbon_factor,
            unit_price,
            total_qty,
        ) in rows:
            reuse_cfg = reuse_cfg_by_rid.get(rid)
            total_em = compute_resource_emission(
                float(total_qty), float(carbon_factor), reuse_cfg
            )
            total_cost = float(total_qty) * get_effective_unit_price(
                unit_price, reuse_cfg
            )
            raw.append((
                period,
                rid,
                rname,
                category,
                float(total_qty),
                total_cost,
                total_em,
                bucket_by_rid.get(rid),
            ))
            distinct_periods.add(period)
            distinct_resources.add(rid)

        # period_index：按升序排列后的周期序号，1-based
        sorted_periods = sorted(distinct_periods)
        period_to_index = {p: i + 1 for i, p in enumerate(sorted_periods)}

        items = [
            CarbonUsageStat(
                period=period,
                period_index=period_to_index[period],
                resource_id=resource_id,
                resource_name=resource_name,
                category=category,
                quantity=total_qty,
                cost=cost,
                emission=total_em,
                bucket=bucket,
            )
            for (
                period,
                resource_id,
                resource_name,
                category,
                total_qty,
                cost,
                total_em,
                bucket,
            ) in raw
        ]

        return CarbonStatsResp(
            items=items,
            total_periods=len(distinct_periods),
            total_resources=len(distinct_resources),
        )

    async def get_scope_stats(
        self,
        usage_type: UsageType,
        block_id: int | None = None,
        building_id: int | None = None,
    ) -> CarbonScopeStatsResp:
        """按空间维度（区块 / 楼栋 / 项目级未关联）× 资源聚合碳排放与成本。

        归属规则：
        - 工序关联楼栋 → building（所属区块取楼栋的 block_id，缺省回退工序首个关联区块）
        - 工序仅关联区块（可多选）→ 计入每个关联区块的 block 汇总
        - 均未关联 → unassigned（项目级）
        同时补零返回项目内全部区块/楼栋，便于前端完整渲染空间分布图。
        """
        reuse_cfg_by_rid, bucket_by_rid = await self._load_reuse_and_buckets()

        blocks = (
            await self.session.exec(
                select(Block)
                .where(Block.project_id == self.project_id)
                .order_by(col(Block.id).asc())
            )
        ).all()
        buildings = (
            await self.session.exec(
                select(Building)
                .where(Building.project_id == self.project_id)
                .order_by(col(Building.id).asc())
            )
        ).all()
        block_name_by_id = {b.id: b.name for b in blocks if b.id is not None}
        building_by_id = {b.id: b for b in buildings if b.id is not None}

        block_link_rows = (
            await self.session.exec(
                select(TaskBlock.task_id, TaskBlock.block_id)
                .where(TaskBlock.project_id == self.project_id)
                .order_by(col(TaskBlock.block_id).asc())
            )
        ).all()
        task_block_map: dict[int, list[int]] = {}
        for tid, bid in block_link_rows:
            task_block_map.setdefault(tid, []).append(bid)

        scope_cond = self._scope_condition(block_id, building_id)
        filters = [
            TaskResourceUsage.project_id == self.project_id,
            TaskResourceUsage.usage_type == usage_type,
        ]
        if scope_cond is not None:
            filters.append(scope_cond)

        stmt = (
            select(  # type: ignore[call-overload, ty:no-matching-overload]
                col(Task.id).label("task_id"),
                col(Task.building_id).label("task_building_id"),
                col(Resource.id).label("resource_id"),
                col(Resource.name).label("resource_name"),
                col(Resource.category).label("category"),
                col(Resource.carbon_factor).label("carbon_factor"),
                col(Resource.unit_price).label("unit_price"),
                func.sum(TaskResourceUsage.quantity).label("total_quantity"),
            )
            .join(
                Resource,
                (col(Resource.id) == TaskResourceUsage.resource_id)
                & (col(Resource.project_id) == TaskResourceUsage.project_id),
            )
            .outerjoin(Task, col(Task.id) == TaskResourceUsage.task_id)
            .where(*filters)
            .group_by(
                col(Task.id),
                col(Task.building_id),
                col(Resource.id),
                col(Resource.name),
                col(Resource.category),
                col(Resource.carbon_factor),
                col(Resource.unit_price),
            )
        )
        rows = (await self.session.exec(stmt)).all()

        # key = (scope_type, block_id, building_id, resource_id)
        agg: dict[tuple[str, int | None, int | None, int], list[float]] = {}
        names: dict[tuple[str, int | None, int | None], str] = {}
        resource_name_by_id: dict[int, str] = {}
        category_by_id: dict[int, ResourceCategory] = {}
        for (
            task_id,
            task_building_id,
            rid,
            resource_name,
            category,
            carbon_factor,
            unit_price,
            total_qty,
        ) in rows:
            resource_name_by_id[rid] = resource_name
            category_by_id[rid] = category
            reuse_cfg = reuse_cfg_by_rid.get(rid)
            emission = compute_resource_emission(
                float(total_qty), float(carbon_factor), reuse_cfg
            )
            cost = float(total_qty) * get_effective_unit_price(unit_price, reuse_cfg)
            linked_blocks = (
                task_block_map.get(task_id, []) if task_id is not None else []
            )

            if task_building_id is not None:
                bld = building_by_id.get(task_building_id)
                eff_block_id = (
                    bld.block_id
                    if bld is not None and bld.block_id is not None
                    else (linked_blocks[0] if linked_blocks else None)
                )
                key = ("building", eff_block_id, task_building_id, rid)
                names[("building", eff_block_id, task_building_id)] = (
                    bld.name if bld is not None else f"楼栋 #{task_building_id}"
                )
                entry = agg.setdefault(key, [0.0, 0.0])
                entry[0] += emission
                entry[1] += cost
            elif linked_blocks:
                for bid in linked_blocks:
                    key = ("block", bid, None, rid)
                    names[("block", bid, None)] = block_name_by_id.get(
                        bid, f"区块 #{bid}"
                    )
                    entry = agg.setdefault(key, [0.0, 0.0])
                    entry[0] += emission
                    entry[1] += cost
            else:
                key = ("unassigned", None, None, rid)
                names[("unassigned", None, None)] = "项目级（未关联）"
                entry = agg.setdefault(key, [0.0, 0.0])
                entry[0] += emission
                entry[1] += cost

        # 补零：保证无用量的区块/楼栋也出现在空间分布中
        for bid, bname in block_name_by_id.items():
            if block_id is not None and bid != block_id:
                continue
            names.setdefault(("block", bid, None), bname)
            agg.setdefault(("block", bid, None, 0), [0.0, 0.0])
        for bid, bld in building_by_id.items():
            if building_id is not None and bid != building_id:
                continue
            if block_id is not None and bld.block_id != block_id:
                continue
            names.setdefault(("building", bld.block_id, bid), bld.name)
            agg.setdefault(("building", bld.block_id, bid, 0), [0.0, 0.0])

        def _sort_key(
            item: tuple[tuple[str, int | None, int | None, int], list[float]],
        ):
            (stype, bid, ldid, rid), _vals = item
            order = {"block": 0, "building": 1, "unassigned": 2}.get(stype, 3)
            return (order, bid or 0, ldid or 0, rid)

        items = [
            CarbonScopeStat(
                scope_type=stype,
                block_id=bid,
                building_id=ldid,
                name=names.get((stype, bid, ldid), "项目级（未关联）"),
                resource_id=rid,
                resource_name=resource_name_by_id.get(rid, "—"),
                category=category_by_id.get(rid, ResourceCategory.others),
                bucket=bucket_by_rid.get(rid) if rid else None,
                emission=vals[0],
                cost=vals[1],
            )
            for (stype, bid, ldid, rid), vals in sorted(
                agg.items(), key=_sort_key
            )
        ]
        return CarbonScopeStatsResp(items=items)


async def get_carbon_stats_service(
    session: AsyncSession,
    project_id: int,
) -> CarbonStatsService:
    """FastAPI 依赖注入工厂。"""
    return CarbonStatsService(session, project_id)


__all__ = ["CarbonStatsService", "get_carbon_stats_service"]
