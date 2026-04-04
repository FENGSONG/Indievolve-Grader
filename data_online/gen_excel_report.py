#!/usr/bin/env python3
"""从 benchmark CSV 生成 Excel 报告"""
import csv, json, re, os
from collections import defaultdict
from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
from openpyxl.utils import get_column_letter

RATE = 6.88
data_dir = 'data_online/data_online'
csv_path = 'data_online/benchmark_results_9models.csv'
out_path = 'data_online/客观题识别能力测试报告.xlsx'

# ═══ 1. 加载正确答案 ═══
correct_map = {}
for subj in ['化学', '历史', '地理']:
    subj_dir = os.path.join(data_dir, subj)
    for stu_dir in os.listdir(subj_dir):
        fp = os.path.join(subj_dir, stu_dir, 'grading_result.json')
        if not os.path.exists(fp):
            continue
        with open(fp, encoding='utf-8') as f:
            d = json.load(f)
        stu_name = d.get('student_name', '')
        for q in d['questions']:
            if q['question_type'] == 'objective':
                correct_map[(subj, stu_name)] = q.get('correct_answers', {})
                break

# ═══ 2. 读取成功数据 ═══
rows = []
with open(csv_path, encoding='utf-8-sig') as f:
    for r in csv.DictReader(f):
        if r.get('model_name') and not r.get('error', '').strip():
            rows.append(r)

# ═══ 3. 解析答案 ═══
def parse_answers(raw):
    if not raw:
        return {}
    text = raw.strip()
    text = re.sub(r'^```(?:json)?\s*\n?', '', text)
    text = re.sub(r'\n?\s*```\s*$', '', text)
    text = text.strip()
    try:
        obj = json.loads(text)
        if isinstance(obj, dict):
            return obj.get('answers', obj) if 'answers' in obj else obj
    except:
        pass
    depth = 0
    start = None
    for i, ch in enumerate(text):
        if ch == '{':
            if depth == 0: start = i
            depth += 1
        elif ch == '}':
            depth -= 1
            if depth == 0 and start is not None:
                try:
                    obj = json.loads(text[start:i+1])
                    if isinstance(obj, dict):
                        return obj.get('answers', obj) if 'answers' in obj else obj
                except:
                    start = None
    return {}

# ═══ 4. 组织数据 ═══
data = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
model_stats = defaultdict(lambda: {
    "time_sum": 0, "cost_sum": 0, "count": 0,
    "correct": 0, "total": 0,
    "consistent": 0, "consistent_total": 0,
    "by_subject": defaultdict(lambda: {
        "time_sum": 0, "cost_sum": 0, "count": 0,
        "correct": 0, "total": 0,
    })
})

for r in rows:
    m = r['model_name']
    subj = r['subject']
    stu = r['student_name']
    rnd = r.get('round', '?')
    raw = r.get('raw_response', '')
    t = float(r.get('response_time_s', 0) or 0)
    cost = float(r.get('cost_usd', 0) or 0)
    answers = parse_answers(raw)

    data[m][subj][stu].append({
        "round": rnd, "answers": answers, "time": t, "cost": cost,
    })

    correct_ans = correct_map.get((subj, stu), {})
    hits = 0
    total_q = len(correct_ans)
    for qnum, ca in correct_ans.items():
        ma = str(answers.get(qnum, answers.get(str(qnum), ''))).strip().upper()
        if ma == str(ca).strip().upper():
            hits += 1

    ms = model_stats[m]
    ms["time_sum"] += t
    ms["cost_sum"] += cost
    ms["count"] += 1
    ms["correct"] += hits
    ms["total"] += total_q

    bs = ms["by_subject"][subj]
    bs["time_sum"] += t
    bs["cost_sum"] += cost
    bs["count"] += 1
    bs["correct"] += hits
    bs["total"] += total_q

# 一致性
for m in data:
    for subj in data[m]:
        for stu in data[m][subj]:
            rounds_list = data[m][subj][stu]
            if len(rounds_list) >= 2:
                ans_strs = [json.dumps(rd['answers'], sort_keys=True) for rd in rounds_list]
                model_stats[m]["consistent_total"] += 1
                if len(set(ans_strs)) == 1:
                    model_stats[m]["consistent"] += 1

all_models = sorted(model_stats.keys(), key=lambda m: -model_stats[m]['correct'] / max(model_stats[m]['total'], 1))

# ═══ 5. 样式定义 ═══
header_font = Font(bold=True, size=11, color="FFFFFF")
header_fill = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
header_align = Alignment(horizontal="center", vertical="center", wrap_text=True)
cell_align = Alignment(horizontal="center", vertical="center")
left_align = Alignment(horizontal="left", vertical="center")
thin_border = Border(
    left=Side(style='thin'), right=Side(style='thin'),
    top=Side(style='thin'), bottom=Side(style='thin')
)
correct_fill = PatternFill(start_color="C6EFCE", end_color="C6EFCE", fill_type="solid")
wrong_fill = PatternFill(start_color="FFC7CE", end_color="FFC7CE", fill_type="solid")
rank_fills = [
    PatternFill(start_color="FFD700", end_color="FFD700", fill_type="solid"),  # gold
    PatternFill(start_color="C0C0C0", end_color="C0C0C0", fill_type="solid"),  # silver
    PatternFill(start_color="CD7F32", end_color="CD7F32", fill_type="solid"),  # bronze
]

def style_header(ws, row, max_col):
    for col in range(1, max_col + 1):
        cell = ws.cell(row=row, column=col)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = header_align
        cell.border = thin_border

def style_cell(cell, align=cell_align):
    cell.alignment = align
    cell.border = thin_border

# ═══ 6. 创建 Excel ═══
wb = Workbook()

# ── Sheet 1: 综合排名 ──
ws1 = wb.active
ws1.title = "综合排名"
ws1.append(["客观题（单选）识别能力测试报告"])
ws1.merge_cells('A1:G1')
ws1['A1'].font = Font(bold=True, size=16)
ws1['A1'].alignment = Alignment(horizontal="center")

ws1.append([])
ws1.append(["测试范围：化学(14题)、历史(16题)、地理(16题)，均为单选题"])
ws1.merge_cells('A3:G3')
ws1.append(["测试方式：每张答题卡由 9 个模型各识别 5 次"])
ws1.merge_cells('A4:G4')
ws1.append([f"有效记录：{len(rows)} 条 | 汇率：1 USD = {RATE} CNY | 时间：2026-04-02"])
ws1.merge_cells('A5:G5')
ws1.append([])

headers = ["排名", "模型", "识别准确率", "5轮一致性", "平均耗时", "单次费用(¥)", "总费用(¥)"]
ws1.append(headers)
style_header(ws1, 7, len(headers))

for i, m in enumerate(all_models, 1):
    s = model_stats[m]
    acc = s['correct'] / s['total'] * 100 if s['total'] else 0
    cons = s['consistent'] / s['consistent_total'] * 100 if s['consistent_total'] else 0
    avg_t = s['time_sum'] / s['count'] if s['count'] else 0
    total_cny = s['cost_sum'] * RATE
    per_cny = total_cny / s['count'] if s['count'] else 0

    row_data = [i, m, f"{acc:.1f}%", f"{cons:.0f}%", f"{avg_t:.2f}s", f"¥{per_cny:.4f}", f"¥{total_cny:.2f}"]
    ws1.append(row_data)
    row_num = 7 + i
    for col in range(1, len(headers) + 1):
        cell = ws1.cell(row=row_num, column=col)
        style_cell(cell, left_align if col == 2 else cell_align)
    # 前三名高亮
    if i <= 3:
        for col in range(1, len(headers) + 1):
            ws1.cell(row=row_num, column=col).fill = rank_fills[i - 1]

ws1.column_dimensions['A'].width = 6
ws1.column_dimensions['B'].width = 22
ws1.column_dimensions['C'].width = 14
ws1.column_dimensions['D'].width = 14
ws1.column_dimensions['E'].width = 12
ws1.column_dimensions['F'].width = 14
ws1.column_dimensions['G'].width = 12

# ── Sheet 2: 分科目 ──
ws2 = wb.create_sheet("分科目准确率")

row_num = 1
for subj in ['化学', '历史', '地理']:
    ws2.cell(row=row_num, column=1, value=f"{subj}").font = Font(bold=True, size=14)
    row_num += 1

    headers = ["模型", "准确率", "正确/总题", "平均耗时", "总费用(¥)"]
    for col, h in enumerate(headers, 1):
        ws2.cell(row=row_num, column=col, value=h)
    style_header(ws2, row_num, len(headers))
    row_num += 1

    ranked = sorted(all_models, key=lambda m: -model_stats[m]['by_subject'][subj]['correct'] / max(model_stats[m]['by_subject'][subj]['total'], 1))
    for m in ranked:
        bs = model_stats[m]['by_subject'][subj]
        if not bs['total']:
            continue
        acc = bs['correct'] / bs['total'] * 100
        avg_t = bs['time_sum'] / bs['count'] if bs['count'] else 0
        total_cny = bs['cost_sum'] * RATE
        vals = [m, f"{acc:.1f}%", f"{bs['correct']}/{bs['total']}", f"{avg_t:.2f}s", f"¥{total_cny:.2f}"]
        for col, v in enumerate(vals, 1):
            cell = ws2.cell(row=row_num, column=col, value=v)
            style_cell(cell, left_align if col == 1 else cell_align)
        row_num += 1
    row_num += 1

ws2.column_dimensions['A'].width = 22
ws2.column_dimensions['B'].width = 12
ws2.column_dimensions['C'].width = 14
ws2.column_dimensions['D'].width = 12
ws2.column_dimensions['E'].width = 12

# ── Sheet 3+: 每科识别明细 ──
for subj in ['化学', '历史', '地理']:
    sample_correct = None
    for key in correct_map:
        if key[0] == subj:
            sample_correct = correct_map[key]
            break
    if not sample_correct:
        continue
    qnums = sorted(sample_correct.keys(), key=lambda x: int(x) if x.isdigit() else x)

    ws = wb.create_sheet(f"{subj}明细")

    all_students = set()
    for m in data:
        for stu in data[m].get(subj, {}):
            all_students.add(stu)

    row_num = 1
    for stu in sorted(all_students):
        correct_ans = correct_map.get((subj, stu), {})

        # 学生名
        ws.cell(row=row_num, column=1, value=f"{stu}").font = Font(bold=True, size=12)
        row_num += 1

        # 正确答案行
        ws.cell(row=row_num, column=1, value="正确答案")
        ws.cell(row=row_num, column=1).font = Font(bold=True, color="4472C4")
        ws.cell(row=row_num, column=2, value="")
        for qi, q in enumerate(qnums):
            cell = ws.cell(row=row_num, column=3 + qi, value=correct_ans.get(q, ''))
            cell.font = Font(bold=True, color="4472C4")
            style_cell(cell)
        row_num += 1

        # 表头
        headers = ["模型", "轮次"] + qnums + ["正确数", "耗时", "费用(¥)"]
        for col, h in enumerate(headers, 1):
            ws.cell(row=row_num, column=col, value=h)
        style_header(ws, row_num, len(headers))
        row_num += 1

        # 数据行
        for m in all_models:
            rounds_list = data[m].get(subj, {}).get(stu, [])
            for rd in sorted(rounds_list, key=lambda x: str(x['round'])):
                ans = rd['answers']
                hits = 0
                col = 1
                ws.cell(row=row_num, column=col, value=m)
                style_cell(ws.cell(row=row_num, column=col), left_align)
                col += 1
                ws.cell(row=row_num, column=col, value=f"R{rd['round']}")
                style_cell(ws.cell(row=row_num, column=col))
                col += 1

                for q in qnums:
                    ma = str(ans.get(q, ans.get(str(q), ''))).strip().upper()
                    ca = str(correct_ans.get(q, '')).strip().upper()
                    cell = ws.cell(row=row_num, column=col, value=ma if ma else "—")
                    style_cell(cell)
                    if ma == ca:
                        cell.fill = correct_fill
                        hits += 1
                    elif ma:
                        cell.fill = wrong_fill
                        cell.font = Font(color="FF0000")
                    col += 1

                ws.cell(row=row_num, column=col, value=f"{hits}/{len(qnums)}")
                style_cell(ws.cell(row=row_num, column=col))
                col += 1
                ws.cell(row=row_num, column=col, value=f"{rd['time']:.1f}s")
                style_cell(ws.cell(row=row_num, column=col))
                col += 1
                cost_cny = rd['cost'] * RATE
                ws.cell(row=row_num, column=col, value=f"¥{cost_cny:.4f}")
                style_cell(ws.cell(row=row_num, column=col))

                row_num += 1

        row_num += 1  # 学生之间空一行

    # 列宽
    ws.column_dimensions['A'].width = 22
    ws.column_dimensions['B'].width = 6
    for qi in range(len(qnums)):
        ws.column_dimensions[get_column_letter(3 + qi)].width = 5
    ws.column_dimensions[get_column_letter(3 + len(qnums))].width = 8
    ws.column_dimensions[get_column_letter(4 + len(qnums))].width = 8
    ws.column_dimensions[get_column_letter(5 + len(qnums))].width = 10

# ── Sheet: 费用汇总 ──
ws_cost = wb.create_sheet("费用汇总")
pricing = {
    "Claude-Sonnet-4.6": (3.00, 15.00),
    "Gemini-3.1-Pro": (2.00, 12.00),
    "Qwen3-VL-235B": (0.20, 0.88),
    "GLM-4.6V": (0.30, 0.90),
    "GPT-4o": (2.50, 10.00),
    "Claude-Opus-4.6": (5.00, 25.00),
    "Gemini-2.5-Flash": (0.30, 2.50),
    "Qwen2.5-VL-72B": (0.80, 0.80),
    "GPT-4o-mini": (0.15, 0.60),
}
headers = ["模型", "Input ¥/1M", "Output ¥/1M", "调用次数", "总费用(¥)"]
for col, h in enumerate(headers, 1):
    ws_cost.cell(row=1, column=col, value=h)
style_header(ws_cost, 1, len(headers))

total_all = 0
for i, m in enumerate(all_models, 1):
    s = model_stats[m]
    p = pricing.get(m, (0, 0))
    total_cny = s['cost_sum'] * RATE
    total_all += total_cny
    vals = [m, f"¥{p[0]*RATE:.2f}", f"¥{p[1]*RATE:.2f}", s['count'], f"¥{total_cny:.2f}"]
    for col, v in enumerate(vals, 1):
        cell = ws_cost.cell(row=1 + i, column=col, value=v)
        style_cell(cell, left_align if col == 1 else cell_align)

# 合计行
r = len(all_models) + 2
ws_cost.cell(row=r, column=1, value="合计").font = Font(bold=True)
ws_cost.cell(row=r, column=4, value=sum(s['count'] for s in model_stats.values()))
ws_cost.cell(row=r, column=5, value=f"¥{total_all:.2f}")
for col in range(1, 6):
    cell = ws_cost.cell(row=r, column=col)
    cell.font = Font(bold=True)
    style_cell(cell)

ws_cost.column_dimensions['A'].width = 22
ws_cost.column_dimensions['B'].width = 14
ws_cost.column_dimensions['C'].width = 14
ws_cost.column_dimensions['D'].width = 10
ws_cost.column_dimensions['E'].width = 12

# ═══ 保存 ═══
wb.save(out_path)
print(f"Excel 报告已生成: {out_path}")
