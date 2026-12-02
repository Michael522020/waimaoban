-- 审批单补上所属用户、专家、工具名和参数，便于按人过滤并在页面展示。
-- 禁止修改已发布的 001_init.sql 与 002_owner_scope.sql。

ALTER TABLE approvals ADD COLUMN user_id VARCHAR(36) REFERENCES users (id);
ALTER TABLE approvals ADD COLUMN expert_id VARCHAR(36) NOT NULL DEFAULT '';
ALTER TABLE approvals ADD COLUMN tool TEXT NOT NULL DEFAULT ('');
ALTER TABLE approvals ADD COLUMN args_json TEXT NOT NULL DEFAULT ('{}');

CREATE INDEX idx_approvals_user ON approvals (user_id);
