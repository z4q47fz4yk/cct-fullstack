"""add window_days to plan_task

Revision ID: a7f3c9e1d2b4
Revises: c99f04371213
Create Date: 2026-12-14 22:10:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a7f3c9e1d2b4"
down_revision: Union[str, Sequence[str], None] = "c99f04371213"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add nullable window_days JSON column to plan_task."""
    op.add_column("plan_task", sa.Column("window_days", sa.JSON(), nullable=True))


def downgrade() -> None:
    """Drop window_days from plan_task."""
    op.drop_column("plan_task", "window_days")
