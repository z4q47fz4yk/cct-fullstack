"""计划进度（计划工序）相关依赖注入函数"""

from functools import lru_cache
from typing import Annotated

from fastapi import Depends, HTTPException
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from src.dependencies.public.project import CurrentProject
from src.dependencies.public.session import get_db_session
from src.models.plan_task import PlanTask, PlanTaskDependency
from src.services.task_assembler import TaskAssembler
from src.services.task_dependency import TaskDependencyService
from src.services.task_scheduler import TaskSchedulerService
from src.services.x_tag import PlanTaskTagService
from src.utils.query import project_filter


async def get_plan_task(
    id: int,
    project: CurrentProject,
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> PlanTask:
    """获取当前项目内的计划工序，不存在或不属于当前项目则抛出 404。"""
    stmt = project_filter(
        select(PlanTask).where(col(PlanTask.id) == id), PlanTask, project.id
    )
    task = (await session.exec(stmt)).first()
    if task is None:
        raise HTTPException(status_code=404, detail=f"ID 为 {id} 的计划任务不存在")
    return task


@lru_cache
def get_plan_task_dependency_service() -> TaskDependencyService:
    """获取计划工序依赖图服务实例（复用递归 CTE 图算法）。"""
    return TaskDependencyService(
        task_model=PlanTask,
        dependency_model=PlanTaskDependency,
    )


def get_plan_task_scheduler_service(
    dep_service: Annotated[
        TaskDependencyService, Depends(get_plan_task_dependency_service)
    ],
) -> TaskSchedulerService:
    """获取计划工序调度计算服务实例。"""
    return TaskSchedulerService(
        dependency_service=dep_service,
        task_model=PlanTask,
        dependency_model=PlanTaskDependency,
    )


def get_plan_task_assembler() -> TaskAssembler:
    """获取计划工序响应组装工具实例（与实际任务共用结构）。"""
    return TaskAssembler()


def get_plan_task_tag_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    project: CurrentProject,
) -> PlanTaskTagService:
    """获取当前项目的计划工序标签赋值服务。"""
    return PlanTaskTagService(session, project.id)


__all__ = [
    "get_plan_task",
    "get_plan_task_dependency_service",
    "get_plan_task_scheduler_service",
    "get_plan_task_assembler",
    "get_plan_task_tag_service",
    "PlanTaskTagService",
]
