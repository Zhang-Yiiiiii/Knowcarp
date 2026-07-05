# KnowCarp 接口契约文档

## 1. 文档目的

本文件定义当前版本的对外 HTTP 接口格式，供前端、部署和联调使用。

当前版本：`v2.3`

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
    "content": "图书馆借阅区什么时候关门？",
    "attachments": [
      {"attachment_id": "att-demo-001"}
    ]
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
- `message.content`：可选，消息文本；若为空，则必须至少提供一个附件引用
- `message.attachments`：可选，已上传附件的引用列表；每项为 `{attachment_id}`
- `retrieval-only` 模式不支持多模态文件理解；若当前部署未配置在线大模型，附件仅用于协议兼容、历史持久化以及有限的文本兜底，不应视为图片 / PDF / DOCX 等文件理解能力
- `stream`：同步接口必须为 `false` 或省略；若为 `true`，应改调流式接口
- `knowledge_base_id`：可选，当前版本仅支持默认值 `campus_knowledge`

### 3.3.1 聊天附件上传接口

`POST /chat/attachments`

请求类型：`multipart/form-data`

表单字段：

- `files`：必填，可重复，支持图片、TXT、Markdown、PDF、DOCX
- `user_id`：可选，用于限制附件引用的所属用户

响应体：

```json
{
  "items": [
    {
      "attachment": {
        "attachment_id": "att-demo-001",
        "kind": "pdf",
        "mime_type": "application/pdf",
        "file_name": "guide.pdf",
        "file_size": 24576,
        "summary": "校园办事指南 PDF 摘要",
        "extracted_text": "......",
        "created_at": "2026-05-29T12:00:00.000000+00:00"
      }
    }
  ]
}
```

说明：

- 聊天消息发送前，应先调用该接口上传附件，再把返回的 `attachment_id` 填入 `message.attachments`
- 当前支持的附件类型：图片、TXT、Markdown、PDF、DOCX
- 附件上传成功后不会立即进入会话历史，只有在后续消息发送成功并引用该 `attachment_id` 后，才会绑定到对应用户消息
- 上传成功但始终未绑定到消息的附件会按服务端 TTL 规则做机会清理；默认 TTL 为 24 小时
- 损坏或无法解析的 PDF 会返回 `400`，而不是服务端 `500`
- Word 文档仅支持 `.docx`；上传后会提取正文文本，并按普通文件卡片在前端展示

### 3.3.2 聊天附件内容读取接口

`GET /chat/attachments/{attachment_id}/content?user_id=frontend-demo-user`

查询参数：

- `user_id`：可选；当附件上传时带了 `user_id`，读取时也必须提供相同值

说明：

- 图片附件会以 `inline` 方式返回，适合直接作为前端 `img.src` 使用
- PDF、TXT、Markdown 等非图片附件会以文件响应形式返回，前端可用于打开或下载
- 若附件不存在、文件丢失，或当前 `user_id` 无权访问，返回 `404`

响应头示例：

```text
HTTP/1.1 200 OK
Content-Type: image/png
Content-Disposition: inline; filename="photo.png"
```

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
  "finish_reason": "stop",
  "grounding": {
    "answer_found": true,
    "top_score": 0.91,
    "contribution_suggestion": null
  }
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
- `grounding`：证据判定，仅 `rag+llm` 模式返回；`retrieval-only` 模式为 `null`
  - `grounding.answer_found`：AI 是否在知识库中找到足以确切回答该问题的证据
  - `grounding.top_score`：本次检索的最高相关度分数，可能为 `null`
  - `grounding.contribution_suggestion`：`answer_found=false` 时给出的帖子草稿对象 `{title, content, board}`，供前端引导用户把问题发到帖子板块求助；`answer_found=true` 时为 `null`。判定主要由大模型阅读检索片段做出（相关度分数会因主题相关而虚高，单独不可靠），`top_score` 低于地板阈值时直接判没找到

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

#### `message.status`

```text
event: message.status
data: {"conversation_id":"conv-demo-001","message_id":"msg-asst-001","phase":"retrieving","label":"正在检索知识库"}
```

可选地，当服务端能够识别到具体工具名时，还会附带 `tool_name`：

```text
event: message.status
data: {"conversation_id":"conv-demo-001","message_id":"msg-asst-001","phase":"tool_calling","label":"正在调用工具 · retrieve_campus_knowledge","tool_name":"retrieve_campus_knowledge"}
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

- `message.status` 用于提示当前阶段，当前可能值包括 `thinking`、`retrieving`、`tool_calling`、`responding`
- `message.status.data.label` 为面向用户的中文展示文案，前端可直接展示
- `message.delta` 只承载新增文本片段，前端需自行拼接完整回答
- `message.completed` 的 `data` 结构与同步聊天接口响应体一致
- 流式接口中的运行时错误以 `error` 事件返回，而不是 HTTP 4xx/5xx 响应体

### 3.5 会话列表接口

`GET /chat/conversations?user_id=frontend-demo-user&limit=10&q=图书馆`

查询参数：

- `user_id`：可选，按调用方用户标识过滤会话
- `limit`：可选，返回数量上限，默认 `20`，最大 `100`
- `q`：可选，按会话标题、最近一条 assistant 摘要和会话消息内容做混合搜索；空串按未传处理

搜索行为说明：

- 当 `q` 为空时，接口按 `last_message_at` 倒序返回最近会话。
- 当 `q` 非空时，接口使用“关键词 + 语义相似度”混合重排：
  - 关键词分：标题命中、最近回复摘要命中、消息正文命中会叠加加权分。
  - 语义分：使用 `BAAI/bge-small-zh-v1.5` 向量模型计算 query 与候选会话文本的余弦相似度。
  - 总分：`combined_score = keyword_score + semantic_score`，按总分降序返回。
- 候选会话池来自该用户最近会话（上限受内部候选池参数控制），再进行重排。
- 若语义编码异常（例如模型不可用），接口会自动退化为仅关键词搜索，不影响可用性。
- 模型采用惰性加载：首次语义搜索时加载模型；模型已在本机缓存时不会重复下载。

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

`GET /chat/conversations/{conversation_id}/messages?user_id=frontend-demo-user`

查询参数：

- `user_id`：可选，按调用方用户标识过滤；传入后只允许读取该用户自己的会话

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

当会话不存在，或传入的 `user_id` 与该会话不匹配时，接口返回 `404`。

### 3.7 会话删除接口

`DELETE /chat/conversations/{conversation_id}?user_id=frontend-demo-user`

查询参数：

- `user_id`：可选，按调用方用户标识过滤；传入后只允许删除该用户自己的会话

响应：

- 成功时返回 `204 No Content`
- 会话不存在，或传入的 `user_id` 与该会话不匹配时返回 `404`

### 3.7.1 语音转写接口（语音输入 · API 方案）

`POST /voice/transcribe`

把前端录制的音频片段转写为文本，供「语音输入」的 **API 方案**回填到输入框。
（**本地方案**用浏览器原生 Web Speech API，不经过后端。）

请求：`multipart/form-data`

- `file`：音频文件字段（如 `audio/webm`），**必填**

响应体：

```json
{
  "text": "图书馆借阅区几点关门"
}
```

错误：

- 上传音频为空 → `422`
- 后端未配置语音凭据（`VOICE_*` / `LLM_*` 均缺失）→ `503`

### 3.7.2 语音合成接口（回答朗读 · API 方案）

`POST /voice/speech`

把文本合成为语音音频，供「回答朗读」的 **API 方案**播放。
（**本地方案**用浏览器原生 `speechSynthesis`，不经过后端。）

请求体：

```json
{
  "text": "图书馆借阅区开放到 22:00。",
  "voice": "alloy"
}
```

- `text`：待朗读文本，**必填**，去除首尾空白后不能为空（1–4000 字）
- `voice`：可选，覆盖默认嗓音

响应：

- 成功返回二进制音频，`Content-Type: audio/mpeg`
- `text` 为空 → `422`
- 后端未配置语音凭据 → `503`

> 注意：底层走 OpenAI 兼容 audio 接口。后端 `.env` 用独立的 `VOICE_*` 凭据
> （未配置时回退 `LLM_*`）；**DeepSeek 无 audio 接口**，启用 API 语音方案需
> 配置一个支持 `audio.transcriptions` / `audio.speech` 的 OpenAI 兼容服务。

### 3.7.3 离线语音转写接口（语音输入 · 离线方案）

`POST /voice/local/transcribe`

与 `POST /voice/transcribe` 请求 / 响应结构完全一致（`multipart/form-data` 上传 `file`，
返回 `{ "text": "..." }`），区别是后端用**真离线** whisper.cpp 转写（不联网）。

- 上传音频为空 → `422`
- 离线引擎未就绪（未下载二进制 / 模型，`WHISPER_CPP_*`、`PIPER_*` 未配置）→ `503`

### 3.7.4 离线语音合成接口（回答朗读 · 离线方案）

`POST /voice/local/speech`

请求体与 `POST /voice/speech` 一致（`{ "text": "...", "voice"?: "..." }`），区别是后端用
**真离线** piper 合成，响应 `Content-Type: audio/wav`（云端方案是 `audio/mpeg`）。

- `text` 为空 → `422`
- 离线引擎未就绪 → `503`

> 注意：离线方案不走云端、断网可用。转写用 whisper.cpp 二进制（依赖 `ffmpeg` 转码），
> 合成用 piper-tts Python 包；配置见 `WHISPER_CPP_*` / `PIPER_MODEL` / `FFMPEG_BIN`，
> 需先运行 `scripts/setup_voice.py`（Windows `setup_voice.ps1` / Linux `setup_voice.sh` 包装）
> 下载二进制与模型、安装 piper-tts。

### 3.8 热点问题接口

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

### 3.9 帖子信息流接口

`GET /reco/recommendations?user_id=frontend-demo-user&limit=10&scene=feed&sort=recommended`

查询参数：

- `user_id`：可选，调用方用户标识；传入后返回当前用户是否已点赞
- `limit`：可选，返回数量上限，默认 `10`，范围 `1` 到 `50`
- `scene`：当前仅支持 `feed`
- `sort`：可选，默认 `recommended`；`recommended` 走在线推荐流水线，`hot` 按全局热度倒序返回，`latest` 按帖子发布时间倒序返回
- `disable_consumed_filter`：可选，默认 `false`；仅用于本地调试推荐效果，设为 `true` 时 `read`、`comment_open`、`like` 不再从 `recommended` 结果中过滤已消费帖子

当前接口走在线推荐流水线：优先使用本地可用的 bge 向量召回（由 `RECO_BGE_MODEL_PATH` 指向本地模型目录），不可用时自动降级到热度 / 新鲜度兜底。帖子数据来自 SQLite 最小帖子库；后端会按 `post_id` 补齐内置校园示例帖子，并在同一 `post_id` 的标题、正文、作者、发布时间、板块或计数字段变化时用种子文件刷新帖子基础数据。帖子字段刷新不会重灌已有评论或点赞等互动数据。向量召回会在每次推荐时读取当前 `user_id` 最近 20 条搜索日志，因此聊天页新问题写入 `logs/query_log.jsonl` 后，下一次推荐请求即可使用新兴趣，不需要重启后端。
当 `sort=hot` 时，接口直接读取帖子库并按 `like_count * 3 + read_count * 2 + comment_count * 4 + collect_count * 5` 返回全局热门帖子，推荐理由统一为”热门互动”。其中 `read_count` 来自 `POST /posts/events` 记录的 `read` 行为，`comment_count` 使用评论表实时派生；`disable_consumed_filter` 不影响热门排序。
当 `sort=latest` 时，接口直接读取帖子库并按 `created_at DESC, like_count DESC, post_id ASC` 返回，推荐理由统一为“最新发布”。
`comment_count` 使用评论表实时派生，口径为主评论 + 一层回复总数，必须与展开评论区可见条目数量一致。
推荐会消费帖子行为埋点：`read`、`comment_open`、`like` 默认会作为已消费帖子过滤，并在向量召回可用时把对应帖子文本并入用户兴趣；`impression` 只记录曝光，不过滤。`disable_consumed_filter=true` 只关闭已消费结果过滤，不关闭去重、板块配额或用户兴趣画像。**推荐 tab 会自动排除当前用户自己发布的帖子**。
用户发布或删除帖子成功后，后端会清空在线推荐流水线缓存；下一次 `recommended` 请求会重新读取帖子库，因此新帖和删除结果会同步进入推荐流。

响应体：

```json
{
  "items": [
    {
      "post_id": "post-library-seat",
      "title": "华工帮室友对象（女生）",
      "board": "social",
      "reco_score": 1.0,
      "reason": "近期热门",
      "content": "【关于我室友#处对象 #华南理工大学 #恋爱#大学生交友 #硕士研究生 #分配对象  】...",
      "author_name": "帮室友把关",
      "author_user_id": null,
      "like_count": 105,
      "comment_count": 9,
      "collect_count": 12,
      "liked_by_me": false,
      "collected_by_me": false,
      "created_at": "2026-05-23T08:00:00+00:00"
    }
  ]
}
```

### 3.10 帖子详情与互动接口

以下写操作端点需要 JWT Bearer Token 认证（`Authorization: Bearer <token>`），读操作和埋点端点继续支持可选的 `?user_id=` 查询参数。

`POST /posts`（需认证：`Authorization: Bearer <token>`）

发布一条当前用户的新帖子。服务端从 JWT 提取当前用户 ID 作为 `author_user_id`，从 `users` 表解析展示名 `author_name`。

请求体：

```json
{
  "title": "西区今晚有没有还能借用的自习室？",
  "content": "想找 20:00 后能安静讨论项目的教室，最好离宿舍区近一点。",
  "board": "library"
}
```

字段限制：

- `title`：必填，长度 `1` 到 `40`。
- `content`：必填，长度 `1` 到 `1500`。
- `board`：必填，长度 `1` 到 `50`，当前前端使用 `general`、`social`、`dorm`、`service`、`library`。

成功时返回 `201` 和帖子详情响应体。

`GET /posts/{post_id}?user_id=frontend-demo-user`

返回单帖详情。`user_id` 可选，传入后返回当前用户是否已点赞。

`DELETE /posts/{post_id}`（需认证：`Authorization: Bearer <token>`）

删除当前用户自己发布的帖子；管理员可删除任意帖子。当前登录用户是作者，或 `role='admin'` 时允许删除。成功返回 `204 No Content`；帖子不存在返回 `404`；普通非作者删除返回 `403`。删除采用物理删除，相关点赞、评论和行为事件由 SQLite 外键级联清理。

`POST /posts/{post_id}/like`（需认证：`Authorization: Bearer <token>`）

为当前用户点赞帖子。重复点赞保持幂等，不重复增加点赞数。

`DELETE /posts/{post_id}/like`（需认证：`Authorization: Bearer <token>`）

取消当前用户点赞。未点赞时保持幂等。

`GET /posts/liked?page=1&page_size=20`（需认证：`Authorization: Bearer <token>`）

返回当前用户点赞过的帖子列表，按点赞时间倒序。响应体与推荐信息流一致（`RecommendationResponse`），每项 `liked_by_me` 恒为 `true`，`reason` 统一为 `"已赞"`。支持分页参数 `page`（默认 `1`）和 `page_size`（默认 `20`，上限 `100`）。

`GET /posts/mine?page=1&page_size=20`（需认证：`Authorization: Bearer <token>`）

返回当前用户自己发布的帖子列表（仅 `status='published'`），按发布时间倒序。响应体与推荐信息流一致（`RecommendationResponse`），每项 `reason` 统一为 `"我的发布"`，`reco_score` 为 `0.0`。支持分页参数 `page`（默认 `1`）和 `page_size`（默认 `20`，上限 `100`）。每项额外包含 `ingested` 布尔字段表示该帖是否已被审核入库。

`GET /posts/{post_id}/comments?user_id=frontend-demo-user&sort=default`

按需读取帖子评论区。`sort` 支持：

- `default`：默认排序，按点赞数优先，再按发布时间倒序。
- `latest`：按发布时间倒序。

`POST /posts/{post_id}/comments`（需认证：`Authorization: Bearer <token>`）

发表主评论或回复主评论。请求体：

```json
{
  "content": "这个提醒很实用。",
  "parent_comment_id": null
}
```

`parent_comment_id` 为空时发表主评论；传主评论 ID 时发表一层回复。当前不支持回复一条回复形成三级嵌套。

`POST /posts/{post_id}/comments/{comment_id}/like`（需认证：`Authorization: Bearer <token>`）

为当前用户点赞评论或回复。重复点赞保持幂等，不重复增加点赞数。

`DELETE /posts/{post_id}/comments/{comment_id}/like`（需认证：`Authorization: Bearer <token>`）

取消当前用户对评论或回复的点赞。未点赞时保持幂等。

### 3.11 通知

需要认证（`Authorization: Bearer <token>`），操作范围仅限当前用户自己的通知。

`GET /notifications?type=like&page=1&page_size=20`

查询当前用户的通知列表，支持按类型过滤和分页。

响应体：

```json
{
  "items": [
    {
      "id": 1,
      "type": "like",
      "title": "张三 赞了你的帖子",
      "content": "\"图书馆开放时间\"",
      "is_read": false,
      "created_at": "2026-05-31T20:00:00",
      "post_id": "post-abc123",
      "sender_user_id": 2,
      "sender_name": "张三"
    }
  ],
  "page": 1,
  "page_size": 20
}
```

`GET /notifications/unread-count`

响应体：

```json
{"unread_count": 5}
```

`POST /notifications/{id}/read`

标记单条已读。无权或不存在返回 404。响应体：

```json
{"ok": true}
```

`POST /notifications/read-all`

全部已读。可选查询参数 `type`（`like|collect|comment|system`）仅标记指定类型已读。响应体：

```json
{"ok": true}
```

---

`POST /posts/events?user_id=frontend-demo-user`

批量记录帖子行为埋点。`user_id` 必填；任一 `post_id` 不存在时返回 `404`，不写入孤立行为。

请求体：

```json
{
  "events": [
    {
      "post_id": "post-library-seat",
      "event_type": "impression",
      "scene": "feed",
      "dwell_ms": null
    }
  ]
}
```

`event_type` 支持：

- `impression`：推荐流曝光，只用于漏斗记录。
- `read`：点击阅读全文，用于推荐过滤和兴趣画像。
- `comment_open`：展开评论区，用于推荐过滤和兴趣画像。
- `like`：点赞成功，用于推荐过滤和兴趣画像。

响应体：

```json
{
  "accepted_count": 1
}
```

详情响应体：

```json
{
  "post_id": "post-library-seat",
  "title": "华工帮室友对象（女生）",
  "board": "social",
  "content": "【关于我室友#处对象 #华南理工大学 #恋爱#大学生交友 #硕士研究生 #分配对象  】...",
  "author_name": "帮室友把关",
  "author_user_id": null,
  "created_at": "2026-05-22T12:00:00+00:00",
  "like_count": 105,
  "comment_count": 9,
  "liked_by_me": false
}
```

互动响应体：

```json
{
  "post_id": "post-library-seat",
  "like_count": 106,
  "comment_count": 9,
  "liked_by_me": true
}
```

评论列表响应体：

```json
{
  "post_id": "post-library-seat",
  "sort": "default",
  "items": [
    {
      "comment_id": "comment-matchmaking-1",
      "post_id": "post-library-seat",
      "parent_comment_id": null,
      "author_name": "研一吃瓜群众",
      "content": "这条件写得好认真哈哈哈，感觉室友本人应该挺靠谱，蹲一个后续。",
      "created_at": "2026-05-22T13:11:00+00:00",
      "like_count": 18,
      "liked_by_me": false,
      "reply_count": 1,
      "post_comment_count": null,
      "replies": [
        {
          "comment_id": "comment-matchmaking-1-reply-1",
          "post_id": "post-library-seat",
          "parent_comment_id": "comment-matchmaking-1",
          "author_name": "楼主",
          "content": "是真的靠谱，我只是负责把关，不包分配成功哈哈。",
          "created_at": "2026-05-22T13:12:00+00:00",
          "like_count": 9,
          "liked_by_me": false,
          "reply_count": 0,
          "post_comment_count": null,
          "replies": []
        }
      ]
    }
  ]
}
```

评论点赞响应体：

```json
{
  "comment_id": "comment-library-seat-1",
  "post_id": "post-library-seat",
  "like_count": 6,
  "liked_by_me": true
}
```

说明：发表评论或回复时返回的评论对象会带 `post_comment_count`，表示该帖最新评论总数；评论列表中的已有评论该字段为 `null`。

### 3.12 排行榜接口（"问的最多"）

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

### 3.13 认证 — 注册

`POST /auth/register`

请求体：

```json
{
  "username": "string (2-50)",
  "password": "string (6-100)",
  "display_name": "string (optional, max 50)"
}
```

响应 `201`：

```json
{
  "access_token": "jwt...",
  "token_type": "bearer",
  "refresh_token": "jwt...",
  "user": {
    "id": 1,
    "username": "newuser",
    "display_name": "New User",
    "avatar": "",
    "role": "user",
    "created_at": "2026-05-26T..."
  }
}
```

错误：`409` 用户名已被注册，`422` 字段校验失败。

---

### 3.14 认证 — 登录

`POST /auth/login`

请求体：

```json
{
  "username": "string",
  "password": "string"
}
```

响应 `200`：同注册，返回 `{ access_token, token_type, refresh_token, user }`。

本端点同时接受普通用户和管理员账户。管理员不再被拦截——管理员只是 `role='admin'` 的普通用户。

错误：`401` 用户名或密码错误（含剩余尝试次数），`403` 账户已禁用，`429` 登录频率过高。

安全机制：
- 登录失败 5 次后同一 IP 锁定 15 分钟
- 恒定时间密码比对（防时序攻击）
- 用户不存在时执行假 hash（防用户名枚举）

---

### 3.13a 认证 — 管理员登录

`POST /admin/login`

请求体：

```json
{
  "username": "string",
  "password": "string"
}
```

响应 `200`：同 `/auth/login`，返回 `{ access_token, token_type, refresh_token, user }`。

仅 `role='admin'` 的用户可通过此端点。普通用户凭据正确也会返回 `401`（防角色枚举）。

管理员凭据从数据库（bcrypt）校验，`.env` 中的 `ADMIN_USERNAME`/`ADMIN_PASSWORD` 仅用于首次启动时引导创建管理员账户。

错误：`401` 凭据错误或非管理员，`403` 账户已禁用，`429` 登录频率过高。

---

### 3.14 认证 — 当前用户

`GET /auth/me`

请求头：`Authorization: Bearer <access_token>`

响应 `200`：

```json
{
  "id": 1,
  "username": "alice",
  "role": "user",
  "display_name": "Alice",
  "avatar": ""
}
```

错误：`401` 令牌无效。

---

### 3.16 认证 — 刷新令牌

`POST /auth/refresh`

请求体：

```json
{
  "refresh_token": "jwt..."
}
```

响应 `200`：`{ "access_token": "...", "token_type": "bearer", "refresh_token": "..." }`

每次刷新都会签发一个新的 `refresh_token`（令牌轮转），旧 refresh token 应立即丢弃。前端应使用新返回的 `refresh_token` 覆盖存储中的旧值。

错误：`401` 刷新令牌无效或已过期。

---

### 3.17 用户 — 个人资料

`GET /users/me`

请求头：`Authorization: Bearer <access_token>`

响应 `200`：返回 `UserPublic` 对象。

`PUT /users/me`

请求体（所有字段可选）：

```json
{
  "display_name": "string",
  "email": "string",
  "avatar": "string",
  "bio": "string"
}
```

响应 `200`：返回更新后的 `UserPublic` 对象。

`PUT /users/me/password`

请求体：

```json
{
  "old_password": "string",
  "new_password": "string (min 6)"
}
```

响应 `200`：`{ "message": "密码已更新" }`

---

### 3.18 用户 — 公开资料

`GET /users/{user_id}/public`

无需认证。响应 `200`：返回 `UserPublic` 对象。

---

### 3.19 管理员 — 用户管理

所有端点需要 `Authorization: Bearer <admin_token>`，非管理员返回 `403`。

`GET /admin/users?page=1&page_size=20&search=&status=`

响应 `200`：

```json
{
  "items": [ { "id": 1, "username": "...", "display_name": "...", "avatar": "", "role": "user", "created_at": "..." } ],
  "total": 100,
  "page": 1,
  "page_size": 20
}
```

`GET /admin/users/{user_id}` — 查看用户详情。

`PUT /admin/users/{user_id}` — 编辑用户：

```json
{ "role": "user|admin", "status": "active|disabled", "display_name": "string" }
```

`DELETE /admin/users/{user_id}` — 禁用用户（软删除），不能禁用自己。

---

## 4. 错误响应约定

同步接口失败时，服务遵循 FastAPI 默认错误格式：

```json
{
  "detail": "错误信息"
}
```

常见错误：

- `400`：请求参数不合法、知识库 ID 不支持、或同步接口错误传入 `stream=true`
- `404`：数据目录不存在、会话 ID 不存在，或帖子 / 评论不存在
- `422`：查询参数或请求体不符合约束，例如点赞缺少 `user_id`，或回复一条回复形成三级嵌套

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
  "finish_reason": "string",
  "grounding": {
    "answer_found": "boolean",
    "top_score": "number | null",
    "contribution_suggestion": {
      "title": "string",
      "content": "string",
      "board": "string"
    }
  }
}
```

`grounding` 整体可为 `null`（`retrieval-only` 模式）；`contribution_suggestion` 在
`answer_found=true` 时为 `null`。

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

### 推荐帖子响应

```json
{
  "items": [
    {
      "post_id": "string",
      "title": "string",
      "board": "string",
      "reco_score": "number",
      "reason": "string | null",
      "content": "string | null",
      "author_name": "string | null",
      "like_count": "integer",
      "comment_count": "integer",
      "collect_count": "integer",
      "liked_by_me": "boolean",
      "collected_by_me": "boolean"
    }
  ]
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

### 帖子行为埋点请求

```json
{
  "events": [
    {
      "post_id": "string",
      "event_type": "impression | read | comment_open | like",
      "scene": "feed",
      "dwell_ms": "integer | null"
    }
  ]
}
```

### 帖子行为埋点响应

```json
{
  "accepted_count": "integer"
}
```

### 帖子详情响应

```json
{
  "post_id": "string",
  "title": "string",
  "board": "string",
  "content": "string",
  "author_name": "string",
  "created_at": "datetime",
  "like_count": "integer",
  "comment_count": "integer",
  "collect_count": "integer",
  "liked_by_me": "boolean",
  "collected_by_me": "boolean"
}
```

## 5. 社交互动接口（v2 新增）

### 5.1 关注

`POST /social/follow/{target_user_id}` — 关注用户（需认证）

响应: `{"ok": true}`

`DELETE /social/follow/{target_user_id}` — 取消关注（需认证）

响应: `{"ok": true}`

`GET /social/following` — 我关注的人（需认证，分页）

响应:
```json
{
  "items": [{"user_id": 1, "username": "alice", "nickname": "Alice", "avatar": "", "created_at": "datetime"}],
  "page": 1, "page_size": 20
}
```

`GET /social/followers` — 我的粉丝（需认证，分页）

`GET /social/following/{user_id}/status` — 检查关注状态（需认证）

响应: `{"is_following": true}`

`GET /social/user/{user_id}/following` — 某用户的关注列表（公开）

`GET /social/user/{user_id}/followers` — 某用户的粉丝列表（公开）

### 5.2 收藏

`POST /collect/{post_id}` — 收藏帖子（需认证）

响应: `{"ok": true, "collect_count": <int>, "collected_by_me": true}`

`DELETE /collect/{post_id}` — 取消收藏（需认证）

响应: `{"ok": true, "collect_count": <int>, "collected_by_me": false}`

`GET /collect/collections` — 我的收藏（需认证，分页）

返回收藏帖子的完整详情，响应体与推荐信息流一致（`RecommendationResponse`），每项 `collected_by_me` 恒为 `true`，`reason` 统一为 `"已收藏"`。查询参数同 `GET /posts/liked`。

`GET /collect/{post_id}/status` — 检查收藏状态（需认证）

响应: `{"is_collected": true}`

### 5.3 浏览

`POST /view/{post_id}` — 记录浏览（需认证）

`GET /view/history` — 浏览历史（需认证，limit 参数）

响应:
```json
{
  "items": [{"post_id": "post-xxx", "title": "标题", "board": "chat", "viewed_at": "datetime"}]
}
```

### 5.4 转发

`POST /share/{post_id}` — 转发帖子（需认证）

`GET /share/shares` — 我的转发（需认证，分页）

响应:
```json
{
  "items": [{"post_id": "post-xxx", "title": "标题", "board": "chat", "shared_at": "datetime"}],
  "page": 1, "page_size": 20
}
```

## 6. 对接建议

- 前端对接时只依赖本文件中的字段，不要直接猜测后端内部实现。
- 前端应复用同一个 `conversation_id` 继续多轮会话，以便服务端复用对应线程状态。
- 若前端使用流式接口，应在本地累计 `message.delta`，并以 `message.completed` 为最终落盘结果。
- 若前端需要对 `mode` 做展示，建议将 `rag+llm` 显示为“智能回答”，`retrieval-only` 显示为“检索结果”。
- 当前版本只有一个知识库，若未传 `knowledge_base_id`，默认使用 `campus_knowledge`。
- 社交互动接口（关注/收藏/浏览/转发）统一通过 JWT Bearer Token 认证，user_id 为 INTEGER 类型。
