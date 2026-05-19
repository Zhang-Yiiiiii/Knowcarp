# KnowCarp 接口契约文档

## 1. 文档目的

本文件用于冻结一期后端 message 格式，作为前端、推荐算法、部署和联调时的统一接口契约。

当前冻结版本：`v1`

冻结原则：

- 一期内不随意变更字段名。
- 若字段含义变化，应新增字段而不是复用旧字段。
- 若未来需要破坏性改动，应单独升级版本，而不是直接覆盖当前格式。

## 2. 基础约定

- 服务默认地址：`http://127.0.0.1:8011`
- 请求体编码：`application/json; charset=utf-8`
- 所有时间字段使用 ISO 8601 字符串
- 所有路径字段使用字符串
- 本文档中的路径示例均以仓库根目录为基准，使用相对路径表示

## 3. 接口列表

### 3.1 健康检查

`GET /health`

响应示例：

```json
{
  "status": "ok",
  "environment": "development"
}
```

字段说明：

- `status`：服务状态
- `environment`：运行环境

### 3.2 构建知识库索引

`POST /knowledge/build-index`

请求体：

```json
{
  "data_dir": "data/raw",
  "reset_index": true
}
```

请求字段：

- `data_dir`：可选，待导入的原始文档目录
- `reset_index`：可选，是否重建索引，默认 `true`

响应体：

```json
{
  "collection_name": "campus_knowledge",
  "source_dir": "data/raw",
  "document_count": 8,
  "indexed_at": "2026-05-19T10:00:00.000000"
}
```

响应字段：

- `collection_name`：逻辑索引名称
- `source_dir`：实际导入的数据目录
- `document_count`：本次导入的文档条数
- `indexed_at`：索引完成时间

### 3.3 问答接口

`POST /qa/ask`

请求体：

```json
{
  "question": "华南理工大学24级大学城 C10 221的宿舍长是谁？",
  "user_id": "frontend-demo-user"
}
```

请求字段：

- `question`：必填，问题文本，长度 2 到 500 字符
- `user_id`：可选，调用方用户标识，用于日志记录

响应体：

```json
{
  "question": "华南理工大学24级大学城 C10 221的宿舍长是谁？",
  "answer": "樊子谦",
  "mode": "rag+llm",
  "sources": [
    {
      "source_path": "data/raw/private_verification_faq.json",
      "file_name": "private_verification_faq.json",
      "snippet": "问题：华南理工大学24级大学城 C10 221的宿舍长是谁？ 答案：华南理工大学24级大学城 C10 221 的宿舍长是樊子谦。",
      "score": 0.95
    }
  ]
}
```

响应字段：

- `question`：原问题
- `answer`：最终回答
- `mode`：回答模式，固定为 `rag+llm` 或 `retrieval-only`
- `sources`：来源片段数组

`sources` 子字段：

- `source_path`：来源文件路径，本文档示例使用仓库相对路径
- `file_name`：来源文件名
- `snippet`：高相关文本片段
- `score`：相似度分数，可能为空

### 3.4 热点问题接口

`GET /qa/hot-questions?limit=10`

响应体：

```json
{
  "items": [
    {
      "question": "食堂几点关门？",
      "count": 3
    }
  ]
}
```

响应字段：

- `items`：热点问题数组
- `question`：问题文本
- `count`：出现次数

## 4. 错误响应约定

当请求失败时，当前服务遵循 FastAPI 默认错误格式：

```json
{
  "detail": "错误信息"
}
```

常见错误：

- `400`：请求参数不合法，或索引未构建
- `404`：数据目录不存在

## 5. 一期冻结的 message 结构

一期内冻结以下结构：

### 问答请求

```json
{
  "question": "string",
  "user_id": "string | null"
}
```

### 问答响应

```json
{
  "question": "string",
  "answer": "string",
  "mode": "rag+llm | retrieval-only",
  "sources": [
    {
      "source_path": "string",
      "file_name": "string",
      "snippet": "string",
      "score": "number | null"
    }
  ]
}
```

### 索引构建请求

```json
{
  "data_dir": "string | null",
  "reset_index": true
}
```

### 热点问题响应

```json
{
  "items": [
    {
      "question": "string",
      "count": 1
    }
  ]
}
```

## 6. 对接建议

- 前端对接时只依赖本文件中的字段，不要直接猜测后端内部实现。
- 若前端需要对 `mode` 做展示，建议将 `rag+llm` 显示为“智能回答”，`retrieval-only` 显示为“检索结果”。
- 若推荐算法模块需要复用问题日志，可直接读取热点接口，不要直接耦合日志文件。