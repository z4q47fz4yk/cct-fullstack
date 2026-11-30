"""add window_days to task

Revision ID: f2b3c4d5e6a7
Revises: e7f1a2b3c4d5
Create Date: 2026-12-01 01:05:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f2b3c4d5e6a7"
down_revision: Union[str, Sequence[str], None] = "e7f1a2b3c4d5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add nullable window_days JSON column to task."""
    op.add_column("task", sa.Column("window_days", sa.JSON(), nullable=True))


def downgrade() -> None:
    """Drop window_days from task."""
    op.drop_column("task", "window_days")
