from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.exc import IntegrityError
from sqlmodel import SQLModel, col, func, select
from sqlmodel.ext.asyncio.session import AsyncSession
from sqlmodel.sql.expression import SelectOfScalar

from src.dependencies.public.pagination import PagiCallable, get_pagination
from src.dependencies.public.project import CurrentProject
from src.dependencies.public.session import get_db_session
from src.models.block import Block
from src.models.building import Building
from src.schemas.building import BuildingCreate, BuildingResp, BuildingUpdate
from src.schemas.public.pagination import ListResp
from src.utils.db_errors import is_unique_violation
from src.utils.query import project_count_filter, project_filter

router = APIRouter(
    prefix="/projects/{project_id}/building",
    tags=["building"],
)


class NotFoundResp(SQLModel):
    detail: str


async def _ensure_block_in_project(
    session: AsyncSession, project_id: int, block_id: int
) -> None:
    """校验区块存在且属于当前项目，否则 404。"""
    stmt = project_filter(
        select(Block).where(col(Block.id) == block_id), Block, project_id
    )
    if (await session.exec(stmt)).first() is None:
        raise HTTPException(
            status_code=404, detail=f"区块 ID {block_id} 不存在或不属于当前项目"
        )


@router.get(
    path="",
    status_code=200,
    response_model=ListResp[BuildingResp],
    summary="Building List",
    description="列出当前项目内的楼栋，支持分页、按名称查找、按所属区块筛选",
)
async def list_buildings(
    project: CurrentProject,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    paginate: Annotated[PagiCallable, Depends(get_pagination)],
    name: Annotated[str | None, Query()] = None,
    block_id: Annotated[int | None, Query()] = None,
):
    stmt = select(Building)
    stmt_count: SelectOfScalar[int] = select(func.count()).select_from(Building)

    stmt = project_filter(stmt, Building, project.id)
    stmt_count = project_count_filter(stmt_count, Building, project.id)

    if name is not None:
        stmt = stmt.filter(col(Building.name).contains(name))
        stmt_count = stmt_count.filter(col(Building.name).contains(name))
    if block_id is not None:
        stmt = stmt.filter(col(Building.block_id) == block_id)
        stmt_count = stmt_count.filter(col(Building.block_id) == block_id)

    # 稳定排序，保证分页间不漂移
    stmt = stmt.order_by(col(Building.id).asc())
    stmt = paginate(stmt)

    items = (await session.exec(stmt)).all()
    count = (await session.exec(stmt_count)).one()
    return ListResp[BuildingResp](items=items, total=count)


@router.get(
    path="/{id}",
    responses={404: {"model": NotFoundResp}},
    response_model=BuildingResp,
    status_code=200,
    summary="Get Single Building",
)
async def get_building(
    id: int,
    project: CurrentProject,
    session: Annotated[AsyncSession, Depends(get_db_session)],
):
    """获取当前项目内的楼栋（按项目范围过滤，跨项目与不存在同样返回 404）"""
    stmt = project_filter(
        select(Building).where(col(Building.id) == id), Building, project.id
    )
    building = (await session.exec(stmt)).first()
    if building is None:
        raise HTTPException(status_code=404, detail=f"ID 为 {id} 的楼栋不存在")
    return building


@router.post(
    "",
    response_model=BuildingResp,
    status_code=201,
    responses={
        404: {"model": NotFoundResp, "description": "所属区块不存在"},
        409: {"model": NotFoundResp, "description": "楼栋名称重复"},
    },
    summary="Create Building",
)
async def create_building(
    project: CurrentProject,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    building: BuildingCreate,
):
    if building.block_id is not None:
        await _ensure_block_in_project(session, project.id, building.block_id)

    db_building = Building.model_validate({
        **building.model_dump(),
        "project_id": project.id,
    })
    session.add(db_building)
    try:
        await session.commit()
    except IntegrityError as e:
        # (project_id, name) 唯一约束冲突——楼栋名称与项目内已有楼栋重名
        await session.rollback()
        if is_unique_violation(e):
            raise HTTPException(
                status_code=409,
                detail=f"楼栋名称 '{building.name}' 在当前项目内已被占用",
            ) from e
        raise
    await session.refresh(db_building)
    return db_building


@router.put(
    "/{id}",
    response_model=BuildingResp,
    responses={
        404: {"model": NotFoundResp, "description": "楼栋或所属区块不存在"},
        409: {"model": NotFoundResp, "description": "楼栋名称重复"},
    },
    status_code=200,
    summary="Update Building",
)
async def update_building(
    project: CurrentProject,
    db_building: Annotated[Building, Depends(get_building)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    building: BuildingUpdate,
):
    update_data = building.model_dump(exclude_unset=True)
    # 显式关联新区块时校验其存在且属于当前项目（null 表示解除关联，无需校验）
    if update_data.get("block_id") is not None:
        await _ensure_block_in_project(session, project.id, update_data["block_id"])

    db_building.sqlmodel_update(update_data)
    session.add(db_building)
    try:
        await session.commit()
    except IntegrityError as e:
        await session.rollback()
        if is_unique_violation(e):
            raise HTTPException(
                status_code=409,
                detail=f"楼栋名称 '{db_building.name}' 在当前项目内已被占用",
            ) from e
        raise
    await session.refresh(db_building)
    return db_building


@router.delete("/{id}", status_code=204, summary="Delete Building")
async def delete_building(
    building: Annotated[Building, Depends(get_building)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
):
    """删除楼栋（get_building 已按项目范围过滤）。

    关联的工序通过 ON DELETE SET NULL 自动解除关联，不会被删除。
    """
    try:
        await session.delete(building)
        await session.commit()
    except IntegrityError as e:
        raise HTTPException(
            status_code=409, detail="楼栋删除失败：仍被其他数据引用"
        ) from e
