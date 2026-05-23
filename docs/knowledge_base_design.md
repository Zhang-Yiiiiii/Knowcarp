# KnowCarp 知识库设计方案

## 1. 定位

KnowCarp 知识库 = **结构化存储 + 全文检索**，不包含 RAG 检索和 Agent 对话。

上游：爬虫采集的原始数据（`resource/`）  
下游：RAG 模块直接 SELECT 查询全文

## 2. 技术选型

SQLite（单文件 `data/KnowCarp.db`）

| 理由 | 说明 |
|------|------|
| 零配置 | Python 内置 `sqlite3`，无需安装服务 |
| 文件级 | 一个 .db 文件即整个库，备份/迁移方便 |
| FTS5 | 内置全文搜索引擎，中文分词可用 jieba 插件 |
| 够用 | 万级文档量，SQLite 完全胜任 |

## 3. Schema

### 3.1 ER 图

```
sources 1 ──── N documents
```

### 3.2 表结构

```sql
-- 来源表：记录数据的发布账号/站点
CREATE TABLE sources (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL UNIQUE,     -- 如 '教务处-通知公告', '鲤工包打听'
    source_type TEXT NOT NULL,            -- 'official_website' | 'wechat' | 'faq' | 'guide'
    base_url    TEXT,                     -- 来源首页 URL
    created_at  TEXT DEFAULT (datetime('now'))
);

-- 文档表：每条知识
CREATE TABLE documents (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id       INTEGER REFERENCES sources(id),
    title           TEXT NOT NULL,
    url             TEXT,                 -- 原始文章 URL
    content         TEXT NOT NULL,        -- 清洗后的正文全文
    content_length  INTEGER,
    category        TEXT,                 -- 文章所属分类
    keywords        TEXT,                 -- JSON 数组字符串
    publish_date    TEXT,                 -- 原文发布日期
    collected_at    TEXT,                 -- 采集时间
    created_at      TEXT DEFAULT (datetime('now'))
);

-- 全文索引（虚拟表）
CREATE VIRTUAL TABLE documents_fts USING fts5(
    title,
    content,
    content=documents,                    -- 关联到 documents 主表
    content_rowid=id,
    tokenize='unicode61'                  -- 后续可换成 jieba 分词
);

-- 触发器：保持 FTS 与主表同步
CREATE TRIGGER documents_ai AFTER INSERT ON documents BEGIN
    INSERT INTO documents_fts(rowid, title, content)
    VALUES (new.id, new.title, new.content);
END;

CREATE TRIGGER documents_ad AFTER DELETE ON documents BEGIN
    INSERT INTO documents_fts(documents_fts, rowid, title, content)
    VALUES ('delete', old.id, old.title, old.content);
END;

CREATE TRIGGER documents_au AFTER UPDATE ON documents BEGIN
    INSERT INTO documents_fts(documents_fts, rowid, title, content)
    VALUES ('delete', old.id, old.title, old.content);
    INSERT INTO documents_fts(rowid, title, content)
    VALUES (new.id, new.title, new.content);
END;
```

### 3.3 索引

```sql
CREATE INDEX idx_documents_source_id ON documents(source_id);
CREATE INDEX idx_documents_category ON documents(category);
CREATE INDEX idx_documents_publish_date ON documents(publish_date);
CREATE INDEX idx_sources_type ON sources(source_type);
```

## 4. 数据流

```
resource/scut/pages/**/meta.json  ──┐
resource/wechat/pages/**/meta.json ──┤
data/knowledge_base.json           ──┘
         │
         ▼
    migrate.py（一次性迁移脚本）
         │
         ├── INSERT INTO sources (去重)
         └── INSERT INTO documents (逐条)
         │
         ▼
    data/KnowCarp.db
```

## 5. 查询示例

```sql
-- 全文搜索
SELECT content FROM documents_fts
WHERE documents_fts MATCH '校车 发车 时间'
ORDER BY rank;

-- 按来源类型搜
SELECT title, content
FROM documents d JOIN sources s ON d.source_id = s.id
WHERE s.source_type = 'wechat';

-- 按分类 + 时间范围
SELECT title, publish_date, content
FROM documents
WHERE category = '教务处-通知公告'
  AND publish_date >= '2025-01-01'
ORDER BY publish_date DESC;

-- 模糊搜索标题
SELECT title, url FROM documents
WHERE title LIKE '%图书馆%';

-- 统计各来源文档数
SELECT s.name, COUNT(*) AS cnt
FROM sources s JOIN documents d ON s.source_id = d.id
GROUP BY s.name ORDER BY cnt DESC;
```

## 6. 模块结构

```
src/database/
├── __init__.py
├── schema.py        # CREATE TABLE + 索引 + 触发器
├── migrate.py       # resource/ → SQLite 一次性迁移
└── query.py         # 常用查询封装
```

## 7. 待讨论

- [ ] 中文分词：`unicode61` 对中文支持一般，是否换成 jieba + `jieba_tokenizer`？
- [ ] content 字段：存清洗后的纯文本 OR 也保留原始 HTML？
- [ ] 是否在迁移时做去重/清洗，还是保持原样？
- [ ] 分块表（chunks）要现在就建还是留给下游 RAG 模块？
