"""add plan task tables for planned progress entry

新增「计划进度录入」独立数据表（结构完全对齐实际进度 task 系列表）：
- plan_task：计划工序
- plan_task_dependency：计划工序前置依赖
- plan_task_block：计划工序-区块多对多关联
- plan_task_tag：计划工序-标签多对多关联
并为带 updated_at 的表挂载自动刷新触发器。

Revision ID: f1a2b3c4d5e6
Revises: d6e0f4a8b203
Create Date: 2026-12-14 10:00:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa
import sqlmodel.sql.sqltypes

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f1a2b3c4d5e6"
down_revision: Union[str, Sequence[str], None] = "d6e0f4a8b203"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "plan_task",
        sa.Column("code", sqlmodel.sql.sqltypes.AutoString(length=20), nullable=False),
        sa.Column("name", sqlmodel.sql.sqltypes.AutoString(length=100), nullable=False),
        sa.Column(
            "description", sqlmodel.sql.sqltypes.AutoString(length=500), nullable=True
        ),
        sa.Column("duration", sa.Float(), nullable=False),
        sa.Column("completed", sa.Float(), nullable=False),
        sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False),
        sa.Column("building_id", sa.Integer(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("project_id", sa.Integer(), nullable=False),
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.ForeignKeyConstraint(["building_id"], ["building.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["project_id"], ["project.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("project_id", "code", name="uix_plan_task_project_code"),
        sa.CheckConstraint("duration >= 0.5", name="ck_plan_task_duration_min"),
        sa.CheckConstraint(
            "completed >= 0 AND completed <= 1",
            name="ck_plan_task_completed_range",
        ),
    )
    op.create_index(
        op.f("ix_plan_task_project_id"), "plan_task", ["project_id"], unique=False
    )
    op.create_index(op.f("ix_plan_task_code"), "plan_task", ["code"], unique=False)
    op.create_index(op.f("ix_plan_task_name"), "plan_task", ["name"], unique=False)
    op.create_index(
        op.f("ix_plan_task_building_id"), "plan_task", ["building_id"], unique=False
    )
    op.create_index(
        "ix_plan_task_project_sort",
        "plan_task",
        ["project_id", "sort_order", "id"],
        unique=False,
    )

    op.create_table(
        "plan_task_dependency",
        sa.Column("task_id", sa.Integer(), nullable=False),
        sa.Column("predecessor_id", sa.Integer(), nullable=False),
        sa.Column(
            "type",
            sa.Enum("FS", "SS", "FF", name="dependencytype"),
            nullable=False,
        ),
        sa.Column("lag", sa.Integer(), server_default="0", nullable=False),
        sa.Column("project_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["predecessor_id"], ["plan_task.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["project_id"], ["project.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["task_id"], ["plan_task.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("task_id", "predecessor_id"),
        sa.CheckConstraint(
            "task_id != predecessor_id", name="ck_plan_dependency_no_self_ref"
        ),
    )
    op.create_index(
        op.f("ix_plan_task_dependency_project_id"),
        "plan_task_dependency",
        ["project_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_plan_task_dependency_predecessor_id"),
        "plan_task_dependency",
        ["predecessor_id"],
        unique=False,
    )

    op.create_table(
        "plan_task_block",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("task_id", sa.Integer(), nullable=False),
        sa.Column("block_id", sa.Integer(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("project_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["block_id"], ["block.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["project.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["task_id"], ["plan_task.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "project_id", "task_id", "block_id", name="uix_plan_task_block"
        ),
    )
    op.create_index(
        op.f("ix_plan_task_block_project_id"),
        "plan_task_block",
        ["project_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_plan_task_block_task_id"),
        "plan_task_block",
        ["task_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_plan_task_block_block_id"),
        "plan_task_block",
        ["block_id"],
        unique=False,
    )
    op.create_index(
        "ix_plan_task_block_block_task",
        "plan_task_block",
        ["project_id", "block_id", "task_id"],
        unique=False,
    )

    op.create_table(
        "plan_task_tag",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("task_id", sa.Integer(), nullable=False),
        sa.Column("tag_id", sa.Integer(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("project_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["project.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tag_id"], ["tag.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["task_id"], ["plan_task.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "project_id", "task_id", "tag_id", name="uix_plan_task_tag"
        ),
    )
    op.create_index(
        op.f("ix_plan_task_tag_project_id"),
        "plan_task_tag",
        ["project_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_plan_task_tag_task_id"),
        "plan_task_tag",
        ["task_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_plan_task_tag_tag_id"),
        "plan_task_tag",
        ["tag_id"],
        unique=False,
    )
    op.create_index(
        "ix_plan_task_tag_tag_task",
        "plan_task_tag",
        ["project_id", "tag_id", "task_id"],
        unique=False,
    )

    for table in ("plan_task", "plan_task_block", "plan_task_tag"):
        op.execute(
            f"""
            CREATE TRIGGER update_{table}_updated_at
            BEFORE UPDATE ON {table}
            FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();
            """
        )


def downgrade() -> None:
    """Downgrade schema."""
    for table in ("plan_task", "plan_task_block", "plan_task_tag"):
        op.execute(f"DROP TRIGGER IF EXISTS update_{table}_updated_at ON {table}")

    op.drop_index("ix_plan_task_tag_tag_task", table_name="plan_task_tag")
    op.drop_index(op.f("ix_plan_task_tag_tag_id"), table_name="plan_task_tag")
    op.drop_index(op.f("ix_plan_task_tag_task_id"), table_name="plan_task_tag")
    op.drop_index(op.f("ix_plan_task_tag_project_id"), table_name="plan_task_tag")
    op.drop_table("plan_task_tag")

    op.drop_index("ix_plan_task_block_block_task", table_name="plan_task_block")
    op.drop_index(op.f("ix_plan_task_block_block_id"), table_name="plan_task_block")
    op.drop_index(op.f("ix_plan_task_block_task_id"), table_name="plan_task_block")
    op.drop_index(op.f("ix_plan_task_block_project_id"), table_name="plan_task_block")
    op.drop_table("plan_task_block")

    op.drop_index(
        op.f("ix_plan_task_dependency_predecessor_id"),
        table_name="plan_task_dependency",
    )
    op.drop_index(
        op.f("ix_plan_task_dependency_project_id"),
        table_name="plan_task_dependency",
    )
    op.drop_table("plan_task_dependency")

    op.drop_index("ix_plan_task_project_sort", table_name="plan_task")
    op.drop_index(op.f("ix_plan_task_building_id"), table_name="plan_task")
    op.drop_index(op.f("ix_plan_task_name"), table_name="plan_task")
    op.drop_index(op.f("ix_plan_task_code"), table_name="plan_task")
    op.drop_index(op.f("ix_plan_task_project_id"), table_name="plan_task")
    op.drop_table("plan_task")
