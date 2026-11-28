"""add usage source and allocation profile tables

Revision ID: c9d8e7f6a5b4
Revises: 40c7f4d849e1
Create Date: 2026-11-28 21:30:00.000000

为分配猜测功能建库表：
1. PostgreSQL ENUM usagesource(MANUAL/MODEL) + task_resource_usage.source 列
   （server_default 'MANUAL'，旧数据与手动录入路径均为人工）。
2. allocation_profile / allocation_profile_entry：强度档案（历史参考值），
   “重建历史参考值”写入一行档案与若干条资源×工序强度。
"""

from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c9d8e7f6a5b4"
down_revision: Union[str, Sequence[str], None] = "40c7f4d849e1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # 1. 用量来源枚举 + 列
    postgresql.ENUM(
        "MANUAL",
        "MODEL",
        name="usagesource",
    ).create(op.get_bind())
    op.add_column(
        "task_resource_usage",
        sa.Column(
            "source",
            postgresql.ENUM(
                "MANUAL", "MODEL", name="usagesource", create_type=False
            ),
            server_default=sa.text("'MANUAL'"),
            nullable=False,
        ),
    )

    # 2. 强度档案（历史参考值）
    postgresql.ENUM(
        "UNIFORM",
        "REGRESSION",
        name="allocationstrategy",
    ).create(op.get_bind())
    op.create_table(
        "allocation_profile",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column(
            "project_id",
            sa.Integer(),
            sa.ForeignKey("project.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "strategy",
            postgresql.ENUM(
                "UNIFORM",
                "REGRESSION",
                name="allocationstrategy",
                create_type=False,
            ),
            nullable=False,
        ),
        sa.Column("interval_days", sa.Integer(), nullable=False),
        sa.Column("sample_days", sa.Integer(), nullable=False),
        sa.Column(
            "diagnostics", sa.JSON(), server_default=sa.text("'{}'::json"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_allocation_profile_project_id"),
        "allocation_profile",
        ["project_id"],
    )

    # 3. 档案明细（资源 × 工序强度）
    op.create_table(
        "allocation_profile_entry",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column(
            "project_id",
            sa.Integer(),
            sa.ForeignKey("project.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "profile_id",
            sa.Integer(),
            sa.ForeignKey("allocation_profile.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "resource_id",
            sa.Integer(),
            sa.ForeignKey("resource.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "task_id",
            sa.Integer(),
            sa.ForeignKey("task.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("strength", sa.Float(), nullable=False),
        sa.CheckConstraint("strength >= 0", name="ck_profile_entry_strength"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "project_id",
            "profile_id",
            "resource_id",
            "task_id",
            name="uix_profile_entry",
        ),
    )
    op.create_index(
        "ix_allocation_profile_entry_project_id",
        "allocation_profile_entry",
        ["project_id"],
    )
    op.create_index(
        "ix_allocation_profile_entry_profile_id",
        "allocation_profile_entry",
        ["profile_id"],
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("allocation_profile_entry")
    op.drop_table("allocation_profile")
    postgresql.ENUM(name="allocationstrategy").drop(op.get_bind())
    op.drop_column("task_resource_usage", "source")
    postgresql.ENUM(name="usagesource").drop(op.get_bind())
