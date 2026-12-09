-- ============================================================================
-- 项目-区块-楼栋-工序 空间层级：手工建表 SQL（PostgreSQL）
--
-- 等价于以下 4 个 Alembic 迁移的合并结果：
--   b3e7a1c90d12  新建 block / building 表，task 增加 block_id / building_id
--   d9a4c2f71b35  block/building 增加概况字段
--   e5b8d3a61c47  block 增加施工分区字段（编号/负责人/计划日期）
--   a6c9e4b82d53  building 增加概况与碳排放/成本指标字段
--
-- 手工执行后请让 Alembic 跳过这 4 个迁移（二选一）：
--   方式一（推荐）：alembic stamp a6c9e4b82d53
--   方式二：UPDATE alembic_version SET version_num = 'a6c9e4b82d53';
-- ============================================================================

BEGIN;

-- ─── 区块（施工分区）表 ─────────────────────────────────────────────────────
CREATE TABLE block (
    id                          SERIAL PRIMARY KEY,
    project_id                  INTEGER NOT NULL
        REFERENCES project (id) ON DELETE CASCADE,
    name                        VARCHAR(100) NOT NULL,
    description                 VARCHAR(500),
    -- 施工分区字段
    code                        VARCHAR(50),           -- 分区编号，如 A区
    manager                     VARCHAR(50),           -- 分区负责人
    land_area                   DOUBLE PRECISION,      -- 占地面积（m²）
    underground_building_area   DOUBLE PRECISION,      -- 地下建筑面积（m²）
    aboveground_building_area   DOUBLE PRECISION,      -- 地上建筑面积（m²）
    planned_start_date          DATE,                  -- 计划开始日期
    planned_completion_date     DATE,                  -- 计划完成日期
    created_at                  TIMESTAMP NOT NULL DEFAULT now(),
    updated_at                  TIMESTAMP NOT NULL DEFAULT now(),
    CONSTRAINT uix_block_project_name UNIQUE (project_id, name)
);
CREATE INDEX ix_block_project_id ON block (project_id);

-- ─── 楼栋表 ────────────────────────────────────────────────────────────────
CREATE TABLE building (
    id                                  SERIAL PRIMARY KEY,
    project_id                          INTEGER NOT NULL
        REFERENCES project (id) ON DELETE CASCADE,
    block_id                            INTEGER
        REFERENCES block (id) ON DELETE SET NULL,
    name                                VARCHAR(100) NOT NULL,
    description                         VARCHAR(500),
    -- 建筑概况
    land_area                           DOUBLE PRECISION,  -- 占地面积（m²）
    building_area                       DOUBLE PRECISION,  -- 建筑面积（m²）
    underground_building_area           DOUBLE PRECISION,  -- 地下建筑面积（m²）
    aboveground_building_area           DOUBLE PRECISION,  -- 地上建筑面积（m²）
    building_type                       VARCHAR(20),       -- 建筑类型
    building_category                   VARCHAR(20),       -- 建筑分类（多层/高层/超高层）
    -- 结构概况
    structure_type                      VARCHAR(50),       -- 结构形式
    structural_safety_level             VARCHAR(20),       -- 结构安全等级
    foundation_design_level             VARCHAR(20),       -- 基础设计等级
    pile_foundation_design_level        VARCHAR(20),       -- 桩基设计等级
    fire_resistance_level               VARCHAR(20),       -- 建筑耐火等级
    seismic_fortification_intensity     VARCHAR(20),       -- 抗震设防烈度
    underground_waterproof_level        VARCHAR(20),       -- 地下工程防水等级
    prefabrication_rate                 DOUBLE PRECISION,  -- 装配率（%）
    design_service_life                 INTEGER,           -- 设计使用年限（年）
    aboveground_floors                  INTEGER,           -- 地上层数
    underground_floors                  INTEGER,           -- 地下层数
    building_height                     DOUBLE PRECISION,  -- 建筑高度（m）
    -- 碳排放指标（tCO₂e）
    construction_carbon_emission_limit  DOUBLE PRECISION,  -- 施工阶段碳排放总量指标
    carbon_emission_limit_production    DOUBLE PRECISION,  -- 建材生产阶段指标
    carbon_emission_limit_transport     DOUBLE PRECISION,  -- 建材运输阶段指标
    carbon_emission_limit_construction  DOUBLE PRECISION,  -- 建筑建造阶段指标
    -- 成本指标
    total_cost_limit                    DOUBLE PRECISION,  -- 施工阶段总成本指标（万元）
    created_at                          TIMESTAMP NOT NULL DEFAULT now(),
    updated_at                          TIMESTAMP NOT NULL DEFAULT now(),
    CONSTRAINT uix_building_project_name UNIQUE (project_id, name)
);
CREATE INDEX ix_building_project_id ON building (project_id);
CREATE INDEX ix_building_block_id ON building (block_id);

-- ─── 工序（task）增加可选空间关联 ──────────────────────────────────────────
ALTER TABLE task ADD COLUMN block_id INTEGER
    REFERENCES block (id) ON DELETE SET NULL;
ALTER TABLE task ADD COLUMN building_id INTEGER
    REFERENCES building (id) ON DELETE SET NULL;
CREATE INDEX ix_task_block_id ON task (block_id);
CREATE INDEX ix_task_building_id ON task (building_id);

-- ─── updated_at 自动更新触发器（复用已有函数） ─────────────────────────────
CREATE TRIGGER update_block_updated_at
    BEFORE UPDATE ON block
    FOR EACH ROW
EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER update_building_updated_at
    BEFORE UPDATE ON building
    FOR EACH ROW
EXECUTE FUNCTION update_updated_at_column();

COMMIT;

-- ─── 回滚（如需） ──────────────────────────────────────────────────────────
-- BEGIN;
-- DROP TRIGGER IF EXISTS update_building_updated_at ON building;
-- DROP TRIGGER IF EXISTS update_block_updated_at ON block;
-- DROP INDEX IF EXISTS ix_task_building_id;
-- DROP INDEX IF EXISTS ix_task_block_id;
-- ALTER TABLE task DROP COLUMN IF EXISTS building_id;
-- ALTER TABLE task DROP COLUMN IF EXISTS block_id;
-- DROP TABLE IF EXISTS building;
-- DROP TABLE IF EXISTS block;
-- COMMIT;
