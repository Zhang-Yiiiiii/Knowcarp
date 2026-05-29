# 爬虫管理面板 — 设计文档

## 架构概览

```
┌─ Frontend (CrawlerPanel.tsx) ─────────────────────────────────┐
│  StatusCard │ ScheduleCard │ SourcesTable │ HistoryTable │ LogViewer │
└──────────────────────────┬─────────────────────────────────────┘
                           │ HTTP (JWT admin auth)
                           ▼
┌─ Backend API (admin_crawler.py) ───────────────────────────────┐
│  /run  /stop  /status  /sources  /logs  /history  /schedule   │
└──────────────────────────┬─────────────────────────────────────┘
                           │
                           ▼
┌─ Crawler Service (crawler_service.py) ─────────────────────────┐
│  CrawlerStatus · background workers · manifest · scheduler     │
└──────────────────────────┬─────────────────────────────────────┘
                           │
                           ▼
┌─ Crawler Framework (crawler/) ─────────────────────────────────┐
│  BaseCrawler → ScutCrawler / JiaowuCrawler / WechatCrawler     │
│  CrawlManifest → crawl_manifest.json                           │
│  Pipeline: cleaner → dedup → relevancy → validator             │
└────────────────────────────────────────────────────────────────┘
```

## 后端

### 服务层 `backend/app/services/crawler_service.py`

**CrawlerStatus** — 线程安全的状态追踪器：

| 字段 | 类型 | 说明 |
|------|------|------|
| `is_running` | `bool` | 当前是否有爬虫在运行 |
| `stop_event` | `threading.Event` | 停止信号，在每篇文章循环中检查 |
| `last_run` | `str` | 上次运行结束时间 (ISO) |
| `last_result` | `str` | `success` / `stopped` / `failed` |
| `last_error` | `str` | 失败时的错误信息 |
| `last_duration_sec` | `float` | 上次运行耗时（秒） |
| `current_stage` | `str` | 当前阶段描述（如 "SCUT — 图书馆-本馆资讯"） |

**后台 worker：**

| 函数 | 说明 |
|------|------|
| `_run_crawl_worker()` | 全量采集：SCUT 26 源 → 教务 2 源 → WeChat 10 公众号 → KB merge |
| `_run_single_source_worker(name, reset)` | 单源采集，可选 reset 清空 manifest 后全量重抓 |

**源注册表** (`_SOURCE_REGISTRY`)：38 个源（SCUT 26 + 教务 2 + WeChat 10）映射到对应的爬虫类型和配置。

> ⚠️ **能力边界**：worker 的 `KB merge` 只把采集结果写入 `knowledgeBase/` 并 `merge_to_kb`
> 生成 `knowledgeBase/knowledge_base.json`，**不会自动**同步到 `data/raw/knowledgebase` 也不重建索引。
> 新采集内容进入 RAG 检索仍需手动跑 `scripts/sync_knowledgebase.py` + `scripts/build_index.py`。
> 完整链路：爬虫 → `knowledgeBase/` → `merge_to_kb` → **手动** `sync_knowledgebase` → `data/raw/knowledgebase` → `build_index`。

**调度引擎：**

- `get_schedule()` / `update_schedule()` — 读/写 `scheduler_config.json`
- `_scheduler_loop()` — 后台 daemon 线程，每 60s 检查是否到 `next_run` 时间
- `start_scheduler()` / `stop_scheduler()` — 由 FastAPI lifespan 管理生命周期
- 配置项：`enabled`（默认 false）、`interval_hours`（1~168，默认 6）

**持久化文件**（位于 `knowledgeBase/logs/`）：

| 文件 | 格式 | 说明 |
|------|------|------|
| `crawl_manifest.json` | JSON | 来源状态、已抓 URL 集合 |
| `crawl_*.log` | 纯文本 | 采集运行日志 |
| `run_history.jsonl` | JSONL | 每次运行记录（时间/结果/耗时/文章数） |
| `scheduler_config.json` | JSON | 定时配置（enabled/interval/next_run） |

### API 端点 `backend/app/api/endpoints/admin_crawler.py`

所有端点需管理员 JWT (`Bearer` token，`role=admin`)。

| 方法 | 路径 | 说明 |
|------|------|------|
| `POST` | `/admin/crawler/run` | 启动全量增量采集（409 if running） |
| `POST` | `/admin/crawler/stop` | 请求停止（线程级 Event 信号） |
| `GET` | `/admin/crawler/status` | 运行状态 + manifest 摘要（来源数/文章总数） |
| `GET` | `/admin/crawler/sources` | 来源列表（名称/上次采集/文章数/最新文章日期） |
| `POST` | `/admin/crawler/sources/{name}/run` | 单源采集（可选 `?reset=true` 清空历史） |
| `DELETE` | `/admin/crawler/sources/{name}` | 重置来源 manifest 记录 |
| `GET` | `/admin/crawler/logs` | 日志文件列表（最新 50 个，含大小/修改时间） |
| `GET` | `/admin/crawler/logs/{filename}` | 日志内容（`?lines=200` 控制行数；`?download=true` 下载） |
| `DELETE` | `/admin/crawler/logs` | 清除全部日志文件 |
| `GET` | `/admin/crawler/history` | 运行历史（`?limit=20`，最新在前） |
| `GET` | `/admin/crawler/schedule` | 当前定时配置 |
| `PUT` | `/admin/crawler/schedule` | 更新定时配置（`{"enabled":true,"interval_hours":6}`） |

### 爬虫框架 `crawler/`

**模板方法模式**：`BaseCrawler` 定义 `discover()` → `fetch` → `extract` → `save` 流程，子类实现站点特定选择器。

- `BaseCrawler.__init__` 接受 `stop_event` 参数，在文章循环顶部检查
- `BeautifulSoup` 首选 `lxml` 解析器，失败回退 `html.parser`
- `CrawlManifest` 记录每个源的 `urls_seen` + `articles_count`，保存到 `knowledgeBase/crawl_manifest.json`
- 增量模式：遇已知 URL 即停止该源

## 前端

### 组件层次

```
CrawlerPanel
├── StatusCard      状态 pill + 指标卡片 + 错误/引导 + 开始/停止按钮
├── ScheduleCard    启用开关 + 间隔下拉 + 下次运行时间
├── SourcesTable    搜索 + 排序 + 单源重爬/重置按钮
├── HistoryTable    运行历史记录（时间/结果/耗时/文章数）
└── LogViewer       文件列表 + 内容查看 + 行数/搜索高亮 + 下载/清除
```

### 数据流

- **`useCrawler` hook**：初始加载 5 路并发（status + sources + logs + history + schedule）
- **轮询**：爬虫运行时每 3 秒轮询 status，结束后刷新 sources/logs/history
- **样式**：`cp-` 前缀独立命名空间，支持 `[data-theme='dark']` 暗色模式

### API 层 `frontend/src/api/crawlerApi.ts`

所有函数经 `withAuth()` 包装：401 时自动提示「认证已过期，请前往 /admin/login 重新登录」。

日志下载使用 `fetch` + `Blob` + `URL.createObjectURL` 方式，不在 URL 中暴露 token。

## 种子数据 `data/seed/`

| 文件 | 说明 |
|------|------|
| `crawl_manifest.json` | 7 个来源的示例 manifest |
| `run_history.jsonl` | 5 条运行记录（成功/停止/失败） |
| `sample_crawl.log` | 40 行模拟采集日志 |
