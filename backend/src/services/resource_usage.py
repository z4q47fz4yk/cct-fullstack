"""Resource usage service layer."""
from typing import TYPE_CHECKING

from sqlmodel import col, desc, func, select
from sqlmodel.ext.asyncio.session import AsyncSession
from sqlmodel.sql.expression import SelectOfScalar

from src.models.resource import Resource, ResourceCategory
from src.models.resource_usage import ManualSubmissionBatch, TaskResourceUsage
from src.models.tag import Tag, UsageTag
from src.models.task import Task
from src.schemas.resource_usage import (
    ManualSubmissionBatchResp,
    ResourceUsageBatchCreate,
    ResourceUsageBatchItem,
    ResourceUsageFilter,
    ResourceUsageUpdate,
)
from src.schemas.tag import TagResp
from src.services.task_code import TaskCodeService
from src.utils.query import project_count_filter, project_filter

if TYPE_CHECKING:
    from sqlalchemy import ColumnElement


async def _fetch_manual_batches(
    session: AsyncSession,
    project_id: int,
    manual_batch_ids: set[int],
) -> dict[int, ManualSubmissionBatch]:
    """按 ID 批量加载 ManualSubmissionBatch，并限定项目范围。

    用于在响应序列化时补全 ``TaskResourceUsage.manual_batch`` 嵌套对象，
    避免对每条记录都执行一次额外查询。
    """
    if not manual_batch_ids:
        return {}
    stmt = project_filter(
        select(ManualSubmissionBatch).where(
            col(ManualSubmissionBatch.id).in_(manual_batch_ids)
        ),
        ManualSubmissionBatch,
        project_id,
    )
    rows = (await session.exec(stmt)).all()
    return {b.id: b for b in rows if b.id is not None}


class ResourceUsageService:
    """Service for resource usage operations."""

    def __init__(self, session: AsyncSession, project_id: int) -> None:
        self.session = session
        self.project_id = project_id

    async def batch_create(
        self, data: ResourceUsageBatchCreate
    ) -> tuple[ManualSubmissionBatch, list[TaskResourceUsage]]:
        """Batch create resource usage records with a manual submission batch.

        导入不做校验拦截：未匹配的工序/资源按名称查找或自动创建；同日重复数据直接写入。
        """
        if not data.items:
            raise ValueError("至少需要一条资源使用记录")

        batch = ManualSubmissionBatch(
            name=data.name,
            record_count=len(data.items),
            project_id=self.project_id,
        )
        self.session.add(batch)
        await self.session.flush()

        task_by_id, task_by_label = await self._load_task_lookup()
        resource_by_id, resource_by_name = await self._load_resource_lookup()

        usages: list[TaskResourceUsage] = []
        for item in data.items:
            task_id = await self._resolve_task_id(item, task_by_id, task_by_label)
            resource_id = await self._resolve_resource_id(
                item, resource_by_id, resource_by_name
            )
            usage = TaskResourceUsage(
                task_id=task_id,
                resource_id=resource_id,
                usage_date=item.usage_date,
                quantity=item.quantity,
                usage_type=item.usage_type,
                manual_batch_id=batch.id,
                project_id=self.project_id,
            )  # type: ignore
            self.session.add(usage)
            usages.append(usage)

        await self.session.commit()

        # 批量重载插入的记录，避免逐条 refresh 造成 N+1
        usages_reloaded = (
            await self.session.exec(
                project_filter(
                    select(TaskResourceUsage)
                    .where(TaskResourceUsage.manual_batch_id == batch.id)
                    .order_by(col(TaskResourceUsage.id).asc()),
                    TaskResourceUsage,
                    self.project_id,
                )
            )
        ).all()
        usages = list(usages_reloaded)
        await self.session.refresh(batch)

        return batch, usages

    async def _load_task_lookup(
        self,
    ) -> tuple[dict[int, Task], dict[str, Task]]:
        """加载项目内工序，供批量创建时按 ID / 名称 / 编码快速匹配。"""
        rows = (
            await self.session.exec(project_filter(select(Task), Task, self.project_id))
        ).all()
        by_id = {t.id: t for t in rows if t.id is not None}
        by_label: dict[str, Task] = {}
        for t in rows:
            if t.name:
                by_label.setdefault(t.name.strip(), t)
            if t.code:
                by_label.setdefault(t.code.strip().lower(), t)
        return by_id, by_label

    async def _load_resource_lookup(
        self,
    ) -> tuple[dict[int, Resource], dict[str, Resource]]:
        """加载项目内资源，供批量创建时按 ID / 名称快速匹配。"""
        rows = (
            await self.session.exec(
                project_filter(select(Resource), Resource, self.project_id)
            )
        ).all()
        by_id = {r.id: r for r in rows if r.id is not None}
        by_name = {r.name.strip(): r for r in rows}
        return by_id, by_name

    async def _resolve_task_id(
        self,
        item: ResourceUsageBatchItem,
        by_id: dict[int, Task],
        by_label: dict[str, Task],
    ) -> int:
        """解析工序 ID：优先按 ID，其次按名称/编码，未匹配则自动创建。"""
        if item.task_id is not None and item.task_id in by_id:
            return item.task_id

        label = (item.task_name or "").strip()
        if label:
            existing = by_label.get(label) or by_label.get(label.lower())
            if existing is not None and existing.id is not None:
                return existing.id

        # 未匹配到工序：自动创建（短名称优先作为编码，否则用 AUTO-N 序列编码）
        code = (
            label
            if 0 < len(label) <= 20 and label.lower() not in by_label
            else await TaskCodeService.generate_task_code(self.session)
        )
        task = Task(
            project_id=self.project_id,
            code=code,
            name=label[:100] or "未命名工序",
            duration=1.0,
            completed=0.0,
        )
        self.session.add(task)
        await self.session.flush()
        assert task.id is not None
        by_id[task.id] = task
        by_label[label or task.name] = task
        by_label[task.name] = task
        by_label[task.code.lower()] = task
        return task.id

    async def _resolve_resource_id(
        self,
        item: ResourceUsageBatchItem,
        by_id: dict[int, Resource],
        by_name: dict[str, Resource],
    ) -> int:
        """解析资源 ID：优先按 ID，其次按名称，未匹配则自动创建。"""
        if item.resource_id is not None and item.resource_id in by_id:
            return item.resource_id

        name = (item.resource_name or "").strip()
        existing = by_name.get(name) if name else None
        if existing is not None and existing.id is not None:
            return existing.id

        resource = Resource(
            project_id=self.project_id,
            name=name[:100] or "未命名资源",
            description="",
            category=ResourceCategory.material,
            unit=(item.resource_unit or "1")[:20],
            unit_price=item.resource_unit_price or 0.0,
            carbon_factor=item.resource_carbon_factor or 0.0,
        )
        self.session.add(resource)
        await self.session.flush()
        assert resource.id is not None
        by_id[resource.id] = resource
        by_name[resource.name] = resource
        return resource.id

    async def get_by_id(self, id: int) -> TaskResourceUsage | None:
        """Get resource usage by ID (scoped to project)."""
        stmt = project_filter(
            select(TaskResourceUsage).where(TaskResourceUsage.id == id),
            TaskResourceUsage,
            self.project_id,
        )
        return (await self.session.exec(stmt)).first()

    def _usage_filter_conditions(
        self, filters: ResourceUsageFilter
    ) -> list[ColumnElement[bool]]:
        """把列表筛选条件展开为 SQLModel 表达式，供列表/计数/标签查询共用。"""
        conditions: list[ColumnElement[bool]] = []
        if filters.resource_ids:
            conditions.append(
                col(TaskResourceUsage.resource_id).in_(filters.resource_ids)
            )
        if filters.task_ids:
            conditions.append(col(TaskResourceUsage.task_id).in_(filters.task_ids))
        if filters.batch_id is not None:
            conditions.append(col(TaskResourceUsage.batch_id) == filters.batch_id)
        if filters.manual_batch_id is not None:
            conditions.append(
                col(TaskResourceUsage.manual_batch_id) == filters.manual_batch_id
            )
        if filters.from_date is not None:
            conditions.append(col(TaskResourceUsage.usage_date) >= filters.from_date)
        if filters.to_date is not None:
            conditions.append(col(TaskResourceUsage.usage_date) <= filters.to_date)
        if filters.usage_type is not None:
            conditions.append(col(TaskResourceUsage.usage_type) == filters.usage_type)
        return conditions

    async def get_list(
        self, filters: ResourceUsageFilter
    ) -> tuple[list[TaskResourceUsage], int]:
        """按过滤条件返回全部资源使用记录（不分页，最新在前）与其总数。"""
        conditions = self._usage_filter_conditions(filters)
        stmt = project_filter(
            select(TaskResourceUsage).where(*conditions),
            TaskResourceUsage,
            self.project_id,
        )
        stmt_count: SelectOfScalar[int] = project_count_filter(
            select(func.count()).select_from(TaskResourceUsage).where(*conditions),
            TaskResourceUsage,
            self.project_id,
        )

        # 稳定排序：最新记录在前
        stmt = stmt.order_by(desc(TaskResourceUsage.id))

        items = (await self.session.exec(stmt)).all()
        count = (await self.session.exec(stmt_count)).one()

        return list(items), count

    async def get_usage_tags(
        self, filters: ResourceUsageFilter
    ) -> dict[int, list[TagResp]]:
        """按列表筛选条件批量预取用量直接标签，避免把 ID 列表作为绑定参数。"""
        stmt = (
            select(Tag, UsageTag.usage_id)
            .join(UsageTag, col(UsageTag.tag_id) == col(Tag.id))
            .join(
                TaskResourceUsage,
                col(UsageTag.usage_id) == col(TaskResourceUsage.id),
            )
            .where(
                col(UsageTag.project_id) == self.project_id,
                col(TaskResourceUsage.project_id) == self.project_id,
                *self._usage_filter_conditions(filters),
            )
            .order_by(col(Tag.id).asc())
        )
        rows = (await self.session.exec(stmt)).all()
        tags_by_usage: dict[int, list[TagResp]] = {}
        for tag, usage_id in rows:
            if usage_id is not None:
                tags_by_usage.setdefault(usage_id, []).append(
                    TagResp.model_validate(tag)
                )
        return tags_by_usage

    async def update(
        self, id: int, data: ResourceUsageUpdate
    ) -> TaskResourceUsage | None:
        """Update resource usage."""
        usage = await self.get_by_id(id)
        if usage is None:
            return None

        update_data = data.model_dump(exclude_unset=True)
        for key, value in update_data.items():
            setattr(usage, key, value)

        self.session.add(usage)
        await self.session.commit()
        await self.session.refresh(usage)
        return usage

    async def delete(self, id: int) -> bool:
        """Delete resource usage."""
        usage = await self.get_by_id(id)
        if usage is None:
            return False

        await self.session.delete(usage)
        await self.session.commit()
        return True

    async def build_response(self, usage: TaskResourceUsage) -> dict:
        """为单条资源使用记录构造响应增量字典（仅包含 manual_batch）。

        其余字段由 ``ResourceUsageResp.model_validate(usage)`` 从 ORM 对象直接填充。
        """
        manual_batch_resp: ManualSubmissionBatchResp | None = None
        if usage.manual_batch_id is not None:
            batches = await _fetch_manual_batches(
                self.session, self.project_id, {usage.manual_batch_id}
            )
            if usage.manual_batch_id in batches:
                manual_batch_resp = ManualSubmissionBatchResp.model_validate(
                    batches[usage.manual_batch_id]
                )
        return {"id": usage.id, "manual_batch": manual_batch_resp}

    async def build_responses(self, usages: list[TaskResourceUsage]) -> list[dict]:
        """列表场景的批量版本：单次 SELECT 加载所有去重后的 manual_batch。

        避免对每条 usage 单独查询而引入 N+1。
        """
        batch_ids = {u.manual_batch_id for u in usages if u.manual_batch_id is not None}
        batches = await _fetch_manual_batches(self.session, self.project_id, batch_ids)
        out: list[dict] = []
        for u in usages:
            mb_resp: ManualSubmissionBatchResp | None = None
            if u.manual_batch_id is not None and u.manual_batch_id in batches:
                mb_resp = ManualSubmissionBatchResp.model_validate(
                    batches[u.manual_batch_id]
                )
            out.append({"id": u.id, "manual_batch": mb_resp})
        return out


async def get_resource_usage_service(
    session: AsyncSession,
    project_id: int,
) -> ResourceUsageService:
    """Factory function for dependency injection."""
    return ResourceUsageService(session, project_id)
