"""add task sort_order

工序新增自定义排序号 sort_order：
- task 表新增 sort_order（NOT NULL，默认 0）
- 既有工序按项目内 id 顺序初始化为 10, 20, 30...
- 新增 (project_id, sort_order, id) 复合索引

Revision ID: c5d9e3f7a102
Revises: b4c8d2e6f901
Create Date: 2026-12-11 15:30:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c5d9e3f7a102"
down_revision: Union[str, Sequence[str], None] = "b4c8d2e6f901"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "task",
        sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False),
    )
    op.execute(
        sa.text(
            """
            UPDATE task
            SET sort_order = sub.rn * 10
            FROM (
                SELECT id, ROW_NUMBER() OVER (PARTITION BY project_id ORDER BY id) AS rn
                FROM task
            ) AS sub
            WHERE task.id = sub.id
            """
        )
    )
    op.create_index(
        "ix_task_project_sort", "task", ["project_id", "sort_order", "id"], unique=False
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_task_project_sort", table_name="task")
    op.drop_column("task", "sort_order")
