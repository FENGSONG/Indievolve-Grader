#!/usr/bin/env python3
"""生成项目代码修改报告 Word 文档"""
from docx import Document
from docx.shared import Pt, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml.ns import qn

OUTPUT = "data_online/reports/项目代码修改报告.docx"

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
    table = doc.add_table(rows=1 + len(rows), cols=len(headers))
    table.style = 'Table Grid'
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    for i, h in enumerate(headers):
        cell = table.rows[0].cells[i]
        cell.text = h
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = p.runs[0]
        run.bold = True
        run.font.size = Pt(10)
        run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
        shading = cell._element.get_or_add_tcPr()
        bg = shading.makeelement(qn('w:shd'), {
            qn('w:fill'): '2F5496', qn('w:val'): 'clear',
        })
        shading.append(bg)
    for ri, row in enumerate(rows):
        for ci, val in enumerate(row):
            cell = table.rows[1 + ri].cells[ci]
            cell.text = str(val)
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER if ci != 0 else WD_ALIGN_PARAGRAPH.LEFT
            for run in p.runs:
                run.font.size = Pt(10)
    if col_widths:
        for i, w in enumerate(col_widths):
            for row in table.rows:
                row.cells[i].width = Cm(w)
    doc.add_paragraph()
    return table


def code_block(text):
    p = doc.add_paragraph()
    run = p.add_run(text)
    run.font.name = 'Consolas'
    run.font.size = Pt(9)
    return p


# ══════════════════════════════════════════════════════════════════════
# 标题
# ══════════════════════════════════════════════════════════════════════
title = doc.add_heading('项目代码修改报告', level=0)
title.alignment = WD_ALIGN_PARAGRAPH.CENTER

p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
run = p.add_run('日期: 2026-04-03 | 项目: LLM 答题卡识别系统')
run.font.size = Pt(11)
run.font.color.rgb = RGBColor(0x66, 0x66, 0x66)

doc.add_paragraph()

# ── 1. 修改概述 ──
doc.add_heading('一、修改概述', level=1)

doc.add_paragraph(
    '本次修改围绕"英语客观题多模型识别能力测试"需求，对原有测试脚本进行了重构，'
    '并新建了模块化的测试框架。核心变化是：引入 Claude-Sonnet-4.6 作为对照模型，'
    '新增重试机制和统计指标，输出标准化的 JSON + Excel 报告。'
)

add_table(
    ['类型', '数量', '说明'],
    [
        ['修改已有文件', '2', 'test_english_3models.py, gen_excel_4rounds.py'],
        ['新建文件', '5', 'api_client.py, evaluator.py, benchmark_subject.py, report_excel.py, 英语客观题提示词.txt'],
        ['生成文件', '2', '英语客观题识别测试方案.docx, 项目代码修改报告.docx'],
    ],
    col_widths=[4, 2, 10],
)

# ── 2. 文件修改明细 ──
doc.add_heading('二、文件修改明细', level=1)

# --- 2.1 test_english_3models.py ---
doc.add_heading('2.1  test_english_3models.py（重构）', level=2)
p = doc.add_paragraph()
run = p.add_run('路径: ')
run.bold = True
p.add_run('D:\\indievolve\\data_online\\test_english_3models.py')

add_table(
    ['修改点', '修改前', '修改后'],
    [
        ['死代码', 'test_one_student() 函数存在但未被调用（70行）', '已删除'],
        ['API Key', 'DashScope key 直接硬编码在源码中', '改为 os.environ.get("DASHSCOPE_API_KEY", fallback)'],
        ['费用计算', 'OpenRouter 费用用硬编码的 2.00/12.00，\n与 MODELS 定义的 price 字段不一致', '提取为 calc_cost() 函数，\n统一使用 model 定义的 input_price/output_price'],
        ['重复逻辑', '费用计算、答案解析、对比逻辑\n在 test_one_student 和 run_single_task 中重复', '提取为 calc_cost()、extract_model_answers()、\ncompare_answers() 三个独立函数'],
        ['重试机制', '无。DashScope 限流和 Gemini 截断\n只打印警告', '新增 call_model_with_retry()，\n最多3次，指数退避 5s->10s->20s'],
        ['路径硬编码', 'SUBJECT_DIR、PROMPT_FILE、\n输出路径全部写死', '改为环境变量可覆盖的配置常量'],
        ['题目数', '硬编码 total_questions=55', '从学生数据动态获取'],
        ['JSON输出', '无 models 字段', '新增 models 字段供报告脚本自动读取'],
    ],
    col_widths=[3, 5.5, 5.5],
)

# --- 2.2 gen_excel_4rounds.py ---
doc.add_heading('2.2  gen_excel_4rounds.py（重构）', level=2)
p = doc.add_paragraph()
run = p.add_run('路径: ')
run.bold = True
p.add_run('D:\\indievolve\\data_online\\gen_excel_4rounds.py')

add_table(
    ['修改点', '修改前', '修改后'],
    [
        ['模型名硬编码', 'model_names 列表手动写死3个模型名', '从 JSON 的 models 字段自动提取'],
        ['路径硬编码', '输入输出路径写死', '通过环境变量 INPUT_JSON / OUTPUT_XLSX 可覆盖'],
        ['列数固定', '表头/列宽按3个模型写死', '根据 num_models 动态计算'],
        ['排名填色越界', '只有 gold/silver/bronze 3个填色', '模型超过3个时不再报错'],
        ['标题硬编码', '"10名学生 x 3模型 x 4轮"', '学生数、模型数、轮数从数据中动态获取'],
    ],
    col_widths=[3, 5.5, 5.5],
)

# ── 3. 新建文件 ──
doc.add_heading('三、新建文件', level=1)

# --- 3.1 api_client.py ---
doc.add_heading('3.1  api_client.py — 统一 API 调用模块', level=2)
p = doc.add_paragraph()
run = p.add_run('路径: ')
run.bold = True
p.add_run('D:\\indievolve\\data_online\\api_client.py')

doc.add_paragraph('职责: 封装 DashScope 和 OpenRouter 两种 API 的调用逻辑，提供统一的 call_model() 接口。')

add_table(
    ['函数/类', '功能'],
    [
        ['_call_dashscope()', '调用 DashScope OpenAI 兼容接口，返回 (content, in_tok, out_tok, elapsed)'],
        ['_call_openrouter()', '调用 OpenRouter API，检测 finish_reason=length 截断并抛出 TruncatedError'],
        ['TruncatedError', '自定义异常，响应被 max_tokens 截断时抛出'],
        ['call_model()', '统一入口，自动重试3次，指数退避(5s->10s->20s)，\n截断时自动加大 max_tokens 重试'],
        ['calc_cost()', '根据模型定义的价格计算费用，USD 模型按 6.88 汇率转人民币，\n统一返回 (cost_cny, "¥x.xxxx")'],
    ],
    col_widths=[4, 10],
)

# --- 3.2 evaluator.py ---
doc.add_heading('3.2  evaluator.py — 答案解析与统计模块', level=2)
p = doc.add_paragraph()
run = p.add_run('路径: ')
run.bold = True
p.add_run('D:\\indievolve\\data_online\\evaluator.py')

add_table(
    ['函数', '功能'],
    [
        ['parse_json()', '从模型返回文本中提取 JSON 对象（支持 markdown 代码块、嵌套对象）'],
        ['extract_answers()', '从 JSON 中提取 answers 字典'],
        ['compare_answers()', '逐题对比模型答案与标准答案，返回 (命中数, 总数, 明细)'],
        ['calc_accuracy()', '计算准确率百分比'],
        ['calc_std_dev()', '计算标准差（评估多轮稳定性）'],
        ['calc_success_rate()', '计算成功率百分比'],
        ['summarize_model()', '汇总模型全部结果，计算准确率/标准差/成功率/vs对照差异/淘汰判定'],
    ],
    col_widths=[4, 10],
)

doc.add_paragraph('淘汰判定规则（在 summarize_model 中实现）:')
items = [
    '准确率低于对照模型 5 个百分点以上 -> 标记"不推荐"',
    '标准差 > 5% -> 标记"不稳定"',
    '成功率 < 90% -> 标记"不可靠"',
]
for item in items:
    doc.add_paragraph(item, style='List Bullet')

# --- 3.3 benchmark_subject.py ---
doc.add_heading('3.3  benchmark_subject.py — 单科测试主入口', level=2)
p = doc.add_paragraph()
run = p.add_run('路径: ')
run.bold = True
p.add_run('D:\\indievolve\\data_online\\benchmark_subject.py')

doc.add_paragraph('核心职责: 加载数据 -> 构建任务 -> 并发调用 -> 汇总统计 -> 保存 JSON')

doc.add_paragraph()
p = doc.add_paragraph()
run = p.add_run('命令行参数:')
run.bold = True

code_block(
    'python benchmark_subject.py\n'
    '  --subject 英语          # 学科名称（默认英语）\n'
    '  --subject-dir <path>    # 学科数据目录（默认自动查找）\n'
    '  --prompt <path>         # 提示词文件（默认: 答案提取指令/客观题/客观题提示词.txt）\n'
    '  --rounds 4              # 测试轮次（默认4）\n'
    '  --workers 15            # 并发数（默认15）\n'
    '  --output-dir <path>     # 输出目录（默认: data_online/reports）'
)

doc.add_paragraph()
p = doc.add_paragraph()
run = p.add_run('4 个模型配置:')
run.bold = True

add_table(
    ['模型', '角色', 'API', 'model_id', '输入价格', '输出价格'],
    [
        ['Claude-Sonnet-4.6', '对照', 'OpenRouter', 'anthropic/claude-sonnet-4-6-20260218', '$3.00', '$15.00'],
        ['Qwen3.6-Plus', '挑战', 'DashScope', 'qwen3.6-plus', '¥2.00', '¥8.00'],
        ['Qwen3-VL-Plus', '挑战', 'DashScope', 'qwen3-vl-plus', '¥2.00', '¥5.00'],
        ['Gemini-3.1-Pro', '挑战', 'OpenRouter', 'google/gemini-3.1-pro-preview', '$2.00', '$12.00'],
    ],
    col_widths=[3, 1.3, 2, 5, 1.5, 1.5],
)

# --- 3.4 report_excel.py ---
doc.add_heading('3.4  report_excel.py — Excel 报告生成', level=2)
p = doc.add_paragraph()
run = p.add_run('路径: ')
run.bold = True
p.add_run('D:\\indievolve\\data_online\\report_excel.py')

doc.add_paragraph('从 benchmark JSON 读取数据，生成包含 4 个 Sheet 的 Excel 报告:')

add_table(
    ['Sheet', '内容', '特色'],
    [
        ['综合排名', '4模型横向对比:\n准确率/标准差/成功率/耗时/费用/vs对照/判定', '按准确率排名，对照行蓝底，\n淘汰项红色标注'],
        ['vs 对照分析', '每个挑战模型与 Claude 的差异，\n含按学生维度的对比', 'vs对照差异按颜色区分:\n绿=优于 / 黄=接近 / 红=差'],
        ['逐轮明细', '4轮 x 10学生 x 4模型的每次调用结果', '100%绿色 / 90%+黄色 / <80%红色\n对照列蓝底'],
        ['按学生汇总', '每个学生在4个模型上的4轮综合表现', '显示成功轮数和错误轮数'],
    ],
    col_widths=[3, 5.5, 5.5],
)

code_block('python report_excel.py --input data_online/reports/英语_benchmark.json')

# --- 3.5 英语客观题提示词 ---
doc.add_heading('3.5  英语客观题提示词.txt — 英语专属提示词', level=2)
p = doc.add_paragraph()
run = p.add_run('路径: ')
run.bold = True
p.add_run('D:\\indievolve\\答案提取指令\\客观题\\英语客观题提示词.txt')

doc.add_paragraph('基于对原版客观题提示词的分析和 487 个错误案例的研究，生成英语专属版本。')

add_table(
    ['改动点', '原版', '英语专属版'],
    [
        ['答题卡布局', '无描述', '明确4个区域的排列方式（4列x5行等）和选项范围'],
        ['36-40题选项', '"A B C D 等"（模糊）', '明确标注 A B C D E F G 七个选项，\n要求逐个检查全部7个选项'],
        ['输出字段', 'answers + confidence + flags', '仅输出 answers（减少token消耗和截断风险）'],
        ['识别规则', '完整保留', '完整保留（涂改处理、逐题检查等）'],
    ],
    col_widths=[3, 5.5, 5.5],
)

doc.add_paragraph('注: 默认测试使用通用客观题提示词。英语专属版可通过 --prompt 参数指定。')

# ── 4. 目录结构 ──
doc.add_heading('四、修改后目录结构', level=1)

code_block(
    'D:\\indievolve\\data_online\\\n'
    '  ├── api_client.py              [新建] 统一API调用 + 重试 + 费用计算\n'
    '  ├── evaluator.py               [新建] 答案解析 + 对比 + 统计指标\n'
    '  ├── benchmark_subject.py       [新建] 单科测试主入口（通用）\n'
    '  ├── report_excel.py            [新建] Excel报告生成（4个Sheet）\n'
    '  ├── test_english_3models.py    [重构] 原英语3模型测试脚本\n'
    '  ├── gen_excel_4rounds.py       [重构] 原Excel报告生成脚本\n'
    '  ├── gen_test_plan.py           [新建] 测试方案Word文档生成\n'
    '  ├── gen_change_report.py       [新建] 本修改报告生成\n'
    '  └── reports/                   [新建] 报告输出目录\n'
    '        ├── 英语_benchmark.json    (测试后生成)\n'
    '        ├── 英语_benchmark.xlsx    (测试后生成)\n'
    '        └── 项目代码修改报告.docx   (本文档)\n'
    '\n'
    'D:\\indievolve\\答案提取指令\\客观题\\\n'
    '  ├── 客观题提示词.txt             [未修改] 通用客观题提示词（默认使用）\n'
    '  └── 英语客观题提示词.txt         [新建] 英语专属提示词（可选）'
)

# ── 5. 使用方式 ──
doc.add_heading('五、使用方式', level=1)

doc.add_heading('5.1  运行英语测试', level=2)
code_block(
    'cd D:\\indievolve\n'
    'python data_online/benchmark_subject.py'
)
doc.add_paragraph('默认: 英语 + 通用客观题提示词 + 4轮 + 15并发，输出到 data_online/reports/')

doc.add_heading('5.2  使用英语专属提示词', level=2)
code_block(
    'python data_online/benchmark_subject.py \\\n'
    '  --prompt 答案提取指令/客观题/英语客观题提示词.txt'
)

doc.add_heading('5.3  生成 Excel 报告', level=2)
code_block(
    'python data_online/report_excel.py \\\n'
    '  --input data_online/reports/英语_benchmark.json'
)

doc.add_heading('5.4  后续扩展到其他学科', level=2)
code_block(
    'python data_online/benchmark_subject.py --subject 数学\n'
    'python data_online/report_excel.py --input data_online/reports/数学_benchmark.json'
)

# ── 保存 ──
doc.save(OUTPUT)
print(f"已生成: {OUTPUT}")
