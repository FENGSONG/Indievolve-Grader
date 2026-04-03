#!/usr/bin/env python3
"""
单科客观题多模型识别能力测试 — 主入口

用法:
  python benchmark_subject.py
  python benchmark_subject.py --subject 数学 --prompt 答案提取指令/客观题/数学提示词.txt --rounds 4

默认: 英语, 4轮, 15并发
"""
import argparse, json, base64, os, sys, time, threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from collections import defaultdict

# 确保同目录下的模块可导入
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from api_client import call_model, calc_cost, _print_lock
from evaluator import extract_answers, compare_answers, calc_accuracy, summarize_model

# ── 模型定义 ──────────────────────────────────────────────────────────
MODELS = [
    {
        "name": "Claude-Sonnet-4.6",
        "role": "baseline",
        "api": "openrouter",
        "model_id": "anthropic/claude-sonnet-4.6",
        "input_price": 3.00,    # USD/1M tokens
        "output_price": 15.00,
        "currency": "usd",
    },
    {
        "name": "Qwen3.6-Plus",
        "role": "challenger",
        "api": "dashscope",
        "model_id": "qwen3.6-plus",
        "input_price": 2.00,    # ¥/1M tokens
        "output_price": 8.00,
        "currency": "cny",
    },
    {
        "name": "Qwen3-VL-Plus",
        "role": "challenger",
        "api": "dashscope",
        "model_id": "qwen3-vl-plus",
        "input_price": 2.00,
        "output_price": 5.00,
        "currency": "cny",
    },
    {
        "name": "Gemini-3.1-Pro",
        "role": "challenger",
        "api": "openrouter",
        "model_id": "google/gemini-3.1-pro-preview",
        "input_price": 2.00,
        "output_price": 12.00,
        "currency": "usd",
    },
]

BASELINE_NAME = "Claude-Sonnet-4.6"


# ── 数据加载 ──────────────────────────────────────────────────────────
def load_student(subject_dir, stu_folder):
    """加载一个学生的答题卡图片和标准答案"""
    stu_dir = os.path.join(subject_dir, stu_folder)
    img_path = os.path.join(stu_dir, "选择题.png")
    result_path = os.path.join(stu_dir, "grading_result.json")

    with open(result_path, encoding='utf-8') as f:
        grading = json.load(f)

    correct_answers = {}
    recognized_answers = {}
    for q in grading['questions']:
        if q['question_type'] == 'objective':
            correct_answers = q.get('correct_answers', {})
            recognized_answers = q.get('recognized_answers', {})
            break

    with open(img_path, "rb") as f:
        img_b64 = base64.b64encode(f.read()).decode()

    return {
        "name": grading.get("student_name", stu_folder),
        "folder": stu_folder,
        "img_b64": img_b64,
        "correct_answers": correct_answers,
        "recognized_answers": recognized_answers,
    }


# ── 单任务执行 ────────────────────────────────────────────────────────
def run_single_task(task, prompt):
    """执行单个任务: 一个学生 x 一个模型 x 一轮"""
    rnd, stu, model = task
    name = model['name']
    recognized_answers = stu['recognized_answers']

    try:
        content, in_tok, out_tok, elapsed = call_model(model, prompt, stu['img_b64'])
        cost_cny, cost_label = calc_cost(model, in_tok, out_tok)

        model_answers = extract_answers(content)
        hits, total, detail = compare_answers(model_answers, recognized_answers)
        acc = calc_accuracy(hits, total)

        result = {
            "model": name,
            "model_id": model['model_id'],
            "role": model['role'],
            "accuracy": acc,
            "correct": hits,
            "total": total,
            "time": elapsed,
            "cost": cost_label,
            "cost_cny": cost_cny,
            "input_tokens": in_tok,
            "output_tokens": out_tok,
            "model_answers": model_answers,
            "detail": detail,
        }

        role_tag = " [对照]" if model['role'] == 'baseline' else ""
        with _print_lock:
            print(f"  R{rnd} | {stu['name']:<8s} | {name:<20s}{role_tag} | {hits}/{total} ({acc:.1f}%) | {elapsed:.1f}s | {cost_label}", flush=True)

        return rnd, stu['name'], stu['folder'], result

    except Exception as e:
        with _print_lock:
            print(f"  R{rnd} | {stu['name']:<8s} | {name:<20s} | ❌ {str(e)[:60]}", flush=True)
        return rnd, stu['name'], stu['folder'], {"model": name, "role": model['role'], "error": str(e)}


# ── 主流程 ────────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(description="单科客观题多模型识别能力测试")
    parser.add_argument("--subject", default="英语", help="学科名称")
    parser.add_argument("--subject-dir", default=None, help="学科数据目录（默认自动查找）")
    parser.add_argument("--prompt", default=None, help="提示词文件路径（默认自动查找）")
    parser.add_argument("--rounds", type=int, default=4, help="测试轮次（默认4）")
    parser.add_argument("--workers", type=int, default=45, help="并发数（默认45）")
    parser.add_argument("--students", type=int, default=0, help="测试学生数（0=全部，默认0）")
    parser.add_argument("--output-dir", default="data_online/reports", help="输出目录")
    args = parser.parse_args()

    # 路径
    subject_dir = args.subject_dir or f"data_online/data_online/{args.subject}"
    prompt_file = args.prompt or "答案提取指令/客观题/客观题提示词.txt"
    os.makedirs(args.output_dir, exist_ok=True)
    output_json = os.path.join(args.output_dir, f"{args.subject}_benchmark.json")

    # 加载提示词
    with open(prompt_file, encoding='utf-8') as f:
        prompt = f.read().strip()

    # 加载学生
    student_dirs = sorted(os.listdir(subject_dir))
    if args.students > 0:
        student_dirs = student_dirs[:args.students]
    students = []
    for folder in student_dirs:
        stu = load_student(subject_dir, folder)
        students.append(stu)

    num_questions = len(students[0]['recognized_answers']) if students else 0
    model_names = [m['name'] for m in MODELS]

    print("=" * 90)
    print(f"{args.subject}客观题识别测试 — {len(students)}名学生 x {len(MODELS)}模型 x {args.rounds}轮 x {args.workers}并发")
    print(f"对照模型: {BASELINE_NAME}")
    print(f"题目数: {num_questions} | 提示词: {prompt_file}")
    print(f"准确率 = 模型识别 vs recognized_answers（学生实际填涂）")
    print("=" * 90)
    print()

    for stu in students:
        print(f"  已加载: {stu['name']} ({len(stu['recognized_answers'])} 题)")
    print()

    # 构建任务
    tasks = []
    for rnd in range(1, args.rounds + 1):
        for stu in students:
            for model in MODELS:
                tasks.append((rnd, stu, model))

    total_calls = len(tasks)
    print(f"总任务: {total_calls} 次API调用\n")

    # 并发执行
    all_raw = []
    t_start = time.time()
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(run_single_task, t, prompt): t for t in tasks}
        for future in as_completed(futures):
            try:
                all_raw.append(future.result())
            except Exception as e:
                print(f"  [异常] {e}", flush=True)

    t_total = time.time() - t_start
    print(f"\n完成! 总耗时 {t_total:.0f}s")

    # ── 组织结果 ──────────────────────────────────────────────────────
    grouped = defaultdict(lambda: defaultdict(lambda: {
        "results": [], "folder": "", "recognized_answers": {}, "correct_answers": {}
    }))
    for rnd, stu_name, folder, result in all_raw:
        g = grouped[rnd][stu_name]
        g["results"].append(result)
        g["folder"] = folder
        for s in students:
            if s['name'] == stu_name:
                g["recognized_answers"] = s["recognized_answers"]
                g["correct_answers"] = s["correct_answers"]
                break

    all_results = []
    for rnd in sorted(grouped):
        for stu_name in sorted(grouped[rnd]):
            g = grouped[rnd][stu_name]
            all_results.append({
                "round": rnd,
                "student": stu_name,
                "folder": g["folder"],
                "recognized_answers": g["recognized_answers"],
                "correct_answers": g["correct_answers"],
                "results": g["results"],
            })

    # ── 按模型汇总 ───────────────────────────────────────────────────
    model_results = defaultdict(list)  # model_name -> [result, ...]
    for stu_data in all_results:
        for r in stu_data['results']:
            model_results[r['model']].append(r)

    # 先算对照模型
    baseline_summary = summarize_model(BASELINE_NAME, model_results.get(BASELINE_NAME, []))

    summaries = {}
    for mn in model_names:
        if mn == BASELINE_NAME:
            summaries[mn] = baseline_summary
        else:
            summaries[mn] = summarize_model(mn, model_results.get(mn, []),
                                            BASELINE_NAME, baseline_summary)

    # ── 保存 JSON ────────────────────────────────────────────────────
    output_data = {
        "subject": args.subject,
        "models": model_names,
        "baseline": BASELINE_NAME,
        "total_questions": num_questions,
        "rounds": args.rounds,
        "total_time": t_total,
        "note": "准确率 = 模型识别结果 vs recognized_answers（学生实际填涂）",
        "summaries": {mn: summaries[mn] for mn in model_names},
        "students": all_results,
    }

    with open(output_json, 'w', encoding='utf-8') as f:
        json.dump(output_data, f, ensure_ascii=False, indent=2)
    print(f"\n结果已保存: {output_json}")

    # ── 终端汇总 ─────────────────────────────────────────────────────
    print("\n" + "=" * 90)
    print("综合汇总")
    print("=" * 90)

    print(f"\n{'模型':<22s} {'角色':<6s} {'准确率':>14s} {'标准差':>8s} {'成功率':>8s} {'均时':>7s} {'费用':>10s} {'vs对照':>8s} {'判定'}")
    print("-" * 100)

    for mn in model_names:
        s = summaries[mn]
        role = "对照" if mn == BASELINE_NAME else "挑战"
        acc_str = f"{s['correct']}/{s['total']} ({s['accuracy']:.1f}%)" if s['total'] else "N/A"
        std_str = f"{s['std_dev']:.1f}%"
        sr_str = f"{s['success_rate']:.0f}%"
        time_str = f"{s['avg_time']:.1f}s" if s['avg_time'] else "N/A"
        cost_str = f"¥{s['total_cost']:.2f}"
        vs_str = f"{s['vs_baseline']:+.1f}%" if s['vs_baseline'] is not None else "-"
        elim_str = " | ".join(s['elimination']) if s['elimination'] else "✓ 通过"
        print(f"{mn:<22s} {role:<6s} {acc_str:>14s} {std_str:>8s} {sr_str:>8s} {time_str:>7s} {cost_str:>10s} {vs_str:>8s}  {elim_str}")

    # ── 逐轮明细 ─────────────────────────────────────────────────────
    print(f"\n{'轮次':<4s} {'学生':<12s}", end="")
    for mn in model_names:
        tag = "*" if mn == BASELINE_NAME else " "
        print(f" | {mn}{tag:<{20-len(mn)}s}", end="")
    print()
    print("-" * (16 + 23 * len(model_names)))

    for stu_data in all_results:
        rnd = stu_data.get('round', '?')
        print(f"R{rnd:<3} {stu_data['student']:<12s}", end="")
        for mn in model_names:
            r = next((x for x in stu_data['results'] if x['model'] == mn), None)
            if r is None:
                print(f" | {'--':<20s}", end="")
            elif 'error' in r:
                print(f" | {'❌ 错误':<20s}", end="")
            else:
                print(f" | {r['correct']}/{r['total']} ({r['accuracy']:.0f}%) {r['time']:.0f}s", end="")
        print()

    print(f"\n接下来运行 report_excel.py 生成 Excel 报告:")
    print(f"  python report_excel.py --input {output_json}")


if __name__ == "__main__":
    main()
