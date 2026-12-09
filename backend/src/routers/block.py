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
from src.schemas.block import BlockCreate, BlockResp, BlockUpdate
from src.schemas.public.pagination import ListResp
from src.utils.db_errors import is_unique_violation
from src.utils.query import project_count_filter, project_filter

router = APIRouter(
    prefix="/projects/{project_id}/block",
    tags=["block"],
)


class NotFoundResp(SQLModel):
    detail: str


@router.get(
    path="",
    status_code=200,
    response_model=ListResp[BlockResp],
    summary="Block List",
    description="列出当前项目内的区块，支持分页、按名称查找",
)
async def list_blocks(
    project: CurrentProject,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    paginate: Annotated[PagiCallable, Depends(get_pagination)],
    name: Annotated[str | None, Query()] = None,
):
    stmt = select(Block)
    stmt_count: SelectOfScalar[int] = select(func.count()).select_from(Block)

    stmt = project_filter(stmt, Block, project.id)
    stmt_count = project_count_filter(stmt_count, Block, project.id)

    if name is not None:
        stmt = stmt.filter(col(Block.name).contains(name))
        stmt_count = stmt_count.filter(col(Block.name).contains(name))

    # 稳定排序，保证分页间不漂移
    stmt = stmt.order_by(col(Block.id).asc())
    stmt = paginate(stmt)

    items = (await session.exec(stmt)).all()
    count = (await session.exec(stmt_count)).one()
    return ListResp[BlockResp](items=items, total=count)


@router.get(
    path="/{id}",
    responses={404: {"model": NotFoundResp}},
    response_model=BlockResp,
    status_code=200,
    summary="Get Single Block",
)
async def get_block(
    id: int,
    project: CurrentProject,
    session: Annotated[AsyncSession, Depends(get_db_session)],
):
    """获取当前项目内的区块（按项目范围过滤，跨项目与不存在同样返回 404）"""
    stmt = project_filter(select(Block).where(col(Block.id) == id), Block, project.id)
    block = (await session.exec(stmt)).first()
    if block is None:
        raise HTTPException(status_code=404, detail=f"ID 为 {id} 的区块不存在")
    return block


@router.post(
    "",
    response_model=BlockResp,
    status_code=201,
    responses={409: {"model": NotFoundResp, "description": "区块名称重复"}},
    summary="Create Block",
)
async def create_block(
    project: CurrentProject,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    block: BlockCreate,
):
    db_block = Block(
        name=block.name,
        description=block.description,
        code=block.code,
        manager=block.manager,
        land_area=block.land_area,
        underground_building_area=block.underground_building_area,
        aboveground_building_area=block.aboveground_building_area,
        planned_start_date=block.planned_start_date,
        planned_completion_date=block.planned_completion_date,
        aboveground_workload=block.aboveground_workload,
        underground_workload=block.underground_workload,
        project_id=project.id,
    )
    session.add(db_block)
    try:
        await session.commit()
    except IntegrityError as e:
        # (project_id, name) 唯一约束冲突——区块名称与项目内已有区块重名
        await session.rollback()
        if is_unique_violation(e):
            raise HTTPException(
                status_code=409,
                detail=f"区块名称 '{block.name}' 在当前项目内已被占用",
            ) from e
        raise
    await session.refresh(db_block)
    return db_block


@router.put(
    "/{id}",
    response_model=BlockResp,
    responses={
        404: {"model": NotFoundResp},
        409: {"model": NotFoundResp, "description": "区块名称重复"},
    },
    status_code=200,
    summary="Update Block",
)
async def update_block(
    project: CurrentProject,
    db_block: Annotated[Block, Depends(get_block)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    block: BlockUpdate,
):
    db_block.sqlmodel_update(block.model_dump(exclude_unset=True))
    session.add(db_block)
    try:
        await session.commit()
    except IntegrityError as e:
        await session.rollback()
        if is_unique_violation(e):
            raise HTTPException(
                status_code=409,
                detail=f"区块名称 '{db_block.name}' 在当前项目内已被占用",
            ) from e
        raise
    await session.refresh(db_block)
    return db_block


@router.delete("/{id}", status_code=204, summary="Delete Block")
async def delete_block(
    block: Annotated[Block, Depends(get_block)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
):
    """删除区块（get_block 已按项目范围过滤）。

    关联的楼栋与工序通过 ON DELETE SET NULL 自动解除关联，不会被删除。
    """
    try:
        await session.delete(block)
        await session.commit()
    except IntegrityError as e:
        raise HTTPException(
            status_code=409, detail="区块删除失败：仍被其他数据引用"
        ) from e
