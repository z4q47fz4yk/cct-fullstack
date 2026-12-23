"""决策工具看板路由。

为「决策工具」四个展示看板提供只读聚合接口：

- GET /decision/tasks            碳排放构成（工序）
- GET /decision/cost-composition 成本构成（按楼栋/工序/材料/运输）
- GET /decision/machinery        机械碳排放（电动/燃油/其他）
- GET /decision/indicators       综合指标及项目横向对比
- GET /decision/progress-compare 计划/优化/实际进度对比
- GET /decision/sensitivity      碳价/资金利率/运营管理费率敏感性
- GET /decision/monthly-compare  综合最优/计划/实际 月度碳排放、成本、进度对比
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlmodel.ext.asyncio.session import AsyncSession

from src.dependencies.public.project import CurrentProject
from src.dependencies.public.session import get_db_session
from src.schemas.decision import (
    DecisionCostCompositionResp,
    DecisionIndicatorsResp,
    DecisionMachineryResp,
    DecisionMonthlyCompareResp,
    DecisionProgressCompareResp,
    DecisionSensitivityResp,
    DecisionTaskListResp,
)
from src.services import decision as decision_service

router = APIRouter(
    prefix="/projects/{project_id}/decision",
    tags=["decision"],
)


def _validate_scope(usage_type: str | None) -> str:
    scope = (usage_type or "ALL").upper()
    if scope not in ("ACTUAL", "PLANNED", "ALL"):
        raise HTTPException(
            status_code=422,
            detail=f"不支持的用量口径：{usage_type}（可选 ACTUAL/PLANNED/ALL）",
        )
    return scope


@router.get(
    "/tasks",
    response_model=DecisionTaskListResp,
    status_code=200,
    summary="碳排放构成（工序）",
    description="按工序聚合的碳排放与成本，用于决策工具·碳排放看板。",
)
async def get_decision_tasks_endpoint(
    project: CurrentProject,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    usage_type: Annotated[
        str | None,
        Query(alias="usageType", description="用量口径：ACTUAL/PLANNED/ALL，默认 ALL"),
    ] = None,
) -> DecisionTaskListResp:
    scope = _validate_scope(usage_type)
    return await decision_service.compute_tasks(session, project.id, scope)


@router.get(
    "/cost-composition",
    response_model=DecisionCostCompositionResp,
    status_code=200,
    summary="成本构成",
    description="按楼栋、按工序、按材料、按运输四个维度的成本构成。",
)
async def get_decision_cost_composition_endpoint(
    project: CurrentProject,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    usage_type: Annotated[
        str | None,
        Query(alias="usageType", description="用量口径：ACTUAL/PLANNED/ALL，默认 ALL"),
    ] = None,
) -> DecisionCostCompositionResp:
    scope = _validate_scope(usage_type)
    return await decision_service.compute_cost_composition(session, project.id, scope)


@router.get(
    "/machinery",
    response_model=DecisionMachineryResp,
    status_code=200,
    summary="机械碳排放",
    description="按能源类型（电动机械/燃油机械/其他机械）汇总机械碳排放。",
)
async def get_decision_machinery_endpoint(
    project: CurrentProject,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    usage_type: Annotated[
        str | None,
        Query(alias="usageType", description="用量口径：ACTUAL/PLANNED/ALL，默认 ALL"),
    ] = None,
) -> DecisionMachineryResp:
    scope = _validate_scope(usage_type)
    return await decision_service.compute_machinery(session, project.id, scope)


@router.get(
    "/indicators",
    response_model=DecisionIndicatorsResp,
    status_code=200,
    summary="项目综合指标及横向对比",
    description=(
        "返回全部项目的综合指标：总碳排放量、单位建筑面积碳排放强度、"
        "单位人员碳排放强度（按人工工日）、单位成本碳排放强度。"
        "传入 runId/solutionId 时当前项目采用优化解口径。"
    ),
)
async def get_decision_indicators_endpoint(
    project: CurrentProject,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    usage_type: Annotated[
        str | None,
        Query(alias="usageType", description="用量口径：ACTUAL/PLANNED/ALL，默认 ALL"),
    ] = None,
    run_id: Annotated[
        str | None, Query(alias="runId", description="优化运行 ID（可选）")
    ] = None,
    solution_id: Annotated[
        int | None, Query(alias="solutionId", description="帕累托解 ID（可选）")
    ] = None,
) -> DecisionIndicatorsResp:
    scope = _validate_scope(usage_type)
    try:
        return await decision_service.compute_indicators(
            session, project.id, scope, run_id, solution_id
        )
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e


@router.get(
    "/progress-compare",
    response_model=DecisionProgressCompareResp,
    status_code=200,
    summary="计划/优化/实际进度对比",
    description="逐工序展示计划、优化（帕累托解）与实际进度，并返回月度累计进度曲线。",
)
async def get_decision_progress_compare_endpoint(
    project: CurrentProject,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    run_id: Annotated[
        str | None, Query(alias="runId", description="优化运行 ID（可选）")
    ] = None,
    solution_id: Annotated[
        int | None, Query(alias="solutionId", description="帕累托解 ID（可选）")
    ] = None,
) -> DecisionProgressCompareResp:
    try:
        return await decision_service.compute_progress_compare(
            session, project.id, run_id, solution_id
        )
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e


@router.get(
    "/sensitivity",
    response_model=DecisionSensitivityResp,
    status_code=200,
    summary="敏感性分析",
    description=(
        "随着参数增加（碳汇价格 / 资金利率 / 运营管理费率），"
        "按等权综合评分展示选中的多目标方案变化。"
    ),
)
async def get_decision_sensitivity_endpoint(
    project: CurrentProject,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    kind: Annotated[
        str,
        Query(
            description="参数类型：carbon_price / irr / management_rate",
        ),
    ],
    run_id: Annotated[
        str | None, Query(alias="runId", description="优化运行 ID（可选）")
    ] = None,
) -> DecisionSensitivityResp:
    if kind not in ("carbon_price", "irr", "management_rate"):
        raise HTTPException(
            status_code=422,
            detail="kind 需为 carbon_price / irr / management_rate",
        )
    try:
        return await decision_service.compute_sensitivity(
            session, project.id, kind, run_id
        )
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e


@router.get(
    "/monthly-compare",
    response_model=DecisionMonthlyCompareResp,
    status_code=200,
    summary="月度对比",
    description="综合最优成果与计划进度、实际进度下每月的碳排放、成本、进度对比。",
)
async def get_decision_monthly_compare_endpoint(
    project: CurrentProject,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    run_id: Annotated[
        str | None, Query(alias="runId", description="优化运行 ID（可选）")
    ] = None,
    solution_id: Annotated[
        int | None, Query(alias="solutionId", description="帕累托解 ID（可选）")
    ] = None,
) -> DecisionMonthlyCompareResp:
    try:
        return await decision_service.compute_monthly_compare(
            session, project.id, run_id, solution_id
        )
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
