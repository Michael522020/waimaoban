-- 外贸全流程能力：开发信、询盘增强、订单履约、客诉闭环。
-- 禁止修改已发布的迁移脚本。
-- 注意：inquiries 表已由 009 建立，本迁移只做**扩展**（ALTER ADD COLUMN），
-- 不重建表，以保留既有数据与 CHECK 约束。

-- ---------- FR-20 开发信 ----------

CREATE TABLE devmail_contacts (
    id VARCHAR(36) PRIMARY KEY,
    owner_id VARCHAR(36) NOT NULL REFERENCES users (id),
    company TEXT NOT NULL,
    contact_name TEXT NOT NULL DEFAULT (''),
    country TEXT NOT NULL DEFAULT (''),
    timezone TEXT NOT NULL DEFAULT ('UTC'),
    email TEXT NOT NULL DEFAULT (''),
    language TEXT NOT NULL DEFAULT ('en'),
    notes TEXT NOT NULL DEFAULT (''),
    created_at TEXT NOT NULL
);

CREATE TABLE devmail_sequences (
    id VARCHAR(36) PRIMARY KEY,
    owner_id VARCHAR(36) NOT NULL REFERENCES users (id),
    name TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT ('active'),
    created_at TEXT NOT NULL
);

CREATE TABLE devmail_sequence_contacts (
    sequence_id VARCHAR(36) NOT NULL REFERENCES devmail_sequences (id),
    contact_id VARCHAR(36) NOT NULL REFERENCES devmail_contacts (id),
    PRIMARY KEY (sequence_id, contact_id)
);

CREATE TABLE devmail_steps (
    id VARCHAR(36) PRIMARY KEY,
    sequence_id VARCHAR(36) NOT NULL REFERENCES devmail_sequences (id),
    step_index INTEGER NOT NULL,
    day_offset INTEGER NOT NULL,
    angle TEXT NOT NULL,
    subject TEXT NOT NULL DEFAULT (''),
    body TEXT NOT NULL DEFAULT (''),
    created_at TEXT NOT NULL
);

CREATE TABLE devmail_sends (
    id VARCHAR(36) PRIMARY KEY,
    owner_id VARCHAR(36) NOT NULL REFERENCES users (id),
    contact_id VARCHAR(36) NOT NULL REFERENCES devmail_contacts (id),
    sequence_id VARCHAR(36) NOT NULL DEFAULT '',
    step_index INTEGER NOT NULL DEFAULT 0,
    subject TEXT NOT NULL DEFAULT (''),
    body TEXT NOT NULL DEFAULT (''),
    language TEXT NOT NULL DEFAULT ('en'),
    status TEXT NOT NULL DEFAULT ('draft'),
    scheduled_at TEXT NOT NULL DEFAULT (''),
    sent_at TEXT NOT NULL DEFAULT (''),
    delivered INTEGER NOT NULL DEFAULT 0,
    opened INTEGER NOT NULL DEFAULT 0,
    clicked INTEGER NOT NULL DEFAULT 0,
    replied INTEGER NOT NULL DEFAULT 0,
    bounced INTEGER NOT NULL DEFAULT 0,
    risk_flags TEXT NOT NULL DEFAULT ('[]'),
    missing_fields TEXT NOT NULL DEFAULT ('[]'),
    created_at TEXT NOT NULL
);

CREATE INDEX idx_devmail_sends_owner ON devmail_sends (owner_id);
CREATE INDEX idx_devmail_sends_contact ON devmail_sends (contact_id);
CREATE INDEX idx_devmail_contacts_owner ON devmail_contacts (owner_id);

-- ---------- FR-21 询盘增强（扩展 009 的 inquiries） ----------

ALTER TABLE inquiries ADD COLUMN channel TEXT NOT NULL DEFAULT ('');
ALTER TABLE inquiries ADD COLUMN contact_name TEXT NOT NULL DEFAULT ('');
ALTER TABLE inquiries ADD COLUMN subject TEXT NOT NULL DEFAULT ('');
ALTER TABLE inquiries ADD COLUMN body TEXT NOT NULL DEFAULT ('');
ALTER TABLE inquiries ADD COLUMN language TEXT NOT NULL DEFAULT ('');
ALTER TABLE inquiries ADD COLUMN inquiry_type VARCHAR(32) NOT NULL DEFAULT ('unknown');
ALTER TABLE inquiries ADD COLUMN type_reason TEXT NOT NULL DEFAULT ('');
ALTER TABLE inquiries ADD COLUMN type_confidence REAL NOT NULL DEFAULT 0;
ALTER TABLE inquiries ADD COLUMN customer_id VARCHAR(36) NOT NULL DEFAULT '';
ALTER TABLE inquiries ADD COLUMN background TEXT NOT NULL DEFAULT ('');
ALTER TABLE inquiries ADD COLUMN background_missing TEXT NOT NULL DEFAULT ('[]');
ALTER TABLE inquiries ADD COLUMN first_seen_at TEXT NOT NULL DEFAULT ('');
ALTER TABLE inquiries ADD COLUMN responded_at TEXT NOT NULL DEFAULT ('');

CREATE INDEX idx_inquiries_type ON inquiries (inquiry_type);

CREATE TABLE customer_profiles (
    id VARCHAR(36) PRIMARY KEY,
    owner_id VARCHAR(36) NOT NULL REFERENCES users (id),
    company TEXT NOT NULL,
    contact_name TEXT NOT NULL DEFAULT (''),
    country TEXT NOT NULL DEFAULT (''),
    source TEXT NOT NULL DEFAULT (''),
    grade TEXT NOT NULL DEFAULT ('C'),
    interests TEXT NOT NULL DEFAULT (''),
    notes TEXT NOT NULL DEFAULT (''),
    created_at TEXT NOT NULL
);

CREATE INDEX idx_customer_profiles_owner ON customer_profiles (owner_id);

-- ---------- FR-22 跟单履约与售后闭环 ----------

CREATE TABLE orders (
    id VARCHAR(36) PRIMARY KEY,
    owner_id VARCHAR(36) NOT NULL REFERENCES users (id),
    customer_id VARCHAR(36) NOT NULL DEFAULT '',
    order_no TEXT NOT NULL,
    product TEXT NOT NULL DEFAULT (''),
    amount TEXT NOT NULL DEFAULT (''),
    currency TEXT NOT NULL DEFAULT ('USD'),
    stage TEXT NOT NULL DEFAULT ('已下单'),
    payment_status TEXT NOT NULL DEFAULT ('未收款'),
    delivery_date TEXT NOT NULL DEFAULT (''),
    notes TEXT NOT NULL DEFAULT (''),
    created_at TEXT NOT NULL
);

CREATE TABLE order_milestones (
    id VARCHAR(36) PRIMARY KEY,
    order_id VARCHAR(36) NOT NULL REFERENCES orders (id),
    `key` TEXT NOT NULL,
    label TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT ('pending'),
    completed_at TEXT NOT NULL DEFAULT (''),
    note TEXT NOT NULL DEFAULT ('')
);

CREATE INDEX idx_order_milestones_order ON order_milestones (order_id);

CREATE TABLE complaints (
    id VARCHAR(36) PRIMARY KEY,
    owner_id VARCHAR(36) NOT NULL REFERENCES users (id),
    order_id VARCHAR(36) NOT NULL DEFAULT '',
    customer_id VARCHAR(36) NOT NULL DEFAULT '',
    title TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT ('品质'),
    impact TEXT NOT NULL DEFAULT (''),
    status TEXT NOT NULL DEFAULT ('已登记'),
    resolution TEXT NOT NULL DEFAULT (''),
    reply_draft TEXT NOT NULL DEFAULT (''),
    closed_at TEXT NOT NULL DEFAULT (''),
    created_at TEXT NOT NULL
);

CREATE TABLE complaint_actions (
    id VARCHAR(36) PRIMARY KEY,
    complaint_id VARCHAR(36) NOT NULL REFERENCES complaints (id),
    action TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT (''),
    created_at TEXT NOT NULL
);

CREATE INDEX idx_complaints_owner ON complaints (owner_id);
