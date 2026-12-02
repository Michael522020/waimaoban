-- 通道补上失败次数、最近错误和所属用户。不接入具体 IM 驱动。
-- 禁止修改已发布的 001 至 006。

ALTER TABLE channels ADD COLUMN owner_id VARCHAR(36) NOT NULL DEFAULT '';
ALTER TABLE channels ADD COLUMN last_error TEXT NOT NULL DEFAULT ('');
ALTER TABLE channels ADD COLUMN fail_count INTEGER NOT NULL DEFAULT 0;
