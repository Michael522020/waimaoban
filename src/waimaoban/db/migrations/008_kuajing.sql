-- 跨境包：跟踪卡、信号、周报检索、素材与视频用量。
-- 禁止修改已发布的迁移。

CREATE TABLE radar_cards (
    id VARCHAR(36) PRIMARY KEY,
    owner_id VARCHAR(36) NOT NULL,
    keyword TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT (''),
    created_at TEXT NOT NULL
);

CREATE TABLE radar_signals (
    id VARCHAR(36) PRIMARY KEY,
    card_id VARCHAR(36) NOT NULL REFERENCES radar_cards (id),
    dimension TEXT NOT NULL,
    value REAL,
    missing INTEGER NOT NULL DEFAULT 0 CHECK (missing IN (0, 1)),
    note TEXT NOT NULL DEFAULT (''),
    observed_at TEXT NOT NULL
);

CREATE TABLE radar_reports_fts (
    card_id VARCHAR(36) NOT NULL,
    body TEXT NOT NULL,
    KEY idx_radar_reports_card (card_id),
    FULLTEXT INDEX ft_radar_body (body) WITH PARSER ngram
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE media_assets (
    id VARCHAR(36) PRIMARY KEY,
    owner_id VARCHAR(36) NOT NULL,
    expert_id VARCHAR(36) NOT NULL DEFAULT '',
    kind TEXT NOT NULL,
    path TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    provider TEXT NOT NULL DEFAULT (''),
    units REAL NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE video_usage (
    id VARCHAR(36) PRIMARY KEY,
    owner_id VARCHAR(36) NOT NULL,
    provider TEXT NOT NULL,
    units REAL NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX idx_radar_owner ON radar_cards (owner_id);
CREATE INDEX idx_radar_signals_card ON radar_signals (card_id);
CREATE INDEX idx_media_owner ON media_assets (owner_id);
