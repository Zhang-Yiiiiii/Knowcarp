# 爬虫管理功能 — 分步实施方案

## 已完成

### Step 1: 后端爬虫服务 `backend/app/services/crawler_service.py`
- `CrawlerStatus` 类：线程安全的状态追踪（运行中/上次运行时间/耗时/当前阶段）
- `start_crawl_background()`：后台线程执行增量爬虫（SCUT → 教务 → 合并知识库）
- `read_manifest()` / `list_sources()`：读取 CrawlManifest 状态
- `list_logs()` / `read_log()`：列出/读取爬虫日志文件

### Step 2: 后端 API 端点 `backend/app/api/endpoints/admin_crawler.py`
| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/admin/crawler/run` | 触发增量采集（需管理员） |
| GET | `/admin/crawler/status` | 运行状态 + manifest 摘要 |
| GET | `/admin/crawler/sources` | 各来源详情列表 |
| GET | `/admin/crawler/logs` | 日志文件列表 |
| GET | `/admin/crawler/logs/{filename}` | 日志内容（支持 ?lines=200） |

### Step 3: 路由注册 `backend/app/api/routes.py`
- 已添加 `admin_crawler_router`

### Step 4: 前端 API 层 `frontend/src/api/crawlerApi.ts`
- `triggerCrawl` / `fetchCrawlerStatus` / `fetchCrawlerSources` / `fetchCrawlerLogs` / `fetchCrawlerLogContent`
- 类型定义：`CrawlerStatusResponse`, `CrawlerSource`, `CrawlerLogEntry`, `CrawlerLogContent`

---

## 待完成

### Step 5: 前端爬虫管理 Hook `frontend/src/features/admin/useCrawler.ts`
- 封装状态轮询逻辑（每 3 秒轮询 `/admin/crawler/status`，完成后停止）
- 暴露：`status`, `sources`, `logs`, `triggerRun()`, `viewLog(filename)`
- 拉取 sources 和 logs 列表

### Step 6: 爬虫管理面板组件 `frontend/src/features/admin/CrawlerPanel.tsx`
拆分为三个子区域：
1. **状态卡片** — 运行指示灯（绿色脉冲/灰色停止）、上次运行时间、耗时、当前阶段
2. **操作区** — "开始增量采集" 按钮（运行中禁用，显示进度文字）、刷新按钮
3. **来源表格** — 来源名称、上次采集时间、文章数、最新文章日期
4. **日志查看器** — 日志文件下拉列表 → 选中后显示最后 N 行内容

### Step 7: 接入 AdminPage `frontend/src/pages/AdminPage.tsx`
- 将爬虫 tab 的占位内容替换为 `<CrawlerPanel />`

### Step 8: 验证
- 后端重启，确认 `/admin/crawler/status` 返回正常
- 前端确认爬虫 tab 各功能可用
