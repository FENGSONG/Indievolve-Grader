#!/usr/bin/env python3
"""生成英语客观题4模型识别测试方案 Word 文档"""
from docx import Document
from docx.shared import Pt, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml.ns import qn

OUTPUT = "data_online/英语客观题识别测试方案.docx"

doc = Document()

# ── 全局样式 ──
style = doc.styles['Normal']
style.font.name = '微软雅黑'
style.font.size = Pt(11)
style.element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')
style.paragraph_format.space_after = Pt(4)
style.paragraph_format.line_spacing = 1.25

for level in range(1, 4):
    hs = doc.styles[f'Heading {level}']
    hs.font.name = '微软雅黑'
    hs.element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')
    hs.font.color.rgb = RGBColor(0x1F, 0x47, 0x88)


def add_table(headers, rows, col_widths=None):
    """添加带样式的表格"""
    table = doc.add_table(rows=1 + len(rows), cols=len(headers))
    table.style = 'Table Grid'
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    # 表头
    for i, h in enumerate(headers):
        cell = table.rows[0].cells[i]
        cell.text = h
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = p.runs[0]
        run.bold = True
        run.font.size = Pt(10)
        run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
        # 表头背景色
        shading = cell._element.get_or_add_tcPr()
        bg = shading.makeelement(qn('w:shd'), {
            qn('w:fill'): '2F5496',
            qn('w:val'): 'clear',
        })
        shading.append(bg)
    # 数据行
    for ri, row in enumerate(rows):
        for ci, val in enumerate(row):
            cell = table.rows[1 + ri].cells[ci]
            cell.text = str(val)
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            for run in p.runs:
                run.font.size = Pt(10)
    # 列宽
    if col_widths:
        for i, w in enumerate(col_widths):
            for row in table.rows:
                row.cells[i].width = Cm(w)
    doc.add_paragraph()
    return table


# ══════════════════════════════════════════════════════════════════════
# 标题
# ══════════════════════════════════════════════════════════════════════
title = doc.add_heading('英语客观题多模型识别能力测试方案', level=0)
title.alignment = WD_ALIGN_PARAGRAPH.CENTER

doc.add_paragraph()

# ── 1. 测试配置 ──
doc.add_heading('一、测试配置', level=1)

add_table(
    ['项目', '值'],
    [
        ['学科', '英语（客观题 55 题单选）'],
        ['样本', '10 名学生答题卡（选择题.png）'],
        ['对照模型', 'Claude-Sonnet-4.6（当前生产用模型）'],
        ['挑战模型', 'Qwen3.6-Plus、Qwen3-VL-Plus、Gemini-3.1-Pro'],
        ['测试轮次', '4 轮'],
        ['并发策略', '同一张图片同时发给 4 个模型'],
    ],
    col_widths=[4, 12],
)

# ── 2. 测试目的 ──
doc.add_heading('二、测试目的', level=1)

doc.add_paragraph(
    '以 Claude-Sonnet-4.6 作为基线（Baseline），评估其他 3 个模型能否在准确率、'
    '稳定性、速度、成本上达到或超越基线，为后续模型替换/选型提供数据支撑。'
)

# ── 3. 模型信息 ──
doc.add_heading('三、模型信息', level=1)

add_table(
    ['模型', '角色', '接入方式', '输入价格', '输出价格'],
    [
        ['Claude-Sonnet-4.6', '对照', 'OpenRouter', '$3.00/1M tokens', '$15.00/1M tokens'],
        ['Qwen3.6-Plus', '挑战', 'DashScope', '¥2.00/1M tokens', '¥8.00/1M tokens'],
        ['Qwen3-VL-Plus', '挑战', 'DashScope', '¥2.00/1M tokens', '¥5.00/1M tokens'],
        ['Gemini-3.1-Pro', '挑战', 'OpenRouter', '$2.00/1M tokens', '$12.00/1M tokens'],
    ],
    col_widths=[3.5, 1.5, 2.5, 3.5, 3.5],
)

# ── 4. 测试流程 ──
doc.add_heading('四、测试流程', level=1)

doc.add_paragraph('每轮测试按以下流程执行，共 4 轮：')
doc.add_paragraph()

steps = [
    ('加载数据', '读取 10 名学生的答题卡图片（选择题.png）和标准答案（grading_result.json 中的 recognized_answers）。'),
    ('构建任务', '为每个"学生 x 模型"组合创建一个调用任务，共 10 x 4 = 40 个任务/轮。'),
    ('并发调用', '同一张答题卡图片同时发给 4 个模型，确保对比公平。使用线程池并发执行，DashScope 限流 5 并发，OpenRouter 限流 10 并发。'),
    ('解析答案', '从模型返回的文本中提取 JSON 格式的答案字典。'),
    ('逐题对比', '将模型识别的答案与 recognized_answers 逐题比较，记录命中/未命中。'),
    ('记录结果', '保存每次调用的准确率、耗时、token 用量、费用、逐题明细。'),
]
for i, (title_text, desc) in enumerate(steps, 1):
    p = doc.add_paragraph()
    run = p.add_run(f'步骤 {i}：{title_text}')
    run.bold = True
    p.add_run(f'\n{desc}')

doc.add_paragraph()

# 流程图（文字版）
p = doc.add_paragraph()
run = p.add_run('并发执行示意：')
run.bold = True

flow_text = """
同一张答题卡图片
    |---> Claude-Sonnet-4.6 (对照) ---|
    |---> Qwen3.6-Plus               ---|    x 4轮
    |---> Qwen3-VL-Plus              ---|
    |---> Gemini-3.1-Pro              ---|
                      |
           与 recognized_answers 逐题对比
                      |
           各模型 vs 对照模型，计算差异
"""
p = doc.add_paragraph()
run = p.add_run(flow_text.strip())
run.font.name = 'Consolas'
run.font.size = Pt(9)

doc.add_paragraph()

# ── 5. 重试机制 ──
doc.add_heading('五、重试机制', level=1)

doc.add_paragraph('针对 API 调用不稳定的情况（尤其是 Gemini），设计如下重试策略：')

add_table(
    ['场景', '处理方式', '最大重试次数'],
    [
        ['网络超时 / HTTP 错误', '指数退避重试（5s -> 10s -> 20s）', '3 次'],
        ['DashScope 限流 (429)', '指数退避重试', '3 次'],
        ['Gemini 响应截断\n(finish_reason=length)', '加大 max_tokens 后重试', '3 次'],
        ['JSON 解析失败', '重新调用获取', '3 次'],
        ['3 次全部失败', '记录为该次失败，不阻塞其他任务', '-'],
    ],
    col_widths=[4, 6.5, 3],
)

# ── 6. 评估指标 ──
doc.add_heading('六、评估指标', level=1)

add_table(
    ['指标', '计算方式', '说明'],
    [
        ['准确率', '命中题数 / 总题数', '核心指标'],
        ['vs 对照差异', '该模型准确率 - Claude 准确率', '正值 = 优于对照'],
        ['稳定性（标准差）', '4 轮准确率的标准差', '越小越稳定'],
        ['成功率', '成功调用次数 / 总调用次数', 'API 可靠性'],
        ['平均耗时', '成功调用的平均响应时间', '速度参考'],
        ['总费用', 'token 用量 x 单价', '成本参考'],
        ['性价比', '准确率 / 单次调用均价', '综合参考'],
    ],
    col_widths=[3, 5, 5.5],
)

# ── 7. 淘汰标准 ──
doc.add_heading('七、淘汰标准', level=1)

doc.add_paragraph('以 Claude-Sonnet-4.6 的表现为基线，满足以下任一条件的模型标记为不推荐，后续学科测试中直接跳过：')

add_table(
    ['条件', '阈值', '标记'],
    [
        ['准确率低于对照', '差距 > 5 个百分点', '不推荐'],
        ['稳定性差', '标准差 > 5%', '不稳定'],
        ['API 不可靠', '成功率 < 90%', '不可靠'],
    ],
    col_widths=[4, 5, 4],
)

# ── 8. 输出物 ──
doc.add_heading('八、输出物', level=1)

doc.add_heading('8.1 JSON 原始数据', level=2)
doc.add_paragraph('包含每轮 x 每学生 x 每模型的完整结果：准确率、逐题明细、token 用量、耗时、费用、模型原始返回。')

doc.add_heading('8.2 Excel 测试报告（4 个 Sheet）', level=2)

add_table(
    ['Sheet', '内容'],
    [
        ['综合排名', '4 模型横向对比：准确率、稳定性、成功率、耗时、费用，Claude 行标注"对照"'],
        ['vs 对照分析', '每个挑战模型与 Claude 的逐项差异，含每个学生维度的对比'],
        ['逐轮明细', '4 轮 x 10 学生 x 4 模型的每次调用结果'],
        ['按学生汇总', '每个学生在 4 个模型上的 4 轮综合表现'],
    ],
    col_widths=[3, 11],
)

# ── 9. 通用性设计 ──
doc.add_heading('九、通用性设计', level=1)

doc.add_paragraph('本测试方案和脚本设计为单科通用，后续扩展到其他学科只需更改参数：')

p = doc.add_paragraph()
run = p.add_run('python benchmark_subject.py --subject 数学 --prompt 数学提示词.txt')
run.font.name = 'Consolas'
run.font.size = Pt(10)

doc.add_paragraph()
points = [
    '脚本自动读取指定学科目录下的所有学生数据',
    '模型列表中被淘汰的模型自动跳过，只测试存活模型 + 对照',
    '报告生成脚本自适应模型数量，无需手动修改',
    '提示词文件按学科独立管理，支持客观题/主观题不同模板',
]
for pt in points:
    doc.add_paragraph(pt, style='List Bullet')

# ── 保存 ──
doc.save(OUTPUT)
print(f"已生成: {OUTPUT}")
