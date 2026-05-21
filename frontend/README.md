# 博学小鲤 · 前端

校园生活智能问答系统「博学小鲤」的 Web 前端，基于 **React + Vite + TypeScript**。

## 板块

主界面顶部有三个板块，导航配置集中在 `src/layout/navItems.ts`，新增板块只需追加一项：

| 板块 | 路由 | 状态 |
| --- | --- | --- |
| 聊天 | `/chat` | 已对接 Knowcarp 后端 `/chat/messages` |
| 帖子 | `/posts` | 占位页（待后端提供帖子接口） |
| 设置 | `/settings` | 本地设置：后端地址、主题、用户标识 |

## 目录结构

```
src/
  api/        后端接口封装（client / chatApi / types）
  layout/     主布局与导航
  pages/      三个板块页面
  features/
    chat/     聊天消息流、输入框、useChat
    settings/ 本地设置存储与 useSettings
  utils/      通用工具
  test/       Vitest 全局测试配置
```

## 命令

```bash
npm install        # 安装依赖
npm run dev        # 本地开发（http://localhost:5173）
npm run test       # 运行测试（Vitest）
npm run build      # 类型检查 + 生产构建
```

## 后端联调

- 默认后端地址 `http://127.0.0.1:8011`，可在「设置」板块修改并测试连通性。
- 浏览器直连后端需后端开启 CORS（见 Knowcarp 后端 `CORS_ALLOW_ORIGINS`）。
- 接口字段严格对应 `docs/api-contract.md`。

## 测试

采用「先写测试后写实现」方式开发，覆盖 API 封装、设置存储、聊天逻辑、
路由与各板块页面。运行 `npm run test` 查看。
