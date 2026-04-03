#!/usr/bin/env python3
"""测试 3 个模型对英语客观题的识别能力（并发版）"""
import json, base64, time, os, re, requests, threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from collections import defaultdict

# ── 配置 ──────────────────────────────────────────────────────────────
DASHSCOPE_KEY = os.environ.get("DASHSCOPE_API_KEY", "")
OPENROUTER_KEY = os.environ.get("OPENROUTER_API_KEY", "")

SUBJECT_DIR = os.environ.get("SUBJECT_DIR", "data_online/data_online/英语")
PROMPT_FILE = os.environ.get("PROMPT_FILE", "答案提取指令/客观题/客观题提示词.txt")
OUTPUT_JSON = os.environ.get("OUTPUT_JSON", "data_online/english_3models_all_rounds.json")

ROUNDS = int(os.environ.get("TEST_ROUNDS", "1"))
WORKERS = int(os.environ.get("TEST_WORKERS", "10"))
MAX_RETRIES = int(os.environ.get("MAX_RETRIES", "3"))
RETRY_DELAY = float(os.environ.get("RETRY_DELAY", "5"))

STUDENT_DIRS = sorted(os.listdir(SUBJECT_DIR))

with open(PROMPT_FILE, encoding='utf-8') as f:
    PROMPT = f.read().strip()

MODELS = [
    {
        "name": "Qwen3.6-Plus",
        "api": "dashscope",
        "model_id": "qwen3.6-plus",
        "input_price": 2.00,   # ¥/1M tokens
        "output_price": 8.00,
    },
    {
        "name": "Qwen3-VL-Plus",
        "api": "dashscope",
        "model_id": "qwen3-vl-plus",
        "input_price": 2.00,
        "output_price": 5.00,
    },
    {
        "name": "Gemini-3.1-Pro",
        "api": "openrouter",
        "model_id": "google/gemini-3.1-pro-preview",
        "input_price": 2.00 * 6.88,   # USD 转 ¥
        "output_price": 12.00 * 6.88,
    },
]

_print_lock = threading.Lock()


# ── 学生数据加载 ──────────────────────────────────────────────────────
def load_student(stu_folder):
    """加载一个学生的数据"""
    stu_dir = os.path.join(SUBJECT_DIR, stu_folder)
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


# ── API 调用 ──────────────────────────────────────────────────────────
def call_dashscope(model_id, prompt, img_b64, api_key):
    """调用 DashScope OpenAI 兼容接口"""
    url = "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model_id,
        "messages": [
            {"role": "user", "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img_b64}"}},
            ]}
        ],
        "max_tokens": 2048,
        "temperature": 0,
    }
    t0 = time.time()
    resp = requests.post(url, headers=headers, json=payload, timeout=180)
    elapsed = time.time() - t0
    resp.raise_for_status()
    body = resp.json()
    content = body["choices"][0]["message"]["content"]
    usage = body.get("usage", {})
    return content, usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0), elapsed


def call_openrouter(model_id, prompt, img_b64, api_key):
    """调用 OpenRouter API"""
    url = "https://openrouter.ai/api/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model_id,
        "messages": [
            {"role": "user", "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img_b64}"}},
            ]}
        ],
        "max_tokens": 4096,
        "temperature": 0,
    }
    t0 = time.time()
    resp = requests.post(url, headers=headers, json=payload, timeout=180)
    elapsed = time.time() - t0
    resp.raise_for_status()
    body = resp.json()
    msg = body["choices"][0]["message"]
    content = msg.get("content", "")
    if not content and "parts" in msg:
        content = "".join(p.get("text", "") for p in msg["parts"])
    finish = body["choices"][0].get("finish_reason", "")
    if finish == "length":
        raise RuntimeError("响应因 max_tokens 截断 (finish_reason=length)")
    usage = body.get("usage", {})
    return content, usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0), elapsed


def call_model_with_retry(model, prompt, img_b64):
    """带重试的模型调用"""
    last_err = None
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            if model['api'] == 'dashscope':
                return call_dashscope(model['model_id'], prompt, img_b64, DASHSCOPE_KEY)
            else:
                return call_openrouter(model['model_id'], prompt, img_b64, OPENROUTER_KEY)
        except Exception as e:
            last_err = e
            if attempt < MAX_RETRIES:
                with _print_lock:
                    print(f"    ⚠ {model['name']} 第{attempt}次失败: {str(e)[:60]}，{RETRY_DELAY}s后重试...", flush=True)
                time.sleep(RETRY_DELAY)
    raise last_err


# ── 结果处理 ──────────────────────────────────────────────────────────
def parse_json(text):
    """从返回文本中提取 JSON"""
    if not text:
        return {}
    text = text.strip()
    text = re.sub(r'^```(?:json)?\s*\n?', '', text)
    text = re.sub(r'\n?\s*```\s*$', '', text)
    text = text.strip()
    try:
        obj = json.loads(text)
        if isinstance(obj, dict):
            return obj.get('answers', obj) if 'answers' in obj else obj
    except Exception:
        pass
    depth = 0
    start = None
    for i, ch in enumerate(text):
        if ch == '{':
            if depth == 0:
                start = i
            depth += 1
        elif ch == '}':
            depth -= 1
            if depth == 0 and start is not None:
                try:
                    obj = json.loads(text[start:i+1])
                    if isinstance(obj, dict):
                        return obj
                except Exception:
                    start = None
    return {}


def calc_cost(model, input_tokens, output_tokens):
    """根据模型定义的价格计算费用（¥）"""
    cost = (input_tokens / 1_000_000) * model['input_price'] + \
           (output_tokens / 1_000_000) * model['output_price']
    if model['api'] == 'openrouter':
        cost_usd = cost / 6.88
        return cost, f"¥{cost:.4f} (${cost_usd:.4f})"
    return cost, f"¥{cost:.4f}"


def compare_answers(model_answers, recognized_answers):
    """对比模型答案与标准答案，返回 (命中数, 总数, 明细)"""
    hits = 0
    total = len(recognized_answers)
    detail = {}
    for qnum in sorted(recognized_answers.keys(), key=lambda x: int(x)):
        ra = recognized_answers[qnum].upper()
        ma = str(model_answers.get(qnum, model_answers.get(str(qnum), ''))).strip().upper()
        if ma == ra:
            hits += 1
        detail[qnum] = {"model": ma, "actual": ra, "match": ma == ra}
    return hits, total, detail


def extract_model_answers(content):
    """从模型返回内容中提取答案字典"""
    answers = parse_json(content)
    if 'answers' in answers and isinstance(answers['answers'], dict):
        return answers['answers']
    return answers


# ── 任务执行 ──────────────────────────────────────────────────────────
def run_single_task(task):
    """执行单个任务: 一个学生 x 一个模型 x 一轮"""
    rnd, stu, model = task
    name = model['name']
    recognized_answers = stu['recognized_answers']

    try:
        content, in_tok, out_tok, elapsed = call_model_with_retry(model, PROMPT, stu['img_b64'])
        cost, cost_label = calc_cost(model, in_tok, out_tok)
        model_answers = extract_model_answers(content)
        hits, total, detail = compare_answers(model_answers, recognized_answers)
        acc = hits / total * 100 if total else 0

        result = {
            "model": name,
            "model_id": model['model_id'],
            "accuracy": acc,
            "correct": hits,
            "total": total,
            "time": elapsed,
            "cost": cost_label,
            "input_tokens": in_tok,
            "output_tokens": out_tok,
            "model_answers": model_answers,
            "detail": detail,
        }

        with _print_lock:
            print(f"  R{rnd} | {stu['name']:<8s} | {name:<16s} | {hits}/{total} ({acc:.1f}%) | {elapsed:.1f}s | {cost_label}", flush=True)

        return rnd, stu['name'], stu['folder'], result

    except Exception as e:
        with _print_lock:
            print(f"  R{rnd} | {stu['name']:<8s} | {name:<16s} | ❌ {str(e)[:60]}", flush=True)
        return rnd, stu['name'], stu['folder'], {"model": name, "error": str(e)}


# ── 主流程 ────────────────────────────────────────────────────────────
def main():
    print("=" * 80)
    print(f"英语客观题识别测试 — {len(STUDENT_DIRS)}名学生 × {len(MODELS)}模型 × {ROUNDS}轮 × {WORKERS}并发")
    print("准确率 = 模型识别 vs recognized_answers（学生实际填涂）")
    print(f"重试策略: 最多{MAX_RETRIES}次, 间隔{RETRY_DELAY}s")
    print("=" * 80)
    print()

    # 加载学生数据
    students = []
    for folder in STUDENT_DIRS:
        stu = load_student(folder)
        students.append(stu)
        print(f"已加载: {stu['name']} ({len(stu['recognized_answers'])} 题)")
    print()

    # 构建任务列表
    tasks = []
    for rnd in range(1, ROUNDS + 1):
        for stu in students:
            for model in MODELS:
                tasks.append((rnd, stu, model))

    print(f"总任务: {len(tasks)} 次API调用, {WORKERS} 并发\n")

    # 并发执行
    all_raw = []
    t_start = time.time()
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        futures = {pool.submit(run_single_task, t): t for t in tasks}
        for future in as_completed(futures):
            try:
                all_raw.append(future.result())
            except Exception as e:
                print(f"  [异常] {e}", flush=True)

    t_total = time.time() - t_start
    print(f"\n完成! 总耗时 {t_total:.0f}s")

    # 组织结果: round -> student -> [results]
    grouped = defaultdict(lambda: defaultdict(lambda: {"results": [], "folder": "", "recognized_answers": {}, "correct_answers": {}}))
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

    # 保存 JSON
    with open(OUTPUT_JSON, 'w', encoding='utf-8') as f:
        json.dump({
            "subject": "英语",
            "models": [m['name'] for m in MODELS],
            "total_questions": len(students[0]['recognized_answers']) if students else 0,
            "note": "准确率 = 模型识别结果 vs recognized_answers（学生实际填涂）",
            "students": all_results,
        }, f, ensure_ascii=False, indent=2)
    print(f"结果已保存: {OUTPUT_JSON}")

    # 汇总表
    print("\n" + "=" * 80)
    print("汇总")
    print("=" * 80)

    model_summary = {}
    for stu_data in all_results:
        for r in stu_data['results']:
            if 'error' in r:
                continue
            name = r['model']
            if name not in model_summary:
                model_summary[name] = {"correct": 0, "total": 0, "time_sum": 0, "cost_sum": 0, "count": 0}
            ms = model_summary[name]
            ms["correct"] += r["correct"]
            ms["total"] += r["total"]
            ms["time_sum"] += r["time"]
            ms["count"] += 1
            cost_str = r["cost"].replace("¥", "").split(" ")[0]
            ms["cost_sum"] += float(cost_str)

    print(f"\n{'模型':<20s} {'总准确率':>12s} {'平均耗时':>10s} {'总费用':>10s}")
    print("-" * 60)
    for name in model_summary:
        ms = model_summary[name]
        acc = ms['correct'] / ms['total'] * 100 if ms['total'] else 0
        avg_t = ms['time_sum'] / ms['count'] if ms['count'] else 0
        print(f"{name:<20s} {ms['correct']}/{ms['total']} ({acc:.1f}%) {avg_t:>7.1f}s    ¥{ms['cost_sum']:.4f}")

    # 每轮 x 每个学生 x 每个模型
    print(f"\n{'轮次':<4s} {'学生':<12s}", end="")
    for m in MODELS:
        print(f" | {m['name']:<18s}", end="")
    print()
    print("-" * 85)
    for stu_data in all_results:
        rnd = stu_data.get('round', '?')
        print(f"R{rnd:<3} {stu_data['student']:<12s}", end="")
        for r in stu_data['results']:
            if 'error' in r:
                print(f" | {'错误':<18s}", end="")
            else:
                print(f" | {r['correct']}/{r['total']} ({r['accuracy']:.0f}%) {r['time']:.0f}s", end="")
        print()


if __name__ == "__main__":
    main()
