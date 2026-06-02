/**
 * 生成第二周周报 docx 文件。
 *
 * 用法：node scripts/gen_weekly_report.js
 * 输出：docs/第二周周报_李维信.docx
 */

const fs = require("fs");
const {
  Document,
  Packer,
  Paragraph,
  TextRun,
  Table,
  TableRow,
  TableCell,
  AlignmentType,
  BorderStyle,
  ShadingType,
  WidthType,
} = require("docx");

const BORDER = {
  style: BorderStyle.SINGLE,
  size: 1,
  color: "000000",
};
const BORDERS = { top: BORDER, bottom: BORDER, left: BORDER, right: BORDER };
const CELL_MARGINS = { top: 80, bottom: 80, left: 120, right: 120 };

const TABLE_WIDTH = 9026;
const COL1 = 1500;
const COL2 = 3000;
const COL3 = 1000;
const COL4 = 3526;
const col234 = COL2 + COL3 + COL4;

// ---- 组装文档 ----

const doc = new Document({
  styles: {
    default: {
      document: {
        run: { font: "Arial", size: 21 },
      },
    },
  },
  sections: [
    {
      properties: {
        page: {
          size: { width: 11906, height: 16838 }, // A4
          margin: { top: 1440, right: 1440, bottom: 1440, left: 1440 },
        },
      },
      children: [
        // 标题
        new Paragraph({
          alignment: AlignmentType.CENTER,
          spacing: { after: 120 },
          children: [
            new TextRun({
              text: "工作周报",
              bold: true,
              font: "Arial",
              size: 36,
            }),
          ],
        }),
        new Paragraph({
          alignment: AlignmentType.CENTER,
          spacing: { after: 80 },
          children: [
            new TextRun({
              text: "Work Review",
              font: "Arial",
              size: 24,
              italics: true,
            }),
          ],
        }),
        new Paragraph({
          alignment: AlignmentType.CENTER,
          spacing: { after: 200 },
          children: [
            new TextRun({
              text: "编号：SCUT-100",
              bold: true,
              font: "Arial",
              size: 22,
            }),
          ],
        }),

        // 主表格
        new Table({
          width: { size: TABLE_WIDTH, type: WidthType.DXA },
          columnWidths: [COL1, COL2, COL3, COL4],
          rows: [
            // 表头行
            new TableRow({
              children: [
                new TableCell({
                  borders: BORDERS, width: { size: COL1, type: WidthType.DXA },
                  margins: CELL_MARGINS,
                  shading: { fill: "D5E8F0", type: ShadingType.CLEAR },
                  verticalAlign: "center",
                  children: [new Paragraph({
                    alignment: AlignmentType.CENTER,
                    children: [new TextRun({ text: "项目组", bold: true, font: "Arial", size: 22 })],
                  })],
                }),
                new TableCell({
                  borders: BORDERS, width: { size: COL2, type: WidthType.DXA },
                  margins: CELL_MARGINS, verticalAlign: "center",
                  children: [new Paragraph({
                    alignment: AlignmentType.CENTER,
                    children: [new TextRun({ text: "第15组 博学小鲤", font: "Arial", size: 21 })],
                  })],
                }),
                new TableCell({
                  borders: BORDERS, width: { size: COL3, type: WidthType.DXA },
                  margins: CELL_MARGINS,
                  shading: { fill: "D5E8F0", type: ShadingType.CLEAR },
                  verticalAlign: "center",
                  children: [new Paragraph({
                    alignment: AlignmentType.CENTER,
                    children: [new TextRun({ text: "姓名", bold: true, font: "Arial", size: 22 })],
                  })],
                }),
                new TableCell({
                  borders: BORDERS, width: { size: COL4, type: WidthType.DXA },
                  margins: CELL_MARGINS, verticalAlign: "center",
                  children: [new Paragraph({
                    alignment: AlignmentType.CENTER,
                    children: [new TextRun({ text: "李维信", font: "Arial", size: 21 })],
                  })],
                }),
              ],
            }),
            // 周次行
            new TableRow({
              children: [
                new TableCell({
                  borders: BORDERS, width: { size: COL1, type: WidthType.DXA },
                  margins: CELL_MARGINS,
                  shading: { fill: "D5E8F0", type: ShadingType.CLEAR },
                  verticalAlign: "center",
                  children: [new Paragraph({
                    alignment: AlignmentType.CENTER,
                    children: [new TextRun({ text: "周次", bold: true, font: "Arial", size: 22 })],
                  })],
                }),
                new TableCell({
                  borders: BORDERS, width: { size: col234, type: WidthType.DXA },
                  margins: CELL_MARGINS, verticalAlign: "center",
                  children: [new Paragraph({
                    alignment: AlignmentType.CENTER,
                    children: [new TextRun({ text: "第二周", font: "Arial", size: 21 })],
                  })],
                }),
              ],
            }),
            // 本周综述
            buildSectionRow(
              "本周综述",
              `围绕帖子推荐系统与前后端联调，本周完成前端帖子流界面、推荐管线集成、热门/最新后端接口、向量召回降级告警与测试等工作。主要产出如下：

1. 前端帖子流界面：基于 React + TypeScript + React Router 实现单页帖子信息流，包含推荐/热门/最新三个排序 Tab 切换、帖子卡片展示（标题/正文/点赞/评论/分享）、发布帖子面板、已消费过滤开关；配合实现操作栏（点赞/评论/分享/折叠）、内联评论组件（默认/最新排序、回复、点赞）；封装前端 API 层（帖子增删、点赞、评论、行为埋点上报等 7 个接口），声明前端类型模型隔离后端字段变更；编写完整交互测试覆盖全部用户操作路径。

2. 推荐管线复用已有设施集成：以适配器模式将推荐管线对接现有帖子存储，无需新建数据通路；在线向量召回复用 RAG 系统已部署的 bge 句向量模型（BAAI/bge-small-zh-v1.5），用户兴趣向量构建复用已有搜索日志存储，并通过指纹缓存实现日志变更时自动刷新用户向量，无需重启服务；整条在线推荐管线以 FastAPI 依赖注入方式懒加载为模块级单例，帖子增删时自动触发管线失效与重建。

3. 热门与最新后端接口：在同一推荐端点中实现热度排序与时间排序两种非个性化路径。热度排序采用加权公式 like_count×3 + read_count×2 + comment_count×4，同分时按点赞数、评论数、发布时间稳定排序；时间排序按发布时间倒序返回最新帖子流。两者复用统一响应模型，前端切换排序 Tab 仅需改变排序参数。

4. 向量召回降级告警：对 bge 模型路径不可用和句向量编码器初始化失败两种场景分别添加告警日志，提示推荐系统已降级至热度兜底召回，并指明恢复个性化召回所需的配置项。

5. 降级行为测试覆盖：新增测试用例验证模型路径缺失时后端输出降级告警日志，确保推荐系统可观测性行为可回归。`
            ),
            // 本周问题
            buildSectionRow(
              "本周问题",
              `- 向量召回依赖本地 bge 句向量模型（约 2GB），在未部署模型的环境中只能依赖热度兜底召回，个性化推荐能力受限；模型文件路径配置错误或文件损坏时，编码器初始化静默失败，需依赖告警日志才能发现。

- 用户行为数据（搜索日志、帖子阅读/点赞/评论）不足时，用户兴趣向量构建材料稀薄，向量召回返回空列表，推荐流退化为纯热度驱动，本质上变为"新帖优先 + 点赞辅助"的非个性化信息流。

- 三因子线性加权排序的默认权重（向量 1.0、热度 0.3、时新 0.1）基于经验设定，缺乏线上 A/B 实验或离线评估数据支撑，实际效果待验证。

- 前端帖子流与后端推荐接口联调尚未完成，推荐理由字段在不同排序路径下的前端展示、已消费过滤开关的边界行为（空结果、全部已消费）仍需端到端验证。`
            ),
            // 本周建议
            buildSectionRow(
              "本周建议",
              `- 建议部署环境预置 bge 句向量模型文件，并正确配置模型路径环境变量；启动后端后检查日志确认无向量召回降级告警。

- 建议积累一定量的用户行为数据后再评估向量召回效果，避免小样本下的评估偏差；短期可考虑用合成数据或种子数据进行离线评测。

- 默认权重参数当前硬编码，后续可考虑通过环境变量或配置文件暴露，便于调参和 A/B 实验。

- 建议尽快完成前后端联调，用浏览器实际验证推荐/热门/最新三个排序 Tab 的数据正确性和切换流畅性。`
            ),
            // 下周计划
            buildSectionRow(
              "下周计划",
              `**核心目标：**完成消息通知系统端到端实现，打通帖子互动 → 通知生成 → 前端推送的完整链路。

**具体任务：**

1. 互动钩子集成：在帖子点赞、收藏、评论/回复等写操作端点中嵌入通知创建逻辑。点赞/收藏场景按发布者去重（24h 内同用户同帖子同类型 UPDATE 而非 INSERT）；评论回复场景需查询被回复评论的作者身份。通知创建失败不影响主互动（日志告警，不抛异常），自己互动不生成通知。

2. 前端接入真实通知 API：封装通知 API 层，实现通知列表分页/类型过滤、未读计数、单条已读和全部已读。将前端通知状态管理从 mock 数据切换到真实 API，接入 JWT 认证 header，未登录时不发起请求并返回空状态。删除 mock 数据和独立预览页面。

3. 通知 UI 组件完善：铃铛组件接入真实未读计数、下拉预览和点击跳转。通知页面实现列表渲染、类型 Tab 筛选、已读/未读视觉区分、点击标已读并跳转关联帖子。设置页面补全消息通知入口（跳转通知偏好设置），修复通知设置开关的视觉反馈缺陷。

4. 未登录 UX 收尾：帖子流点赞按钮未登录时点击跳转登录页（不调 API）；发布按钮未登录时改为"登录后发布"并跳登录；评论输入框未登录时禁用并提示"登录后参与讨论"。

5. 测试与验证：编写后端通知 API 测试（认证 401、列表分页/过滤、标记已读、未读计数）和通知存储测试（建表自愈、去重逻辑、批量标记）。编写前端测试覆盖铃铛渲染、通知页面交互、设置页开关、未登录跳转。完成端到端验证链路：点赞/收藏/评论 → 数据库写入 → API 返回 → 前端铃铛刷新。`
            ),
          ],
        }),
      ],
    },
  ],
});

// ---- 辅助函数 ----

function buildSectionRow(label, content) {
  const paragraphs = [];
  const lines = content.split("\n");

  for (const line of lines) {
    if (line.trim() === "") {
      // 空行 -> 空白段落保持间距
      paragraphs.push(
        new Paragraph({
          spacing: { before: 20, after: 20 },
          children: [new TextRun({ text: "", font: "Arial", size: 21 })],
        })
      );
      continue;
    }

    const children = [];
    // 粗体标记
    if (line.startsWith("**") && line.includes("**")) {
      children.push(
        new TextRun({
          text: line.replace(/\*\*/g, ""),
          bold: true,
          font: "Arial",
          size: 21,
        })
      );
    } else {
      children.push(new TextRun({ text: line, font: "Arial", size: 21 }));
    }

    paragraphs.push(
      new Paragraph({
        spacing: { before: 20, after: 20 },
        children,
      })
    );
  }

  return new TableRow({
    children: [
      new TableCell({
        borders: BORDERS,
        width: { size: COL1, type: WidthType.DXA },
        margins: CELL_MARGINS,
        shading: { fill: "D5E8F0", type: ShadingType.CLEAR },
        verticalAlign: "top",
        children: [
          new Paragraph({
            alignment: AlignmentType.CENTER,
            spacing: { before: 40, after: 40 },
            children: [
              new TextRun({ text: label, bold: true, font: "Arial", size: 22 }),
            ],
          }),
        ],
      }),
      new TableCell({
        borders: BORDERS,
        width: { size: col234, type: WidthType.DXA },
        margins: CELL_MARGINS,
        verticalAlign: "top",
        children: paragraphs,
      }),
    ],
  });
}

// ---- 输出 ----
const OUT_PATH = "docs/第二周周报_李维信.docx";
Packer.toBuffer(doc).then((buffer) => {
  fs.writeFileSync(OUT_PATH, buffer);
  console.log("周报已生成：" + OUT_PATH);
});
