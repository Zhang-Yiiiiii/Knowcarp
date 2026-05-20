# KnowCarp

KnowCarp 是“校园生活百事通”项目，目标是把校园 FAQ 和常见文档导入本地知识库，通过 RAG 与轻量 Agent 提供自然语言问答服务。


当前版本已经具备可运行的最小闭环：文档导入、索引构建、命令行提问、HTTP API 提问、来源片段返回、热点问题统计。

详细项目文档见 [docs/project-guide.md](docs/project-guide.md)，接口契约见 [docs/api-contract.md](docs/api-contract.md)。如果你只想快速跑通一次，按下面的“快速开始”和“调用方式”即可。

## 功能概览

- 支持导入 FAQ JSON/CSV、Markdown、TXT、PDF、DOCX 文档。
- 使用 LlamaIndex 构建本地持久化索引，不依赖额外向量数据库服务。
- 支持两种问答模式：
    - `rag+llm`：配置在线大模型后，返回生成式自然语言答案。
    - `retrieval-only`：未配置在线模型时，返回高相关知识片段和来源。
- 提供命令行入口与 FastAPI 接口，适合本地调试、演示和后续前后端分离扩展。
- 自动记录问题日志，并提供热点问题查询接口。

## 项目结构

- [backend/app/main.py](backend/app/main.py)：FastAPI 服务入口。
- [backend/app/config.py](backend/app/config.py)：环境变量与路径配置。
- [backend/app/ingest/loaders.py](backend/app/ingest/loaders.py)：原始文档装载逻辑。
- [backend/app/ingest/pipeline.py](backend/app/ingest/pipeline.py)：索引构建与加载。
- [backend/app/rag/answering.py](backend/app/rag/answering.py)：问答模式选择与来源组装。
- [backend/app/services/query_log.py](backend/app/services/query_log.py)：查询日志与热点统计。
- [scripts/build_index.py](scripts/build_index.py)：命令行索引构建脚本。
- [scripts/ask.py](scripts/ask.py)：命令行问答脚本。
- [data/raw](data/raw)：原始测试文档目录。
- [data/index](data/index)：本地持久化索引目录。
- [eval/questions.json](eval/questions.json)：样例评测问题。
- [docs/api-contract.md](docs/api-contract.md)：冻结的一期接口契约文档。

## 环境准备

推荐方式是使用虚拟环境，并通过激活 `.venv` 后再执行后续命令：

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
CHUNK_SIZE=512
CHUNK_OVERLAP=64
SIMILARITY_TOP_K=4

# Storage
CHECKPOINT_SQLITE_PATH=data/state/langgraph_checkpoint.sqlite3
APP_SQLITE_PATH=data/state/knowcarp.sqlite3

# Agent runtime
AGENT_MAX_ITERATIONS=4
```

当前推荐统一使用 `LLM_*` 变量名。历史变量 `API_KEY`、`MODEL`、`API_BASE`
仍保留兼容，但不建议继续作为主配置写法。

## 快速开始

1. 准备环境并安装依赖。
2. 配置 [/.env](.env)。
3. 把校园 FAQ 或校园文档放入 [data/raw](data/raw)。
4. 构建索引。
5. 通过命令行或 HTTP API 提问。

建议同时混入一小部分“搜索引擎无法直接获得”的验证样本，例如宿舍内部信息或闭环测试数据。当前仓库已内置 [data/raw/private_verification_faq.json](data/raw/private_verification_faq.json) 用于验证 RAG 是否真正命中私有知识，而不是依赖模型常识作答。

## 调用方式

以下路径示例均以仓库根目录为基准，使用相对路径表示。

### 1. 构建知识库索引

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

### 2. 命令行问答

```powershell
python scripts/ask.py "食堂几点关门？"
python scripts/ask.py "宿舍报修怎么申请？"
```

返回结果为 JSON，核心字段包括：

- `question`：原始问题
- `answer`：系统回答
- `mode`：`rag+llm` 或 `retrieval-only`
- `sources`：来源片段列表

### 3. 启动 HTTP 服务

```powershell
python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8011
```

服务启动后可访问以下接口。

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

### 6. 通过 API 提问

```powershell
$body = @{ question = "图书馆借阅区什么时候关门？" } | ConvertTo-Json

Invoke-RestMethod -Uri "http://127.0.0.1:8011/qa/ask" -Method Post -Body $body -ContentType "application/json; charset=utf-8"
```

请求体字段：

- `question`：必填，2 到 500 字符
- `user_id`：可选，用于日志记录

示例响应结构：

```json
{
    "question": "图书馆借阅区什么时候关门？",
    "answer": "图书馆借阅区开放时间为 8:00 至 22:00。",
    "mode": "rag+llm",
    "sources": [
        {
            "source_path": "data/raw/campus_guide.md",
            "file_name": "campus_guide.md",
            "snippet": "图书馆周一到周日均开放，自习区开放时间为 6:30 至 23:00，借阅区开放时间为 8:00 至 22:00。",
            "score": 0.91
        }
    ]
}
```

### 7. 查询热点问题

```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:8011/qa/hot-questions?limit=10" -Method Get
```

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

- 当 [/.env](.env) 中配置了 `API_KEY` 时，系统使用 `rag+llm` 模式。
- 当未配置 `API_KEY` 时，系统使用 `retrieval-only` 模式，只返回高相关片段与来源，不做生成式改写。

## 常见问题

### 1. 提示索引为空

先执行：

```powershell
python scripts/build_index.py
```

### 2. 提示未找到支持的文档

确认 [data/raw](data/raw) 下存在可识别的 `.json`、`.csv`、`.txt`、`.md`、`.pdf`、`.docx` 文件。

### 3. 命令行可以提问，但返回 `retrieval-only`

说明 [/.env](.env) 中缺少有效的 `API_KEY`，或者模型地址不可访问。

### 4. Windows 环境下模型缓存出现 symlink 警告

这是 HuggingFace 在 Windows 上的常见提示，不影响功能，只是缓存效率较低。

## 后续扩展方向

- 用户贡献问答与审核流程
- 多数据源抓取器
- 前端对话页面
- 更完整的评测集和命中率统计
- 接入更复杂的 Agent 工作流
