"""drop task_resource_usage daily unique constraint

Revision ID: e7f1a2b3c4d5
Revises: c4d5e6f7a8b9
Create Date: 2026-12-14 11:00:00.000000

取消 (project_id, task_id, resource_id, usage_date, usage_type) 唯一约束，
导入不再校验单日重复数据，允许同一工序同一资源在同一天保存多条记录。
"""

from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e7f1a2b3c4d5"
down_revision: Union[str, Sequence[str], None] = "c4d5e6f7a8b9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.drop_constraint(
        "uix_task_resource_date", "task_resource_usage", type_="unique"
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.create_unique_constraint(
        "uix_task_resource_date",
        "task_resource_usage",
        ["project_id", "task_id", "resource_id", "usage_date", "usage_type"],
    )
