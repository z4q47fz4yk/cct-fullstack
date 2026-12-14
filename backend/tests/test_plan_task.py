# pyright: reportCallIssue=false
"""计划进度（plan-task）接口测试：独立 CRUD、依赖、标签及与实际任务隔离。"""

import pytest
from httpx2 import AsyncClient
from sqlmodel.ext.asyncio.session import AsyncSession

from src.models.plan_task import PlanTask
from src.models.tag import Tag
from src.models.task import Task

PID = 1


@pytest.mark.parametrize(
    "payload, code",
    [
        pytest.param({}, 422, id="invalid_payload_empty"),
        pytest.param({"name": "test", "duration": 5.0}, 422, id="missing_code"),
        pytest.param(
            {"name": "test", "duration": 5.0, "code": "   "}, 422, id="blank_code"
        ),
        pytest.param(
            {"name": "test", "duration": 0.3, "code": "PC-001"},
            422,
            id="duration_too_small",
        ),
        pytest.param(
            {"name": "test", "duration": 5.0, "code": "PC-001", "completed": 1.5},
            422,
            id="completed_out_of_range",
        ),
        pytest.param(
            {"name": "计划土方", "duration": 5.0, "code": "PC-001"},
            201,
            id="minimal",
        ),
        pytest.param(
            {
                "name": "计划钢筋",
                "duration": 3.0,
                "code": "PC-002",
                "predecessor_ids": [1],
                "sort_order": 2,
            },
            201,
            id="with_predecessor",
        ),
        pytest.param(
            {"name": "计划编码重复", "duration": 2.0, "code": "PC-001"},
            409,
            id="duplicate_code_in_plan",
        ),
    ],
)
async def test_create_plan_task(client: AsyncClient, payload: dict, code: int):
    resp = await client.post(f"/projects/{PID}/plan-task", json=payload)
    assert resp.status_code == code
    if resp.status_code == 201:
        data = resp.json()
        assert data["code"] == payload["code"].strip()
        assert data["sortOrder"] == payload.get("sort_order", 0)
        assert data["blockIds"] == []


async def test_plan_task_isolated_from_actual_task(
    db_session: AsyncSession, client: AsyncClient
):
    """计划任务与实际任务同编码互不冲突，删除计划任务不影响实际任务。"""
    actual = Task(
        project_id=PID, code="SHARED-001", name="实际工序", duration=4.0, completed=0.0
    )
    db_session.add(actual)
    await db_session.commit()

    # 相同 code 在计划进度中可独立创建
    resp = await client.post(
        f"/projects/{PID}/plan-task",
        json={"code": "SHARED-001", "name": "计划工序", "duration": 6.0},
    )
    assert resp.status_code == 201
    plan_id = resp.json()["id"]

    # 实际任务列表与计划任务列表互不可见
    plan_list = (await client.get(f"/projects/{PID}/plan-task")).json()["items"]
    actual_list = (await client.get(f"/projects/{PID}/task")).json()["items"]
    assert [t["id"] for t in plan_list] == [plan_id]
    assert actual["id"] in [t["id"] for t in actual_list]
    assert plan_id not in [t["id"] for t in actual_list]

    # 删除计划任务不影响实际任务
    del_resp = await client.delete(f"/projects/{PID}/plan-task/{plan_id}")
    assert del_resp.status_code == 204
    assert (await client.get(f"/projects/{PID}/task/{actual.id}")).status_code == 200
    assert (await client.get(f"/projects/{PID}/plan-task/{plan_id}")).status_code == 404


async def test_update_and_delete_plan_task(client: AsyncClient):
    create_resp = await client.post(
        f"/projects/{PID}/plan-task",
        json={"code": "PC-UPD", "name": "更新前", "duration": 2.0},
    )
    assert create_resp.status_code == 201
    tid = create_resp.json()["id"]

    upd_resp = await client.put(
        f"/projects/{PID}/plan-task/{tid}",
        json={"name": "更新后", "completed": 0.5},
    )
    assert upd_resp.status_code == 200
    data = upd_resp.json()
    assert data["name"] == "更新后"
    assert data["completed"] == 0.5
    assert data["code"] == "PC-UPD"
    assert data["createdAt"] != data["updatedAt"]

    # NOT NULL 字段显式 null 返回 422
    assert (
        await client.put(f"/projects/{PID}/plan-task/{tid}", json={"code": None})
    ).status_code == 422

    assert (await client.delete(f"/projects/{PID}/plan-task/{tid}")).status_code == 204


async def test_plan_task_dependencies_and_stats(client: AsyncClient):
    # 计划任务1 -> 计划任务2，工期分别为 5、3，关键路径工期为 8
    r1 = await client.post(
        f"/projects/{PID}/plan-task",
        json={"code": "PC-1", "name": "计划1", "duration": 5.0},
    )
    r2 = await client.post(
        f"/projects/{PID}/plan-task",
        json={"code": "PC-2", "name": "计划2", "duration": 3.0},
    )
    id1, id2 = r1.json()["id"], r2.json()["id"]

    # 循环依赖检测
    cycle = await client.post(
        f"/projects/{PID}/plan-task/{id1}/predecessors",
        json={"predecessorId": id2},
    )
    assert cycle.status_code == 422

    dep = await client.post(
        f"/projects/{PID}/plan-task/{id2}/predecessors",
        json={"predecessorId": id1, "type": "FS", "lag": 1},
    )
    assert dep.status_code == 201
    assert dep.json()["code"] == "PC-1"

    # 被依赖的计划任务不可删除
    assert (await client.delete(f"/projects/{PID}/plan-task/{id1}")).status_code == 409

    # 关键路径工期 = 5 + 1(lag) + 3 = 9
    stats = (await client.get(f"/projects/{PID}/plan-task/stats")).json()
    assert stats["totalTasks"] == 2
    assert stats["criticalDuration"] == 9.0

    # 更新滞后天数为 0 后关键路径工期为 8
    upd_dep = await client.put(
        f"/projects/{PID}/plan-task/{id2}/predecessors/{id1}", json={"lag": 0}
    )
    assert upd_dep.status_code == 200
    stats = (await client.get(f"/projects/{PID}/plan-task/stats")).json()
    assert stats["criticalDuration"] == 8.0

    # 可选前置任务排除自身、已选前置与后继
    avail = (await client.get(f"/projects/{PID}/plan-task/{id1}/available-predecessors")).json()
    assert avail == []

    # 删除前置依赖后可删除前置任务
    assert (
        await client.delete(f"/projects/{PID}/plan-task/{id2}/predecessors/{id1}")
    ).status_code == 204
    assert (await client.delete(f"/projects/{PID}/plan-task/{id1}")).status_code == 204


async def test_plan_task_tags(db_session: AsyncSession, client: AsyncClient):
    tag = Tag(project_id=PID, name="计划标签", group="工序", description="")
    db_session.add(tag)
    await db_session.commit()

    resp = await client.post(
        f"/projects/{PID}/plan-task",
        json={"code": "PC-TAG", "name": "带标签计划", "duration": 1.0},
    )
    tid = resp.json()["id"]

    set_resp = await client.put(
        f"/projects/{PID}/plan-task/{tid}/tags", json={"tagIds": [tag.id]}
    )
    assert set_resp.status_code == 200
    assert [t["name"] for t in set_resp.json()] == ["计划标签"]

    listed = (await client.get(f"/projects/{PID}/plan-task?include_tags=true")).json()[
        "items"
    ]
    assert listed[0]["tags"][0]["name"] == "计划标签"

    # 单点新增与删除幂等
    assert (
        await client.post(f"/projects/{PID}/plan-task/{tid}/tags/{tag.id}")
    ).status_code == 200
    assert (
        await client.delete(f"/projects/{PID}/plan-task/{tid}/tags/{tag.id}")
    ).status_code == 204
    assert (
        await client.get(f"/projects/{PID}/plan-task/{tid}/tags")
    ).json() == []
