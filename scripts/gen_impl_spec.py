#!/usr/bin/env python3
'''生成<帖子用例实现规约.docx> —— RUP Use-Case 实现规约格式'''
from docx import Document
from docx.shared import Pt, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml.ns import qn, nsdecls
from docx.oxml import parse_xml
import os

doc = Document()

# ---- 样式设置 ----
style = doc.styles['Normal']
style.font.name = 'Microsoft YaHei'
style.font.size = Pt(11)
style.element.rPr.rFonts.set(qn('w:eastAsia'), 'Microsoft YaHei')
style.paragraph_format.line_spacing = 1.35

# A4 页面
section = doc.sections[0]
section.page_width = Cm(21.0)
section.page_height = Cm(29.7)
section.top_margin = Cm(2.54)
section.bottom_margin = Cm(2.54)
section.left_margin = Cm(2.5)
section.right_margin = Cm(2.5)

# ---- 页眉页脚 ----
header = section.header
hp = header.paragraphs[0]
hp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
run = hp.add_run('Use-Case-用例实现规约：发布与互动帖子')
run.font.size = Pt(9)
run.font.italic = True
run.font.color.rgb = RGBColor(128, 128, 128)

footer = section.footer
fp = footer.paragraphs[0]
fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
run = fp.add_run('华南理工大学软件学院          Page ')
run.font.size = Pt(9)
run.font.color.rgb = RGBColor(128, 128, 128)
# page number field
fldChar1 = parse_xml(r'<w:fldChar %s w:fldCharType="begin"/>' % nsdecls('w'))
instrText = parse_xml(r'<w:instrText %s xml:space="preserve"> PAGE </w:instrText>' % nsdecls('w'))
fldChar2 = parse_xml(r'<w:fldChar %s w:fldCharType="end"/>' % nsdecls('w'))
run2 = fp.add_run()
run2._r.append(fldChar1)
run2._r.append(instrText)
run2._r.append(fldChar2)


# ===== 辅助函数 =====
def set_run_font(run):
    run.font.name = 'Microsoft YaHei'
    run._element.rPr.rFonts.set(qn('w:eastAsia'), 'Microsoft YaHei')

def add_heading1(text):
    p = doc.add_heading(text, level=1)
    for run in p.runs:
        set_run_font(run)
    return p

def add_heading2(text):
    p = doc.add_heading(text, level=2)
    for run in p.runs:
        set_run_font(run)
    return p

def add_body(text, indent=True):
    p = doc.add_paragraph(text)
    p.paragraph_format.line_spacing = 1.35
    p.paragraph_format.space_after = Pt(6)
    if indent:
        p.paragraph_format.first_line_indent = Cm(0.74)
    for run in p.runs:
        set_run_font(run)
    return p

def add_info_blue(text):
    '''RUP 模板指导文字'''
    p = doc.add_paragraph(text)
    p.paragraph_format.line_spacing = 1.35
    for run in p.runs:
        set_run_font(run)
        run.font.italic = True
        run.font.color.rgb = RGBColor(0, 112, 192)
    return p

def add_table_with_data(headers, rows):
    '''添加专业表格'''
    table = doc.add_table(rows=1 + len(rows), cols=len(headers))
    table.style = 'Table Grid'
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = True

    shading_elm = parse_xml(r'<w:shd %s w:fill="D5E8F0" w:val="clear"/>' % nsdecls('w'))
    for i, header in enumerate(headers):
        cell = table.rows[0].cells[i]
        cell.text = ''
        p = cell.paragraphs[0]
        run = p.add_run(header)
        run.bold = True
        run.font.size = Pt(10)
        set_run_font(run)
        cell._tc.get_or_add_tcPr().append(shading_elm)

    for r, row in enumerate(rows):
        for c, text in enumerate(row):
            cell = table.rows[r + 1].cells[c]
            cell.text = ''
            p = cell.paragraphs[0]
            run = p.add_run(text)
            run.font.size = Pt(10)
            set_run_font(run)

    return table


# ==================== 封面 ====================
for _ in range(10):
    doc.add_paragraph('')

p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
run = p.add_run('博学小鲤  KnowCarp')  # 博学小鲤  KnowCarp
run.font.size = Pt(26)
run.bold = True
set_run_font(run)

p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
run = p.add_run('Use-Case-用例实现规约：发布与互动帖子')
run.font.size = Pt(20)
run.bold = True
set_run_font(run)

p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
run = p.add_run('版本 1.0')  # 版本 1.0
run.font.size = Pt(14)

p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
run = p.add_run('2026/05/31')
run.font.size = Pt(11)

doc.add_page_break()

# ==================== 修订历史 ====================
add_heading1('修订历史记录')  # 修订历史记录
add_table_with_data(
    ['日期', '版本', '说明', '作者'],  # 日期, 版本, 说明, 作者
    [['2026/5/31', '1.0',
      '帖子发布、浏览、点赞、评论、回复、删除与行为埋点',  # 帖子发布、浏览、点赞、评论、回复、删除与行为埋点
      '张毅']]  # 张毅
)
doc.add_page_break()

# ==================== 目录占位 ====================
add_heading1('目录')  # 目录
p = doc.add_paragraph('（在 Word 中右键此处选择“更新域”以生成目录；或插入自动目录域）')
# (在 Word 中右键此处选择"更新域"以生成目录；或插入自动目录域)
p.runs[0].font.size = Pt(10)
p.runs[0].font.italic = True
doc.add_page_break()

# ==================== 第 1 节：简介 ====================
add_heading1('1. 简介')  # 1. 简介
add_info_blue('[用例实现规约的简介应提供整个文档的概述。它应包括此用例实现规约的目的、范围、定义、首字母缩写词、缩略语、参考资料和概述。]')
# [用例实现规约的简介应提供整个文档的概述。它应包括此用例实现规约的目的、范围、定义、首字母缩写词、缩略语、参考资料和概述。]

add_heading2('1.1 目的')  # 1.1 目的
add_body('本文档说明“发布与互动帖子”用例在当前版本中的实现方式，重点描述参与该用例的边界对象、控制对象、实体对象及其协作关系，帮助开发、测试和评审人员从代码实现角度理解该用例如何落地。')
# 本文档说明“发布与互动帖子”用例在当前版本中的实现方式...

add_heading2('1.2 范围')  # 1.2 范围
add_body('本实现规约覆盖前端帖子页到后端帖子接口、PostStore 持久化、推荐信息流适配以及行为埋点的完整实现链。文档不讨论管理后台审核流程、用户认证与授权（已由 auth 模块独立覆盖）、以及推荐算法的离线评估与模型训练。')

add_heading2('1.3 定义、首字母缩写词和缩略语')  # 1.3 定义、首字母缩写词和缩略语
add_body('Boundary：与外部参与者直接交互的边界对象，例如 PostsPage、postsApi.ts 和 posts.py。')
add_body('Control：控制业务流程的对象，例如 PostStore 和 RecommendationPipeline。')
add_body('Entity：承载持久化状态或核心数据结构的对象，例如 PostCreateRequest、PostDetailResponse 和 PostRecord。')
add_body('VOPC：参与用例的视图（View Of Participating Classes），即用例实现中参与协作的类。')
add_body('幂等：同一操作重复执行不产生额外副作用，例如重复点赞不会重复增加计数。')
add_body('行为埋点：在用户执行曝光、阅读、评论展开、点赞等操作时上报的事件记录，供推荐系统过滤已消费内容和画像更新。')

add_heading2('1.4 参考资料')  # 1.4 参考资料
add_body('《用例规约：发布与互动帖子》')
add_body('《软件架构文档》')
add_body('《前后端接口契约》（docs/api-contract.md）')
add_body('《帖子 Post 模块说明》（docs/post.md）')

add_heading2('1.5 概述')  # 1.5 概述
add_body('第 2 节从 VOPC 类图、顺序图和协作图三个角度说明该用例的实现；第 3 节总结实现中派生出的非功能性和工程性要求。当前文档用职责表和交互步骤替代图形化细节说明，以保证内容与现有源代码严格对应。')

# ==================== 第 2 节：事件流 – 设计 ====================
add_heading1('2. 事件流 – 设计')  # 2. 事件流 – 设计
add_body('“发布与互动帖子”用例的实现围绕“前端收集请求与用户操作 → 后端 PostStore 统一持久化 → 推荐流水线缓存同步 → 行为埋点回流”展开。其核心控制对象是 PostStore，它屏蔽了 SQLite 直接操作的细节，使发布、点赞、评论、删除和行为埋点接口共享同一套数据一致性保障。')

add_heading2('2.1 VOPC 类图')  # 2.1 VOPC 类图
add_body('下表以 Boundary / Control / Entity 的方式替代图形化 VOPC 类图，说明发布与互动帖子用例中真正参与协作的核心实现元素。')
add_body('图 2-1 给出了发布与互动帖子用例实现的 VOPC 类图，说明 Boundary、Control 和 Entity 三类对象如何在实现上分工。')

add_table_with_data(
    ['类别', '对象/类', '职责', '对应实现'],
    [
        ['Boundary', 'PostsPage /\npostsApi.ts',
         '接收用户输入、渲染帖子信息流、管理发布子界面、上报行为埋点。',
         'frontend/src/pages/PostsPage.tsx\nfrontend/src/api/postsApi.ts'],
        ['Boundary', 'PostActions /\nPostComments',
         '帖子操作栏（点赞/删除）、评论区（评论列表/发布评论/回复/评论点赞）。',
         'frontend/src/features/posts/\nPostActions.tsx\nPostComments.tsx'],
        ['Boundary', 'posts.py',
         'HTTP 路由边界，接收帖子发布、详情、删除、点赞、评论、评论点赞和行为埋点请求，映射异常为 HTTP 错误。',
         'backend/app/api/endpoints/\nposts.py'],
        ['Boundary', 'recommendations.py',
         'HTTP 路由边界，接收推荐信息流请求，按排序档位分流到推荐流水线或直接查询。',
         'backend/app/api/endpoints/\nrecommendations.py'],
        ['Control', 'PostStore',
         '统一控制帖子 CRUD、点赞幂等、评论层级校验、行为埋点写入、种子数据管理和 SQLite schema 自愈。',
         'backend/app/persistence/\npost_store.py'],
        ['Control', 'RecommendationPipeline\n/ OnlineVectorRecall\n/ OnlinePopularityRecall',
         '推荐流水线编排：多路召回、加权排序、重排过滤、缓存管理和降级兖底。',
         'backend/app/reco/pipeline.py\nbackend/app/reco/online.py'],
        ['Entity', 'PostCreateRequest\n/ PostDetailResponse\n/ PostInteractionResponse',
         '承载帖子发布请求、详情响应和互动状态的数据结构。',
         'backend/app/models/schemas.py'],
        ['Entity', 'PostCommentResponse\n/ PostCommentInteraction\nResponse',
         '承载评论列表、评论点赞状态和评论数口径的数据结构。',
         'backend/app/models/schemas.py'],
        ['Entity', 'PostRecord\n/ RecommendationResponse\n/ RecoItemModel',
         '承载帖子持久化记录、推荐信息流响应和单条推荐结果的数据结构。',
         'backend/app/persistence/post_store.py\nbackend/app/models/schemas.py'],
    ]
)

doc.add_paragraph('')

add_heading2('2.2 顺序图')  # 2.2 顺序图
add_body('发布与互动帖子的时序可以按以下顺序理解：')
add_body('图 2-2 给出了发布与互动帖子用例的顺序图，建议放在本节说明段之后、编号步骤列表之前，以便读者先整体理解交互时序，再阅读逐步说明。')
doc.add_paragraph('')

steps = [
    '用户进入帖子页（PostsPage），前端以当前 user_id、默认排序 recommended、数量 limit 调用推荐接口 GET /reco/recommendations，加载信息流。',
    '推荐接口根据 sort 参数分流：recommended 走 RecommendationPipeline.recommend()；hot 走 PostStore.list_hot_posts() 按热度公式 like_count×3 + read_count×2 + comment_count×4 排序；latest 走 PostStore.list_posts() 按发布时间倒序；返回的每条帖子补齐 liked_by_me、comment_count 等实时字段。',
    '用户点击“发布提问”，打开发布子界面；选择板块（board）、输入标题（title）和正文（content），前端做非空和长度校验后调用 POST /posts?user_id=<user_id>。',
    'posts.py 接收 PostCreateRequest，对 title/content/board/user_id 执行 strip()，校验长度限制（title 1-40 字，content 1-1500 字，board 1-50 字）后交由 PostStore.create_post() 持久化。',
    'PostStore 生成 post_id（格式 post-<uuid>），写入 posts 表，返回 PostDetailResponse（like_count=0, comment_count=0, liked_by_me=false）；接口返回 201。',
    '发布成功后，后端调用推荐流水线缓存失效逻辑，使下一次 recommended 请求重建流水线；前端将新帖插入信息流顶部。',
    '用户对帖子点赞时，前端调用 POST /posts/{post_id}/like?user_id=<user_id>；PostStore 按 (post_id, user_id) 幂等处理，写入 post_likes 表并增减 posts.like_count。取消点赞走 DELETE 同路径，重复取消不继续减少计数。',
    '用户展开评论区时，前端调用 GET /posts/{post_id}/comments?user_id=<user_id>&sort=default；PostStore 按排序规则（default 按点赞数优先再按时间倒序，latest 按时间倒序）返回主评论及一层回复，comment_count 以评论表实时 COUNT 为准。',
    '用户发表评论时，前端调用 POST /posts/{post_id}/comments?user_id=<user_id>，传入 content 和 parent_comment_id；PostStore 校验 parent_comment_id 只能指向主评论（不能指向回复形成三级嵌套），校验通过后写入 post_comments 表并返回新评论对象。',
    '用户删除自己帖子时，前端调用 DELETE /posts/{post_id}?user_id=<user_id>；PostStore 校验 author_user_id 与当前 user_id 一致后执行物理删除，post_likes、post_comments、post_comment_likes 和 post_events 由外键级联清理；成功后返回 204，同时使推荐流水线缓存失效。',
    '前端在信息流渲染、阅读全文、展开评论和点赞成功时，批量上报行为埋点 POST /posts/events；PostStore 写入 post_events 表，供推荐系统过滤已消费帖子和更新用户兴趣画像。',
]
for i, step in enumerate(steps, 1):
    add_body(f'{i}. {step}')

add_heading2('2.3 协作图')  # 2.3 协作图
add_body('从协作关系看，发布与互动帖子不是简单的一次 HTTP 调用，而是多个边界对象与控制对象围绕同一帖子数据展开的合作。下表用对象协作矩阵描述这一过程。')
add_body('图 2-3 给出了发布与互动帖子用例的协作图，建议放在本节说明段之后、协作矩阵表之前，用于展示参与对象之间的编号消息关系。')

add_table_with_data(
    ['对象', '主要协作对象', '协作说明'],
    [
        ['PostsPage', 'postsApi.ts / PostActions\n/ PostComments',
         '作为前端主界面，负责协调信息流渲染、发布子界面、操作栏和评论区的展示与交互。'],
        ['postsApi.ts', 'posts.py /\nfetchRecommendations',
         '封装所有帖子相关 HTTP 请求（发布/点赞/评论/删除/埋点/推荐流），统一管理 URL、查询参数和请求体。'],
        ['posts.py', 'PostStore / schemas',
         '作为接口边界接收 HTTP 请求，完成参数校验后把所有业务逻辑委派给 PostStore。'],
        ['recommendations.py', 'RecommendationPipeline\n/ PostStore',
         '按 sort 档位分流：recommended 调用推荐流水线，hot/latest 直接读取 PostStore；拼接实时字段后返回。'],
        ['PostStore', 'SQLite（posts / post_likes\n/ post_comments /\npost_comment_likes /\npost_events）',
         '统一控制帖子、点赞、评论、埋点的持久化，保证外键级联、幂等处理和 schema 自愈。'],
        ['RecommendationPipeline', 'OnlineVectorRecall /\nOnlinePopularityRecall\n/ PostStore',
         '编排多路召回、加权排序和重排过滤；向量召回不可用时自动降级到热度兖底。'],
    ]
)

# ==================== 第 3 节：派生需求 ====================
add_heading1('3. 派生需求')  # 3. 派生需求

derived_reqs = [
    '派生需求 1：前后端必须使用统一 JSON 协议，帖子发布、点赞、评论、删除和行为埋点接口的字段名和错误码必须与接口契约（docs/api-contract.md）严格一致，防止前后端字段漂移。',
    '派生需求 2：点赞和取消点赞必须按 (post_id, user_id) 或 (comment_id, user_id) 幂等处理——重复点赞不增加计数，重复取消点赞不减少计数。',
    '派生需求 3：删除帖子时必须校验 author_user_id 与当前 user_id 一致，否则返回 403；后端是权限最终校验点，前端仅做 UI 层隐藏。',
    '派生需求 4：评论回复只能挂在一层主评论下，parent_comment_id 指向一条回复时后端必须返回 422，防止形成不可展示的三级嵌套。',
    '派生需求 5：comment_count 公开读取必须以评论表实时 SELECT COUNT(*) 为准，口径为主评论 + 一层回复总数，不能依赖 posts.comment_count 表字段（该字段仅随写入自增，不反映删除）。',
    '派生需求 6：用户发布或删除帖子成功后，推荐流水线缓存必须失效，使下一次 recommended 请求重新读取帖子库，保证新帖和删除结果同步进入推荐流。',
    '派生需求 7：行为埋点（impression / read / comment_open / like）必须批量上报；任一 post_id 不存在时返回 404 且不写入孤立行为。',
    '派生需求 8：推荐信息流在个性化信号或向量模型不可用时必须自动降级到热度/新鲜度兖底，接口正常返回不报错；匿名用户（未传 user_id）liked_by_me 统一为 false。',
    '派生需求 9：种子数据刷新不能覆盖运行期互动数据（评论、点赞、埋点），仅当帖子基础字段（board/title/content/author_name/created_at/like_count/comment_count）变化时才刷新 posts 表行。',
    '派生需求 10：前端发布表单必须做板块选择、标题和正文实时字数提示；标题或正文为空、超出限制或提交中时禁用发布按钮；所有输入持久化前必须执行 strip()。',
    '派生需求 11：接口层必须把 PostStore 抛出的各类异常明确映射为 HTTP 错误——帖子不存在返回 404、非作者删除返回 403、回复三级嵌套返回 422、缺少 user_id 返回 422、目录或文件类异常按对应语义映射。',
    '派生需求 12：前端信息流状态中须保存 baseUrl 和 userId；当设置页修改后端地址或用户标识时，旧请求结果不能错误覆盖新状态。',
]
for req in derived_reqs:
    add_body(req)

# ---- 保存 ----
out_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'docs', '帖子用例实现规约.docx')
doc.save(out_path)
print(f'OK: {out_path}')
