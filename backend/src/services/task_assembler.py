"""任务响应组装工具

纯静态工具类，负责将 Task 模型转换为响应字典。
"""

from typing import Any, Protocol

from src.schemas.task import TaskDependencyInfo


class AssemblableTask(Protocol):
    """任务响应组装所需的模型结构（实际工序与计划工序通用）"""

    id: int | None
    code: str
    name: str
    description: str | None
    category: str
    quantity: float | None
    quantity_unit: str
    area_factor: float | None
    duration: float
    completed: float
    sort_order: int
    building_id: int | None
    created_at: Any
    updated_at: Any


class TaskAssembler:
    """任务响应组装工具类"""

    @staticmethod
    def build_task_response(
        task: AssemblableTask,
        is_critical: bool | None = None,
        predecessors: list[TaskDependencyInfo] | None = None,
        block_ids: list[int] | None = None,
    ) -> dict[str, Any]:
        """将 Task 模型转换为包含 is_critical、predecessors 和 blockIds 的响应字典

        由于 is_critical 是动态计算的，不在数据库中存储，
        所以使用此方法构造响应数据。

        参数:
            task: 任务模型
            is_critical: 是否是关键任务；列表接口传入计算结果，
                单条接口不计算时传 None（响应中为 null）
            predecessors: 前置任务依赖列表，默认为空列表
            block_ids: 关联区块ID列表（多对多关联表 task_block）

        返回:
            dict: 任务响应字典
        """
        return {
            "id": task.id,
            "code": task.code,
            "name": task.name,
            "description": task.description or "",
            "category": task.category or "",
            "quantity": task.quantity,
            "quantityUnit": task.quantity_unit or "",
            "areaFactor": task.area_factor,
            "duration": task.duration,
            "completed": task.completed,
            "sortOrder": task.sort_order,
            "blockIds": list(block_ids or []),
            "buildingId": task.building_id,
            # 验收窗口为可选能力，按能力探测读取（实际工序与计划工序均已支持）
            "windowDays": getattr(task, "window_days", None),
            "createdAt": task.created_at,
            "updatedAt": task.updated_at,
            "isCritical": is_critical,
            "predecessors": predecessors or [],
        }
