"""add temporary_facility and carbon_price resource categories

资源类别新增「临时设施 temporary_facility」「碳价 carbon_price」：
- PostgreSQL 枚举 resourcecategory 追加两个值（autocommit 执行，避免事务内不可用）
- 重建 usage_snapshot 物化视图，同步内置分类中文名映射
- 为既有项目补种「临时设施」「碳价」默认标签（is_default=true）

Revision ID: d6e0f4a8b203
Revises: c5d9e3f7a102
Create Date: 2026-12-11 18:00:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d6e0f4a8b203"
down_revision: Union[str, Sequence[str], None] = "c5d9e3f7a102"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _snapshot_sql(extra_values: str = "") -> str:
    return f"""
CREATE MATERIALIZED VIEW usage_snapshot AS
SELECT
    tru.id                     AS usage_id,
    tru.project_id             AS project_id,
    tru.task_id                AS task_id,
    tru.resource_id            AS resource_id,
    tru.usage_date             AS usage_date,
    tru.quantity               AS quantity,
    tru.usage_type             AS usage_type,
    task.name                  AS task_name,
    r.name                     AS resource_name,
    r.category::text           AS resource_category,
    r.unit                     AS unit,
    COALESCE((
        SELECT array_agg(DISTINCT merged.name)
        FROM (
            SELECT tag.name FROM usage_tag ut JOIN tag ON tag.id = ut.tag_id
             WHERE ut.usage_id = tru.id AND ut.project_id = tru.project_id
            UNION ALL
            SELECT tag.name FROM resource_tag rt JOIN tag ON tag.id = rt.tag_id
             WHERE rt.resource_id = tru.resource_id AND rt.project_id = tru.project_id
            UNION ALL
            SELECT tag.name FROM task_tag tt JOIN tag ON tag.id = tt.tag_id
             WHERE tt.task_id = tru.task_id AND tt.project_id = tru.project_id
            UNION ALL
            SELECT cl.label
            FROM (VALUES
                ('labor'::text, '人工'),
                ('machinery'::text, '机械'),
                ('material'::text, '材料'),
                ('transport'::text, '运输'),
                ('others'::text, '其他'){extra_values}
            ) AS cl(code, label)
            WHERE cl.code = r.category::text
        ) merged
    ), ARRAY[]::text[])        AS tags
FROM task_resource_usage tru
JOIN task     ON task.id     = tru.task_id
JOIN resource r ON r.id      = tru.resource_id
"""


def upgrade() -> None:
    """Upgrade schema."""
    # 1. 扩展 PG 枚举（autocommit 避免部分 PG 版本限制）
    with op.get_context().autocommit_block():
        op.execute(
            "ALTER TYPE resourcecategory ADD VALUE IF NOT EXISTS 'temporary_facility'"
        )
        op.execute(
            "ALTER TYPE resourcecategory ADD VALUE IF NOT EXISTS 'carbon_price'"
        )

    # 2. 重建 usage_snapshot 物化视图，纳入新分类标签
    op.execute("DROP MATERIALIZED VIEW IF EXISTS usage_snapshot")
    op.execute(
        _snapshot_sql(
            ",\n                ('temporary_facility'::text, '临时设施'),"
            "\n                ('carbon_price'::text, '碳价')"
        )
    )
    op.execute(
        "CREATE INDEX ix_usage_snapshot_project_date"
        " ON usage_snapshot (project_id, usage_date)"
    )
    op.execute(
        "CREATE INDEX ix_usage_snapshot_project_type"
        " ON usage_snapshot (project_id, usage_type)"
    )

    # 3. 为既有项目补种默认分类标签
    op.execute(
        sa.text(
            """
            INSERT INTO tag (
                project_id, name, "group", description, is_default, created_at, updated_at
            )
            SELECT p.id, v.name, '资源类别', '系统默认资源类别标签', true, now(), now()
            FROM project p
            CROSS JOIN (VALUES ('临时设施'::varchar), ('碳价'::varchar)) AS v(name)
            ON CONFLICT ON CONSTRAINT uix_tag_project_name DO NOTHING
            """
        )
    )


def downgrade() -> None:
    """Downgrade schema.

    PostgreSQL 不支持删除枚举值；回滚仅恢复物化视图映射并移除未使用的默认标签。
    """
    op.execute(
        sa.text(
            "DELETE FROM tag WHERE is_default = true AND name IN ('临时设施', '碳价')"
        )
    )
    op.execute("DROP MATERIALIZED VIEW IF EXISTS usage_snapshot")
    op.execute(_snapshot_sql())
    op.execute(
        "CREATE INDEX ix_usage_snapshot_project_date"
        " ON usage_snapshot (project_id, usage_date)"
    )
    op.execute(
        "CREATE INDEX ix_usage_snapshot_project_type"
        " ON usage_snapshot (project_id, usage_type)"
    )
