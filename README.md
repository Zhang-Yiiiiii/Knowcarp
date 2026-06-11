# KnowCarp

KnowCarp 是「校园生活百事通」项目，面向华南理工大学学生提供自然语言问答与定向内容推荐。系统把校园 FAQ 与常见文档导入本地知识库，通过 RAG + 轻量 Agent 提供问答服务，并基于向量召回提供帖子推荐能力。

## 项目模块

| 模块 | 位置 | 主要能力 |
| --- | --- | --- |
| **后端**（FastAPI） | [backend/app/](backend/app/) | 文档导入 → 索引构建 → 会话式聊天 API（同步 + SSE 流式）→ 来源片段返回 → 热点统计 → 排行榜 → 最小帖子库与互动接口 |
| **推荐系统** | [backend/app/reco/](backend/app/reco/) | 三段式流水线（召回 → 排序 → 重排过滤）；在线接口接入最小帖子库，支持本地 bge 向量召回并可降级到热度 / 新鲜度兜底；含「问的最多」排行榜（LLM 打标聚类 → PII 过滤 → 同人去重 / 时间衰减 → LLM 生成标题，后台预计算写快照）、合成数据生成器、双塔实验代码与离线评估 |
| **爬虫系统** | [crawler/](crawler/) | 模板方法模式的校园数据采集框架（SCUT 官网 / 教务处 / 微信公众号），支持增量采集、线程级停止、定时调度；管理员后台面板可查看状态/来源/日志/运行历史并触发单源重爬 |
| **前端**（React + Vite） | [frontend/](frontend/) | 聊天 / 帖子 / 设置 三板块 + 登录/注册 + 个人资料 + 管理员后台；聊天页右侧「问的最多」排行榜（日 / 周 / 月，点击回填）、语音输入与回答朗读（本地浏览器 / 离线本机 / 云端 API 三链路，设置页切换）；多主题（明暗 × 5 配色），完整对接后端契约 |

后端双模式：配置在线大模型走 `rag+llm`（生成式回答），未配置则降级 `retrieval-only`（仅返回相关片段）。

## 文档索引

- [docs/project-guide.md](docs/project-guide.md) — 后端整体设计与开发指引
- [docs/api-contract.md](docs/api-contract.md) — 冻结的对外接口契约（前后端联调以此为准）
- [docs/multimodal.md](docs/multimodal.md) — 多模态聊天说明（上传、存储、回放、限制）
- [docs/post.md](docs/post.md) — 帖子 Post 模块实现说明（后端接口、SQLite、推荐适配、前端调用）
- [docs/recommendation-design.md](docs/recommendation-design.md) — 推荐系统方案设计稿
- [docs/reco-integration-contract.md](docs/reco-integration-contract.md) — 推荐与帖子后端 / 前端的集成契约
- [docs/user-auth-system.md](docs/user-auth-system.md) — 用户认证系统技术交接文档（架构、API、数据库、前端组件、常见操作）
- [docs/crawler-management-plan.md](docs/crawler-management-plan.md) — 爬虫管理面板设计文档（后端服务、API 端点、前端组件、定时调度）
- [frontend/README.md](frontend/README.md) — 前端独立说明

> 如果你只想快速跑通后端，按下面的「快速开始」和「调用方式」即可。前端运行说明见 [frontend/README.md](frontend/README.md)。

## 功能概览

- 支持导入 FAQ JSON/CSV、normalized JSON 文档、Markdown、TXT、PDF、DOCX 文档。
- 支持通过 raw file sidecar metadata 为 TXT/MD/PDF/DOCX 补充结构化字段与 exclusion 配置。
- 使用 LlamaIndex 构建本地持久化索引，不依赖额外向量数据库服务。
- 内置中文系统提示词，明确 agent 身份为华南理工大学校园生活百事通。
- 支持会话式聊天请求，使用 `conversation_id` 承载服务端线程状态。
- 支持会话列表与历史消息查询，便于前端还原聊天侧边栏和会话详情。
- 在 `rag+llm` 模式下支持多模态聊天输入（图片 / TXT / Markdown / PDF / DOCX）、历史回放、图片预览与会话删除时的物理文件清理。
- 多模态附件上传与消息持久化具备一致性保护：批量上传失败会整批回滚，聊天落库与附件绑定在同一事务内完成。
- 支持同步聊天响应与 SSE 流式输出。
- 支持对话语音能力：语音输入（输入框麦克风，实时流式 / 整段转文字，3 秒静默或手动停止）与回答朗读（每条回答下方喇叭，聊天页右上角总开关控制是否自动朗读，默认关）。提供三条可切换链路：**本地浏览器**（Web Speech API，零配置）、**云端 API**（后端代理 OpenAI 兼容 audio，需配 `VOICE_*`）、**离线本机**（whisper.cpp + piper，断网可用，跑 `scripts/setup_voice.ps1` 下模型）。详见下方「语音能力配置」。
- 支持在线推荐帖子流、帖子发布、作者删除、帖子详情、帖子点赞、评论、回复和评论点赞，供前端 `/posts` 板块联调。
- 帖子信息流支持推荐、热门、最新、已赞、已收藏和我的发布六种视图；热门按点赞、阅读全文、评论和收藏的加权热度返回；推荐流自动排除当前用户自己的帖子。
- 支持两种回答模式：
    - `rag+llm`：配置在线大模型后，由 LangChain agent 负责回答；遇到校内事实型问题、模型不确定的问题或依赖外部知识的问题时，优先调用校园知识库检索工具。
    - `retrieval-only`：未配置在线模型时，回退到检索结果模式，返回高相关知识片段和来源。
- 提供命令行入口与 FastAPI 接口，适合本地调试、演示和后续前后端分离扩展。
- 自动记录问题日志，并提供热点问题查询接口。
- 提供「问的最多」排行榜：对问题日志做语义聚类 + LLM 生成口语化标题，后台预计算、接口只读快照。
- 提供用户注册与登录：用户可注册账户并登录，JWT 鉴权；管理员拥有独立后台入口。
- 提供管理员后台：知识库条目增删改查与待审核队列（approve / reject 状态流转）、用户管理（列表/搜索/角色/禁用），经 JWT 管理员鉴权保护。
- 提供爬虫管理面板：实时状态（运行中/空闲/已停止）、来源表格（38 个来源：SCUT 26 + 教务 2 + 微信 10，含搜索/排序/单源重爬/重置）、运行历史（每次采集结果/耗时/文章数）、日志查看器（搜索高亮/行数限制/下载/清除）、定时采集调度（可配置间隔 1h–7d，默认禁用）。
- 用户贡献引导：`rag+llm` 模式下大模型判定知识库未能确切回答某问题时，随回答返回一份帖子草稿建议，前端据此弹卡片引导用户把问题发到帖子板块求助。
- 帖子问答审核入库：管理员后台可手动或定时触发 LLM 审核帖子问答，把「有确切答案、值得沉淀」的整理成待审核候选，在**审核工作区**逐条精审——一屏看全原帖正文、采纳/忽略的评论原文、可编辑的问答草稿与 AI 判定理由，可勾选精选评论；管理员通过后该问答即增量写入 RAG 检索索引（手动新增/编辑/删除条目均联动索引；全量 rebuild 也会合并所有已通过条目）。审核轨迹（含被判无价值的）在审核日志区只读可查。

## 项目结构

- [backend/app/main.py](backend/app/main.py)：FastAPI 服务入口。
- [backend/app/config.py](backend/app/config.py)：环境变量与路径配置。
- [backend/app/agent/campus_agent.py](backend/app/agent/campus_agent.py)：聊天入口编排，负责会话 ID、消息 ID、同步响应、流式事件以及 retrieval-only 回退路径。
- [backend/app/api/routes.py](backend/app/api/routes.py)：HTTP 路由聚合入口。
- [backend/app/api/endpoints](backend/app/api/endpoints)：按 system、auth、knowledge、admin、chat、voice、posts、analytics、recommendations、leaderboard 划分的 HTTP 端点模块。
- [backend/app/agent/runtime/agent_runtime_factory.py](backend/app/agent/runtime/agent_runtime_factory.py)：LangChain agent 运行时装配。
- [backend/app/agent/tools/knowledge_retrieval_tool.py](backend/app/agent/tools/knowledge_retrieval_tool.py)：将现有 LlamaIndex 检索器包装为 agent 可调用工具。
- [backend/app/persistence/conversation_store.py](backend/app/persistence/conversation_store.py)：会话与消息历史的 SQLite 持久化层。
- [backend/app/ingest/loaders.py](backend/app/ingest/loaders.py)：稳定的 ingest 公开入口，负责扫描文件并委派给具体 loader 策略。
- [backend/app/ingest/loader_strategy/](backend/app/ingest/loader_strategy/)：按文件上下文选择 FAQ JSON、normalized JSON、FAQ CSV、raw file 等不同加载策略，并共享 metadata sidecar helper。
- [backend/app/ingest/knowledgebase_sync.py](backend/app/ingest/knowledgebase_sync.py)：将 knowledgeBase 原始输出清洗并同步到标准 raw 目录。
- [backend/app/services/index_service.py](backend/app/services/index_service.py)：索引构建、加载与 LlamaIndex 运行时配置。
- [backend/app/rag/answering.py](backend/app/rag/answering.py)：无 LLM 配置时的 retrieval-only 回退路径。
- [backend/app/rag/source_nodes.py](backend/app/rag/source_nodes.py)：统一提取检索节点文本与元数据，隔离 LlamaIndex 细节。
- [backend/app/services/query_log.py](backend/app/services/query_log.py)：查询日志与热点统计。
- [backend/app/reco/](backend/app/reco/)：推荐系统模块（encoder / recall / two_tower / ranking / rerank / repository / pipeline / online / evaluation / learned_ranker），用于在线推荐、离线推荐流水线和后续真实个性化推荐接入，对外接口 `GET /reco/recommendations`；以及「问的最多」排行榜模块（sanitizer / pii / tag_cluster / aggregation / title / pipeline_llm / background），对外接口 `GET /reco/leaderboard`。
- [backend/app/llm/llm_client.py](backend/app/llm/llm_client.py)：统一的 JSON LLM 客户端（排行榜的 PII 判定 / 标签 / 标题都走它），支持装饰器叠加缓存 / 重试。
- [backend/app/persistence/post_store.py](backend/app/persistence/post_store.py)：最小帖子库、帖子发布、作者删除、帖子点赞、评论、回复和评论点赞的 SQLite 持久化层。
- [backend/app/persistence/snapshot_store.py](backend/app/persistence/snapshot_store.py)：排行榜快照持久化（后台预计算结果，接口只读快照）。
- [backend/app/persistence/knowledge_store.py](backend/app/persistence/knowledge_store.py)：管理员知识库条目与审核队列的 SQLite 持久化层（条目 CRUD、`source`/`status` 字段、approve / reject 状态流转）。
- [backend/app/auth/](backend/app/auth/)：用户认证模块（`jwt.py` 签发与校验 JWT、`password.py` bcrypt 哈希与验证、`rate_limit.py` 登录频率限制、`admin.py` 管理员凭据校验），由 `api/endpoints/auth.py` 暴露注册/登录/当前用户/令牌刷新端点，`api/endpoints/users.py` 暴露个人资料与密码修改端点，`api/endpoints/admin_users.py` 暴露管理员用户管理端点。
- [backend/app/persistence/user_store.py](backend/app/persistence/user_store.py)：用户账户 SQLite 持久化（注册、登录、资料修改、角色/状态管理、管理员初始化）。
- [backend/app/services/crawler_service.py](backend/app/services/crawler_service.py)：爬虫管理服务（状态追踪、后台 worker、日志/来源/历史读写、单源重爬、定时调度引擎）。
- [backend/app/api/endpoints/admin_crawler.py](backend/app/api/endpoints/admin_crawler.py)：爬虫管理 API 端点（run / stop / status / sources / logs / history / schedule）。
- [crawler/](crawler/)：独立爬虫框架（BaseCrawler 模板方法 + SCUT/教务/WeChat site 实现 + manifest 增量追踪 + pipeline 去重/清洗）。
- [backend/app/rag/grounding.py](backend/app/rag/grounding.py)：`rag+llm` 模式下判定知识库是否确切回答了问题，未命中时生成帖子草稿建议（用户贡献引导），随 `ChatResponse.grounding` 返回。
- [frontend/](frontend/)：React + Vite + TypeScript 前端（聊天 / 帖子 / 设置 三板块 + 管理员后台 + 多主题；聊天页含「问的最多」排行榜面板与「答不上引导发帖」贡献卡片）。
- [scripts/build_index.py](scripts/build_index.py)：命令行索引构建脚本。
- [scripts/sync_knowledgebase.py](scripts/sync_knowledgebase.py)：将 knowledgeBase/scut、课表、考试资料同步到 [data/raw/knowledgebase](data/raw/knowledgebase)。
- [scripts/ask.py](scripts/ask.py)：命令行聊天脚本。
- [data/raw](data/raw)：原始测试文档目录。
- [data/seed](data/seed)：本地演示种子数据目录，含帖子示例、爬虫 manifest/历史/日志样例，不参与 RAG 知识库索引。
- [data/index](data/index)：本地持久化索引目录。
- [eval/questions.json](eval/questions.json)：样例评测问题。
- [eval/reco/](eval/reco/)：推荐系统离线评估 driver 与结果报告。
- [docs/api-contract.md](docs/api-contract.md)：冻结的一期接口契约文档。
- [docs/post.md](docs/post.md)：帖子 Post 模块实现说明，按代码梳理接口、SQLite 表、推荐适配、前端调用和测试覆盖。
- [docs/recommendation-design.md](docs/recommendation-design.md)：推荐系统方案设计稿。
- [docs/reco-integration-contract.md](docs/reco-integration-contract.md)：推荐与帖子后端 / 前端集成契约。

## 环境准备

推荐方式是使用虚拟环境，并通过激活 `.venv` 后再执行后续命令。

### macOS / Linux

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e .
```

### Windows

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e .
```

激活成功后，终端前通常会出现 `(.venv)`。此时后续命令中的 `python`
和 `pip` 都会自动使用该项目自己的虚拟环境：

```powershell
python scripts/build_index.py
python scripts/ask.py "食堂几点关门？"
python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8011
```

## 配置文件

复制 [/.env.example](.env.example) 为 [/.env](.env)，然后填写模型配置。

项目标准变量名如下：

```env
# App
APP_ENV=development

# LLM
LLM_PROVIDER=openai
LLM_MODEL=gpt-5-nano
LLM_API_KEY=
LLM_BASE_URL=

# RAG
EMBEDDING_MODEL=BAAI/bge-small-zh-v1.5
EMBEDDING_MODEL_PATH=
CHUNK_SIZE=512
CHUNK_OVERLAP=64
SIMILARITY_TOP_K=4

# Storage
CHECKPOINT_SQLITE_PATH=data/state/langgraph_checkpoint.sqlite3
APP_SQLITE_PATH=data/state/knowcarp.sqlite3

# Agent runtime
AGENT_MAX_ITERATIONS=4

# Admin Auth（首次启动自动创建管理员账户）
ADMIN_USERNAME=admin
ADMIN_PASSWORD=admin123
JWT_SECRET=knowcarp-jwt-secret-2026
JWT_ALGORITHM=HS256
JWT_EXPIRE_MINUTES=480
```

当前推荐统一使用 `LLM_*` 变量名。历史变量 `API_KEY`、`MODEL`、`API_BASE`
仍保留兼容，但不建议继续作为主配置写法。

### 语音能力配置（可选）

对话语音有三条可在前端「设置 > 语音」切换的链路（输入 / 输出可分别选择、自由组合）。
默认组合：**语音输入 = 本地浏览器**（真流式、最跟手）、**语音输出 = 云端 API**（音质最佳），
经实测对比后选定；新环境若未配 `VOICE_*` 凭据，可改用本地浏览器或离线朗读。

- **本地浏览器**：浏览器原生 Web Speech API，零配置开箱即用（识别实际走浏览器厂商云）。
- **云端 API**：经后端代理 OpenAI 兼容 audio 服务，音质最好。需在 `.env` 配 `VOICE_API_KEY`/`VOICE_BASE_URL`
  （缺省回退 `LLM_*`）；注意 **DeepSeek 无 audio 接口**，需用支持 `audio.transcriptions`/`audio.speech` 的服务。
- **离线本机**：真离线 whisper.cpp（转写）+ piper-tts（合成），断网可用、跨平台。一键准备：
  - Windows：`pwsh scripts/setup_voice.ps1`
  - Linux/macOS：`bash scripts/setup_voice.sh`
  - （二者都调用跨平台的 `python scripts/setup_voice.py`，可加 `--whisper-model small` 等参数）

  脚本会下载 whisper.cpp 二进制（Linux 无预编译则自动源码 cmake 编译，需 `git`/`cmake`/`build-essential`）+
  ggml 模型、安装 `piper-tts` pip 包 + 下载中文语音模型、准备 `ffmpeg`（PATH 没有则下载静态构建），
  并自动回填 `WHISPER_CPP_*`/`PIPER_MODEL`/`FFMPEG_BIN` 到 `.env`。下载物落在 `models/voice/`（已 .gitignore 忽略）。
  piper 合成用 pip 包而非预编译二进制——后者 onnxruntime 在部分环境会崩、各平台不同，pip 包跨平台一致便于部署。

系统提示词内置在 [backend/app/config.py](backend/app/config.py) 中，默认使用中文角色设定“华南理工大学校园生活百事通”，并要求在回答校内事实型问题、模型不确定的问题或依赖外部知识的问题时优先调用知识库检索工具。该提示词不再通过 [/.env](.env) 配置。

### 本地 embedding 模型

索引构建默认使用 `EMBEDDING_MODEL=BAAI/bge-small-zh-v1.5`，首次运行会由
`sentence-transformers` 从 Hugging Face 下载模型。若本机网络访问 Hugging Face
不稳定，可能在 `python scripts/build_index.py` 时出现 SSL EOF、连接重试或
`Cannot send a request, as the client has been closed` 等底层错误。

离线或校园网受限环境建议先把 `BAAI/bge-small-zh-v1.5` 下载到本地目录，然后在
[/.env](.env) 中设置：

```env
EMBEDDING_MODEL_PATH=/absolute/path/to/bge-small-zh-v1.5
```

配置 `EMBEDDING_MODEL_PATH` 后，RAG 索引构建会优先从该本地目录加载模型；
相对路径会按仓库根目录解析。路径不存在时会直接报出配置错误，避免继续触发
Hugging Face 网络请求。

### 本地 SQLite 数据库

项目默认会在 [data/state](data/state) 下使用两个 SQLite 文件：

| 环境变量 | 默认路径 | 主要用途 |
| --- | --- | --- |
| `APP_SQLITE_PATH` | `data/state/knowcarp.sqlite3` | 业务状态库，保存会话摘要、消息历史、最小帖子库、帖子作者、点赞、评论、回复和评论点赞等数据。 |
| `CHECKPOINT_SQLITE_PATH` | `data/state/langgraph_checkpoint.sqlite3` | LangGraph checkpoint 库，用于保存 Agent 运行过程中的线程状态，支持按 `conversation_id` 延续上下文。 |

`APP_SQLITE_PATH` 对应的是前端和 HTTP API 主要会看到的业务数据；例如首次访问帖子信息流时，后端会读取 [data/seed/posts.json](data/seed/posts.json)，并按 `post_id` 补齐或刷新校园示例帖子。若同一 `post_id` 的标题、正文、作者、发布时间、板块或计数字段发生变化，后端会用种子文件替换帖子基础数据；已有评论和点赞等互动数据不会因帖子字段刷新而重灌。种子文件路径可通过 `POST_SEED_DATA_PATH` 覆盖；文件缺失、JSON 解析失败或字段结构不合法时会直接报错。`CHECKPOINT_SQLITE_PATH` 主要服务 Agent 运行。

两个路径都可以在 [/.env](.env) 中覆盖。若删除这些 SQLite 文件，项目会在下次启动或访问相关功能时重新创建表；但已有会话、消息、帖子互动状态和 checkpoint 会丢失。调试前建议先备份需要保留的数据库文件。

## 快速开始

1. 准备环境并安装依赖。
2. 配置 [/.env](.env)。
3. 把校园 FAQ 或校园文档放入 [data/raw](data/raw)。
4. 若需要导入 [knowledgeBase](knowledgeBase) 中的 scut、课表、考试资料，先运行同步脚本。
5. 构建索引。
6. 通过命令行或 HTTP API 发起聊天。

当前推荐的 knowledgeBase 工作流是：`sync -> build -> ask`。

建议同时混入一小部分“搜索引擎无法直接获得”的验证样本，例如宿舍内部信息或闭环测试数据。当前仓库已内置 [data/raw/private_verification_faq.json](data/raw/private_verification_faq.json) 用于验证 RAG 是否真正命中私有知识，而不是依赖模型常识作答。

## 调用方式

以下路径示例均以仓库根目录为基准，使用相对路径表示。

### 1. 构建知识库索引

若要把 [knowledgeBase](knowledgeBase) 中的 scut、课表、考试资料纳入索引，先执行：

```powershell
python scripts/sync_knowledgebase.py
```

该命令会把清洗后的标准化产物写入 [data/raw/knowledgebase](data/raw/knowledgebase)，随后再执行索引构建：

其中：

- scut 公告会同步为正文文件加 sidecar metadata。
- 课表等结构化来源会同步为 normalized JSON document。
- 考试资料可继续以原始文件形式进入 loader，并由 sidecar 补充 metadata。

使用命令行脚本：

```powershell
python scripts/build_index.py
```

成功后会输出类似结果：

```json
{
    "collection_name": "campus_knowledge",
    "source_dir": "data/raw",
    "document_count": 5,
    "indexed_at": "2026-05-19T00:00:00.000000"
}
```

### 2. 命令行聊天

```powershell
python scripts/ask.py "食堂几点关门？"
python scripts/ask.py "宿舍报修怎么申请？" conv-demo-001
```

返回结果为 JSON，核心字段包括：

- `conversation_id`：会话 ID
- `message`：assistant 消息对象
- `mode`：`rag+llm` 或 `retrieval-only`
- `knowledge_base_id`：本次使用的知识库
- `sources`：来源片段列表

### 3. 启动 HTTP 服务

```powershell
python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8011
```

服务启动后可访问以下接口。

### 3.1 Cloudflare Tunnel

通过 Cloudflare Tunnel 将服务暴露到公网。

**安装 cloudflared：**

```powershell
winget install Cloudflare.cloudflared
```

**启动服务与 Tunnel·：**

| 终端 | 目录 | 命令 |
|------|------|------|
| 1 | `backend/` | `python -m uvicorn app.main:app --host 0.0.0.0 --port 8011` |
| 2 | `frontend/` | `npm run dev` |
| 3 | 任意 | `cloudflared tunnel --url http://localhost:5173` |
| 4 | 任意 | `cloudflared tunnel --url http://localhost:8011` |

终端 3 会生成前端公网地址（如 `https://xxx.trycloudflare.com`）。
终端 4 会生成后端公网地址。

### 4. 健康检查

```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:8011/health" -Method Get
```

示例响应：

```json
{
    "status": "ok",
    "environment": "development"
}
```

### 5. 通过 API 构建索引

```powershell
$body = @{
    data_dir = "data/raw"
    reset_index = $true
} | ConvertTo-Json

Invoke-RestMethod -Uri "http://127.0.0.1:8011/knowledge/build-index" -Method Post -Body $body -ContentType "application/json; charset=utf-8"
```

请求体字段：

- `data_dir`：要导入的文档目录，可省略，默认读取 [data/raw](data/raw)
- `reset_index`：是否重建索引，默认 `true`

### 6. 通过 API 发送聊天消息

```powershell
$body = @{
    conversation_id = "conv-demo-001"
    user_id = "frontend-demo-user"
    message = @{
        message_id = "msg-user-001"
        content = "图书馆借阅区什么时候关门？"
    }
} | ConvertTo-Json -Depth 5

Invoke-RestMethod -Uri "http://127.0.0.1:8011/chat/messages" -Method Post -Body $body -ContentType "application/json; charset=utf-8"
```

请求体字段：

- `conversation_id`：可选，会话 ID；不传时由服务端生成
- `user_id`：可选，用于日志记录
- `message.message_id`：可选，用户消息 ID
- `message.content`：必填，消息正文
- `knowledge_base_id`：可选，当前仅支持默认值 `campus_knowledge`

示例响应结构：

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

### 7. 通过 API 流式接收聊天消息

```powershell
curl.exe -N -X POST http://127.0.0.1:8011/chat/messages/stream -H "Content-Type: application/json" -d "{\"conversation_id\":\"conv-demo-001\",\"message\":{\"message_id\":\"msg-user-002\",\"content\":\"图书馆借阅区什么时候关门？\"}}"
```

流式接口会返回 `conversation.started`、`message.delta`、`message.completed`
等 SSE 事件。前端应累计 `message.delta`，并以 `message.completed` 作为最终落盘结果。

### 8. 查询会话列表

```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:8011/chat/conversations?user_id=frontend-demo-user&limit=10" -Method Get
```

返回字段包括：

- `conversation_id`：会话 ID
- `title`：默认使用首条用户消息生成的会话标题
- `last_message_preview`：最近一条 assistant 回复摘要
- `message_count`：当前已持久化消息数

### 9. 查询单个会话的历史消息

```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:8011/chat/conversations/conv-demo-001/messages" -Method Get
```

该接口会返回会话元数据和完整消息数组，适合前端初始化聊天详情页。

### 10. 查询热点问题

```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:8011/qa/hot-questions?limit=10" -Method Get
```

### 11. 查询「问的最多」排行榜

```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:8011/reco/leaderboard?window=daily&limit=10" -Method Get
```

`window` 取 `daily` / `weekly` / `monthly`。与 `/qa/hot-questions` 的纯字面计数不同，
本接口按**语义**聚类（不同措辞合并），结果由后台任务每 2 小时预计算写入快照，
需配置 `LLM_API_KEY`。服务刚启动、后台尚未跑完时返回空列表。

## 支持的数据格式

当前支持以下输入：

- FAQ JSON：支持数组形式，或形如 `{ "faqs": [...] }` 的对象形式
- FAQ CSV：至少包含 `question` 和 `answer` 列
- 文本类文档：`.txt`、`.md`
- 文档类文件：`.pdf`、`.docx`

FAQ 建议格式示例：

```json
[
    {
        "question": "食堂几点关门？",
        "answer": "一食堂工作日营业至晚上 20:30，周末营业至晚上 20:00。",
        "keywords": ["食堂", "营业时间"]
    }
]
```

## 运行模式说明

- 当 [/.env](.env) 中配置了 `LLM_API_KEY` 时，系统使用 `rag+llm` 模式，由 LangChain agent 组织回答，并在需要校内知识依据时调用检索工具。
- 当未配置 `LLM_API_KEY` 时，系统使用 `retrieval-only` 模式，只返回高相关片段与来源，不做生成式改写。

## 常见问题

### 1. 提示索引为空

先执行：

```powershell
python scripts/build_index.py
```

### 2. 提示未找到支持的文档

确认 [data/raw](data/raw) 下存在可识别的 `.json`、`.csv`、`.txt`、`.md`、`.pdf`、`.docx` 文件。

### 3. 命令行可以聊天，但返回 `retrieval-only`

说明 [/.env](.env) 中缺少有效的 `LLM_API_KEY`，或者模型地址不可访问。

### 4. Windows 环境下模型缓存出现 symlink 警告

这是 HuggingFace 在 Windows 上的常见提示，不影响功能，只是缓存效率较低。

## 后续扩展方向

- 帖子编辑/草稿/附件图片等完整发布能力，以及添加书签/分享等更细粒度行为埋点（当前帖子 MVP 已有曝光、阅读全文、评论展开、点赞/收藏成功事件，推荐/热门/最新/已赞/已收藏/我的发布六 Tab 切换、板块标签展示和推荐流排除自己帖子）
- 在真实阅读数据上重新训练双塔（当前合成数据上双塔过拟合，MVP 暂用冻结 bge；详见 [eval/reco/](eval/reco/) 评估报告）
- 用户主动投稿入口（已支持「答不上引导发帖求助」+「帖子问答 LLM 审核入库」，尚无独立的用户提交问答表单）
- 用户身份与社区互动深度打通（发帖/评论/点赞已接入真实用户标识，对话记录仍使用前端生成的访客 ID）
- 多数据源抓取器（校园官网 / 公众号 / 通知）
- 更完整的评测集和命中率统计
- 接入更复杂的 Agent 工作流
