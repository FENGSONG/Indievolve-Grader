#!/usr/bin/env python3
"""
从 benchmark JSON 生成 Excel 测试报告（4 个 Sheet）

用法:
  python report_excel.py --input data_online/results/英语_benchmark.json
"""
import argparse, json, os
from collections import defaultdict
from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side

# ── 样式 ──────────────────────────────────────────────────────────────
thin = Border(left=Side('thin'), right=Side('thin'), top=Side('thin'), bottom=Side('thin'))
hfont = Font(bold=True, size=11, color="FFFFFF")
hfill = PatternFill("solid", fgColor="2F5496")
halign = Alignment(horizontal="center", vertical="center", wrap_text=True)
calign = Alignment(horizontal="center", vertical="center")
lalign = Alignment(horizontal="left", vertical="center")

ok_fill = PatternFill("solid", fgColor="C6EFCE")
warn_fill = PatternFill("solid", fgColor="FFEB9C")
err_fill = PatternFill("solid", fgColor="FFC7CE")
baseline_fill = PatternFill("solid", fgColor="D6E4F0")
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
    return cell


def set_col_widths(ws, widths):
    for i, w in enumerate(widths):
        ws.column_dimensions[chr(ord('A') + i)].width = w


# ══════════════════════════════════════════════════════════════════════
def main():
    parser = argparse.ArgumentParser(description="生成 Excel 测试报告")
    parser.add_argument("--input", required=True, help="benchmark JSON 文件路径")
    parser.add_argument("--output", default=None, help="输出 xlsx 路径（默认同目录）")
    args = parser.parse_args()

    with open(args.input, encoding='utf-8') as f:
        data = json.load(f)

    subject = data['subject']
    model_names = data['models']
    baseline = data['baseline']
    summaries = data['summaries']
    rounds = data.get('rounds', 4)
    num_models = len(model_names)

    output_path = args.output or os.path.join(
        os.path.dirname(args.input), f"{subject}_benchmark.xlsx")

    wb = Workbook()

    # ── Sheet 1: 综合排名 ────────────────────────────────────────────
    ws1 = wb.active
    ws1.title = "综合排名"

    # 标题
    ws1.merge_cells(start_row=1, start_column=1, end_row=1, end_column=9)
    ws1['A1'] = f"{subject}客观题识别测试 — 综合排名"
    ws1['A1'].font = Font(bold=True, size=14)
    ws1['A1'].alignment = Alignment(horizontal="center")
    ws1.append([])
    ws1.append([f"对照模型: {baseline} | {rounds}轮测试"])
    ws1.merge_cells(start_row=3, start_column=1, end_row=3, end_column=9)
    ws1.append([])

    headers = ["排名", "模型", "角色", "总准确率", "标准差", "成功率", "平均耗时", "总费用", "vs对照", "判定"]
    ws1.append(headers)
    style_header(ws1, 5, len(headers))

    # 按准确率排名
    ranked = sorted(model_names, key=lambda m: -summaries[m].get('accuracy', 0))

    for i, mn in enumerate(ranked):
        s = summaries[mn]
        role = "对照" if mn == baseline else "挑战"
        acc = f"{s['correct']}/{s['total']} ({s['accuracy']:.1f}%)" if s['total'] else "N/A"
        std = f"{s['std_dev']:.1f}%"
        sr = f"{s['success_count']}/{s['total_count']} ({s['success_rate']:.0f}%)"
        avg_t = f"{s['avg_time']:.1f}s" if s['avg_time'] else "N/A"
        cost = f"¥{s['total_cost']:.2f}"
        vs = f"{s['vs_baseline']:+.1f}%" if s.get('vs_baseline') is not None else "-"
        elim = " | ".join(s['elimination']) if s['elimination'] else "通过"

        row_data = [i + 1, mn, role, acc, std, sr, avg_t, cost, vs, elim]
        ws1.append(row_data)
        r = 6 + i
        for c in range(1, len(headers) + 1):
            cell = ws1.cell(row=r, column=c)
            sc(cell, lalign if c in (2, 10) else calign)
            if mn == baseline:
                cell.fill = baseline_fill
            elif i < len(rank_fills):
                cell.fill = rank_fills[i]
        # 判定列着色
        elim_cell = ws1.cell(row=r, column=10)
        if s['elimination']:
            elim_cell.fill = err_fill
            elim_cell.font = Font(color="FF0000")
        else:
            elim_cell.fill = ok_fill

    set_col_widths(ws1, [5, 22, 6, 22, 8, 14, 10, 10, 9, 24])

    # ── Sheet 2: vs 对照分析 ─────────────────────────────────────────
    ws2 = wb.create_sheet("vs 对照分析")

    ws2.merge_cells(start_row=1, start_column=1, end_row=1, end_column=6)
    ws2['A1'] = f"各模型 vs {baseline}（对照）"
    ws2['A1'].font = Font(bold=True, size=14)
    ws2['A1'].alignment = Alignment(horizontal="center")
    ws2.append([])

    # 对照模型指标
    bs = summaries[baseline]
    ws2.append([f"对照基线: 准确率 {bs['accuracy']:.1f}% | 标准差 {bs['std_dev']:.1f}% | 均时 {bs['avg_time']:.1f}s | 费用 ¥{bs['total_cost']:.2f}"])
    ws2.merge_cells(start_row=3, start_column=1, end_row=3, end_column=6)
    ws2.append([])

    headers2 = ["挑战模型", "准确率", "vs对照", "标准差", "成功率", "费用节省", "判定"]
    ws2.append(headers2)
    style_header(ws2, 5, len(headers2))

    challengers = [mn for mn in model_names if mn != baseline]
    for i, mn in enumerate(challengers):
        s = summaries[mn]
        acc = f"{s['accuracy']:.1f}%"
        vs = f"{s['vs_baseline']:+.1f}%" if s.get('vs_baseline') is not None else "N/A"
        std = f"{s['std_dev']:.1f}%"
        sr = f"{s['success_rate']:.0f}%"
        cost_save = ""
        if bs['total_cost'] > 0 and s['total_cost'] > 0:
            save_pct = (1 - s['total_cost'] / bs['total_cost']) * 100
            cost_save = f"{save_pct:+.0f}%"
        elim = " | ".join(s['elimination']) if s['elimination'] else "通过"

        row_data = [mn, acc, vs, std, sr, cost_save, elim]
        ws2.append(row_data)
        r = 6 + i
        for c in range(1, len(headers2) + 1):
            cell = ws2.cell(row=r, column=c)
            sc(cell, lalign if c in (1, 7) else calign)

        # vs对照着色
        vs_cell = ws2.cell(row=r, column=3)
        if s.get('vs_baseline') is not None:
            if s['vs_baseline'] >= 0:
                vs_cell.fill = ok_fill
            elif s['vs_baseline'] > -5:
                vs_cell.fill = warn_fill
            else:
                vs_cell.fill = err_fill

        elim_cell = ws2.cell(row=r, column=7)
        if s['elimination']:
            elim_cell.fill = err_fill
            elim_cell.font = Font(color="FF0000")
        else:
            elim_cell.fill = ok_fill

    # 按学生维度的 vs 对照
    ws2.append([])
    ws2.append([])
    merge_row = ws2.max_row + 1
    ws2.cell(row=merge_row, column=1, value="按学生维度 vs 对照")
    ws2.cell(row=merge_row, column=1).font = Font(bold=True, size=12)
    ws2.merge_cells(start_row=merge_row, start_column=1, end_row=merge_row, end_column=1 + len(challengers) * 2)

    stu_headers = ["学生", f"{baseline}"]
    for mn in challengers:
        stu_headers += [mn, "vs对照"]
    header_row = merge_row + 1
    for ci, h in enumerate(stu_headers):
        ws2.cell(row=header_row, column=ci + 1, value=h)
    style_header(ws2, header_row, len(stu_headers))

    # 按学生聚合
    stu_model_acc = defaultdict(lambda: defaultdict(list))  # stu -> model -> [acc, ...]
    all_stu_names = []
    seen_stu = set()
    for sd in data['students']:
        sn = sd['student']
        if sn not in seen_stu:
            all_stu_names.append(sn)
            seen_stu.add(sn)
        for r in sd['results']:
            if 'error' not in r:
                stu_model_acc[sn][r['model']].append(r['accuracy'])

    data_row = header_row + 1
    for sn in all_stu_names:
        col = 1
        ws2.cell(row=data_row, column=col, value=sn)
        sc(ws2.cell(row=data_row, column=col), lalign)
        col += 1

        bl_accs = stu_model_acc[sn].get(baseline, [])
        bl_avg = sum(bl_accs) / len(bl_accs) if bl_accs else 0
        ws2.cell(row=data_row, column=col, value=f"{bl_avg:.1f}%")
        sc(ws2.cell(row=data_row, column=col))
        col += 1

        for mn in challengers:
            ch_accs = stu_model_acc[sn].get(mn, [])
            ch_avg = sum(ch_accs) / len(ch_accs) if ch_accs else 0
            diff = ch_avg - bl_avg

            ws2.cell(row=data_row, column=col, value=f"{ch_avg:.1f}%")
            sc(ws2.cell(row=data_row, column=col))
            col += 1

            diff_cell = ws2.cell(row=data_row, column=col, value=f"{diff:+.1f}%")
            sc(diff_cell)
            if diff >= 0:
                diff_cell.fill = ok_fill
            elif diff > -5:
                diff_cell.fill = warn_fill
            else:
                diff_cell.fill = err_fill
            col += 1

        data_row += 1

    set_col_widths(ws2, [22, 12, 12, 10, 10, 10, 24])

    # ── Sheet 3: 逐轮明细 ────────────────────────────────────────────
    ws3 = wb.create_sheet("逐轮明细")
    detail_cols = 2 + num_models

    ws3.merge_cells(start_row=1, start_column=1, end_row=1, end_column=detail_cols)
    ws3['A1'] = f"{rounds}轮识别明细"
    ws3['A1'].font = Font(bold=True, size=14)
    ws3['A1'].alignment = Alignment(horizontal="center")
    ws3.append([])

    headers3 = ["轮次", "学生"] + [f"{mn}{'*' if mn == baseline else ''}" for mn in model_names]
    ws3.append(headers3)
    style_header(ws3, 3, detail_cols)

    row_num = 4
    for stu_data in data['students']:
        rnd = stu_data.get('round', '?')
        ws3.cell(row=row_num, column=1, value=f"R{rnd}")
        sc(ws3.cell(row=row_num, column=1))
        ws3.cell(row=row_num, column=2, value=stu_data['student'])
        sc(ws3.cell(row=row_num, column=2), lalign)

        for ci, mn in enumerate(model_names):
            col = 3 + ci
            result = next((r for r in stu_data['results'] if r['model'] == mn), None)

            if result is None:
                cell = ws3.cell(row=row_num, column=col, value="--")
            elif 'error' in result:
                cell = ws3.cell(row=row_num, column=col, value="错误")
                cell.fill = err_fill
                cell.font = Font(color="FF0000")
            else:
                val = f"{result['correct']}/{result['total']} ({result['accuracy']:.0f}%) {result['time']:.0f}s"
                cell = ws3.cell(row=row_num, column=col, value=val)
                if result['accuracy'] == 100:
                    cell.fill = ok_fill
                elif result['accuracy'] >= 90:
                    cell.fill = warn_fill
                elif result['accuracy'] < 80:
                    cell.fill = err_fill
                    cell.font = Font(color="FF0000")
                else:
                    cell.fill = warn_fill
            sc(cell)

            # 对照模型列加底色
            if mn == baseline and result and 'error' not in result:
                cell.fill = baseline_fill

        row_num += 1

    ws3.column_dimensions['A'].width = 6
    ws3.column_dimensions['B'].width = 12
    for ci in range(num_models):
        ws3.column_dimensions[chr(ord('C') + ci)].width = 26

    # ── Sheet 4: 按学生汇总 ──────────────────────────────────────────
    ws4 = wb.create_sheet("按学生汇总")
    stu_cols = 1 + num_models

    ws4.merge_cells(start_row=1, start_column=1, end_row=1, end_column=stu_cols)
    ws4['A1'] = f"按学生汇总 ({rounds}轮)"
    ws4['A1'].font = Font(bold=True, size=14)
    ws4['A1'].alignment = Alignment(horizontal="center")
    ws4.append([])

    headers4 = ["学生"] + [f"{mn}{'*' if mn == baseline else ''}" for mn in model_names]
    ws4.append(headers4)
    style_header(ws4, 3, stu_cols)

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
    for sn in all_stu_names:
        ws4.cell(row=row_num, column=1, value=sn)
        sc(ws4.cell(row=row_num, column=1), lalign)

        for ci, mn in enumerate(model_names):
            col = 2 + ci
            sm = stu_model[sn][mn]
            if sm['total'] > 0:
                acc = sm['correct'] / sm['total'] * 100
                val = f"{sm['correct']}/{sm['total']} ({acc:.0f}%) [{sm['count']}ok/{sm['count'] + sm['errors']}轮]"
                cell = ws4.cell(row=row_num, column=col, value=val)
                if mn == baseline:
                    cell.fill = baseline_fill
                elif acc == 100:
                    cell.fill = ok_fill
                elif acc >= 90:
                    cell.fill = warn_fill
                else:
                    cell.fill = err_fill
            elif sm['errors'] > 0:
                cell = ws4.cell(row=row_num, column=col, value=f"全部错误 ({sm['errors']}轮)")
                cell.fill = err_fill
                cell.font = Font(color="FF0000")
            else:
                cell = ws4.cell(row=row_num, column=col, value="--")
            sc(cell)
        row_num += 1

    ws4.column_dimensions['A'].width = 12
    for ci in range(num_models):
        ws4.column_dimensions[chr(ord('B') + ci)].width = 30

    # ── 保存 ──────────────────────────────────────────────────────────
    wb.save(output_path)
    print(f"已生成: {output_path}")


if __name__ == "__main__":
    main()
