# 🐟 KnowCarp · 校园生活百事通

KnowCarp 面向华南理工大学学生，提供校园问答和帖子推荐。你可以查询校车班次、图书馆开放时间，查看回答引用的校园资料，也可以发帖向同学求助。

## 🚀 快速开始

准备 **Python 3.11+** 和 **Node.js 22.12 及以上的 22.x 版本或 Node.js 24 LTS**。以下命令从仓库根目录执行。仓库已包含[示例资料](data/raw/)，无需大模型密钥即可体验检索。

### 1. 安装后端依赖

**Windows · PowerShell**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e .
if (!(Test-Path .env)) { Copy-Item .env.example .env }
```

<details>
<summary>macOS / Linux</summary>

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
test -f .env || cp .env.example .env
```

</details>

### 2. 构建索引，试问一个问题

首次运行会从 Hugging Face 下载 `BAAI/bge-small-zh-v1.5`。已有本地模型时，可在 `.env` 中将 `EMBEDDING_MODEL_PATH` 设为模型目录。

```shell
python scripts/build_index.py
python scripts/ask.py "图书馆借阅区什么时候关门？"
```

查看输出中的 `sources`，对照[示例校园指引](data/raw/campus_guide.md)。其中借阅区的关门时间是 **22:00**，自习区是 **23:00**。

### 3. 启动网页

在刚才的终端启动后端。

```shell
python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8011
```

另开一个终端，在仓库根目录启动前端。

```shell
npm --prefix frontend ci
npm --prefix frontend run dev
```

打开 [KnowCarp](http://localhost:5173) 开始提问。连接异常时，先检查[后端健康状态](http://127.0.0.1:8011/health)，再确认前端设置中的服务地址为 `http://127.0.0.1:8011`。

## ✨ 核心功能

| 功能 | 使用场景 |
| --- | --- |
| 校园问答 | 在同一会话中连续追问，流式阅读回答，查看引用片段和来源 |
| 多模态对话 | 在生成模式下上传图片、PDF 或 DOCX 文档，使用语音输入和回答朗读 |
| 校园社区 | 发布帖子、评论、点赞和收藏，按推荐、热门或最新浏览 |
| 个性化推荐 | 根据兴趣召回相关帖子，结合热度和发布时间排序 |
| 热点榜单 | 将问法相近的问题合并，按日、周、月查看「问的最多」 |
| 资料采集 | 管理员按来源更新校园资料，查看采集日志和运行记录 |

## 📚 知识库与回答模式

在 [`.env.example`](.env.example) 中查看配置项，修改本地 `.env` 后重启后端。

- **检索模式**（`retrieval-only`） · 留空 `LLM_API_KEY`，直接返回相关资料片段和来源。
- **生成模式**（`rag+llm`） · 填写 `LLM_API_KEY` 和 `LLM_MODEL`，按服务商要求设置 `LLM_BASE_URL`。Agent 按需检索校园资料并组织回答。

要添加资料，将 FAQ（JSON、CSV）或文档（Markdown、TXT、PDF、DOCX）放入 `data/raw/`，再运行 `python scripts/build_index.py` 重建本地索引。

<details>
<summary>可选功能与常见问题</summary>

- **同步额外资料** · 如果本地已有 `knowledgeBase/` 资料目录，先运行 `python scripts/sync_knowledgebase.py`，再重建索引。使用仓库自带的示例时可跳过。
- **离线语音** · 在虚拟环境中运行 `python -m pip install -e ".[voice]"` 和 `python scripts/setup_voice.py`，完成后在设置页选择离线语音。
- **榜单为空** · 榜单需要配置大模型密钥，并等待后台任务根据提问记录生成快照。详见[榜单说明](docs/leaderboard-showcase.md)。

</details>

## 🛠️ 项目结构与开发文档

| 目录 | 技术与职责 | 相关文档 |
| --- | --- | --- |
| [frontend/](frontend/) | React、TypeScript、Vite | [前端开发](frontend/README.md) |
| [backend/app/](backend/app/) | FastAPI、LlamaIndex、LangChain、SQLite | [系统设计](docs/project-guide.md) · [接口约定](docs/api-contract.md) · [用户认证](docs/user-auth-system.md) |
| [backend/app/reco/](backend/app/reco/) | 帖子召回、排序与过滤 | [推荐设计](docs/recommendation-design.md) · [推荐接口](docs/reco-integration-contract.md) |
| [crawler/](crawler/) | 校园网站与公众号采集 | [采集配置](crawler/README.md) · [后台管理](docs/crawler-management-plan.md) |

更多文档见[多模态聊天](docs/multimodal.md)、[帖子与互动](docs/post.md)和[推荐评估](eval/reco/)。

<details>
<summary>🧪 运行测试</summary>

在已激活虚拟环境、已安装前端依赖的仓库根目录执行。

```shell
python -m pip install -e ".[dev]"
python -m pytest
npm --prefix frontend run test
```

</details>
