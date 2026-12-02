-- 工作台（行业包）相关字段。
-- 禁止修改已发布的迁移脚本。

-- 用户默认工作台偏好（存 JSON 文本，空字符串表示尚未选择）。
ALTER TABLE users ADD COLUMN preferences_json TEXT NOT NULL DEFAULT ('');

-- 资源所属工作台（可空，空表示通用资源，两个工作台均可见）。
ALTER TABLE experts ADD COLUMN profile VARCHAR(32);
ALTER TABLE skills ADD COLUMN profile VARCHAR(32);
ALTER TABLE kb_docs ADD COLUMN profile VARCHAR(32);

CREATE INDEX idx_experts_profile ON experts (profile);
CREATE INDEX idx_skills_profile ON skills (profile);
CREATE INDEX idx_kb_docs_profile ON kb_docs (profile);
