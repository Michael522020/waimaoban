ALTER TABLE cron_jobs ADD COLUMN name TEXT NOT NULL DEFAULT ('');
ALTER TABLE cron_jobs ADD COLUMN owner_id VARCHAR(36) NOT NULL DEFAULT '';
ALTER TABLE cron_jobs ADD COLUMN last_error TEXT NOT NULL DEFAULT ('');

CREATE TABLE notifications (
    id VARCHAR(36) PRIMARY KEY,
    user_id VARCHAR(36) NOT NULL REFERENCES users (id),
    job_id VARCHAR(36) NOT NULL DEFAULT '',
    expert_id VARCHAR(36) NOT NULL DEFAULT '',
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    level VARCHAR(16) NOT NULL DEFAULT ('info') CHECK (level IN ('info', 'error')),
    created_at VARCHAR(64) NOT NULL
);

CREATE INDEX idx_notifications_user ON notifications (user_id, created_at);
