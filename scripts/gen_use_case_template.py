#!/usr/bin/env python3
'''生成<用例规约模版.docx> —— RUP 用例规约格式
结构：封面(占位符) -> 修订历史(空) -> 目录 -> 空白模板(RUP指导+占位符) -> 示例(发布与互动帖子)'''
from docx import Document
from docx.shared import Pt, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml.ns import qn, nsdecls
from docx.oxml import parse_xml
import os

doc = Document()

# ---- 样式 ----
style = doc.styles['Normal']
style.font.name = 'Microsoft YaHei'
style.font.size = Pt(11)
style.element.rPr.rFonts.set(qn('w:eastAsia'), 'Microsoft YaHei')
style.paragraph_format.line_spacing = 1.35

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
run = hp.add_run('用例规约')
run.font.size = Pt(9)
run.font.italic = True
run.font.color.rgb = RGBColor(128, 128, 128)

footer = section.footer
fp = footer.paragraphs[0]
fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
run = fp.add_run('华南理工大学软件学院          Page ')
run.font.size = Pt(9)
run.font.color.rgb = RGBColor(128, 128, 128)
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

def add_heading3(text):
    p = doc.add_heading(text, level=3)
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
    '''RUP 模板指导文字（蓝色斜体）'''
    p = doc.add_paragraph(text)
    p.paragraph_format.line_spacing = 1.35
    for run in p.runs:
        set_run_font(run)
        run.font.italic = True
        run.font.color.rgb = RGBColor(0, 112, 192)
    return p

def add_placeholder(label, guidance=None):
    '''占位符段落'''
    if guidance:
        add_info_blue(guidance)
    p = doc.add_paragraph('<%s>' % label)
    p.paragraph_format.line_spacing = 1.35
    p.paragraph_format.space_after = Pt(6)
    p.paragraph_format.first_line_indent = Cm(0.74)
    for run in p.runs:
        set_run_font(run)
        run.font.color.rgb = RGBColor(128, 128, 128)
    return p

def add_table_with_data(headers, rows):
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


# ==================== 封面（占位符） ====================
for _ in range(10):
    doc.add_paragraph('')

p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
run = p.add_run('<项目名称>')
run.font.size = Pt(26)
run.bold = True
run.font.color.rgb = RGBColor(128, 128, 128)

p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
run = p.add_run('用例规约：<用例名称>')
run.font.size = Pt(20)
run.bold = True
run.font.color.rgb = RGBColor(128, 128, 128)

p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
run = p.add_run('版本 <1.0>')
run.font.size = Pt(14)
run.font.color.rgb = RGBColor(128, 128, 128)

p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
run = p.add_run('<日/月/年>')
run.font.size = Pt(11)
run.font.color.rgb = RGBColor(128, 128, 128)

doc.add_page_break()

# ==================== 修订历史（空模板） ====================
add_heading1('修订历史记录')
add_info_blue('[在此记录文档的每次修订，包括日期、版本号、变更说明和作者。每次正式评审或基线化后递增版本号。]')
add_table_with_data(
    ['日期', '版本', '说明', '作者'],
    [['', '', '', '']]  # 空行
)
doc.add_page_break()

# ==================== 目录 ====================
add_heading1('目录')
add_info_blue('[在 Word 中右键此处选择"更新域"以生成目录；或插入自动目录域。]')
doc.add_paragraph('')
doc.add_page_break()

# ==================== RUP 模板指导说明 ====================
add_heading1('模板使用说明')
add_info_blue('[以下提供的模板用于 Rational Unified Process 用例规约。其中包括用方括号括起来并以蓝色斜体显示的文本，用于向作者提供指导，在发布此文档之前应该将其删除。]')
add_info_blue('[要定制 Microsoft Word 中的自动字段（选中时显示灰色背景），请选择 File > Properties，然后将 Title、Subject 和 Company 等字段替换为此文档的相应信息。关闭该对话框后，通过选择 Edit > Select All（或 Ctrl-A）并按 F9，或只是在字段上单击并按 F9，可以在整个文档中更新自动字段。]')
add_body('写自己的部分的时候就复制一份模板，追加到别人的后面。')
doc.add_page_break()

# ==================== 空白模板 ====================
add_heading1('用例规约：<用例名称>')

add_heading2('用例名称')
add_placeholder('用例编号', '[格式：UC-<模块缩写>-<序号>，例如 UC-CHAT-01]')
add_placeholder('主要主角', '[用例的主要参与者角色]')
add_placeholder('次要主角', '[用例的次要参与者角色，可选]')
add_placeholder('涉众与关注点', '[列出所有与本用例利益相关的人员及其关注的核心问题]')

add_heading2('简要说明')
add_info_blue('[此说明应该简要介绍该用例的作用和目的。一个段落即足以作此说明。应包括：谁在什么场景下做什么，系统提供什么能力，以及该用例在整个系统中的定位。]')
add_placeholder('简要说明内容')

add_heading2('事件流')
add_info_blue('[当主角有所行动时，此用例随即开始。总是由主角来带动用例。用例应说明主角的行为及系统的响应。应按照主角与系统进行对话的形式来逐步引入用例。如果进行了信息交换，则需指出来回传递的具体信息。简单的备选流可以在基本流文本中提供；较复杂的备选流需要单独小节说明。]')

add_heading3('基本流')
add_info_blue('[描述"一切正常"的主路径。从触发事件开始，到用例目标达成为止，按编号步骤描述参与者动作和系统响应。]')
add_placeholder('基本流步骤 1')
add_placeholder('基本流步骤 2')
add_placeholder('...')

add_heading3('备选流')
add_heading3('<第一备选流>')
add_info_blue('[较复杂的备选流应单独说明。备选流代表由于主事件流中发生异常或分支条件而产生的备选行为。当备选流结束时，除非另外说明，主事件流的事件将重新开始。]')
add_placeholder('备选流步骤')

add_heading3('<第二备选流>')
add_placeholder('备选流步骤')

add_heading2('特殊需求')
add_info_blue('[特殊需求通常是非功能性需求，它为一个用例所专有，但无法在用例的事件流文本中较容易或较自然地进行说明。包括：性能、可用性、可靠性、安全性、兼容性、法律或法规方面的需求。]')
add_placeholder('<第一特殊需求>')

add_heading2('前置条件')
add_info_blue('[用例的前置条件是执行用例之前必须存在的系统状态。这些条件必须在用例开始前被满足。]')
add_placeholder('<前置条件一>')

add_heading2('后置条件')
add_info_blue('[用例的后置条件是用例执行完毕系统可能处于的一组状态。包括成功场景和失败场景下的系统状态。]')
add_placeholder('<后置条件一>')

add_heading2('扩展点')
add_info_blue('[此用例的扩展点。扩展点定义了可以在哪些位置向本用例插入扩展行为（如其他用例的 include 或 extend）。]')
add_placeholder('<扩展点名称>')
add_info_blue('[扩展点在事件流中所处位置的定义。]')

add_heading2('活动图')
add_info_blue('[可以用流程图或活动图描述用例的控制流，包含关键活动节点及其转移关系。如果流程图有助于描述复杂的决策流程，请在此处插入或描述。]')
add_placeholder('活动图或活动节点说明表')

doc.add_page_break()

# ==================== 分隔页 ====================
p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
for _ in range(5):
    doc.add_paragraph('')
run = p.add_run('—— 以下为填写示例 ——')
run.font.size = Pt(14)
run.font.italic = True
run.font.color.rgb = RGBColor(128, 128, 128)
doc.add_page_break()

# ==================== 填写示例：发布与互动帖子 ====================
add_heading1('用例规约：发布与互动帖子')

add_heading2('用例名称')
add_body('用例编号：UC-POST-01')
add_body('主要主角：学生用户')
add_body('次要主角：匿名访客（未登录）')
add_body('涉众与关注点：学生用户希望发布校园生活相关问题帖子、浏览信息流并对感兴趣的帖子进行互动（点赞、评论）；运营方希望帖子内容得到有效曝光、互动数据可用于推荐优化。')

add_heading2('简要说明')
add_body('学生用户进入帖子板块后，系统加载个性化推荐帖子信息流，用户可在推荐/热门/最新三种排序间切换。用户通过发布子界面选择板块并填写标题和正文来发布新帖，发布成功后新帖立即进入信息流。用户可对帖子点赞/取消点赞，展开评论区查看、发表评论和回复（仅一层嵌套），也可删除自己发布的帖子。系统在所有互动过程中自动记录行为埋点，为推荐系统提供已消费过滤和兴趣画像数据。该用例是校园互助社区的核心互动入口，与"浏览推荐帖子信息流"用例互补——后者侧重推荐算法和数据流，本用例侧重用户主动发布与互动行为。')
add_body('图 <编号> 给出了"发布与互动帖子"用例图，展示了学生用户围绕帖子发布、信息流浏览、点赞、评论、删除等行为与系统之间的关系。')

add_heading2('事件流')

add_heading3('基本流')
add_body('当学生用户进入帖子板块时，本用例开始。')
add_body('1. 用户进入帖子板块，前端以当前 user_id、默认排序 recommended、默认数量 limit=10 调用 GET /reco/recommendations 加载信息流。')
add_body('2. 系统根据 sort 参数分流：recommended 走推荐流水线（多路召回 + 加权排序 + 重排过滤），hot 按热度公式排序，latest 按发布时间倒序；返回的每条帖子包含标题、正文、作者、互动数和当前用户点赞状态。')
add_body('3. 前端渲染帖子卡片列表，并在每条帖子进入可视区域时上报 impression 行为埋点。')
add_body('4. 用户点击"发布提问"按钮，打开发布子界面（非全屏）。')
add_body('5. 用户从 general/social/dorm/service/library 中选择板块，输入标题（限40字）和正文（限1500字），前端实时显示字数并做非空和长度校验。')
add_body('6. 用户提交后，前端调用 POST /posts?user_id=<user_id>，提交 title、content、board。')
add_body('7. 后端校验字段长度并对所有输入执行 strip()，生成 post_id 并写入 posts 表，返回 201 和 PostDetailResponse。')
add_body('8. 发布成功后，后端清空推荐流水线缓存；前端将新帖插入当前信息流顶部。')
add_body('9. 用户点击帖子卡片的点赞按钮，前端调用 POST /posts/{post_id}/like?user_id=<user_id>；后端按 (post_id, user_id) 幂等处理，返回最新 like_count 和 liked_by_me 状态。')
add_body('10. 用户再次点击点赞按钮取消点赞，前端调用 DELETE /posts/{post_id}/like?user_id=<user_id>；后端幂等处理。')
add_body('11. 用户点击帖子的评论按钮，前端调用 GET /posts/{post_id}/comments?user_id=<user_id>&sort=default 按需加载评论区。')
add_body('12. 用户在评论区输入内容并发表，前端调用 POST /posts/{post_id}/comments?user_id=<user_id>，传入 content 和可选的 parent_comment_id。')
add_body('13. 用户对自己发布的帖子点击删除，前端弹出确认后调用 DELETE /posts/{post_id}?user_id=<user_id>；后端校验作者身份后执行物理删除，返回 204。')
add_body('14. 用例结束（用户离开帖子板块或关闭应用）。')

add_heading3('备选流')

add_heading3('切换信息流排序')
add_body('在信息流展示后或发起请求时，用户将排序从"推荐"切换为"热门"或"最新"，系统改走对应的排序路径（hot 按全局热度，latest 按发布时间），随后回到基本流第3步渲染。')

add_heading3('输入内容不合法')
add_body('1. 如果标题为空或超过40字，前端禁用发布按钮并给出字数提示。')
add_body('2. 如果正文为空或超过1500字，前端禁用发布按钮并给出字数提示。')
add_body('3. 如果用户在提交中重复点击发布，前端保持按钮禁用状态直到请求完成。')
add_body('4. 用户修正输入后，可重新进入基本流第6步。')

add_heading3('匿名访客冷启动')
add_body('1. 如果请求未携带 user_id（未登录），系统无法判断当前用户点赞状态，所有帖子的 liked_by_me 置为 false。')
add_body('2. 匿名用户仍可浏览信息流和评论区，但发布帖子、点赞、评论和删除操作因缺少 user_id 而返回 422 校验错误。')

add_heading3('帖子不存在或已被删除')
add_body('1. 如果前端请求的帖子 post_id 在数据库中不存在（已被删除或从未存在），后端返回 404。')
add_body('2. 前端收到 404 后显示"帖子不存在"提示，不崩溃。')

add_heading3('非作者尝试删除帖子')
add_body('1. 如果某用户尝试删除另一用户发布的帖子，后端校验 author_user_id 与当前 user_id 不一致，返回 403。')
add_body('2. 前端仅对 author_user_id 等于当前 userId 的帖子展示删除入口，后端是最终权限校验点。')

add_heading3('回复三级嵌套被拒绝')
add_body('1. 如果用户在一条回复下面继续回复（parent_comment_id 指向一条回复而非主评论），后端返回 422。')
add_body('2. 前端应在回复按钮的 UI 层级上避免出现此情况（回复仅出现在主评论层级）。')

add_heading3('推荐流水线降级')
add_body('1. 在基本流第2步，若个性化向量召回不可用（BGE 模型未部署），系统自动跳过向量召回，仅以热度/新鲜度兜底。')
add_body('2. 其余排序和重排步骤不变，接口正常返回，不出错。')

add_heading2('特殊需求')
add_body('性能与可用性：推荐请求应在百毫秒级返回（帖子量级几百至几千）；发布、点赞、评论操作应在亚秒级完成。', indent=True)
add_body('降级策略：推荐召回或个性化信号缺失时必须降级返回兜底结果，不得让接口报错。', indent=True)
add_body('幂等性：点赞和取消点赞必须按 (post_id, user_id) 或 (comment_id, user_id) 幂等处理。', indent=True)
add_body('参数校验：title 限 1-40 字、content 限 1-1500 字、board 限 1-50 字、limit 限 1-50，越界返回校验错误。', indent=True)
add_body('权限控制：删除帖子必须是作者本人，后端校验 author_user_id；前端做 UI 层隐藏但不能替代后端校验。', indent=True)
add_body('数据一致性：comment_count 以评论表实时 COUNT 为准；种子数据刷新不覆盖运行期互动数据。', indent=True)
add_body('缓存同步：发布或删除帖子后必须清空推荐流水线缓存，新帖和删除结果立即反映在推荐流中。', indent=True)
add_body('行为埋点：前端统一在 impression/read/comment_open/like 时机批量上报，post_id 不存在时不写入孤立行为。', indent=True)

add_heading2('前置条件')
add_body('1. 后端 FastAPI 服务已启动，/health 接口正常。')
add_body('2. SQLite 帖子库已初始化（含 posts、post_likes、post_comments、post_comment_likes、post_events 表），种子数据已加载。')
add_body('3. 前端已配置正确的后端地址，用户可访问帖子板块页面。')
add_body('4.（可选）用户已登录并具有稳定的 user_id，以获得个性化推荐和完整互动能力。')

add_heading2('后置条件')
add_body('1. 若用户发布了帖子，posts 表中存在新记录，信息流顶部可见新帖。')
add_body('2. 若用户进行了点赞/取消点赞，post_likes 表已更新，对应帖子的 like_count 正确反映最新状态。')
add_body('3. 若用户发表了评论/回复，post_comments 表中存在新记录，评论区实时展示。')
add_body('4. 若用户删除了帖子，该帖及其关联的点赞、评论、埋点数据已被级联清理。')
add_body('5. 行为埋点已写入 post_events 表，可供推荐系统消费。')
add_body('6. 推荐流水线缓存已同步更新，下一次请求反映最新帖子库状态。')

add_heading2('扩展点')
add_heading3('帖子行为埋点扩展点')
add_body('扩展点位置：在基本流第3步"前端渲染帖子卡片并上报曝光"以及第9、11步互动操作之后。')
add_body('当用户在信息流上发生 read（阅读全文）、comment_open（展开评论）、like（点赞成功）行为时，触发扩展用例"上报帖子行为埋点"，由 POST /posts/events 批量记录；其中 read/comment_open/like 会作为后续推荐流水线的已消费过滤依据。')

add_heading3('推荐信息流扩展点')
add_body('扩展点位置：在基本流第2步加载信息流之时。')
add_body('当请求 sort=recommended 时，触发扩展用例"浏览推荐帖子信息流"（UC-RECO-01），由 RecommendationPipeline 执行多路召回、加权排序和重排过滤。')

add_heading2('活动图')
add_body('活动流程说明：')
add_body('图 <编号> 给出了"发布与互动帖子"用例的活动图，重点展示进入板块、加载信息流、排序切换、发布帖子、点赞互动、评论互动、删除帖子等关键节点及其分支。')
doc.add_paragraph('')

add_table_with_data(
    ['活动节点', '说明'],
    [
        ['开始', '用户进入帖子板块，触发信息流加载。'],
        ['加载信息流', '系统按 sort 参数返回推荐/热门/最新帖子列表。'],
        ['渲染帖子卡片', '前端展示帖子标题、正文、互动数和操作按钮。'],
        ['切换排序', '用户在推荐/热门/最新间切换，系统重新加载信息流。'],
        ['打开发布界面', '用户点击"发布提问"，展示板块选择、标题和正文输入区。'],
        ['填写帖子内容', '用户选择板块、输入标题和正文，前端实时校验。'],
        ['提交帖子', '前端调用 POST /posts，后端持久化并返回新帖。'],
        ['缓存失效', '后端清空推荐流水线缓存，新帖同步进入推荐流。'],
        ['点赞/取消点赞', '用户点击点赞按钮，后端幂等处理并返回最新状态。'],
        ['展开评论区', '用户点击评论按钮，按需加载评论列表。'],
        ['发表评论/回复', '用户输入评论内容，后端校验层级后写入。'],
        ['删除帖子', '作者确认删除后，后端校验权限并物理删除。'],
        ['上报行为埋点', '前端在曝光、阅读、评论展开、点赞时自动上报。'],
        ['结束', '用户离开帖子板块或关闭应用。'],
    ]
)


# ---- 保存 ----
out_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'docs', '用例规约模版.docx')
doc.save(out_path)
print(f'OK: {out_path}')
