"""add task_block multi-block links

工序支持关联多个区块：
- 新建 task_block 多对多关联表（project_id / task_id / block_id，CASCADE 删除）
- 将 task.block_id 既有数据迁移至 task_block
- 移除 task.block_id 单列（回滚时回填首个关联区块）

Revision ID: b4c8d2e6f901
Revises: c9d8e7f6a5b4, e010d3ba6090
Create Date: 2026-12-11 10:00:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b4c8d2e6f901"
down_revision: Union[str, Sequence[str], None] = (
    "c9d8e7f6a5b4",
    "e010d3ba6090",
)
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "task_block",
        sa.Column(
            "created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("project_id", sa.Integer(), nullable=False),
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("task_id", sa.Integer(), nullable=False),
        sa.Column("block_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["block_id"], ["block.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["project.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["task_id"], ["task.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "project_id", "task_id", "block_id", name="uix_task_block"
        ),
    )
    op.create_index(
        "ix_task_block_project_id", "task_block", ["project_id"], unique=False
    )
    op.create_index("ix_task_block_task_id", "task_block", ["task_id"], unique=False)
    op.create_index("ix_task_block_block_id", "task_block", ["block_id"], unique=False)
    op.create_index(
        "ix_task_block_block_task",
        "task_block",
        ["project_id", "block_id", "task_id"],
        unique=False,
    )

    # 既有单区块关联迁移至多区块关联表
    op.execute(
        sa.text(
            """
            INSERT INTO task_block (project_id, task_id, block_id, created_at, updated_at)
            SELECT project_id, id, block_id, now(), now()
            FROM task
            WHERE block_id IS NOT NULL
            ON CONFLICT ON CONSTRAINT uix_task_block DO NOTHING
            """
        )
    )

    op.drop_index("ix_task_block_id", table_name="task")
    op.drop_constraint("fk_task_block_id", "task", type_="foreignkey")
    op.drop_column("task", "block_id")


def downgrade() -> None:
    """Downgrade schema."""
    op.add_column("task", sa.Column("block_id", sa.Integer(), nullable=True))
    op.execute(
        sa.text(
            """
            UPDATE task
            SET block_id = sub.block_id
            FROM (
                SELECT DISTINCT ON (task_id) task_id, block_id
                FROM task_block
                ORDER BY task_id, block_id
            ) AS sub
            WHERE task.id = sub.task_id
            """
        )
    )
    op.create_foreign_key(
        "fk_task_block_id", "task", "block", ["block_id"], ["id"], ondelete="SET NULL"
    )
    op.create_index("ix_task_block_id", "task", ["block_id"], unique=False)

    op.drop_index("ix_task_block_block_task", table_name="task_block")
    op.drop_index("ix_task_block_block_id", table_name="task_block")
    op.drop_index("ix_task_block_task_id", table_name="task_block")
    op.drop_index("ix_task_block_project_id", table_name="task_block")
    op.drop_table("task_block")
