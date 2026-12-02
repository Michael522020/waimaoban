-- 技能与知识库文档补上所属用户，便于按用户隔离。
-- 禁止修改已发布的 001_init.sql。

ALTER TABLE skills ADD COLUMN owner_id VARCHAR(36) REFERENCES users (id);
ALTER TABLE kb_docs ADD COLUMN owner_id VARCHAR(36) REFERENCES users (id);

CREATE INDEX idx_skills_owner ON skills (owner_id);
CREATE INDEX idx_kb_docs_owner ON kb_docs (owner_id);
