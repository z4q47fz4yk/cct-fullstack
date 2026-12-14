"""add category to task and plan_task

为实际工序（task）与计划工序（plan_task）新增「类别」自由文本字段：
- category VARCHAR(50) NOT NULL DEFAULT ''

Revision ID: a2b3c4d5e6f7
Revises: f1a2b3c4d5e6
Create Date: 2026-12-14 14:00:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa
import sqlmodel.sql.sqltypes

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a2b3c4d5e6f7"
down_revision: Union[str, Sequence[str], None] = "f1a2b3c4d5e6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "task",
        sa.Column(
            "category",
            sqlmodel.sql.sqltypes.AutoString(length=50),
            server_default="",
            nullable=False,
        ),
    )
    op.add_column(
        "plan_task",
        sa.Column(
            "category",
            sqlmodel.sql.sqltypes.AutoString(length=50),
            server_default="",
            nullable=False,
        ),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("plan_task", "category")
    op.drop_column("task", "category")
