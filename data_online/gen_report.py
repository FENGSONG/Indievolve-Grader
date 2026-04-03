#!/usr/bin/env python3
"""从 benchmark CSV 生成客观题识别报告"""
import csv, json, re, os
from collections import defaultdict

RATE = 6.88
data_dir = 'data_online/data_online'
csv_path = 'data_online/benchmark_results_9models.csv'
out_path = 'data_online/benchmark_report_9models_detail.md'

# ═══ 1. 加载正确答案 ═══
correct_map = {}
for subj in ['化学','历史','地理']:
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
        if r.get('model_name') and not r.get('error','').strip():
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

# ═══ 5. 生成报告 ═══
lines = []
w = lines.append

w("# 客观题（单选）识别能力测试报告")
w("")
w("> **测试范围**：化学（14题）、历史（16题）、地理（16题）— 共 3 科，均为单选题")
w("> **测试数据**：化学 10 名学生、历史 10 名学生、地理 2 名学生")
w("> **测试方式**：每张答题卡由 9 个模型各识别 5 次")
w(f"> **有效记录**：{len(rows)} 条")
w("> **生成时间**：2026-04-02")
w(f"> **汇率**：1 USD = {RATE} CNY")
w("")

# ── 一、综合排名 ──
w("---")
w("## 一、9 模型综合排名")
w("")
all_models = sorted(model_stats.keys(), key=lambda m: -model_stats[m]['correct']/max(model_stats[m]['total'],1))

w("| 排名 | 模型 | 识别准确率 | 5轮一致性 | 平均耗时 | 单次费用(¥) | 总费用(¥) |")
w("|------|------|----------|----------|---------|-----------|----------|")
for i, m in enumerate(all_models, 1):
    s = model_stats[m]
    acc = s['correct'] / s['total'] * 100 if s['total'] else 0
    cons = s['consistent'] / s['consistent_total'] * 100 if s['consistent_total'] else 0
    avg_t = s['time_sum'] / s['count'] if s['count'] else 0
    total_cny = s['cost_sum'] * RATE
    per_cny = total_cny / s['count'] if s['count'] else 0
    w(f"| {i} | **{m}** | {acc:.1f}% | {cons:.0f}% | {avg_t:.2f}s | ¥{per_cny:.4f} | ¥{total_cny:.2f} |")
w("")

# ── 二、分科目 ──
w("---")
w("## 二、分科目识别准确率")
w("")
for subj in ['化学','历史','地理']:
    w(f"### {subj}")
    w("")
    w("| 模型 | 准确率 | 正确/总题 | 平均耗时 | 总费用(¥) |")
    w("|------|-------|----------|---------|----------|")
    ranked = sorted(all_models, key=lambda m: -model_stats[m]['by_subject'][subj]['correct']/max(model_stats[m]['by_subject'][subj]['total'],1))
    for m in ranked:
        bs = model_stats[m]['by_subject'][subj]
        if not bs['total']:
            continue
        acc = bs['correct'] / bs['total'] * 100
        avg_t = bs['time_sum'] / bs['count'] if bs['count'] else 0
        total_cny = bs['cost_sum'] * RATE
        w(f"| {m} | {acc:.1f}% | {bs['correct']}/{bs['total']} | {avg_t:.2f}s | ¥{total_cny:.2f} |")
    w("")

# ── 三、5轮明细 ──
w("---")
w("## 三、5 轮识别结果明细")
w("")
w("> 每个学生的答题卡被 9 个模型各识别 5 轮，错误答案用 ~~删除线~~ 标注")
w("")

for subj in ['化学','历史','地理']:
    sample_correct = None
    for key in correct_map:
        if key[0] == subj:
            sample_correct = correct_map[key]
            break
    if not sample_correct:
        continue
    qnums = sorted(sample_correct.keys(), key=lambda x: int(x) if x.isdigit() else x)
    w(f"### {subj}（{len(qnums)} 题）")
    w("")

    all_students = set()
    for m in data:
        for stu in data[m].get(subj, {}):
            all_students.add(stu)

    for stu in sorted(all_students):
        correct_ans = correct_map.get((subj, stu), {})
        ans_display = '  '.join(f'{q}={correct_ans.get(q,"?")}' for q in qnums)
        w(f"#### {stu}")
        w(f"**正确答案**：{ans_display}")
        w("")
        header = "| 模型 | 轮次 | " + " | ".join(qnums) + " | 正确数 | 耗时 | 费用(¥) |"
        sep = "|------|------|" + "|".join(["---"] * len(qnums)) + "|--------|------|--------|"
        w(header)
        w(sep)

        for m in all_models:
            rounds_list = data[m].get(subj, {}).get(stu, [])
            for rd in sorted(rounds_list, key=lambda x: str(x['round'])):
                ans = rd['answers']
                cells = []
                hits = 0
                for q in qnums:
                    ma = str(ans.get(q, ans.get(str(q), ''))).strip().upper()
                    ca = str(correct_ans.get(q, '')).strip().upper()
                    if ma == ca:
                        cells.append(f"{ma}")
                        hits += 1
                    elif ma:
                        cells.append(f"~~{ma}~~")
                    else:
                        cells.append("—")
                cost_cny = rd['cost'] * RATE
                w(f"| {m} | R{rd['round']} | " + " | ".join(cells) + f" | {hits}/{len(qnums)} | {rd['time']:.1f}s | ¥{cost_cny:.4f} |")
        w("")

# ── 四、费用汇总 ──
w("---")
w("## 四、费用汇总")
w("")
w("| 模型 | Input ¥/1M | Output ¥/1M | 调用次数 | 总费用(¥) |")
w("|------|-----------|------------|---------|----------|")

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

total_all = 0
for m in all_models:
    s = model_stats[m]
    p = pricing.get(m, (0,0))
    total_cny = s['cost_sum'] * RATE
    total_all += total_cny
    w(f"| {m} | ¥{p[0]*RATE:.2f} | ¥{p[1]*RATE:.2f} | {s['count']} | ¥{total_cny:.2f} |")

w(f"| **合计** | | | **{sum(s['count'] for s in model_stats.values())}** | **¥{total_all:.2f}** |")
w("")
w("---")
w("*本报告由 benchmark 数据自动生成*")

report = "\n".join(lines)
with open(out_path, 'w', encoding='utf-8') as f:
    f.write(report)

print(f"报告已生成: {out_path}")
print(f"共 {len(lines)} 行, {len(report)} 字符")
