"""add construction zone fields to block

区块定位调整为「施工分区」（分区A / 分区B 等），补充施工分区字段：
分区编号、负责人、计划开始/完成日期。

Revision ID: e5b8d3a61c47
Revises: d9a4c2f71b35
Create Date: 2026-12-01 17:00:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa
import sqlmodel.sql.sqltypes

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e5b8d3a61c47"
down_revision: Union[str, Sequence[str], None] = "d9a4c2f71b35"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "block",
        sa.Column("code", sqlmodel.sql.sqltypes.AutoString(length=50), nullable=True),
    )
    op.add_column(
        "block",
        sa.Column(
            "manager", sqlmodel.sql.sqltypes.AutoString(length=50), nullable=True
        ),
    )
    op.add_column("block", sa.Column("planned_start_date", sa.Date(), nullable=True))
    op.add_column(
        "block", sa.Column("planned_completion_date", sa.Date(), nullable=True)
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("block", "planned_completion_date")
    op.drop_column("block", "planned_start_date")
    op.drop_column("block", "manager")
    op.drop_column("block", "code")
