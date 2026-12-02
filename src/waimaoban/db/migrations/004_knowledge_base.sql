-- 知识库本体、摄取状态。禁止修改已发布的 001/002/003。

CREATE TABLE knowledge_bases (
    id VARCHAR(36) PRIMARY KEY,
    name TEXT NOT NULL,
    owner_id VARCHAR(36) REFERENCES users (id),
    shared INTEGER NOT NULL DEFAULT 0 CHECK (shared IN (0, 1)),
    embedding_model_id VARCHAR(36) NOT NULL DEFAULT '',
    embed_dim INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

ALTER TABLE kb_docs ADD COLUMN status TEXT NOT NULL DEFAULT ('pending');
ALTER TABLE kb_docs ADD COLUMN job_id VARCHAR(36) NOT NULL DEFAULT '';
ALTER TABLE kb_docs ADD COLUMN error TEXT NOT NULL DEFAULT ('');
ALTER TABLE kb_docs ADD COLUMN filename TEXT NOT NULL DEFAULT ('');

CREATE INDEX idx_kb_owner ON knowledge_bases (owner_id);
CREATE INDEX idx_kb_docs_job ON kb_docs (job_id);
