# KnowCarp 接口契约文档

## 1. 文档目的

本文件定义当前版本的对外 HTTP 接口格式，供前端、部署和联调使用。

当前版本：`v2`

当前版本不兼容旧的单轮 `question/answer` 接口，统一切换为“消息 + 会话”
聊天协议。

## 2. 基础约定

- 服务默认地址：`http://127.0.0.1:8011`
- 请求体编码：`application/json; charset=utf-8`
- 流式接口响应类型：`text/event-stream`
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

### 3.3 同步聊天接口

`POST /chat/messages`

请求体：

```json
{
  "conversation_id": "conv-demo-001",
  "user_id": "frontend-demo-user",
  "message": {
    "message_id": "msg-user-001",
    "role": "user",
    "content": "图书馆借阅区什么时候关门？"
  },
  "stream": false,
  "knowledge_base_id": "campus_knowledge"
}
```

请求字段：

- `conversation_id`：可选，会话 ID；为空时由服务端生成
- `user_id`：可选，调用方用户标识，用于日志记录
- `message.message_id`：可选，当前用户消息 ID；为空时由服务端生成
- `message.role`：固定为 `user`
- `message.content`：必填，消息文本，长度 2 到 4000 字符
- `stream`：同步接口必须为 `false` 或省略；若为 `true`，应改调流式接口
- `knowledge_base_id`：可选，当前版本仅支持默认值 `campus_knowledge`

响应体：

```json
{
  "conversation_id": "conv-demo-001",
  "message": {
    "message_id": "msg-asst-001",
    "role": "assistant",
    "content": "图书馆借阅区开放时间为 8:00 至 22:00。",
    "created_at": "2026-05-20T10:00:00.000000+00:00",
    "parent_message_id": "msg-user-001"
  },
  "mode": "rag+llm",
  "knowledge_base_id": "campus_knowledge",
  "sources": [
    {
      "source_path": "data/raw/campus_guide.md",
      "file_name": "campus_guide.md",
      "snippet": "图书馆周一到周日均开放，自习区开放时间为 6:30 至 23:00，借阅区开放时间为 8:00 至 22:00。",
      "score": 0.91
    }
  ],
  "finish_reason": "stop"
}
```

响应字段：

- `conversation_id`：会话 ID，同时也是服务端 checkpoint 的线程标识
- `message`：本轮 assistant 消息对象
- `message.message_id`：assistant 消息 ID
- `message.role`：固定为 `assistant`
- `message.content`：assistant 消息正文
- `message.created_at`：生成时间
- `message.parent_message_id`：当前 assistant 回复所对应的用户消息 ID
- `mode`：回答模式，固定为 `rag+llm` 或 `retrieval-only`
- `knowledge_base_id`：本次使用的知识库 ID
- `sources`：来源片段数组
- `finish_reason`：结束原因，当前固定为 `stop`

### 3.4 流式聊天接口

`POST /chat/messages/stream`

请求体结构与 `POST /chat/messages` 相同，但接口会以 SSE 形式返回事件流。

当前会发出的事件类型：

#### `conversation.started`

```text
event: conversation.started
data: {"conversation_id":"conv-demo-001","user_message_id":"msg-user-001","assistant_message_id":"msg-asst-001","knowledge_base_id":"campus_knowledge","mode":"rag+llm"}
```

#### `message.delta`

```text
event: message.delta
data: {"conversation_id":"conv-demo-001","message_id":"msg-asst-001","delta":"图书馆借阅区开放到 22:00。"}
```

#### `message.completed`

```text
event: message.completed
data: {"conversation_id":"conv-demo-001","message":{"message_id":"msg-asst-001","role":"assistant","content":"图书馆借阅区开放到 22:00。","created_at":"2026-05-20T10:00:00.000000+00:00","parent_message_id":"msg-user-001"},"mode":"rag+llm","knowledge_base_id":"campus_knowledge","sources":[],"finish_reason":"stop"}
```

#### `error`

```text
event: error
data: {"detail":"错误信息"}
```

说明：

- `message.delta` 只承载新增文本片段，前端需自行拼接完整回答
- `message.completed` 的 `data` 结构与同步聊天接口响应体一致
- 流式接口中的运行时错误以 `error` 事件返回，而不是 HTTP 4xx/5xx 响应体

### 3.5 会话列表接口

`GET /chat/conversations?user_id=frontend-demo-user&limit=10`

查询参数：

- `user_id`：可选，按调用方用户标识过滤会话
- `limit`：可选，返回数量上限，默认 `20`，最大 `100`

响应体：

```json
{
  "items": [
    {
      "conversation_id": "conv-demo-001",
      "user_id": "frontend-demo-user",
      "knowledge_base_id": "campus_knowledge",
      "title": "图书馆借阅区什么时候关门？",
      "created_at": "2026-05-20T10:00:00.000000+00:00",
      "updated_at": "2026-05-20T10:01:00.000000+00:00",
      "last_message_at": "2026-05-20T10:01:00.000000+00:00",
      "last_message_preview": "图书馆借阅区开放时间为 8:00 至 22:00。",
      "message_count": 2
    }
  ]
}
```

### 3.6 会话消息历史接口

`GET /chat/conversations/{conversation_id}/messages`

响应体：

```json
{
  "conversation_id": "conv-demo-001",
  "user_id": "frontend-demo-user",
  "knowledge_base_id": "campus_knowledge",
  "title": "图书馆借阅区什么时候关门？",
  "created_at": "2026-05-20T10:00:00.000000+00:00",
  "updated_at": "2026-05-20T10:01:00.000000+00:00",
  "messages": [
    {
      "message_id": "msg-user-001",
      "role": "user",
      "content": "图书馆借阅区什么时候关门？",
      "created_at": "2026-05-20T10:00:00.000000+00:00",
      "parent_message_id": null,
      "mode": null,
      "sources": []
    },
    {
      "message_id": "msg-asst-001",
      "role": "assistant",
      "content": "图书馆借阅区开放时间为 8:00 至 22:00。",
      "created_at": "2026-05-20T10:01:00.000000+00:00",
      "parent_message_id": "msg-user-001",
      "mode": "rag+llm",
      "sources": []
    }
  ]
}
```

### 3.7 热点问题接口

`GET /qa/hot-questions?limit=10`

基于查询日志（JSONL）的**精确文本**计数，相同字面的问题才会合并。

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

### 3.8 排行榜接口（"问的最多"）

`GET /reco/leaderboard?window=daily&limit=10`

把同学最近的提问按**语义**聚成榜单（区别于 3.7 的纯字面计数）：不同措辞、
错别字、口语化前缀的同一问题会合并为一条，并生成口语化的热搜式标题。

查询参数：

- `window`：`daily` | `weekly` | `monthly`，默认 `daily`。分别回溯 1 / 7 / 30 天。
- `limit`：返回条目数，`1..50`，默认 `10`。

实现要点（详见 §6 与 `docs/recommendation-design.md`）：

- 数据源是 SQLite `messages` 表里的真实用户提问（`role='user'`）。
- 流水线：清洗去噪 → LLM 判定并剔除含 PII 的问题 → LLM 给每条打
  `(entity, event)` 标签并据此聚类 → 同人去重 + 时间衰减 + 动态阈值排序 →
  LLM 生成簇标题。
- 计算在**后台任务**中每 2 小时跑一次，结果写入快照表；本接口只读最新快照，
  因此响应是 O(1) 查表，不会在请求线程触发 LLM 调用。
- 快照不存在（服务刚启动 / 后台任务尚未跑完 / LLM 全不可用）时返回
  `items: []` 而非报错。

响应体：

```json
{
  "window": "daily",
  "data_source": "real",
  "computed_at": "2026-05-23T11:19:54.536291+00:00",
  "items": [
    {
      "rank": 1,
      "representative": "图书馆几点关门",
      "count": 4,
      "sample_question": "图书馆几点关门"
    }
  ]
}
```

字段说明：

- `data_source`：`real`（真实提问聚合）或 `synthetic`（兜底）；空快照标 `real`。
- `computed_at`：快照计算时间（ISO 8601，UTC）；无快照时为 `null`。前端据此
  显示"X 小时前更新"。
- `representative`：榜单展示标题（口语化整句，非关键词堆叠）。
- `count`：同人去重后的热度计数（同一用户重复问只计一次）。
- `sample_question`：点击条目后填入聊天输入框的样例问题。

## 4. 错误响应约定

同步接口失败时，服务遵循 FastAPI 默认错误格式：

```json
{
  "detail": "错误信息"
}
```

常见错误：

- `400`：请求参数不合法、知识库 ID 不支持、或同步接口错误传入 `stream=true`
- `404`：数据目录不存在，或会话 ID 不存在

## 5. 当前冻结的数据结构

### 聊天请求

```json
{
  "conversation_id": "string | null",
  "user_id": "string | null",
  "message": {
    "message_id": "string | null",
    "role": "user",
    "content": "string"
  },
  "stream": false,
  "knowledge_base_id": "string | null"
}
```

### 聊天响应

```json
{
  "conversation_id": "string",
  "message": {
    "message_id": "string",
    "role": "assistant",
    "content": "string",
    "created_at": "datetime",
    "parent_message_id": "string"
  },
  "mode": "rag+llm | retrieval-only",
  "knowledge_base_id": "string",
  "sources": [
    {
      "source_path": "string",
      "file_name": "string",
      "snippet": "string",
      "score": "number | null"
    }
  ],
  "finish_reason": "string"
}
```

### 流式事件

```json
{
  "event": "conversation.started | message.delta | message.completed | error",
  "data": {}
}
```

### 会话列表响应

```json
{
  "items": [
    {
      "conversation_id": "string",
      "user_id": "string | null",
      "knowledge_base_id": "string",
      "title": "string",
      "created_at": "datetime",
      "updated_at": "datetime",
      "last_message_at": "datetime",
      "last_message_preview": "string",
      "message_count": "integer"
    }
  ]
}
```

### 会话消息历史响应

```json
{
  "conversation_id": "string",
  "user_id": "string | null",
  "knowledge_base_id": "string",
  "title": "string",
  "created_at": "datetime",
  "updated_at": "datetime",
  "messages": [
    {
      "message_id": "string",
      "role": "user | assistant",
      "content": "string",
      "created_at": "datetime",
      "parent_message_id": "string | null",
      "mode": "string | null",
      "sources": []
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

### 排行榜响应

```json
{
  "window": "daily | weekly | monthly",
  "data_source": "real | synthetic",
  "computed_at": "datetime | null",
  "items": [
    {
      "rank": "integer",
      "representative": "string",
      "count": "integer",
      "sample_question": "string"
    }
  ]
}
```

## 6. 对接建议

- 前端对接时只依赖本文件中的字段，不要直接猜测后端内部实现。
- 前端应复用同一个 `conversation_id` 继续多轮会话，以便服务端复用对应线程状态。
- 若前端使用流式接口，应在本地累计 `message.delta`，并以 `message.completed` 为最终落盘结果。
- 若前端需要对 `mode` 做展示，建议将 `rag+llm` 显示为“智能回答”，`retrieval-only` 显示为“检索结果”。
- 当前版本只有一个知识库，若未传 `knowledge_base_id`，默认使用 `campus_knowledge`。