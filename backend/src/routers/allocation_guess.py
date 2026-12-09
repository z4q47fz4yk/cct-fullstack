"""分配猜测路由：强度档案（历史参考值）与日报批次的自动分配。"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel.ext.asyncio.session import AsyncSession

from src.dependencies.public.project import CurrentProject
from src.dependencies.public.session import get_db_session
from src.schemas.allocation_guess import (
    AllocationGuessResp,
    AllocationProfileRebuildResp,
    AllocationProfileResp,
)
from src.services.allocation_guess import AllocationGuessService, BatchNotFoundError

router = APIRouter(
    prefix="/projects/{project_id}/allocation-guess",
    tags=["allocation-guess"],
)


def get_guess_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    project: CurrentProject,
) -> AllocationGuessService:
    """分配猜测服务依赖注入。"""
    return AllocationGuessService(session, project.id)


@router.get(
    "/profile",
    response_model=AllocationProfileResp,
    responses={404: {"description": "尚无强度档案"}},
    summary="读取当前历史参考值（强度档案）",
    description=(
        "返回最新一次“重建历史参考值”的强度矩阵与诊断信息。"
        "项目尚未重建过时返回 404，此时日报猜测会使用均匀参考值。"
    ),
)
async def get_allocation_profile_endpoint(
    service: Annotated[AllocationGuessService, Depends(get_guess_service)],
) -> AllocationProfileResp:
    """读取最新强度档案。"""
    profile = await service.get_profile()
    if profile is None:
        raise HTTPException(
            status_code=404,
            detail="项目尚无强度档案，请先重建历史参考值",
        )
    return profile


@router.post(
    "/profile/rebuild",
    response_model=AllocationProfileRebuildResp,
    status_code=201,
    summary="重建历史参考值",
    description=(
        "用项目全部进度与用量历史重新估计工序强度并写入新档案："
        "数据不足时得到均匀参考值（总量/总增量），"
        "方程数满足下限后用区间回归估计。"
        "此后日报批次的猜测将使用新档案。"
    ),
)
async def rebuild_allocation_profile_endpoint(
    service: Annotated[AllocationGuessService, Depends(get_guess_service)],
) -> AllocationProfileRebuildResp:
    """重建强度档案。"""
    profile = await service.rebuild_profile()
    return AllocationProfileRebuildResp(profile=profile)


@router.post(
    "/batches/{batch_id}/guess",
    response_model=AllocationGuessResp,
    responses={
        404: {"description": "批次不存在"},
        422: {"description": "项目无工序或批次未确认映射"},
    },
    summary="生成日报批次的猜测分配",
    description=(
        "读取最新强度档案（无档案时即时估计），按归属比例把批次内"
        "每条确认资源总量分摊到工序，返回与 allocate 请求同构的条目"
        "（source=MODEL），前端回填后走现有 allocate → submit 流程。"
    ),
)
async def guess_batch_allocation_endpoint(
    batch_id: uuid.UUID,
    service: Annotated[AllocationGuessService, Depends(get_guess_service)],
) -> AllocationGuessResp:
    """生成批次的猜测分配。"""
    try:
        return await service.guess_batch(batch_id)
    except BatchNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
