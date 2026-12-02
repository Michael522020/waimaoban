-- 外贸伴控制面库初始结构。
-- 禁止修改本文件；后续表结构变更必须新增迁移脚本。

CREATE TABLE users (
    id VARCHAR(36) PRIMARY KEY,
    username VARCHAR(64) NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('admin', 'user')),
    created_at TEXT NOT NULL
);

CREATE TABLE models (
    id VARCHAR(36) PRIMARY KEY,
    provider TEXT NOT NULL,
    base_url TEXT NOT NULL DEFAULT (''),
    api_key_ref TEXT NOT NULL DEFAULT (''),
    model_name TEXT NOT NULL,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE experts (
    id VARCHAR(36) PRIMARY KEY,
    owner_id VARCHAR(36) NOT NULL REFERENCES users (id),
    name TEXT NOT NULL,
    soul_md TEXT NOT NULL DEFAULT (''),
    persona TEXT NOT NULL DEFAULT (''),
    model_id VARCHAR(36) REFERENCES models (id),
    workspace_path TEXT NOT NULL,
    shared INTEGER NOT NULL DEFAULT 0 CHECK (shared IN (0, 1)),
    status TEXT NOT NULL DEFAULT ('created') CHECK (
        status IN ('created', 'active', 'disabled', 'deleted')
    ),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE sessions (
    id VARCHAR(36) PRIMARY KEY,
    expert_id VARCHAR(36) NOT NULL REFERENCES experts (id),
    user_id VARCHAR(36) NOT NULL REFERENCES users (id),
    title TEXT NOT NULL DEFAULT (''),
    created_at TEXT NOT NULL
);

CREATE TABLE messages (
    id VARCHAR(36) PRIMARY KEY,
    session_id VARCHAR(36) NOT NULL REFERENCES sessions (id),
    role TEXT NOT NULL CHECK (role IN ('system', 'user', 'assistant', 'tool')),
    content TEXT NOT NULL DEFAULT (''),
    tool_calls_json TEXT NOT NULL DEFAULT ('[]'),
    refs_json TEXT NOT NULL DEFAULT ('[]'),
    status TEXT NOT NULL DEFAULT ('received') CHECK (
        status IN (
            'received',
            'routing',
            'context_building',
            'llm_streaming',
            'tool_pending',
            'approval_wait',
            'tool_done',
            'done',
            'failed'
        )
    ),
    usage_json TEXT NOT NULL DEFAULT ('{}'),
    created_at TEXT NOT NULL
);

CREATE TABLE memories (
    id VARCHAR(36) PRIMARY KEY,
    expert_id VARCHAR(36) NOT NULL REFERENCES experts (id),
    content TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT ('long_term'),
    created_at TEXT NOT NULL,
    FULLTEXT INDEX ft_memories (content) WITH PARSER ngram
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- MySQL 全文检索：FULLTEXT + ngram 分词器支持中文子串检索。
-- 用普通 InnoDB 表 + 显式 id 关联 memories，替代 SQLite 的 fts5 外部内容表与触发器。
CREATE TABLE memories_fts (
    id VARCHAR(36) NOT NULL,
    content TEXT NOT NULL,
    PRIMARY KEY (id),
    FULLTEXT INDEX ft_memories_content (content) WITH PARSER ngram
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE skills (
    id VARCHAR(36) PRIMARY KEY,
    name TEXT NOT NULL,
    path TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    expert_scope TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE kb_docs (
    id VARCHAR(36) PRIMARY KEY,
    kb_id VARCHAR(36) NOT NULL,
    file TEXT NOT NULL,
    hash TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE kb_chunks (
    doc_id VARCHAR(36) NOT NULL REFERENCES kb_docs (id),
    seq INTEGER NOT NULL,
    vec BLOB,
    text TEXT NOT NULL,
    PRIMARY KEY (doc_id, seq)
);

CREATE TABLE channels (
    id VARCHAR(36) PRIMARY KEY,
    type TEXT NOT NULL CHECK (type IN ('telegram', 'wechat')),
    expert_id VARCHAR(36) NOT NULL REFERENCES experts (id),
    credential_ref TEXT NOT NULL DEFAULT (''),
    status TEXT NOT NULL DEFAULT ('configuring') CHECK (
        status IN ('configuring', 'connecting', 'connected', 'reconnecting', 'disabled')
    ),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE cron_jobs (
    id VARCHAR(36) PRIMARY KEY,
    expert_id VARCHAR(36) NOT NULL REFERENCES experts (id),
    expr TEXT NOT NULL,
    prompt TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    next_run TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE approvals (
    id VARCHAR(36) PRIMARY KEY,
    tool_call_id VARCHAR(36) NOT NULL,
    status VARCHAR(32) NOT NULL DEFAULT ('pending') CHECK (
        status IN ('pending', 'approved', 'denied')
    ),
    expires_at TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE audit_log (
    id VARCHAR(36) PRIMARY KEY,
    user_id VARCHAR(36) REFERENCES users (id),
    tool TEXT NOT NULL,
    args_json TEXT NOT NULL DEFAULT ('{}'),
    result TEXT NOT NULL DEFAULT (''),
    created_at TEXT NOT NULL
);

CREATE INDEX idx_experts_owner ON experts (owner_id);
CREATE INDEX idx_sessions_expert ON sessions (expert_id);
CREATE INDEX idx_sessions_user ON sessions (user_id);
CREATE INDEX idx_messages_session ON messages (session_id);
CREATE INDEX idx_memories_expert ON memories (expert_id);
CREATE INDEX idx_kb_docs_kb ON kb_docs (kb_id);
CREATE INDEX idx_channels_expert ON channels (expert_id);
CREATE INDEX idx_cron_expert ON cron_jobs (expert_id);
CREATE INDEX idx_approvals_status ON approvals (status);
CREATE INDEX idx_audit_user ON audit_log (user_id);
