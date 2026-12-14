-- =============================================================
-- 一次性数据修复：将 task.block_id 残留关联同步到 task_block 多对多表
-- 适用场景：
--   1. 已执行过 b4c8d2e6f901 迁移，但之后又有旧版本后端或手工 SQL 写入了 task.block_id
--   2. 数据库中仍保留 task.block_id 列，且部分行 block_id 非空但 task_block 无记录
-- 注意：若尚未执行 b4c8d2e6f901，直接运行 `alembic upgrade head` 即可自动完成迁移。
-- =============================================================

BEGIN;

-- 1. 若 task.block_id 列仍存在，将其非空值合并进 task_block（已存在的关联自动跳过）
DO $$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM information_schema.columns
        WHERE table_name = 'task' AND column_name = 'block_id'
    ) THEN
        INSERT INTO task_block (project_id, task_id, block_id, created_at, updated_at)
        SELECT t.project_id, t.id, t.block_id, now(), now()
        FROM task t
        JOIN block b ON b.id = t.block_id AND b.project_id = t.project_id
        WHERE t.block_id IS NOT NULL
        ON CONFLICT ON CONSTRAINT uix_task_block DO NOTHING;
    END IF;
END $$;

COMMIT;

-- 2. 核对：查看仍未关联任何区块/楼栋的工序（如需排查）
-- SELECT id, project_id, code, name, building_id
-- FROM task t
-- WHERE building_id IS NULL
--   AND NOT EXISTS (SELECT 1 FROM task_block tb WHERE tb.task_id = t.id);
