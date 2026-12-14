"""计划进度（计划工序）管理 API

功能与实际进度（``/task``）完全一致，独立读写 plan_task 系列表。
"""

from typing import TYPE_CHECKING, Annotated, Iterable, cast

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.exc import IntegrityError
from sqlmodel import Field, SQLModel, col, func, select
from sqlmodel.ext.asyncio.session import AsyncSession
from sqlmodel.sql.expression import SelectOfScalar

from src.dependencies.plan_task import (
    PlanTaskTagService,
    get_plan_task,
    get_plan_task_assembler,
    get_plan_task_dependency_service,
    get_plan_task_scheduler_service,
    get_plan_task_tag_service,
)
from src.dependencies.public.pagination import PagiCallable, get_pagination
from src.dependencies.public.project import CurrentProject
from src.dependencies.public.session import get_db_session
from src.models.block import Block
from src.models.building import Building
from src.models.plan_task import PlanTask, PlanTaskBlock, PlanTaskDependency, PlanTaskTag
from src.models.tag import Tag
from src.schemas.public.pagination import ListResp
from src.schemas.tag import TagResp, TaskTagAssignReq
from src.schemas.task import (
    AddPredecessorRequest,
    DependencyType,
    ErrorDetailResp,
    ScheduleStats,
    TaskCreate,
    TaskDependencyInfo,
    TaskDependencyUpdate,
    TaskResp,
    TaskSummary,
    TaskUpdate,
    TaskWithTagsResp,
    ValidationErrorResp,
)
from src.services.tag_assign import TagNotInProjectError, ensure_tag_in_project
from src.services.task_assembler import TaskAssembler
from src.services.task_dependency import TaskDependencyService
from src.services.task_scheduler import calculate_critical_path
from src.utils.db_errors import is_unique_violation
from src.utils.query import project_count_filter, project_filter

router = APIRouter(
    prefix="/projects/{project_id}/plan-task",
    tags=["plan-task"],
)


class NotFoundResp(SQLModel):
    """404 错误响应 Schema"""

    detail: str = Field(description="错误详情")


class ConflictResp(ErrorDetailResp):
    """409 冲突错误响应 Schema"""


class UnprocessableResp(ErrorDetailResp):
    """422 业务逻辑验证错误响应 Schema（非 FastAPI 默认验证错误）"""


async def _ensure_scope_refs_in_project(
    session: AsyncSession,
    project_id: int,
    block_ids: list[int] | None,
    building_id: int | None,
) -> list[int]:
    """校验计划工序关联的区块/楼栋存在且属于当前项目，否则 404。"""
    deduped_blocks = list(dict.fromkeys(block_ids or []))
    if deduped_blocks:
        stmt = project_filter(
            select(Block.id).where(col(Block.id).in_(deduped_blocks)),
            Block,
            project_id,
        )
        found = set((await session.exec(stmt)).all())
        missing = set(deduped_blocks) - found
        if missing:
            raise HTTPException(
                status_code=404,
                detail=f"区块 ID {sorted(missing)} 不存在或不属于当前项目",
            )
    if building_id is not None:
        stmt = project_filter(
            select(Building).where(col(Building.id) == building_id),
            Building,
            project_id,
        )
        if (await session.exec(stmt)).first() is None:
            raise HTTPException(
                status_code=404,
                detail=f"楼栋 ID {building_id} 不存在或不属于当前项目",
            )
    return deduped_blocks


async def _get_block_ids_map(
    session: AsyncSession, task_ids: list[int], project_id: int
) -> dict[int, list[int]]:
    """批量查询计划工序关联的区块 ID（避免 N+1）。"""
    if not task_ids:
        return {}
    rows = (
        await session.exec(
            select(PlanTaskBlock.task_id, PlanTaskBlock.block_id)
            .where(
                PlanTaskBlock.project_id == project_id,
                col(PlanTaskBlock.task_id).in_(task_ids),
            )
            .order_by(col(PlanTaskBlock.block_id).asc())
        )
    ).all()
    out: dict[int, list[int]] = {}
    for task_id, block_id in rows:
        out.setdefault(task_id, []).append(block_id)
    return out


async def _replace_task_blocks(
    session: AsyncSession, task_id: int, project_id: int, block_ids: list[int]
) -> None:
    """整体替换计划工序的区块关联。"""
    existing = (
        await session.exec(
            select(PlanTaskBlock).where(
                PlanTaskBlock.project_id == project_id,
                PlanTaskBlock.task_id == task_id,
            )
        )
    ).all()
    for row in existing:
        await session.delete(row)
    for bid in block_ids:
        session.add(PlanTaskBlock(project_id=project_id, task_id=task_id, block_id=bid))


async def _get_plan_task_or_404(
    session: AsyncSession, project_id: int, task_id: int
) -> PlanTask:
    stmt = project_filter(
        select(PlanTask).where(PlanTask.id == task_id),
        PlanTask,
        project_id,
    )
    task = (await session.exec(stmt)).first()
    if task is None:
        raise HTTPException(
            status_code=404, detail=f"ID 为 {task_id} 的计划任务不存在"
        )
    return task


# =============================================================================
# 统计端点
# =============================================================================


@router.get(
    path="/stats",
    response_model=ScheduleStats,
    summary="获取计划进度统计",
    description="获取项目计划进度的整体统计信息，包括总任务数、总工期、关键路径工期",
)
async def get_plan_schedule_stats(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    project: CurrentProject,
) -> ScheduleStats:
    stmt_tasks = project_filter(select(PlanTask), PlanTask, project.id)
    tasks = (await session.exec(stmt_tasks)).all()

    stmt_deps = project_filter(
        select(PlanTaskDependency), PlanTaskDependency, project.id
    )
    deps = (await session.exec(stmt_deps)).all()

    cp_result = calculate_critical_path(tasks, deps)
    return ScheduleStats(
        total_tasks=len(tasks),
        total_duration=sum(t.duration for t in tasks),
        critical_duration=cp_result["critical_duration"],
    )


# =============================================================================
# 计划任务 CRUD
# =============================================================================


@router.get(
    path="",
    status_code=200,
    response_model=ListResp[TaskWithTagsResp],
    summary="计划任务列表",
    description="列出计划任务条目，支持分页、按名称查找，可按需携带直接标签",
)
async def list_plan_tasks(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    project: CurrentProject,
    paginate: Annotated[PagiCallable, Depends(get_pagination)],
    scheduler: Annotated[TaskSchedulerService, Depends(get_plan_task_scheduler_service)],
    assembler: Annotated[TaskAssembler, Depends(get_plan_task_assembler)],
    dep_service: Annotated[
        TaskDependencyService, Depends(get_plan_task_dependency_service)
    ],
    name: Annotated[str | None, Query()] = None,
    block_id: Annotated[int | None, Query()] = None,
    building_id: Annotated[int | None, Query()] = None,
    include_tags: Annotated[bool, Query()] = False,
):
    stmt = select(PlanTask)
    stmt_count: SelectOfScalar[int] = select(func.count()).select_from(PlanTask)

    def filter[T](s: SelectOfScalar[T]) -> SelectOfScalar[T]:
        if name is not None:
            s = s.filter(col(PlanTask.name).contains(name))
        if block_id is not None:
            s = s.filter(
                col(PlanTask.id).in_(
                    select(PlanTaskBlock.task_id).where(
                        PlanTaskBlock.project_id == project.id,
                        PlanTaskBlock.block_id == block_id,
                    )
                )
            )
        if building_id is not None:
            s = s.filter(col(PlanTask.building_id) == building_id)
        return s

    stmt = filter(stmt)
    stmt_count = filter(stmt_count)
    stmt = project_filter(stmt, PlanTask, project.id)
    stmt_count = project_count_filter(stmt_count, PlanTask, project.id)

    stmt = stmt.order_by(col(PlanTask.sort_order).asc(), col(PlanTask.id).asc())
    stmt = paginate(stmt)

    items = (await session.exec(stmt)).all()
    count = (await session.exec(stmt_count)).one()

    critical_ids = await scheduler.get_critical_task_ids(session, project.id)

    task_ids = [t.id for t in items if t.id is not None]
    predecessors_map = await dep_service.get_predecessors_map(
        session, task_ids, project.id
    )
    block_ids_map = await _get_block_ids_map(session, task_ids, project.id)

    task_resps = [
        assembler.build_task_response(
            t,
            t.id in critical_ids,
            predecessors_map.get(t.id, []),
            block_ids_map.get(t.id, []),
        )
        for t in items
    ]

    if not include_tags:
        return ListResp[TaskWithTagsResp](
            items=[TaskWithTagsResp.model_validate(item) for item in task_resps],
            total=count,
        )

    tags_by_task: dict[int, list[TagResp]] = {}
    if task_ids:
        tag_rows = (
            await session.exec(
                select(Tag, PlanTaskTag.task_id)
                .join(PlanTaskTag, col(PlanTaskTag.tag_id) == col(Tag.id))
                .where(
                    PlanTaskTag.project_id == project.id,
                    col(PlanTaskTag.task_id).in_(task_ids),
                )
                .order_by(col(Tag.id).asc())
            )
        ).all()
        for tag, task_id in tag_rows:
            if task_id is not None:
                tags_by_task.setdefault(task_id, []).append(
                    TagResp.model_validate(tag)
                )

    return ListResp[TaskWithTagsResp](
        items=[
            TaskWithTagsResp.model_validate(
                item, update={"tags": tags_by_task.get(item.get("id") or -1, [])}
            )
            for item in task_resps
        ],
        total=count,
    )


@router.get(
    path="/{id}",
    responses={
        404: {"model": NotFoundResp, "description": "计划任务不存在"},
    },
    response_model=TaskResp,
    status_code=200,
    summary="获取单个计划任务",
)
async def get_plan_task_endpoint(
    task: Annotated[PlanTask, Depends(get_plan_task)],
    project: CurrentProject,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    assembler: Annotated[TaskAssembler, Depends(get_plan_task_assembler)],
    dep_service: Annotated[
        TaskDependencyService, Depends(get_plan_task_dependency_service)
    ],
):
    predecessors_map = await dep_service.get_predecessors_map(
        session, [cast(int, task.id)], project.id
    )
    predecessors = predecessors_map.get(task.id, [])
    block_ids_map = await _get_block_ids_map(session, [cast(int, task.id)], project.id)

    return assembler.build_task_response(
        task, None, predecessors, block_ids_map.get(cast(int, task.id), [])
    )


@router.post(
    path="",
    response_model=TaskResp,
    status_code=201,
    responses={
        404: {"model": NotFoundResp, "description": "前置任务不存在"},
        409: {"model": ConflictResp, "description": "任务编码重复或数据完整性错误"},
    },
    summary="创建计划任务",
    description="创建新计划任务，可指定前置任务ID列表建立依赖关系",
)
async def create_plan_task(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    project: CurrentProject,
    assembler: Annotated[TaskAssembler, Depends(get_plan_task_assembler)],
    dep_service: Annotated[
        TaskDependencyService, Depends(get_plan_task_dependency_service)
    ],
    task: TaskCreate,
):
    predecessor_ids = task.predecessor_ids

    block_ids = await _ensure_scope_refs_in_project(
        session, project.id, task.block_ids, task.building_id
    )

    task_data = task.model_dump(exclude={"predecessor_ids", "block_ids"})
    task_data["project_id"] = project.id
    db_task = PlanTask.model_validate(task_data)

    session.add(db_task)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(
            status_code=409,
            detail=f"任务编码 '{task.code}' 在当前项目计划进度内已被占用",
        ) from None
    await session.refresh(db_task)

    if TYPE_CHECKING:
        assert db_task.id

    if block_ids:
        await _replace_task_blocks(session, db_task.id, project.id, block_ids)
        await session.commit()

    if predecessor_ids:
        stmt_preds = project_filter(
            select(PlanTask).where(col(PlanTask.id).in_(predecessor_ids)),
            PlanTask,
            project.id,
        )
        pred_map = {t.id: t for t in (await session.exec(stmt_preds)).all()}
        missing = set(predecessor_ids).difference(pred_map)
        if missing:
            raise HTTPException(
                status_code=404,
                detail=f"前置任务 ID {missing} 不存在或不属于当前项目",
            )
        for pred_id in predecessor_ids:
            session.add(
                PlanTaskDependency(
                    task_id=db_task.id, predecessor_id=pred_id, project_id=project.id
                )
            )
        await session.commit()
        await session.refresh(db_task)

    predecessors_map = await dep_service.get_predecessors_map(
        session, [db_task.id], project.id
    )
    predecessors = predecessors_map.get(db_task.id, [])

    return assembler.build_task_response(
        db_task, None, predecessors, block_ids
    )


@router.put(
    path="/{id}",
    response_model=TaskResp,
    responses={
        404: {"model": NotFoundResp, "description": "计划任务不存在"},
        409: {"model": ConflictResp, "description": "任务编码重复"},
    },
    status_code=200,
    summary="更新计划任务",
    description="部分更新计划任务信息",
)
async def update_plan_task(
    task: Annotated[PlanTask, Depends(get_plan_task)],
    project: CurrentProject,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    assembler: Annotated[TaskAssembler, Depends(get_plan_task_assembler)],
    task_update: TaskUpdate,
):
    update_data = task_update.model_dump(exclude_unset=True)
    raw_block_ids = update_data.pop("block_ids", None)
    new_block_ids: list[int] | None = None
    if "block_ids" in task_update.model_fields_set:
        new_block_ids = await _ensure_scope_refs_in_project(
            session,
            project.id,
            raw_block_ids or [],
            None,
        )
    if "building_id" in update_data:
        await _ensure_scope_refs_in_project(
            session,
            project.id,
            None,
            update_data.get("building_id"),
        )

    task.sqlmodel_update(update_data)
    if new_block_ids is not None:
        await _replace_task_blocks(
            session, cast(int, task.id), project.id, new_block_ids
        )
    session.add(task)
    try:
        await session.commit()
    except IntegrityError as e:
        await session.rollback()
        if is_unique_violation(e):
            new_code = task_update.code if task_update.code is not None else task.code
            raise HTTPException(
                status_code=409,
                detail=f"任务编码 '{new_code}' 在当前项目计划进度内已被占用",
            ) from e
        raise
    await session.refresh(task)

    block_ids_map = await _get_block_ids_map(session, [cast(int, task.id)], project.id)
    return assembler.build_task_response(
        task, None, block_ids=block_ids_map.get(cast(int, task.id), [])
    )


@router.delete(
    path="/{id}",
    status_code=204,
    responses={
        404: {"model": NotFoundResp, "description": "计划任务不存在"},
        409: {"model": ConflictResp, "description": "任务被其他任务依赖，无法删除"},
    },
    summary="删除计划任务",
    description="删除计划任务，如果被其他任务依赖则返回409冲突",
)
async def delete_plan_task(
    task: Annotated[PlanTask, Depends(get_plan_task)],
    project: CurrentProject,
    session: Annotated[AsyncSession, Depends(get_db_session)],
):
    stmt = project_filter(
        select(PlanTaskDependency).where(PlanTaskDependency.predecessor_id == task.id),
        PlanTaskDependency,
        project.id,
    )
    deps = (await session.exec(stmt)).all()
    if deps:
        dependent_task_ids = [d.task_id for d in deps]
        raise HTTPException(
            status_code=409,
            detail=f"任务被其他任务依赖，无法删除。依赖任务ID: {dependent_task_ids}",
        )

    try:
        await session.delete(task)
        await session.commit()
    except IntegrityError as e:
        raise HTTPException(status_code=409, detail="删除任务时发生完整性错误") from e


# =============================================================================
# 前置依赖关系管理
# =============================================================================


@router.get(
    path="/{id}/predecessors",
    response_model=list[TaskDependencyInfo],
    responses={
        404: {"model": NotFoundResp, "description": "计划任务不存在"},
    },
    summary="获取计划任务的前置依赖列表",
)
async def get_plan_task_predecessors(
    task: Annotated[PlanTask, Depends(get_plan_task)],
    project: CurrentProject,
    session: Annotated[AsyncSession, Depends(get_db_session)],
):
    stmt = (
        select(PlanTaskDependency, PlanTask)
        .join(PlanTask, col(PlanTaskDependency.predecessor_id) == col(PlanTask.id))
        .where(PlanTaskDependency.task_id == task.id)
        .where(col(PlanTaskDependency.project_id) == project.id)
    )
    results = (await session.exec(stmt)).all()

    return [
        TaskDependencyInfo(
            id=pred_task.id,  # type: ignore
            code=pred_task.code,
            name=pred_task.name,
            type=dep.type,
            lag=dep.lag,
        )
        for dep, pred_task in results
    ]


@router.post(
    path="/{id}/predecessors",
    response_model=TaskDependencyInfo,
    status_code=201,
    responses={
        404: {"model": NotFoundResp, "description": "计划任务或前置任务不存在"},
        409: {"model": ConflictResp, "description": "前置依赖已存在"},
        422: {
            "model": UnprocessableResp | ValidationErrorResp,
            "description": "自引用或循环依赖验证失败",
        },
    },
    summary="添加计划任务前置依赖",
)
async def add_plan_task_predecessor(
    id: int,
    request: AddPredecessorRequest,
    project: CurrentProject,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    dep_service: Annotated[
        TaskDependencyService, Depends(get_plan_task_dependency_service)
    ],
):
    stmt_current = select(1).where(
        col(PlanTask.id) == id, col(PlanTask.project_id) == project.id
    )
    if (await session.exec(stmt_current)).first() is None:
        raise HTTPException(
            status_code=404, detail=f"ID 为 {id} 的计划任务不存在或不属于当前项目"
        )

    stmt_pred = select(PlanTask).where(
        col(PlanTask.id) == request.predecessor_id,
        col(PlanTask.project_id) == project.id,
    )
    predecessor = (await session.exec(stmt_pred)).first()
    if predecessor is None:
        raise HTTPException(
            status_code=404,
            detail=f"前置任务 ID {request.predecessor_id} 不存在或不属于当前项目",
        )

    if id == request.predecessor_id:
        raise HTTPException(status_code=422, detail="不能将任务自身设为前置任务")

    existing_stmt = select(1).where(
        PlanTaskDependency.task_id == id,
        PlanTaskDependency.predecessor_id == request.predecessor_id,
        col(PlanTaskDependency.project_id) == project.id,
    )
    if (await session.exec(existing_stmt)).first() is not None:
        raise HTTPException(
            status_code=409,
            detail=f"前置依赖已存在（任务 {id} 已依赖任务 {request.predecessor_id}）",
        )

    would_cycle, cycle_path = await dep_service.would_create_cycle(
        session, id, request.predecessor_id, project.id
    )
    if would_cycle:
        if cycle_path:
            stmt_tasks = select(PlanTask).where(col(PlanTask.id).in_(cycle_path))
            tasks_result = (await session.exec(stmt_tasks)).all()
            task_map = {t.id: t for t in tasks_result}
            path_info = []
            for task_id in cycle_path:
                if task_id in task_map:
                    t = task_map[task_id]
                    path_info.append(f"{t.code}(ID:{t.id})")
                else:
                    path_info.append(f"ID:{task_id}")
            path_str = " -> ".join(path_info) + f" -> {path_info[0]}"
            detail = f"添加此依赖会形成循环依赖: {path_str}"
        else:
            detail = "添加此依赖会形成循环依赖"
        raise HTTPException(status_code=422, detail=detail)

    dep = PlanTaskDependency(
        task_id=id,
        predecessor_id=request.predecessor_id,
        type=request.type or DependencyType.FS,
        lag=request.lag,
        project_id=project.id,
    )
    session.add(dep)
    await session.commit()

    return TaskDependencyInfo(
        id=request.predecessor_id,
        code=predecessor.code,
        name=predecessor.name,
        type=dep.type,
        lag=dep.lag,
    )


@router.delete(
    path="/{id}/predecessors/{predecessor_id}",
    status_code=204,
    responses={
        404: {"model": NotFoundResp, "description": "计划任务或前置依赖不存在"},
    },
    summary="删除计划任务前置依赖",
)
async def remove_plan_task_predecessor(
    predecessor_id: int,
    project: CurrentProject,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    task: Annotated[PlanTask, Depends(get_plan_task)],
):
    stmt = select(PlanTaskDependency).where(
        PlanTaskDependency.task_id == task.id,
        PlanTaskDependency.predecessor_id == predecessor_id,
        col(PlanTaskDependency.project_id) == project.id,
    )
    dep = (await session.exec(stmt)).first()

    if dep is None:
        raise HTTPException(
            status_code=404,
            detail=f"前置依赖不存在（任务 {task.id} 不依赖任务 {predecessor_id}）",
        )

    await session.delete(dep)
    await session.commit()


@router.put(
    path="/{id}/predecessors/{predecessor_id}",
    response_model=TaskDependencyInfo,
    responses={
        404: {"model": NotFoundResp, "description": "计划任务或前置依赖不存在"},
        422: {
            "model": UnprocessableResp | ValidationErrorResp,
            "description": "字段校验失败（如显式传 null）",
        },
    },
    summary="更新计划任务前置依赖",
    description="部分更新前置依赖的依赖类型或滞后天数（lag 可为负数）",
)
async def update_plan_task_predecessor(
    predecessor_id: int,
    request: TaskDependencyUpdate,
    project: CurrentProject,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    task: Annotated[PlanTask, Depends(get_plan_task)],
):
    stmt = select(PlanTaskDependency).where(
        PlanTaskDependency.task_id == task.id,
        PlanTaskDependency.predecessor_id == predecessor_id,
        col(PlanTaskDependency.project_id) == project.id,
    )
    dep = (await session.exec(stmt)).first()

    if dep is None:
        raise HTTPException(
            status_code=404,
            detail=f"前置依赖不存在（任务 {task.id} 不依赖任务 {predecessor_id}）",
        )

    dep.sqlmodel_update(request.model_dump(exclude_unset=True))
    session.add(dep)
    await session.commit()
    await session.refresh(dep)

    stmt_pred = project_filter(
        select(PlanTask).where(col(PlanTask.id) == predecessor_id),
        PlanTask,
        project.id,
    )
    predecessor = (await session.exec(stmt_pred)).first()
    if predecessor is None:
        raise HTTPException(
            status_code=404,
            detail=f"前置任务 ID {predecessor_id} 不存在或不属于当前项目",
        )

    return TaskDependencyInfo(
        id=predecessor_id,
        code=predecessor.code,
        name=predecessor.name,
        type=dep.type,
        lag=dep.lag,
    )


@router.get(
    path="/{id}/available-predecessors",
    response_model=list[TaskSummary],
    responses={
        404: {"model": NotFoundResp, "description": "计划任务不存在"},
    },
    summary="获取计划可选前置任务列表",
)
async def get_plan_available_predecessors(
    task: Annotated[PlanTask, Depends(get_plan_task)],
    project: CurrentProject,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    dep_service: Annotated[
        TaskDependencyService, Depends(get_plan_task_dependency_service)
    ],
):
    existing_stmt = (
        select(PlanTaskDependency.predecessor_id)
        .where(PlanTaskDependency.task_id == task.id)
        .where(PlanTaskDependency.project_id == project.id)
    )
    existing_ids = set((await session.exec(existing_stmt)).all())

    if TYPE_CHECKING:
        assert task.id

    cycle_ids = await dep_service.get_successor_ids(session, task.id, project.id)
    excluded_ids = existing_ids | cycle_ids | {task.id}

    available_stmt = project_filter(
        select(PlanTask).where(col(PlanTask.id).notin_(excluded_ids)),
        PlanTask,
        project.id,
    )
    available_tasks = (await session.exec(available_stmt)).all()
    if TYPE_CHECKING:
        available_tasks = cast(Iterable[TaskResp], available_tasks)

    return [
        TaskSummary(
            id=t.id,
            code=t.code,
            name=t.name,
            duration=t.duration,
        )
        for t in available_tasks
    ]


# =============================================================================
# 计划任务标签管理
# =============================================================================


@router.get(
    "/{task_id}/tags",
    response_model=list[TagResp],
    responses={404: {"model": NotFoundResp}},
    status_code=200,
    summary="获取计划任务的标签",
)
async def get_plan_task_tags(
    task_id: int,
    project: CurrentProject,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    service: Annotated[PlanTaskTagService, Depends(get_plan_task_tag_service)],
):
    await _get_plan_task_or_404(session, project.id, task_id)
    return await service.get_plan_task_tags(task_id)


@router.put(
    "/{task_id}/tags",
    response_model=list[TagResp],
    responses={
        404: {"model": NotFoundResp, "description": "计划任务不存在"},
        422: {"model": ConflictResp, "description": "标签不存在/不属于当前项目"},
    },
    status_code=200,
    summary="替换式设置计划任务的标签",
)
async def set_plan_task_tags(
    task_id: int,
    data: TaskTagAssignReq,
    project: CurrentProject,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    service: Annotated[PlanTaskTagService, Depends(get_plan_task_tag_service)],
):
    await _get_plan_task_or_404(session, project.id, task_id)
    try:
        return await service.set_plan_task_tags(task_id, data.tag_ids)
    except TagNotInProjectError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e


@router.post(
    "/{task_id}/tags/{tag_id}",
    response_model=list[TagResp],
    responses={
        404: {"model": NotFoundResp, "description": "计划任务不存在"},
        422: {"model": ConflictResp, "description": "标签不存在/不属于当前项目"},
    },
    status_code=200,
    summary="为计划任务新增标签关联（幂等）",
)
async def add_plan_task_tag(
    task_id: int,
    tag_id: int,
    project: CurrentProject,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    service: Annotated[PlanTaskTagService, Depends(get_plan_task_tag_service)],
):
    await _get_plan_task_or_404(session, project.id, task_id)
    try:
        return await service.add_plan_task_tag(task_id, tag_id)
    except TagNotInProjectError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e


@router.delete(
    "/{task_id}/tags/{tag_id}",
    responses={404: {"model": NotFoundResp, "description": "计划任务或标签不存在"}},
    status_code=204,
    summary="删除计划任务的标签关联（幂等）",
)
async def remove_plan_task_tag(
    task_id: int,
    tag_id: int,
    project: CurrentProject,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    service: Annotated[PlanTaskTagService, Depends(get_plan_task_tag_service)],
) -> None:
    await _get_plan_task_or_404(session, project.id, task_id)
    tag = await ensure_tag_in_project(session, project.id, tag_id)
    if tag is None:
        raise HTTPException(
            status_code=404, detail=f"ID 为 {tag_id} 的标签不存在或不属于当前项目"
        )
    await service.remove_plan_task_tag(task_id, tag_id)
