"""计划进度（计划工序）数据库模型

独立于实际进度（task / task_dependency / task_block / task_tag），
字段约束与索引完全对齐，供「计划进度录入」独立管理与增删改查。
"""

from typing import Annotated

import sqlalchemy as sa
from sqlmodel import Field, SQLModel

from src.schemas.tag import TagFields
from src.schemas.task import DependencyType, TaskBaseFields

from .mixin import ProjectScopeMixin, TimeStampMixin
from .tag import TagLinkBase


class PlanTask(TimeStampMixin, ProjectScopeMixin, SQLModel, table=True):
    """计划工序数据库模型"""

    __tablename__ = "plan_task"  # pyright: ignore[reportAssignmentType]
    __table_args__ = (
        sa.CheckConstraint("duration >= 0.5", name="ck_plan_task_duration_min"),
        sa.CheckConstraint(
            "completed >= 0 AND completed <= 1", name="ck_plan_task_completed_range"
        ),
        sa.UniqueConstraint("project_id", "code", name="uix_plan_task_project_code"),
        sa.Index("ix_plan_task_project_sort", "project_id", "sort_order", "id"),
    )

    id: int | None = Field(
        default=None,
        primary_key=True,
        sa_column_kwargs={"autoincrement": True},
    )
    code: Annotated[TaskBaseFields.Code, Field(index=True)]
    name: Annotated[TaskBaseFields.Name, Field(index=True)]
    description: Annotated[TaskBaseFields.Description | None, Field(default=None)]
    category: str = Field(
        default="",
        nullable=False,
        sa_column_kwargs={"server_default": ""},
        description="任务类别",
    )
    quantity: Annotated[TaskBaseFields.Quantity | None, Field(default=None)]
    quantity_unit: Annotated[
        TaskBaseFields.QuantityUnit,
        Field(
            default="",
            nullable=False,
            sa_column_kwargs={"server_default": ""},
        ),
    ]
    area_factor: Annotated[TaskBaseFields.AreaFactor | None, Field(default=None)]
    duration: Annotated[TaskBaseFields.Duration, Field(default=1.0)]
    completed: Annotated[TaskBaseFields.Completed, Field(default=0.0)]
    sort_order: int = Field(
        default=0,
        nullable=False,
        sa_column_kwargs={"server_default": "0"},
        description="排序号（越小越靠前）",
    )
    window_days: TaskBaseFields.WindowDays | None = Field(
        default=None, sa_type=sa.JSON, nullable=True
    )

    building_id: int | None = Field(
        default=None,
        foreign_key="building.id",
        ondelete="SET NULL",
        index=True,
        description="关联楼栋ID",
    )


class PlanTaskDependency(ProjectScopeMixin, SQLModel, table=True):
    """计划工序依赖关系数据库模型"""

    __tablename__ = "plan_task_dependency"  # pyright: ignore[reportAssignmentType]
    __table_args__ = (
        sa.CheckConstraint(
            "task_id != predecessor_id", name="ck_plan_dependency_no_self_ref"
        ),
    )

    task_id: int = Field(
        foreign_key="plan_task.id",
        primary_key=True,
        ondelete="CASCADE",
        description="当前计划工序ID",
    )
    predecessor_id: int = Field(
        foreign_key="plan_task.id",
        primary_key=True,
        ondelete="CASCADE",
        index=True,
        description="前置计划工序ID",
    )
    type: DependencyType = Field(
        default=DependencyType.FS, description="依赖类型：FS/SS/FF"
    )
    lag: int = Field(
        default=0,
        sa_column_kwargs={"server_default": "0"},
        description="滞后天数：正数表示在前置约束上再等待，负数表示允许提前/重叠",
    )


class PlanTaskBlock(TimeStampMixin, ProjectScopeMixin, SQLModel, table=True):
    """计划工序-区块多对多关联表"""

    __tablename__ = "plan_task_block"  # pyright: ignore[reportAssignmentType]
    __table_args__ = (
        sa.UniqueConstraint(
            "project_id", "task_id", "block_id", name="uix_plan_task_block"
        ),
        sa.Index("ix_plan_task_block_block_task", "project_id", "block_id", "task_id"),
    )

    id: int | None = Field(
        default=None,
        primary_key=True,
        sa_column_kwargs={"autoincrement": True},
    )
    task_id: int = Field(
        foreign_key="plan_task.id",
        ondelete="CASCADE",
        index=True,
        description="计划工序ID",
    )
    block_id: int = Field(
        foreign_key="block.id",
        ondelete="CASCADE",
        index=True,
        description="关联区块ID",
    )


class PlanTaskTag(TagLinkBase, table=True):
    """计划工序-标签关联表（多对多）"""

    __tablename__ = "plan_task_tag"  # pyright: ignore[reportAssignmentType]
    __table_args__ = (
        sa.UniqueConstraint(
            "project_id", "task_id", "tag_id", name="uix_plan_task_tag"
        ),
        sa.Index("ix_plan_task_tag_tag_task", "project_id", "tag_id", "task_id"),
    )

    id: int | None = Field(
        default=None,
        primary_key=True,
        sa_column_kwargs={"autoincrement": True},
    )
    task_id: Annotated[
        TagFields.TaskId,
        Field(foreign_key="plan_task.id", ondelete="CASCADE", index=True),
    ]


__all__ = [
    "PlanTask",
    "PlanTaskBlock",
    "PlanTaskDependency",
    "PlanTaskTag",
]
