"""分配猜测的强度档案（历史参考值）数据库模型。

一次“重建历史参考值”写入一行 ``AllocationProfile`` 与若干条
``AllocationProfileEntry``（资源 × 工序的强度值）。
猜测日报批次时读取最新档案；档案不存在时用均匀参考值即时估计。
"""

from typing import Annotated, Any

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from sqlmodel import Field, SQLModel, text

from src.schemas.allocation_guess import AllocationStrategy

from .mixin import ProjectScopeMixin, TimeStampMixin


class AllocationProfile(TimeStampMixin, ProjectScopeMixin, SQLModel, table=True):
    """强度档案：一次估计的结果与诊断摘要。"""

    __tablename__ = "allocation_profile"  # pyright: ignore[reportAssignmentType]

    id: int | None = Field(
        default=None,
        primary_key=True,
        sa_column_kwargs={"autoincrement": True},
    )

    strategy: Annotated[
        AllocationStrategy,
        Field(
            default=AllocationStrategy.UNIFORM,
            description="强度估计方式: UNIFORM=均匀参考值, REGRESSION=区间回归",
            sa_column=sa.Column(
                postgresql.ENUM(
                    AllocationStrategy,
                    name="allocationstrategy",
                    values_callable=lambda enum_cls: [e.value for e in enum_cls],
                ),
                nullable=False,
            ),
        ),
    ]

    interval_days: int = Field(ge=1, description="估计所用区间长度（天）")
    sample_days: int = Field(ge=0, description="估计覆盖的天数（进度轴长度）")
    diagnostics: dict[str, Any] = Field(
        default_factory=dict,
        sa_column=sa.Column(
            "diagnostics", sa.JSON, nullable=False, server_default=text("'{}'::json")
        ),
        description="诊断摘要（间隔分位数、方程数、告警等）",
    )


class AllocationProfileEntry(ProjectScopeMixin, SQLModel, table=True):
    """强度档案明细：资源 × 工序的强度值。"""

    __tablename__ = "allocation_profile_entry"  # pyright: ignore[reportAssignmentType]
    __table_args__ = (
        # 同一档案内资源 × 工序唯一
        sa.UniqueConstraint(
            "project_id",
            "profile_id",
            "resource_id",
            "task_id",
            name="uix_profile_entry",
        ),
    )

    id: int | None = Field(
        default=None,
        primary_key=True,
        sa_column_kwargs={"autoincrement": True},
    )
    profile_id: Annotated[
        int,
        Field(
            foreign_key="allocation_profile.id",
            ondelete="CASCADE",
            index=True,
            description="所属档案ID",
        ),
    ]
    resource_id: Annotated[
        int, Field(foreign_key="resource.id", ondelete="CASCADE", description="资源ID")
    ]
    task_id: Annotated[
        int, Field(foreign_key="task.id", ondelete="CASCADE", description="工序ID")
    ]
    strength: float = Field(
        ge=0, description="强度：工序每推进 1 个百分点消耗该资源的量"
    )


__all__ = ["AllocationProfile", "AllocationProfileEntry"]
