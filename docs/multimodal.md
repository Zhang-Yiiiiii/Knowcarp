# 多模态聊天说明

## 1. 文档目标

本文档说明当前版本多模态聊天能力的实现边界、数据链路、存储方式、
前端展示方式以及后续可扩展方向。

本文件补充 [docs/api-contract.md](docs/api-contract.md) 的接口定义，重点回答：

- 当前多模态聊天支持哪些附件类型。
- 附件是如何上传、落盘、持久化、绑定到会话消息的。
- 多模态输入是在什么阶段进入模型的。
- 图片、PDF、文本类、Word 附件当前分别能做什么，不能做什么。

## 2. 当前能力概览

当前聊天支持以下附件类型：

| 类型 | 扩展名 / MIME | 当前作用 |
| --- | --- | --- |
| 图片 | `.jpg` `.jpeg` `.png` `.webp` `.gif` | 作为多模态图片输入发送给模型，可在前端历史消息中直接预览 |
| PDF | `.pdf` | 抽取文本供查询与摘要使用，同时把原始 PDF 作为文件输入发送给模型 |
| 文本 | `.txt` | 读取文本内容，作为文本块发送给模型 |
| Markdown | `.md` `.markdown` | 读取文本内容，作为文本块发送给模型 |
| Word | `.docx` | 抽取正文文本，作为文本块发送给模型，并以文件卡片形式回放 |

当前能力特点：

- 聊天采用“先上传附件，再发送消息引用 attachment_id”的两段式协议。
- 同步聊天和 SSE 流式聊天都支持附件引用。
- 多文件上传采用请求级回滚；同一批次里只要有一个文件解析失败，之前已上传的未绑定附件会一并回收。
- 会话历史支持回放附件；图片可直接预览，其他文件可点击打开或下载。
- 聊天落库与附件绑定采用同一 SQLite 事务，不会出现消息历史已写入但附件仍未绑定的部分成功状态。
- 删除会话时，数据库记录和会话已绑定附件的物理文件会一起清理。
- 上传成功但未绑定到消息的附件会在发送失败时立即回收，并按 TTL 做机会清理。
- 前端在附件发送失败时会明确提示“已回收附件，请重新上传”。

当前明确未实现：

- 图片 OCR。
- 附件内容写入长期知识库索引。

## 3. 核心文件

### 3.1 后端

- [backend/app/api/endpoints/chat.py](backend/app/api/endpoints/chat.py)
  聊天附件上传、内容读取、聊天消息发送、会话历史和删除入口。
- [backend/app/services/attachment_service.py](backend/app/services/attachment_service.py)
  附件校验、落盘、解析、查找、绑定、物理删除的主服务。
- [backend/app/attachments/registry.py](backend/app/attachments/registry.py)
  附件策略注册表，负责按类型分派到具体策略。
- [backend/app/attachments/image.py](backend/app/attachments/image.py)
- [backend/app/attachments/pdf.py](backend/app/attachments/pdf.py)
- [backend/app/attachments/text.py](backend/app/attachments/text.py)
- [backend/app/attachments/markdown.py](backend/app/attachments/markdown.py)
- [backend/app/persistence/attachment_store.py](backend/app/persistence/attachment_store.py)
  聊天附件 SQLite 持久化层。
- [backend/app/agent/campus_agent.py](backend/app/agent/campus_agent.py)
  把附件解析为 query_text、持久化文本和模型输入内容块。

### 3.2 前端

- [frontend/src/features/chat/useChat.ts](frontend/src/features/chat/useChat.ts)
  先上传附件，再发送聊天消息。
- [frontend/src/features/chat/messageMappers.ts](frontend/src/features/chat/messageMappers.ts)
  把后端附件映射为前端展示模型，并清理仅用于后端持久化的附件补充文本。
- [frontend/src/features/chat/MessageList.tsx](frontend/src/features/chat/MessageList.tsx)
  图片渲染为预览，非图片渲染为文件卡片。
- [frontend/src/features/chat/ChatInput.tsx](frontend/src/features/chat/ChatInput.tsx)
  支持文件选择、拖拽上传、自动高度输入框。

## 4. 数据链路

### 4.1 上传阶段

1. 前端选择文件或拖拽文件到输入框。
2. [frontend/src/features/chat/useChat.ts](frontend/src/features/chat/useChat.ts)
   先调用 `POST /chat/attachments`。
3. [backend/app/api/endpoints/chat.py](backend/app/api/endpoints/chat.py)
   把上传文件交给 `AttachmentService.upload_files()`。

### 4.2 附件落盘与持久化阶段

[backend/app/services/attachment_service.py](backend/app/services/attachment_service.py)
在上传时会完成以下操作：

1. 校验数量限制。
2. 校验单文件大小限制。
3. 规范化 MIME type。
4. 为每个附件生成唯一 `attachment_id`。
5. 把原始文件写入：

```text
data/attachments/{attachment_id}/{file_name}
```

6. 调用附件策略提取摘要与文本。
7. 把附件元数据写入 SQLite `chat_attachments` 表。

此时附件已经存在，但尚未绑定到某条聊天消息。

如果同一批次里的后续文件在解析阶段失败：

- 本次请求里前面已成功上传的未绑定附件也会被立即回收。
- 接口整体返回失败，而不是留下部分成功的上传结果。

### 4.3 消息发送阶段

上传成功后，前端再调用 `POST /chat/messages` 或
`POST /chat/messages/stream`，消息体中只传：

- `content`
- `attachments: [{ attachment_id }]`

后端不会让前端直接传文件路径或 Base64 内容。

### 4.4 Agent 组装阶段

[backend/app/agent/campus_agent.py](backend/app/agent/campus_agent.py)
会在真正调用模型前解析附件，并构造三个关键值：

- `query_text`
  用于首轮预检索和回退路径。
- `persisted_content`
  用于会话存档和问题日志。
- `title_seed`
  用于新会话标题生成。

之后，附件会被转换为模型输入内容块：

- 图片：`image` 内容块。
- PDF：`file` 内容块。
- TXT / Markdown / DOCX：`text` 内容块。

如果用户没有输入文字，只上传附件：

- TXT / Markdown / PDF 会优先使用 `extracted_text` 构造 `query_text`。
- 图片当前只会退化成摘要文本，因为没有 OCR。

### 4.5 会话持久化与绑定阶段

在回答生成成功后，`CampusAgent` 会调用
`ConversationStore.save_turn()`：

1. 在同一 SQLite 事务内写入 user / assistant 消息。
2. 在同一事务内把这些 `attachment_id` 绑定到当前 user message。
3. 完成持久化后，流式接口才会对前端发送 `message.completed`。

这意味着：

- 只要附件绑定失败，本轮 user / assistant 消息也不会残留在会话历史中。
- `chat_attachments` 表中的 `conversation_id`、`message_id`、`linked_at`
  只会和对应消息一起成功写入。
- query log 属于 best-effort 统计，不再影响已经成功完成的聊天请求。

### 4.6 历史回放阶段

读取会话历史时：

1. `ConversationStore` 返回消息列表。
2. `CampusAgent` 为每条消息补齐 `attachments` 字段。
3. 前端把图片展示为预览，把非图片展示为文件卡片。
4. 读取附件本体时，前端调用：

```text
GET /chat/attachments/{attachment_id}/content
```

其中：

- 图片以 `inline` 方式返回，适合直接渲染到 `img.src`。
- 非图片以文件响应方式返回。

### 4.7 会话删除阶段

删除会话时，当前实现会：

1. 先找出该会话已绑定附件的 `stored_path`。
2. 删除会话与消息数据库记录。
3. 最后按路径删除物理文件，并清理空目录。

当前只会清理“已经绑定到该会话”的附件；上传成功但从未发送的附件不会在这一步被删除。

如果附件上传成功，但后续聊天请求失败：

- 服务端会回收本次请求里仍未绑定的附件。
- 如果失败发生在最终持久化阶段，已生成但尚未成功绑定的 user / assistant 消息也不会落库。
- 对于用户上传后直接离开页面等未完成发送场景，旧的未绑定附件会在后续请求触发的 TTL 清理中被移除。

## 5. 存储模型

### 5.1 磁盘路径

默认路径来自 [backend/app/config.py](backend/app/config.py)：

```text
ATTACHMENTS_DIR=data/attachments
```

每个附件一个独立目录：

```text
data/attachments/{attachment_id}/{file_name}
```

这意味着磁盘布局以 `attachment_id` 为主键，而不是以 user 或 conversation 分层。

### 5.2 SQLite 字段

附件元数据存放在业务库：

```text
data/state/knowcarp.sqlite3
```

表名：`chat_attachments`

当前核心字段包括：

- `attachment_id`
- `conversation_id`
- `message_id`
- `user_id`
- `kind`
- `mime_type`
- `file_name`
- `file_size`
- `summary`
- `extracted_text`
- `stored_path`
- `created_at`
- `linked_at`

`stored_path` 指向磁盘上的真实文件，数据库不保存原始二进制。

## 6. 按附件类型的当前行为

### 6.1 图片

- 保存原始文件。
- 生成摘要：`用户上传图片《文件名》。`
- `extracted_text` 为空。
- 会把原图编码成 Base64，以 `image` 内容块发给模型。
- 前端历史消息中支持直接预览。

当前限制：

- 没有 OCR。
- 图片内容不会写入知识库索引。
- 纯图片消息的首轮预检索能力较弱。

### 6.2 PDF

- 保存原始文件。
- 使用 `pypdf` 抽取正文文本。
- `summary` 和 `extracted_text` 来自抽取结果。
- 同时把原始 PDF 作为 `file` 内容块发给模型。

### 6.3 文本 / Markdown

- 保存原始文件。
- 读取文件文本内容。
- `summary` 和 `extracted_text` 来自文件正文。
- 作为普通 `text` 内容块发给模型。

其中，文本读取会兼容常见 Windows 编码（UTF-8 with BOM、UTF-16、GB18030）。

### 6.4 Word DOCX

- 保存原始文件。
- 使用 `docx2txt` 抽取正文文本。
- `summary` 和 `extracted_text` 来自文档正文。
- 作为普通 `text` 内容块发给模型。

## 7. 前端展示规则

当前前端展示规则是：

- 纯附件消息：只展示附件卡片，不展示后端持久化时拼接的辅助说明文本。
- 正文 + 附件：只展示用户原始正文，再展示附件卡片。
- 图片：历史消息里直接展示预览。
- 非图片：展示文件卡片，保留文件名与类型标签。

注意：后端为了日志、历史回放、查询兜底等目的，仍会在持久化层保存附件摘要文本；
前端会在消息映射阶段把这些仅用于后端语义补充的文字清理掉。

## 8. 配置与限制

默认配置见 [backend/app/config.py](backend/app/config.py)：

- `ATTACHMENTS_DIR=data/attachments`
- `ATTACHMENT_MAX_FILE_SIZE_MB=20`
- `ATTACHMENT_MAX_FILES_PER_MESSAGE=5`
- `ATTACHMENT_UNLINKED_TTL_HOURS=24`

当前允许的 MIME 类型：

- `application/pdf`
- `application/vnd.openxmlformats-officedocument.wordprocessingml.document`
- `image/gif`
- `image/jpeg`
- `image/png`
- `image/webp`
- `text/markdown`
- `text/plain`

## 9. 当前限制与注意事项

### 9.1 附件不是长期知识库文档

当前附件不会写入 `data/index` 下的长期知识库索引。
因此：

- 它们可以作为当前问答回合的模型输入材料。
- 它们不会自动成为长期 embedding 文档。
- 删除会话后，这些附件也会被当作会话私有数据清理，而不是保留在知识库中。

### 9.2 图片可以作为模型材料，但不是 embedding 检索材料

在 `rag+llm` 路径下，图片会进入模型上下文，模型仍然可以继续调用知识库检索工具。
但由于当前图片没有 OCR，也没有进入向量索引，所以图片本身还不能作为长期
embedding 文档参与知识库检索。

### 9.3 retrieval-only 不提供多模态文件理解

未配置在线大模型时，系统走 `retrieval-only` 路径。
该路径不会把图片、PDF、DOCX 等文件作为真正的多模态输入交给模型理解，
只能依赖现有的纯文本 query fallback。

因此：

- 不应把 `retrieval-only` 视为图片理解或文件理解能力。
- 若需要基于图片、PDF、DOCX 等附件内容做回答，应使用 `rag+llm` 模式。

### 9.4 未绑定附件的清理策略

当前已经支持：

- 绑定到会话后的附件随会话删除而清理。
- 发送失败时回收本次请求里仍未绑定的附件。
- 对超过 TTL 的未绑定附件做机会清理。

## 10. 后续建议

如果要继续增强这一块，优先级建议如下：

1. 图片 OCR：提升纯图片消息的 query 构造与检索能力。
2. 会话级附件检索：让当前会话上传的附件形成临时可检索材料集合。
3. 更多附件策略：如 PPTX 等。

## 11. 关联文档

- [docs/api-contract.md](docs/api-contract.md)
- [docs/project-guide.md](docs/project-guide.md)
- [README.md](../README.md)