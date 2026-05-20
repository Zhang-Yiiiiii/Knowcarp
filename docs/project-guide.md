# KnowCarp 项目文档

## 1. 项目目标

KnowCarp 是“校园生活百事通”一期原型，目标是把校园常见 FAQ、指南类文档和通知类文本统一导入知识库，通过检索增强生成实现问答服务。

一期重点不是复杂多 Agent 协作，而是先稳定跑通这条主链路：

1. 导入校园文档
2. 切分与向量化
3. 构建本地索引
4. 接收用户提问
5. 检索相关内容
6. 返回回答与来源

## 2. 当前能力边界

当前版本已经实现：

- 文档导入
- FAQ 结构化导入
- 本地索引持久化
- 命令行问答
- HTTP API 问答
- 来源片段返回
- 问题日志记录
- 热点问题统计

当前版本暂未实现：

- 用户提交问答并审核入库
- 官网网页抓取器
- 多租户知识库隔离
- 权限认证
- 前端页面
- 复杂工作流编排

## 3. 技术架构

### 3.1 整体流程

```text
原始文档(data/raw)
    -> loaders.py 装载文档
    -> pipeline.py 切分与建索引
    -> data/index 持久化索引
    -> 用户提问
    -> answering.py 检索/生成回答
    -> CampusAgent 封装与日志记录
    -> CLI 或 HTTP API 返回结果
```

### 3.2 关键模块

- [backend/app/config.py](backend/app/config.py)
  负责读取 `.env`，统一管理模型参数、索引路径、分块参数等。

- [backend/app/ingest/loaders.py](backend/app/ingest/loaders.py)
  负责加载 FAQ JSON/CSV 和普通文档。

- [backend/app/ingest/pipeline.py](backend/app/ingest/pipeline.py)
  负责初始化 LlamaIndex、构建索引以及加载持久化索引。

- [backend/app/rag/retriever.py](backend/app/rag/retriever.py)
  负责创建 retriever 和 query engine。

- [backend/app/rag/answering.py](backend/app/rag/answering.py)
  负责区分 `rag+llm` 与 `retrieval-only` 两种回答模式。

- [backend/app/agent/campus_agent.py](backend/app/agent/campus_agent.py)
  负责把问答与日志写入封装为统一服务入口。

- [backend/app/services/query_log.py](backend/app/services/query_log.py)
  负责将问题写入 `logs/query_log.jsonl` 并生成热点统计。

- [backend/app/main.py](backend/app/main.py)
  负责对外暴露 FastAPI 接口。

## 4. 数据约定

建议将知识库数据分为两类：

- 对外公开类：如校历、图书馆规则、食堂营业时间。
- 封闭验证类：如课程项目专门构造的内部测试事实，用于验证 RAG 是否真正命中知识库。

当前仓库中的 [data/raw/private_verification_faq.json](data/raw/private_verification_faq.json) 就属于第二类，用于测试“模型本身不太可能凭常识回答，但知识库能明确召回”的问题。

### 4.1 FAQ JSON

支持两种格式：

```json
[
  {
    "question": "食堂几点关门？",
    "answer": "一食堂工作日营业至 20:30。",
    "keywords": ["食堂", "营业时间"]
  }
]
```

或：

```json
{
  "faqs": [
    {
      "question": "食堂几点关门？",
      "answer": "一食堂工作日营业至 20:30。"
    }
  ]
}
```

### 4.2 FAQ CSV

至少包含：

- `question`
- `answer`

可选包含：

- `keywords`

### 4.3 普通文档

支持：

- `.txt`
- `.md`
- `.pdf`
- `.docx`

所有文档默认从 [data/raw](data/raw) 递归扫描。

## 5. 环境配置

示例见 [/.env.example](.env.example)。

推荐使用的字段：

```env
# LLM
LLM_PROVIDER=openai
LLM_MODEL=gpt-5-nano
LLM_API_KEY=
LLM_BASE_URL=https://api.ohmygpt.com/v1

# RAG
EMBEDDING_MODEL=BAAI/bge-small-zh-v1.5

# Storage
CHECKPOINT_SQLITE_PATH=data/state/langgraph_checkpoint.sqlite3
APP_SQLITE_PATH=data/state/knowcarp.sqlite3
```

当前推荐统一使用 `LLM_*` 变量名。历史变量 `API_KEY`、`MODEL`、`API_BASE`
仅作为兼容别名保留。

## 6. 调用方式

一期冻结的接口 message 格式见 [docs/api-contract.md](docs/api-contract.md)。前后端联调和组内对接应以该文件为准。

### 6.1 通过脚本构建索引

```powershell
python scripts/build_index.py
```

用途：

- 首次导入文档
- 文档更新后重建索引

### 6.2 通过脚本提问

```powershell
python scripts/ask.py "在哪里打印材料？"
```

适用场景：

- 本地联调
- 课堂演示
- 快速验证新文档是否可召回

### 6.3 通过 HTTP API 调用

启动服务：

```powershell
python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8011
```

接口：

- `GET /health`
- `POST /knowledge/build-index`
- `POST /qa/ask`
- `GET /qa/hot-questions`

## 7. 返回结构说明

### 7.1 问答接口返回

- `question`：原问题
- `answer`：最终回答
- `mode`：问答模式
- `sources`：来源片段数组

### 7.2 sources 字段

每个来源片段包含：

- `source_path`：原始文件路径
- `file_name`：文件名
- `snippet`：截断后的高相关内容
- `score`：相似度分数，可能为空

## 8. 运行模式

### 8.1 rag+llm

条件：已配置可用的模型 API。

行为：

- 检索相关片段
- 把片段交给在线模型生成更自然的回答
- 返回生成答案与来源

### 8.2 retrieval-only

条件：未配置 `API_KEY`。

行为：

- 只检索相关片段
- 不调用在线模型
- 直接返回片段摘要和来源

## 9. 日志与热点问题

查询日志写入 [logs](logs) 下的 `query_log.jsonl`。

每条日志包含：

- 问题文本
- 用户 ID（如果有）
- 模式
- 时间戳

热点接口 `GET /qa/hot-questions` 会根据该日志做简单词条计数。

## 10. 常见排查

### 索引为空

原因：未执行构建脚本，或 [data/index](data/index) 为空。

处理：

```powershell
python scripts/build_index.py
```

### 找不到数据目录

原因：`data/raw` 不存在，或者调用 `/knowledge/build-index` 时传入了错误目录。

### 返回 retrieval-only

原因：模型密钥未配置，或 `.env` 未被读取。

### Windows 下 HuggingFace 缓存出现 symlink 警告

这是常见系统提示，不影响功能正确性。

## 11. 建议的演示流程

1. 准备 3 到 5 份校园 FAQ 和生活指引文档。
2. 执行 `python scripts/build_index.py`。
3. 先用 `python scripts/ask.py "宿舍报修怎么申请？"` 做一次常规问题演示。
4. 再用 `python scripts/ask.py "华南理工大学24级大学城 C10 221的宿舍长是谁？"` 做一次封闭事实演示，验证 RAG 是否真实命中私有知识。
5. 启动 FastAPI 服务。
6. 用 Postman、PowerShell 或前端页面调用 `/qa/ask`。
7. 最后调用 `/qa/hot-questions` 展示查询统计。

## 12. 当前结构整理说明

本次整理后，项目结构按“启动层 / 接口层 / Agent 层 / RAG 层 / 数据接入层 / 服务层”划分，目的是降低直接耦合：

- [backend/app/main.py](backend/app/main.py) 只负责创建应用并挂载路由。
- [backend/app/api/routes.py](backend/app/api/routes.py) 只负责 HTTP 协议层和请求分发。
- [backend/app/agent/campus_agent.py](backend/app/agent/campus_agent.py) 只负责编排问答和日志写入。
- [backend/app/rag](backend/app/rag) 只负责检索和回答生成。
- [backend/app/ingest](backend/app/ingest) 只负责数据导入和索引构建。

这样做的目标是：

- 前端和外部系统只依赖接口契约，不依赖内部实现。
- 路由层不直接实现问答逻辑。
- 数据导入、问答、日志统计可以独立演进。

## 13. 后续迭代建议

- 把用户贡献问答做成待审核表
- 新增网页抓取导入器
- 补充评测集与命中率报告
- 引入更细的权限体系
- 二期再考虑 LangGraph 做审核流和复杂编排