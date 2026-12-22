"""任务（工序）数据库模型"""

from typing import Annotated

import sqlalchemy as sa
from sqlmodel import Field, SQLModel

from src.schemas.task import DependencyType, TaskBaseFields

from .mixin import ProjectScopeMixin, TimeStampMixin


class Task(TimeStampMixin, ProjectScopeMixin, SQLModel, table=True):
    """任务（工序）数据库模型"""

    __tablename__ = "task"  # pyright: ignore[reportAssignmentType]
    __table_args__ = (
        # CHECK 约束：工期 >= 0.5
        sa.CheckConstraint("duration >= 0.5", name="ck_task_duration_min"),
        # CHECK 约束：完成度在 0-1 之间
        sa.CheckConstraint(
            "completed >= 0 AND completed <= 1", name="ck_task_completed_range"
        ),
        # 唯一约束：项目内 task code 唯一
        sa.UniqueConstraint("project_id", "code", name="uix_task_project_code"),
        # 列表默认排序：项目内 sort_order 升序
        sa.Index("ix_task_project_sort", "project_id", "sort_order", "id"),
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

    # 可选空间关联：工序可挂到项目（默认）、一个或多个区块（task_block 关联表）或楼栋；
    # 区块/楼栋删除时工序保留并解除关联
    building_id: int | None = Field(
        default=None,
        foreign_key="building.id",
        ondelete="SET NULL",
        index=True,
        description="关联楼栋ID",
    )

    window_days: TaskBaseFields.WindowDays | None = Field(
        default=None, sa_type=sa.JSON, nullable=True
    )


class TaskDependency(ProjectScopeMixin, SQLModel, table=True):
    """任务依赖关系数据库模型"""

    __tablename__ = "task_dependency"  # pyright: ignore[reportAssignmentType]
    __table_args__ = (
        # CHECK 约束：不能自引用
        sa.CheckConstraint(
            "task_id != predecessor_id", name="ck_dependency_no_self_ref"
        ),
    )

    task_id: int = Field(
        foreign_key="task.id",
        primary_key=True,
        ondelete="CASCADE",
        description="当前任务ID",
    )
    predecessor_id: int = Field(
        foreign_key="task.id",
        primary_key=True,
        ondelete="CASCADE",
        index=True,
        description="前置任务ID",
    )
    type: DependencyType = Field(
        default=DependencyType.FS, description="依赖类型：FS/SS/FF"
    )
    lag: int = Field(
        default=0,
        sa_column_kwargs={"server_default": "0"},
        description="滞后天数：正数表示在前置约束上再等待，负数表示允许提前/重叠",
    )


class TaskBlock(TimeStampMixin, ProjectScopeMixin, SQLModel, table=True):
    """工序-区块多对多关联表（一道工序可关联多个施工区块）"""

    __tablename__ = "task_block"  # pyright: ignore[reportAssignmentType]
    __table_args__ = (
        sa.UniqueConstraint("project_id", "task_id", "block_id", name="uix_task_block"),
        sa.Index("ix_task_block_block_task", "project_id", "block_id", "task_id"),
    )

    id: int | None = Field(
        default=None,
        primary_key=True,
        sa_column_kwargs={"autoincrement": True},
    )
    task_id: int = Field(
        foreign_key="task.id",
        ondelete="CASCADE",
        index=True,
        description="工序ID",
    )
    block_id: int = Field(
        foreign_key="block.id",
        ondelete="CASCADE",
        index=True,
        description="关联区块ID",
    )


__all__ = ["Task", "TaskBlock", "TaskDependency"]
