-- MCP 服务登记与专家绑定。禁止修改已发布的 001–004。

CREATE TABLE mcp_servers (
    id VARCHAR(36) PRIMARY KEY,
    name TEXT NOT NULL,
    transport TEXT NOT NULL CHECK (transport IN ('stdio', 'http')),
    command TEXT NOT NULL DEFAULT (''),
    args_json TEXT NOT NULL DEFAULT ('[]'),
    url TEXT NOT NULL DEFAULT (''),
    credential_ref TEXT NOT NULL DEFAULT (''),
    enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    require_approval INTEGER NOT NULL DEFAULT 0 CHECK (require_approval IN (0, 1)),
    owner_id VARCHAR(36) REFERENCES users (id),
    status TEXT NOT NULL DEFAULT ('configuring'),
    last_error TEXT NOT NULL DEFAULT (''),
    fail_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE mcp_bindings (
    server_id VARCHAR(36) NOT NULL REFERENCES mcp_servers (id) ON DELETE CASCADE,
    expert_id VARCHAR(36) NOT NULL,
    PRIMARY KEY (server_id, expert_id)
);

CREATE INDEX idx_mcp_owner ON mcp_servers (owner_id);
CREATE INDEX idx_mcp_bindings_expert ON mcp_bindings (expert_id);
