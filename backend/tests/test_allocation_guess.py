"""分配猜测功能测试。

覆盖：
- 均匀参考值冷启动（无档案时即时估计）
- 区间回归从合成数据恢复真实强度
- 重建历史参考值 → 猜测批次走档案
- 猜测条目守恒（按资源加总等于确认量）、来源标记 MODEL
- allocate 提交后 source 落库（人工 MANUAL / 猜测 MODEL）
"""

# pyright: reportCallIssue=false

import datetime as dt

import pytest_asyncio
from httpx2 import AsyncClient
from sqlmodel.ext.asyncio.session import AsyncSession

from src.models.progress import TaskProgress
from src.models.project import Project
from src.models.resource import Resource
from src.models.task import Task


@pytest_asyncio.fixture
async def project(db_session: AsyncSession) -> Project:
    p = Project(name="Guess Project", is_active=True)
    db_session.add(p)
    await db_session.commit()
    await db_session.refresh(p)
    return p


@pytest_asyncio.fixture
async def tasks(db_session: AsyncSession, project: Project) -> dict[str, Task]:
    pid = project.id
    assert pid is not None
    rows = {
        "A": Task(project_id=pid, code="G-A", name="工序A", duration=10.0),
        "B": Task(project_id=pid, code="G-B", name="工序B", duration=10.0),
    }
    db_session.add_all(rows.values())
    await db_session.commit()
    for t in rows.values():
        await db_session.refresh(t)
    return rows


@pytest_asyncio.fixture
async def resource(db_session: AsyncSession, project: Project) -> Resource:
    r = Resource(
        project_id=project.id,
        name="挖掘机",
        description="测试机械",
        category="machinery",
    )
    db_session.add(r)
    await db_session.commit()
    await db_session.refresh(r)
    return r


def _add_progress(
    db_session: AsyncSession,
    pid: int,
    task_id: int,
    points: list[tuple[dt.date, float]],
) -> None:
    for d, pct in points:
        db_session.add(
            TaskProgress(project_id=pid, task_id=task_id, date=d, percent=pct)
        )


async def _make_batch(
    db_session: AsyncSession,
    pid: int,
    usage_date: dt.date,
    resource: Resource,
    quantity: int,
) -> object:
    from src.models.daily_report import ImportBatch, ImportBatchStatus
    from src.schemas.daily_report import (
        ResourceMappingResource,
        ResourceMappingRespItem,
    )

    confirmed = [
        ResourceMappingRespItem(
            resource=ResourceMappingResource(
                id=resource.id,
                name=resource.name,
                description=resource.description,
                category=resource.category,
            ),
            quantity=quantity,
            cargo=None,
        )
    ]
    batch = ImportBatch(
        project_id=pid,
        original_filename="guess-test.xlsx",
        usage_date=usage_date,
        total_rows=1,
        imported_rows=1,
        status=ImportBatchStatus.MAPPING,
        confirmed_items=[c.model_dump(mode="json") for c in confirmed],
    )
    db_session.add(batch)
    await db_session.commit()
    await db_session.refresh(batch)
    return batch


async def test_guess_uniform_cold_start(
    client: AsyncClient,
    db_session: AsyncSession,
    project: Project,
    tasks: dict[str, Task],
    resource: Resource,
):
    """冷启动：无任何历史 → 均匀参考值，当日无进度记录按未完工工序均分。"""
    pid = project.id
    assert pid is not None
    batch = await _make_batch(db_session, pid, dt.date(2026, 1, 10), resource, 10)

    resp = await client.post(
        f"/projects/{pid}/allocation-guess/batches/{batch.id}/guess"
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["strategy"] == "UNIFORM"
    assert data["profileId"] is None
    # 守恒：两工序各分得一部分，总和等于确认量 10
    assert sum(i["quantity"] for i in data["items"]) == 10
    assert all(i["source"] == "MODEL" for i in data["items"])
    # 无进度记录 → 未完工工序均分（A、B 各 5）
    by_task = {i["taskId"]: i["quantity"] for i in data["items"]}
    assert by_task == {tasks["A"].id: 5, tasks["B"].id: 5}


async def test_guess_pulse_report_uses_interval_expansion(
    client: AsyncClient,
    db_session: AsyncSession,
    project: Project,
    tasks: dict[str, Task],
    resource: Resource,
):
    """脉冲式填报：3 日合并填报落到第 3 天，区间展开使 1-3 日各获得份额。"""
    pid = project.id
    assert pid is not None
    # 工序 A 匀速施工：1/3 日报 10.0（首条），1/5 报 10.6（增量 0.6 覆盖 1/3-1/5）
    _add_progress(
        db_session,
        pid,
        tasks["A"].id,  # type: ignore[arg-type]
        [
            (dt.date(2026, 1, 3), 10.0),
            (dt.date(2026, 1, 5), 10.6),
        ],
    )
    # 工序 B 已完工（100%），当日不应分到量
    _add_progress(
        db_session,
        pid,
        tasks["B"].id,  # type: ignore[arg-type]
        [(dt.date(2026, 1, 1), 100.0)],
    )
    await db_session.commit()
    # 猜测 1 月 4 日（脉冲覆盖的中间日，无 A 的当日记录）
    batch = await _make_batch(db_session, pid, dt.date(2026, 1, 4), resource, 8)

    resp = await client.post(
        f"/projects/{pid}/allocation-guess/batches/{batch.id}/guess"
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    by_task = {i["taskId"]: i["quantity"] for i in data["items"]}
    # B 已完工：时间窗约束 → 不分到任何量；A 独占全部
    assert by_task == {tasks["A"].id: 8}


async def test_rebuild_then_guess_uses_profile(
    client: AsyncClient,
    db_session: AsyncSession,
    project: Project,
    tasks: dict[str, Task],
    resource: Resource,
):
    """合成数据恢复真实强度：A 强度是 B 的 3 倍 → 档案重建后猜测按强度分摊。"""

    from src.models.resource_usage import TaskResourceUsage

    pid = project.id
    assert pid is not None
    tid_a = tasks["A"].id
    tid_b = tasks["B"].id
    assert tid_a is not None and tid_b is not None

    # 窗口错开（报告的支撑结构）：A 在 1/1-1/41，B 在 1/21-2/15。
    # A 每报推进 2.5（共 8 次报），B 每报推进 1.25；首条都报 0 避免初始脉冲。
    for i in range(9):
        day = dt.date(2026, 1, 1) + dt.timedelta(days=i * 5)
        _add_progress(db_session, pid, tid_a, [(day, 2.5 * i)])
    for j in range(9):
        day = dt.date(2026, 1, 21) + dt.timedelta(days=j * 5)
        _add_progress(db_session, pid, tid_b, [(day, 1.25 * j)])
    # 用量：A 每百分点消耗 3，B 每百分点消耗 1
    for i in range(1, 9):
        day = dt.date(2026, 1, 1) + dt.timedelta(days=i * 5)
        db_session.add(
            TaskResourceUsage(
                project_id=pid,
                task_id=tid_a,
                resource_id=resource.id,  # type: ignore[arg-type]
                usage_date=day,
                quantity=3 * 2.5,
                usage_type="ACTUAL",
            )
        )
    for j in range(1, 9):
        day = dt.date(2026, 1, 21) + dt.timedelta(days=j * 5)
        db_session.add(
            TaskResourceUsage(
                project_id=pid,
                task_id=tid_b,
                resource_id=resource.id,  # type: ignore[arg-type]
                usage_date=day,
                quantity=1 * 1.25,
                usage_type="ACTUAL",
            )
        )
    await db_session.commit()

    # 重建历史参考值
    resp = await client.post(f"/projects/{pid}/allocation-guess/profile/rebuild")
    assert resp.status_code == 201, resp.text
    profile = resp.json()["profile"]
    assert profile["strategy"] == "REGRESSION", profile["diagnostics"]
    strengths = {(e["taskId"]): e["strength"] for e in profile["entries"]}
    ratio = strengths[tid_a] / strengths[tid_b]
    assert 2.5 < ratio < 3.5  # 接近真实比值 3（正则化略有收缩）

    # 档案已存在：GET 返回
    resp = await client.get(f"/projects/{pid}/allocation-guess/profile")
    assert resp.status_code == 200
    assert resp.json()["id"] == profile["id"]

    # 猜测批次：使用档案（profileId 非空），按强度比例分摊
    batch = await _make_batch(db_session, pid, dt.date(2026, 2, 10), resource, 20)
    resp = await client.post(
        f"/projects/{pid}/allocation-guess/batches/{batch.id}/guess"
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["profileId"] == profile["id"]
    by_task = {i["taskId"]: i["quantity"] for i in data["items"]}
    assert sum(by_task.values()) == 20
    # 权重比 a_A·w_A : a_B·w_B = 1.5 : 0.25 → 17:3（允许 ±2 取整偏移）
    assert abs(by_task[tid_a] - 17) <= 2
    assert abs(by_task[tid_b] - 3) <= 2


async def test_allocate_source_persisted(
    client: AsyncClient,
    db_session: AsyncSession,
    project: Project,
    tasks: dict[str, Task],
    resource: Resource,
):
    """allocate 携带 source=MODEL → submit 落库后用量来源为 MODEL。"""
    from src.models.daily_report import ImportBatch, ImportBatchStatus
    from src.schemas.daily_report import (
        ResourceMappingResource,
        ResourceMappingRespItem,
    )

    pid = project.id
    assert pid is not None
    tid_a = tasks["A"].id
    assert tid_a is not None

    confirmed = [
        ResourceMappingRespItem(
            resource=ResourceMappingResource(
                id=resource.id,
                name=resource.name,
                description=resource.description,
                category=resource.category,
            ),
            quantity=6,
            cargo=None,
        )
    ]
    batch = ImportBatch(
        project_id=pid,
        original_filename="source-test.xlsx",
        usage_date=dt.date(2026, 3, 1),
        total_rows=1,
        imported_rows=1,
        status=ImportBatchStatus.MAPPING,
        confirmed_items=[c.model_dump(mode="json") for c in confirmed],
    )
    db_session.add(batch)
    await db_session.commit()
    await db_session.refresh(batch)

    # MODEL 分配（模拟前端采纳猜测）
    body = [
        {
            "resourceName": resource.name,
            "taskId": tid_a,
            "quantity": 6,
            "source": "MODEL",
        }
    ]
    resp = await client.post(
        f"/projects/{pid}/daily-report/batches/{batch.id}/allocate", json=body
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()[0]["source"] == "MODEL"

    resp = await client.post(f"/projects/{pid}/daily-report/batches/{batch.id}/submit")
    assert resp.status_code == 200, resp.text

    from sqlmodel import select

    from src.models.resource_usage import TaskResourceUsage

    usage = (
        await db_session.exec(
            select(TaskResourceUsage).where(TaskResourceUsage.batch_id == batch.id)
        )
    ).first()
    assert usage is not None
    assert usage.source == "MODEL"

    # 手动路径（不传 source）默认 MANUAL
    batch2 = ImportBatch(
        project_id=pid,
        original_filename="source-test2.xlsx",
        usage_date=dt.date(2026, 3, 2),
        total_rows=1,
        imported_rows=1,
        status=ImportBatchStatus.MAPPING,
        confirmed_items=[c.model_dump(mode="json") for c in confirmed],
    )
    db_session.add(batch2)
    await db_session.commit()
    await db_session.refresh(batch2)
    body_manual = [{"resourceName": resource.name, "taskId": tid_a, "quantity": 6}]
    resp = await client.post(
        f"/projects/{pid}/daily-report/batches/{batch2.id}/allocate", json=body_manual
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()[0]["source"] == "MANUAL"


async def test_guess_batch_not_found_or_bad_state(
    client: AsyncClient,
    project: Project,
):
    """批次不存在 → 404。"""
    import uuid

    resp = await client.post(
        f"/projects/{project.id}/allocation-guess/batches/{uuid.uuid4()}/guess"
    )
    assert resp.status_code == 404
