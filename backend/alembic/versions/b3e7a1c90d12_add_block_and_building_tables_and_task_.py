"""add block and building tables and task scope refs

新增「项目-区块-楼栋-工序」空间层级：
- 新建 block 表（项目内名称唯一）
- 新建 building 表（项目内名称唯一，可选关联区块，ON DELETE SET NULL）
- task 表新增 block_id / building_id 可空外键（ON DELETE SET NULL）

Revision ID: b3e7a1c90d12
Revises: c4f2e89a1b07
Create Date: 2026-12-01 10:00:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa
import sqlmodel.sql.sqltypes

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b3e7a1c90d12"
down_revision: Union[str, Sequence[str], None] = "c4f2e89a1b07"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "block",
        sa.Column("name", sqlmodel.sql.sqltypes.AutoString(length=100), nullable=False),
        sa.Column(
            "description", sqlmodel.sql.sqltypes.AutoString(length=500), nullable=True
        ),
        sa.Column(
            "created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("project_id", sa.Integer(), nullable=False),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["project.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("project_id", "name", name="uix_block_project_name"),
    )
    op.create_index(op.f("ix_block_project_id"), "block", ["project_id"], unique=False)

    op.create_table(
        "building",
        sa.Column("name", sqlmodel.sql.sqltypes.AutoString(length=100), nullable=False),
        sa.Column(
            "description", sqlmodel.sql.sqltypes.AutoString(length=500), nullable=True
        ),
        sa.Column(
            "created_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("project_id", sa.Integer(), nullable=False),
        sa.Column("block_id", sa.Integer(), nullable=True),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["block_id"], ["block.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["project_id"], ["project.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("project_id", "name", name="uix_building_project_name"),
    )
    op.create_index(
        op.f("ix_building_project_id"), "building", ["project_id"], unique=False
    )
    op.create_index(
        op.f("ix_building_block_id"), "building", ["block_id"], unique=False
    )

    # task 新增可选空间关联列
    op.add_column("task", sa.Column("block_id", sa.Integer(), nullable=True))
    op.add_column("task", sa.Column("building_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "fk_task_block_id",
        "task",
        "block",
        ["block_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_task_building_id",
        "task",
        "building",
        ["building_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(op.f("ix_task_block_id"), "task", ["block_id"], unique=False)
    op.create_index(op.f("ix_task_building_id"), "task", ["building_id"], unique=False)

    # updated_at 触发器（复用已有的 update_updated_at_column 函数）
    op.execute(
        sa.text(
            """
        CREATE TRIGGER update_block_updated_at
            BEFORE UPDATE ON block
            FOR EACH ROW
        EXECUTE FUNCTION update_updated_at_column();
    """
        )
    )
    op.execute(
        sa.text(
            """
        CREATE TRIGGER update_building_updated_at
            BEFORE UPDATE ON building
            FOR EACH ROW
        EXECUTE FUNCTION update_updated_at_column();
    """
        )
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.execute(
        sa.text("DROP TRIGGER IF EXISTS update_building_updated_at ON building;")
    )
    op.execute(sa.text("DROP TRIGGER IF EXISTS update_block_updated_at ON block;"))

    op.drop_index(op.f("ix_task_building_id"), table_name="task")
    op.drop_index(op.f("ix_task_block_id"), table_name="task")
    op.drop_constraint("fk_task_building_id", "task", type_="foreignkey")
    op.drop_constraint("fk_task_block_id", "task", type_="foreignkey")
    op.drop_column("task", "building_id")
    op.drop_column("task", "block_id")

    op.drop_index(op.f("ix_building_block_id"), table_name="building")
    op.drop_index(op.f("ix_building_project_id"), table_name="building")
    op.drop_table("building")
    op.drop_index(op.f("ix_block_project_id"), table_name="block")
    op.drop_table("block")
