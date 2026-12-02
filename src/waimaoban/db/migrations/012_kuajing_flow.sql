-- 跨境电商全流程能力：开店合规、选品测款、Listing 运营、客服评价、库存补货、财务复盘。
-- 禁止修改已发布的迁移脚本。

-- ---------- FR-K07 开店与合规 ----------

CREATE TABLE store_accounts (
    id VARCHAR(36) PRIMARY KEY,
    owner_id VARCHAR(36) NOT NULL REFERENCES users (id),
    platform TEXT NOT NULL,
    site TEXT NOT NULL DEFAULT (''),
    region TEXT NOT NULL DEFAULT (''),
    status TEXT NOT NULL DEFAULT ('筹备中'),
    checklist TEXT NOT NULL DEFAULT ('[]'),
    compliance_json TEXT NOT NULL DEFAULT ('{}'),
    notes TEXT NOT NULL DEFAULT (''),
    created_at TEXT NOT NULL
);

CREATE INDEX idx_store_accounts_owner ON store_accounts (owner_id);

-- ---------- FR-K08 选品与测款 ----------

CREATE TABLE product_candidates (
    id VARCHAR(36) PRIMARY KEY,
    owner_id VARCHAR(36) NOT NULL REFERENCES users (id),
    keyword TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT (''),
    market_score REAL NOT NULL DEFAULT 0,
    competition_score REAL NOT NULL DEFAULT 0,
    profit_score REAL NOT NULL DEFAULT 0,
    risk_score REAL NOT NULL DEFAULT 0,
    total_score REAL NOT NULL DEFAULT 0,
    reasons TEXT NOT NULL DEFAULT ('[]'),
    missing TEXT NOT NULL DEFAULT ('[]'),
    status TEXT NOT NULL DEFAULT ('候选'),
    created_at TEXT NOT NULL
);

CREATE INDEX idx_product_candidates_owner ON product_candidates (owner_id);

CREATE TABLE product_tests (
    id VARCHAR(36) PRIMARY KEY,
    candidate_id VARCHAR(36) NOT NULL REFERENCES product_candidates (id),
    owner_id VARCHAR(36) NOT NULL REFERENCES users (id),
    quantity INTEGER NOT NULL DEFAULT 0,
    budget TEXT NOT NULL DEFAULT (''),
    metrics TEXT NOT NULL DEFAULT ('[]'),
    stop_loss TEXT NOT NULL DEFAULT (''),
    scale_up TEXT NOT NULL DEFAULT (''),
    created_at TEXT NOT NULL
);

-- ---------- FR-K09 商品与 Listing ----------

CREATE TABLE listings (
    id VARCHAR(36) PRIMARY KEY,
    owner_id VARCHAR(36) NOT NULL REFERENCES users (id),
    sku TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT (''),
    bullets TEXT NOT NULL DEFAULT ('[]'),
    description TEXT NOT NULL DEFAULT (''),
    keywords TEXT NOT NULL DEFAULT ('[]'),
    compliance_json TEXT NOT NULL DEFAULT ('{}'),
    status TEXT NOT NULL DEFAULT ('草稿'),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX idx_listings_owner ON listings (owner_id);

CREATE TABLE listing_promotions (
    id VARCHAR(36) PRIMARY KEY,
    owner_id VARCHAR(36) NOT NULL REFERENCES users (id),
    listing_id VARCHAR(36) NOT NULL REFERENCES listings (id),
    promotion_type TEXT NOT NULL,
    start_date TEXT NOT NULL DEFAULT (''),
    end_date TEXT NOT NULL DEFAULT (''),
    note TEXT NOT NULL DEFAULT (''),
    created_at TEXT NOT NULL
);

-- ---------- FR-K10 客服与评价 ----------

CREATE TABLE buyer_messages (
    id VARCHAR(36) PRIMARY KEY,
    owner_id VARCHAR(36) NOT NULL REFERENCES users (id),
    platform TEXT NOT NULL DEFAULT (''),
    subject TEXT NOT NULL DEFAULT (''),
    body TEXT NOT NULL DEFAULT (''),
    language TEXT NOT NULL DEFAULT (''),
    sentiment TEXT NOT NULL DEFAULT ('中性'),
    reply_draft TEXT NOT NULL DEFAULT (''),
    status TEXT NOT NULL DEFAULT ('待回复'),
    created_at TEXT NOT NULL
);

CREATE INDEX idx_buyer_messages_owner ON buyer_messages (owner_id);

CREATE TABLE reviews (
    id VARCHAR(36) PRIMARY KEY,
    owner_id VARCHAR(36) NOT NULL REFERENCES users (id),
    listing_id VARCHAR(36) NOT NULL DEFAULT '',
    rating INTEGER NOT NULL DEFAULT 0,
    content TEXT NOT NULL DEFAULT (''),
    category TEXT NOT NULL DEFAULT ('其他'),
    created_at TEXT NOT NULL
);

CREATE INDEX idx_reviews_owner ON reviews (owner_id);

CREATE TABLE voc_insights (
    id VARCHAR(36) PRIMARY KEY,
    owner_id VARCHAR(36) NOT NULL REFERENCES users (id),
    scope TEXT NOT NULL DEFAULT (''),
    top_painpoints TEXT NOT NULL DEFAULT ('[]'),
    improvements TEXT NOT NULL DEFAULT ('[]'),
    created_at TEXT NOT NULL
);

-- ---------- FR-K11 库存与补货 ----------

CREATE TABLE skus (
    id VARCHAR(36) PRIMARY KEY,
    owner_id VARCHAR(36) NOT NULL REFERENCES users (id),
    sku TEXT NOT NULL,
    product TEXT NOT NULL DEFAULT (''),
    site TEXT NOT NULL DEFAULT (''),
    warehouse TEXT NOT NULL DEFAULT (''),
    stock INTEGER NOT NULL DEFAULT 0,
    in_transit INTEGER NOT NULL DEFAULT 0,
    daily_sales REAL NOT NULL DEFAULT 0,
    age_days INTEGER NOT NULL DEFAULT 0,
    lead_time_days INTEGER NOT NULL DEFAULT 0,
    cost TEXT NOT NULL DEFAULT (''),
    created_at TEXT NOT NULL
);

CREATE INDEX idx_skus_owner ON skus (owner_id);

CREATE TABLE restock_plans (
    id VARCHAR(36) PRIMARY KEY,
    owner_id VARCHAR(36) NOT NULL REFERENCES users (id),
    sku_id VARCHAR(36) NOT NULL REFERENCES skus (id),
    suggestion INTEGER NOT NULL DEFAULT 0,
    suggest_at TEXT NOT NULL DEFAULT (''),
    days_left REAL NOT NULL DEFAULT 0,
    reason TEXT NOT NULL DEFAULT (''),
    created_at TEXT NOT NULL
);

CREATE TABLE returns_log (
    id VARCHAR(36) PRIMARY KEY,
    owner_id VARCHAR(36) NOT NULL REFERENCES users (id),
    sku TEXT NOT NULL DEFAULT (''),
    order_no TEXT NOT NULL DEFAULT (''),
    reason TEXT NOT NULL DEFAULT (''),
    disposition TEXT NOT NULL DEFAULT ('待判定'),
    quantity INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

-- ---------- FR-K12 财务与复盘 ----------

CREATE TABLE settlements (
    id VARCHAR(36) PRIMARY KEY,
    owner_id VARCHAR(36) NOT NULL REFERENCES users (id),
    period TEXT NOT NULL DEFAULT (''),
    gross TEXT NOT NULL DEFAULT ('0'),
    refund TEXT NOT NULL DEFAULT ('0'),
    commission TEXT NOT NULL DEFAULT ('0'),
    storage_fee TEXT NOT NULL DEFAULT ('0'),
    ad_cost TEXT NOT NULL DEFAULT ('0'),
    logistics TEXT NOT NULL DEFAULT ('0'),
    currency TEXT NOT NULL DEFAULT ('USD'),
    rate_note TEXT NOT NULL DEFAULT (''),
    created_at TEXT NOT NULL
);

CREATE INDEX idx_settlements_owner ON settlements (owner_id);

CREATE TABLE sku_profit (
    id VARCHAR(36) PRIMARY KEY,
    owner_id VARCHAR(36) NOT NULL REFERENCES users (id),
    sku TEXT NOT NULL,
    revenue TEXT NOT NULL DEFAULT ('0'),
    purchase TEXT NOT NULL DEFAULT (''),
    freight TEXT NOT NULL DEFAULT (''),
    commission TEXT NOT NULL DEFAULT (''),
    ad TEXT NOT NULL DEFAULT (''),
    return_loss TEXT NOT NULL DEFAULT (''),
    currency TEXT NOT NULL DEFAULT ('USD'),
    rate_note TEXT NOT NULL DEFAULT (''),
    missing_costs TEXT NOT NULL DEFAULT ('[]'),
    created_at TEXT NOT NULL
);

CREATE INDEX idx_sku_profit_owner ON sku_profit (owner_id);
