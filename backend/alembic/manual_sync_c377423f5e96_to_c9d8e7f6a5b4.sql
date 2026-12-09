-- =============================================================
-- 同步迁移：c4f2e89a1b07 之后「restore lag」分支的 3 个迁移
--   c377423f5e96  restore lag to task_dependency
--   40c7f4d849e1  add optimization model version
--   c9d8e7f6a5b4  add usage source and allocation profile tables
-- 适用于停在 e010d3ba6090（block/building 分支头）的库
-- =============================================================

BEGIN;

-- ---------- 1. c377423f5e96: task_dependency 恢复 lag 列 ----------
-- 滞后天数：正数延迟，负数允许提前/重叠；存量数据默认 0
ALTER TABLE task_dependency
    ADD COLUMN lag INTEGER NOT NULL DEFAULT 0;

-- ---------- 2. 40c7f4d849e1: optimization_run 增加模型版本 ----------
ALTER TABLE optimization_run
    ADD COLUMN model_version INTEGER NOT NULL DEFAULT 1;

-- ---------- 3. c9d8e7f6a5b4: 用量来源枚举 + 分配强度档案表 ----------

-- 3.1 用量来源枚举 + task_resource_usage.source 列
CREATE TYPE usagesource AS ENUM ('MANUAL', 'MODEL');

ALTER TABLE task_resource_usage
    ADD COLUMN source usagesource NOT NULL DEFAULT 'MANUAL';

-- 3.2 分配策略枚举
CREATE TYPE allocationstrategy AS ENUM ('UNIFORM', 'REGRESSION');

-- 3.3 强度档案（历史参考值）主表
CREATE TABLE allocation_profile (
    id            SERIAL      NOT NULL,
    project_id    INTEGER     NOT NULL,
    strategy      allocationstrategy NOT NULL,
    interval_days INTEGER     NOT NULL,
    sample_days   INTEGER     NOT NULL,
    diagnostics   JSON        NOT NULL DEFAULT '{}'::json,
    created_at    TIMESTAMP   NOT NULL DEFAULT now(),
    updated_at    TIMESTAMP   NOT NULL DEFAULT now(),
    PRIMARY KEY (id),
    FOREIGN KEY (project_id) REFERENCES project (id) ON DELETE CASCADE
);
CREATE INDEX ix_allocation_profile_project_id
    ON allocation_profile (project_id);

-- 3.4 档案明细（资源 × 工序强度）
CREATE TABLE allocation_profile_entry (
    id          SERIAL  NOT NULL,
    project_id  INTEGER NOT NULL,
    profile_id  INTEGER NOT NULL,
    resource_id INTEGER NOT NULL,
    task_id     INTEGER NOT NULL,
    strength    FLOAT   NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT ck_profile_entry_strength CHECK (strength >= 0),
    CONSTRAINT uix_profile_entry
        UNIQUE (project_id, profile_id, resource_id, task_id),
    FOREIGN KEY (project_id)  REFERENCES project (id)            ON DELETE CASCADE,
    FOREIGN KEY (profile_id)  REFERENCES allocation_profile (id) ON DELETE CASCADE,
    FOREIGN KEY (resource_id) REFERENCES resource (id)           ON DELETE CASCADE,
    FOREIGN KEY (task_id)     REFERENCES task (id)               ON DELETE CASCADE
);
CREATE INDEX ix_allocation_profile_entry_project_id
    ON allocation_profile_entry (project_id);
CREATE INDEX ix_allocation_profile_entry_profile_id
    ON allocation_profile_entry (profile_id);

-- ---------- 4. alembic 版本登记（关键！否则下次 upgrade 会重复执行） ----------
-- 手动执行 DDL 后必须补上这条分支的版本记录，与已有 e010d3ba6090 并存（双头）
INSERT INTO alembic_version (version_num) VALUES ('c9d8e7f6a5b4');

COMMIT;
