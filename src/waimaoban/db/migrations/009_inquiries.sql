-- 询盘看板。禁止修改已发布的迁移。

CREATE TABLE inquiries (
    id VARCHAR(36) PRIMARY KEY,
    owner_id VARCHAR(36) NOT NULL,
    company TEXT NOT NULL,
    country TEXT NOT NULL DEFAULT (''),
    source TEXT NOT NULL DEFAULT (''),
    salesperson TEXT NOT NULL DEFAULT (''),
    summary TEXT NOT NULL DEFAULT (''),
    status VARCHAR(32) NOT NULL CHECK (
        status IN ('待处理', '处理中', '已报价', '已成交', '已流失')
    ),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX idx_inquiries_owner ON inquiries (owner_id, status);
