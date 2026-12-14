-- ============================================================================
-- 计划进度录入：手工建表 SQL（PostgreSQL）
--
-- 等价于 Alembic 迁移：
--   f1a2b3c4d5e6  新建 plan_task / plan_task_dependency / plan_task_block / plan_task_tag
--
-- 说明：
--   1. 依赖既有枚举 dependencytype（FS/SS/FF）与函数 update_updated_at_column()，
--      请确保数据库已执行过基础迁移（至少到 d6e0f4a8b203）。
--   2. 手工执行后请让 Alembic 跳过该迁移（二选一）：
--      方式一（推荐）：alembic stamp f1a2b3c4d5e6
--      方式二：UPDATE alembic_version SET version_num = 'f1a2b3c4d5e6';
-- ============================================================================

BEGIN;

-- ─── 计划工序表 ────────────────────────────────────────────────────────────
CREATE TABLE plan_task (
    id              SERIAL PRIMARY KEY,
    project_id      INTEGER NOT NULL
        REFERENCES project (id) ON DELETE CASCADE,
    code            VARCHAR(20) NOT NULL,
    name            VARCHAR(100) NOT NULL,
    description     VARCHAR(500),
    category        VARCHAR(50) NOT NULL DEFAULT '',
    duration        DOUBLE PRECISION NOT NULL,
    completed       DOUBLE PRECISION NOT NULL,
    sort_order      INTEGER NOT NULL DEFAULT 0,
    building_id     INTEGER
        REFERENCES building (id) ON DELETE SET NULL,
    created_at      TIMESTAMP NOT NULL DEFAULT now(),
    updated_at      TIMESTAMP NOT NULL DEFAULT now(),
    CONSTRAINT ck_plan_task_duration_min CHECK (duration >= 0.5),
    CONSTRAINT ck_plan_task_completed_range CHECK (completed >= 0 AND completed <= 1),
    CONSTRAINT uix_plan_task_project_code UNIQUE (project_id, code)
);
CREATE INDEX ix_plan_task_project_id ON plan_task (project_id);
CREATE INDEX ix_plan_task_code ON plan_task (code);
CREATE INDEX ix_plan_task_name ON plan_task (name);
CREATE INDEX ix_plan_task_building_id ON plan_task (building_id);
CREATE INDEX ix_plan_task_project_sort ON plan_task (project_id, sort_order, id);

-- ─── 计划工序前置依赖表 ────────────────────────────────────────────────────
CREATE TABLE plan_task_dependency (
    task_id         INTEGER NOT NULL
        REFERENCES plan_task (id) ON DELETE CASCADE,
    predecessor_id  INTEGER NOT NULL
        REFERENCES plan_task (id) ON DELETE CASCADE,
    type            dependencytype NOT NULL,
    lag             INTEGER NOT NULL DEFAULT 0,
    project_id      INTEGER NOT NULL
        REFERENCES project (id) ON DELETE CASCADE,
    PRIMARY KEY (task_id, predecessor_id),
    CONSTRAINT ck_plan_dependency_no_self_ref CHECK (task_id != predecessor_id)
);
CREATE INDEX ix_plan_task_dependency_project_id ON plan_task_dependency (project_id);
CREATE INDEX ix_plan_task_dependency_predecessor_id ON plan_task_dependency (predecessor_id);

-- ─── 计划工序-区块多对多关联表 ─────────────────────────────────────────────
CREATE TABLE plan_task_block (
    id              SERIAL PRIMARY KEY,
    project_id      INTEGER NOT NULL
        REFERENCES project (id) ON DELETE CASCADE,
    task_id         INTEGER NOT NULL
        REFERENCES plan_task (id) ON DELETE CASCADE,
    block_id        INTEGER NOT NULL
        REFERENCES block (id) ON DELETE CASCADE,
    created_at      TIMESTAMP NOT NULL DEFAULT now(),
    updated_at      TIMESTAMP NOT NULL DEFAULT now(),
    CONSTRAINT uix_plan_task_block UNIQUE (project_id, task_id, block_id)
);
CREATE INDEX ix_plan_task_block_project_id ON plan_task_block (project_id);
CREATE INDEX ix_plan_task_block_task_id ON plan_task_block (task_id);
CREATE INDEX ix_plan_task_block_block_id ON plan_task_block (block_id);
CREATE INDEX ix_plan_task_block_block_task ON plan_task_block (project_id, block_id, task_id);

-- ─── 计划工序-标签多对多关联表 ─────────────────────────────────────────────
CREATE TABLE plan_task_tag (
    id              SERIAL PRIMARY KEY,
    project_id      INTEGER NOT NULL
        REFERENCES project (id) ON DELETE CASCADE,
    task_id         INTEGER NOT NULL
        REFERENCES plan_task (id) ON DELETE CASCADE,
    tag_id          INTEGER NOT NULL
        REFERENCES tag (id) ON DELETE CASCADE,
    created_at      TIMESTAMP NOT NULL DEFAULT now(),
    updated_at      TIMESTAMP NOT NULL DEFAULT now(),
    CONSTRAINT uix_plan_task_tag UNIQUE (project_id, task_id, tag_id)
);
CREATE INDEX ix_plan_task_tag_project_id ON plan_task_tag (project_id);
CREATE INDEX ix_plan_task_tag_task_id ON plan_task_tag (task_id);
CREATE INDEX ix_plan_task_tag_tag_id ON plan_task_tag (tag_id);
CREATE INDEX ix_plan_task_tag_tag_task ON plan_task_tag (project_id, tag_id, task_id);

-- ─── updated_at 自动更新触发器（复用已有函数） ─────────────────────────────
CREATE TRIGGER update_plan_task_updated_at
    BEFORE UPDATE ON plan_task
    FOR EACH ROW
EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER update_plan_task_block_updated_at
    BEFORE UPDATE ON plan_task_block
    FOR EACH ROW
EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER update_plan_task_tag_updated_at
    BEFORE UPDATE ON plan_task_tag
    FOR EACH ROW
EXECUTE FUNCTION update_updated_at_column();

COMMIT;

-- ─── 回滚（如需） ──────────────────────────────────────────────────────────
-- 注：若已执行 a2b3c4d5e6f7 为实际工序补充类别字段，回滚时按需执行：
-- ALTER TABLE task DROP COLUMN IF EXISTS category;
-- BEGIN;
-- DROP TRIGGER IF EXISTS update_plan_task_tag_updated_at ON plan_task_tag;
-- DROP TRIGGER IF EXISTS update_plan_task_block_updated_at ON plan_task_block;
-- DROP TRIGGER IF EXISTS update_plan_task_updated_at ON plan_task;
-- DROP TABLE IF EXISTS plan_task_tag;
-- DROP TABLE IF EXISTS plan_task_block;
-- DROP TABLE IF EXISTS plan_task_dependency;
-- DROP TABLE IF EXISTS plan_task;
-- COMMIT;
