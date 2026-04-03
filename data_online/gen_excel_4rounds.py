#!/usr/bin/env python3
"""生成英语客观题多轮测试Excel报告"""
import json, os
from collections import defaultdict
from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side

# ── 配置 ──────────────────────────────────────────────────────────────
INPUT_JSON = os.environ.get("INPUT_JSON", "data_online/english_3models_all_rounds.json")
OUTPUT_XLSX = os.environ.get("OUTPUT_XLSX", "data_online/英语客观题识别测试_3模型_4轮.xlsx")

with open(INPUT_JSON, encoding='utf-8') as f:
    data = json.load(f)

# 从 JSON 数据中自动提取模型名列表（保持顺序）
if 'models' in data:
    model_names = data['models']
else:
    seen = set()
    model_names = []
    for sd in data['students']:
        for r in sd['results']:
            mn = r['model']
            if mn not in seen:
                model_names.append(mn)
                seen.add(mn)

num_models = len(model_names)

# ── 样式 ──────────────────────────────────────────────────────────────
wb = Workbook()
thin = Border(left=Side('thin'), right=Side('thin'), top=Side('thin'), bottom=Side('thin'))
hfont = Font(bold=True, size=11, color="FFFFFF")
hfill = PatternFill("solid", fgColor="4472C4")
halign = Alignment(horizontal="center", vertical="center", wrap_text=True)
calign = Alignment(horizontal="center", vertical="center")
lalign = Alignment(horizontal="left", vertical="center")
ok_fill = PatternFill("solid", fgColor="C6EFCE")
warn_fill = PatternFill("solid", fgColor="FFEB9C")
err_fill = PatternFill("solid", fgColor="FFC7CE")
gold = PatternFill("solid", fgColor="FFD700")
silver = PatternFill("solid", fgColor="C0C0C0")
bronze = PatternFill("solid", fgColor="CD7F32")
rank_fills = [gold, silver, bronze]


def style_header(ws, row, cols):
    for c in range(1, cols + 1):
        cell = ws.cell(row=row, column=c)
        cell.font = hfont
        cell.fill = hfill
        cell.alignment = halign
        cell.border = thin


def sc(cell, align=calign):
    cell.alignment = align
    cell.border = thin


# ── 统计 ──────────────────────────────────────────────────────────────
model_summary = {}
for mn in model_names:
    model_summary[mn] = {"correct": 0, "total": 0, "time_sum": 0, "cost_sum": 0, "count": 0, "errors": 0}

for stu_data in data['students']:
    for r in stu_data['results']:
        mn = r['model']
        if mn not in model_summary:
            continue
        ms = model_summary[mn]
        if 'error' in r:
            ms['errors'] += 1
            continue
        ms['correct'] += r['correct']
        ms['total'] += r['total']
        ms['time_sum'] += r['time']
        ms['count'] += 1
        cost_str = r['cost'].replace(chr(165), '').replace('¥', '').split(' ')[0]
        ms['cost_sum'] += float(cost_str)

# 统计轮数和学生数
all_students = []
seen_stu = set()
max_round = 0
for sd in data['students']:
    sn = sd['student']
    if sn not in seen_stu:
        all_students.append(sn)
        seen_stu.add(sn)
    rnd = sd.get('round', 1)
    if rnd > max_round:
        max_round = rnd

# ── Sheet 1: 综合汇总 ────────────────────────────────────────────────
ws1 = wb.active
ws1.title = "综合汇总"
title_cols = 6
ws1.merge_cells(start_row=1, start_column=1, end_row=1, end_column=title_cols)
ws1['A1'] = f"英语客观题识别测试 — {len(all_students)}名学生 x {num_models}模型 x {max_round}轮"
ws1['A1'].font = Font(bold=True, size=14)
ws1['A1'].alignment = Alignment(horizontal="center")
ws1.append([])
ws1.append(["准确率 = 模型识别结果 vs recognized_answers (学生实际填涂)"])
ws1.merge_cells(start_row=3, start_column=1, end_row=3, end_column=title_cols)
ws1.append([])

headers = ["排名", "模型", "总准确率", "成功率", "平均耗时", "总费用"]
ws1.append(headers)
style_header(ws1, 5, 6)

ranked = sorted(model_names, key=lambda m: -model_summary[m]['correct'] / max(model_summary[m]['total'], 1))

for i, mn in enumerate(ranked):
    ms = model_summary[mn]
    acc = "{}/{} ({:.1f}%)".format(ms['correct'], ms['total'], ms['correct'] / ms['total'] * 100) if ms['total'] else "N/A"
    total_runs = ms['count'] + ms['errors']
    success_rate = "{}/{} ({:.0f}%)".format(ms['count'], total_runs, ms['count'] / total_runs * 100) if total_runs else "N/A"
    avg_t = "{:.1f}s".format(ms['time_sum'] / ms['count']) if ms['count'] else "N/A"
    cost = "{:.2f}".format(ms['cost_sum'])
    row_data = [i + 1, mn, acc, success_rate, avg_t, cost]
    ws1.append(row_data)
    r = 6 + i
    fill = rank_fills[i] if i < len(rank_fills) else None
    for c in range(1, 7):
        cell = ws1.cell(row=r, column=c)
        sc(cell, lalign if c == 2 else calign)
        if fill:
            cell.fill = fill

ws1.column_dimensions['A'].width = 6
ws1.column_dimensions['B'].width = 20
ws1.column_dimensions['C'].width = 22
ws1.column_dimensions['D'].width = 14
ws1.column_dimensions['E'].width = 12
ws1.column_dimensions['F'].width = 10

# ── Sheet 2: 逐轮明细 ────────────────────────────────────────────────
ws2 = wb.create_sheet("逐轮明细")
detail_cols = 2 + num_models
ws2.merge_cells(start_row=1, start_column=1, end_row=1, end_column=detail_cols)
ws2['A1'] = f"{max_round}轮识别明细"
ws2['A1'].font = Font(bold=True, size=14)
ws2['A1'].alignment = Alignment(horizontal="center")
ws2.append([])

headers2 = ["轮次", "学生"] + model_names
ws2.append(headers2)
style_header(ws2, 3, detail_cols)

row_num = 4
for stu_data in data['students']:
    rnd = stu_data.get('round', '?')
    stu_name = stu_data['student']
    ws2.cell(row=row_num, column=1, value="R{}".format(rnd))
    sc(ws2.cell(row=row_num, column=1))
    ws2.cell(row=row_num, column=2, value=stu_name)
    sc(ws2.cell(row=row_num, column=2), lalign)

    for ci, mn in enumerate(model_names):
        col = 3 + ci
        result = None
        for r in stu_data['results']:
            if r['model'] == mn:
                result = r
                break
        if result is None:
            cell = ws2.cell(row=row_num, column=col, value="--")
        elif 'error' in result:
            cell = ws2.cell(row=row_num, column=col, value="错误")
            cell.fill = err_fill
            cell.font = Font(color="FF0000")
        else:
            val = "{}/{} ({:.0f}%) {:.0f}s".format(result['correct'], result['total'], result['accuracy'], result['time'])
            cell = ws2.cell(row=row_num, column=col, value=val)
            if result['accuracy'] == 100:
                cell.fill = ok_fill
            elif result['accuracy'] >= 90:
                cell.fill = warn_fill
            elif result['accuracy'] < 50:
                cell.fill = err_fill
                cell.font = Font(color="FF0000")
            else:
                cell.fill = warn_fill
        sc(cell)
    row_num += 1

ws2.column_dimensions['A'].width = 6
ws2.column_dimensions['B'].width = 12
for ci in range(num_models):
    ws2.column_dimensions[chr(ord('C') + ci)].width = 24

# ── Sheet 3: 按学生汇总 ──────────────────────────────────────────────
ws3 = wb.create_sheet("按学生汇总")
stu_cols = 1 + num_models
ws3.merge_cells(start_row=1, start_column=1, end_row=1, end_column=stu_cols)
ws3['A1'] = f"按学生汇总 ({max_round}轮)"
ws3['A1'].font = Font(bold=True, size=14)
ws3['A1'].alignment = Alignment(horizontal="center")
ws3.append([])

headers3 = ["学生"] + model_names
ws3.append(headers3)
style_header(ws3, 3, stu_cols)

stu_model = defaultdict(lambda: defaultdict(lambda: {"correct": 0, "total": 0, "count": 0, "errors": 0}))
for sd in data['students']:
    sn = sd['student']
    for r in sd['results']:
        mn = r['model']
        sm = stu_model[sn][mn]
        if 'error' in r:
            sm['errors'] += 1
        else:
            sm['correct'] += r['correct']
            sm['total'] += r['total']
            sm['count'] += 1

row_num = 4
for sn in all_students:
    ws3.cell(row=row_num, column=1, value=sn)
    sc(ws3.cell(row=row_num, column=1), lalign)
    for ci, mn in enumerate(model_names):
        col = 2 + ci
        sm = stu_model[sn][mn]
        if sm['total'] > 0:
            acc = sm['correct'] / sm['total'] * 100
            val = "{}/{} ({:.0f}%) [{}ok/{}轮]".format(sm['correct'], sm['total'], acc, sm['count'], sm['count'] + sm['errors'])
            cell = ws3.cell(row=row_num, column=col, value=val)
            if acc == 100:
                cell.fill = ok_fill
            elif acc >= 90:
                cell.fill = warn_fill
            else:
                cell.fill = err_fill
        elif sm['errors'] > 0:
            cell = ws3.cell(row=row_num, column=col, value="全部错误 ({}轮)".format(sm['errors']))
            cell.fill = err_fill
            cell.font = Font(color="FF0000")
        else:
            cell = ws3.cell(row=row_num, column=col, value="--")
        sc(cell)
    row_num += 1

ws3.column_dimensions['A'].width = 12
for ci in range(num_models):
    ws3.column_dimensions[chr(ord('B') + ci)].width = 28

wb.save(OUTPUT_XLSX)
print("已生成: " + OUTPUT_XLSX)
