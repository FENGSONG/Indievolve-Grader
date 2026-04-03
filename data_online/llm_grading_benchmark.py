#!/usr/bin/env python3
"""
LLM 自动化阅卷评测脚本 v2.0
============================
通过 OpenRouter API 并发调用多个旗舰大模型，对考试试卷进行自动批改评测，
从 耗时、成本、准确率 三个维度进行量化对比。

核心特性:
  - 四家最新旗舰视觉模型 (Claude / Gemini / Qwen / GLM)
  - 主客观题完全分离测试，独立报告
  - ThreadPoolExecutor 并发 + 指数退避重试 (429 自愈)
  - --workers / --limit 参数，支持从小到大递增测试

使用方法:
  # 小规模试跑 (并发2, 限制5题)
  python llm_grading_benchmark.py --mode objective --workers 2 --limit 5

  # 中规模并发 (并发5, 限制50题)
  python llm_grading_benchmark.py --mode all --workers 5 --limit 50

  # 全量评测
  python llm_grading_benchmark.py --workers 8

  # 仅从已有 CSV 重新生成报告
  python llm_grading_benchmark.py --report-only
"""

import os
import sys
import json
import csv
import time
import base64
import re
import argparse
import threading
from datetime import datetime
from pathlib import Path
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed

try:
    import requests
except ImportError:
    print("错误: 请先安装 requests 库  →  pip install requests")
    sys.exit(1)


# ════════════════════════════════════════════════════════════
#  配置区：最新旗舰视觉模型 & OpenRouter 计费单价
# ════════════════════════════════════════════════════════════
# 价格: USD / 1M tokens  |  更新: 2026-03-30  |  来源: OpenRouter /api/v1/models
# 选型原则: 各厂商当前最强视觉理解模型 (非 preview / 非降级版)

OPENROUTER_API_URL = "https://openrouter.ai/api/v1/chat/completions"

MODELS = {
    # ── 第一轮已测模型 ──
    "Claude-Sonnet-4.6": {
        "model_id":     "anthropic/claude-sonnet-4.6",
        "input_price":  3.00,    # $/1M input tokens
        "output_price": 15.00,   # $/1M output tokens
    },
    "Gemini-3.1-Pro": {
        "model_id":     "google/gemini-3.1-pro-preview",
        "input_price":  2.00,
        "output_price": 12.00,
    },
    "Qwen3-VL-235B": {
        "model_id":     "qwen/qwen3-vl-235b-a22b-instruct",
        "input_price":  0.20,
        "output_price": 0.88,
    },
    "GLM-4.6V": {
        "model_id":     "z-ai/glm-4.6v",
        "input_price":  0.30,
        "output_price": 0.90,
    },
    # ── 第二轮新增模型 ──
    "GPT-4o": {
        "model_id":     "openai/gpt-4o",
        "input_price":  2.50,
        "output_price": 10.00,
    },
    "Claude-Opus-4.6": {
        "model_id":     "anthropic/claude-opus-4.6",
        "input_price":  5.00,
        "output_price": 25.00,
    },
    "Gemini-2.5-Flash": {
        "model_id":     "google/gemini-2.5-flash",
        "input_price":  0.30,
        "output_price": 2.50,
    },
    "Qwen2.5-VL-72B": {
        "model_id":     "qwen/qwen2.5-vl-72b-instruct",
        "input_price":  0.80,
        "output_price": 0.80,
    },
    "GPT-4o-mini": {
        "model_id":     "openai/gpt-4o-mini",
        "input_price":  0.15,
        "output_price": 0.60,
    },
}


# ════════════════════════════════════════════════════════════
#  提示词模板
# ════════════════════════════════════════════════════════════

OBJECTIVE_SYSTEM = (
    "你是一个专业的答题卡识别与阅卷系统。"
    "你的任务是从答题卡图片中准确识别学生填涂或书写的选择题答案。"
)

OBJECTIVE_PROMPT = """\
请识别图片中学生选择的每道题的答案。

要求：
1. 逐题识别学生填涂/书写的答案选项（如 A、B、C、D、E、F、G 等）
2. 多选题请将所有选项合并为一个字符串（如 "AC"、"BCD"）
3. 严格按以下 JSON 格式返回，不要包含任何其他文字或 markdown 标记

返回格式（key 为题号字符串，value 为大写字母答案）：
{"1": "A", "2": "B", "3": "C", "10": "CEG"}"""

SUBJECTIVE_SYSTEM = (
    "你是一个专业的阅卷评分系统。"
    "请根据标准答案，对学生的主观题作答进行评分。评分应公正客观，给分精确到 0.5 分。"
)

SUBJECTIVE_PROMPT_TEMPLATE = """\
请为以下主观题评分。

【题号】第 {question_number} 题
【题型】{question_type}
【满分】{max_score} 分
【标准答案】
{ideal_answer}

请仔细查看学生的答题图片，对比标准答案进行评分。

要求：
1. 根据学生答题内容与标准答案的吻合程度给出合理分数
2. 给分精确到 0.5 分，不超过满分
3. 严格按以下 JSON 格式返回，不要包含其他文字或 markdown 标记

返回格式：
{{"score": 8.0, "reasoning": "简要评分理由"}}"""


# ════════════════════════════════════════════════════════════
#  数据加载
# ════════════════════════════════════════════════════════════

def load_all_papers(data_dir):
    """加载指定目录下所有试卷的 grading_result.json"""
    papers = []
    data_path = Path(data_dir)

    if not data_path.exists():
        print(f"错误: 数据目录不存在 → {data_dir}")
        sys.exit(1)

    for subject_dir in sorted(data_path.iterdir()):
        if not subject_dir.is_dir() or subject_dir.name.startswith('.'):
            continue
        for student_dir in sorted(subject_dir.iterdir()):
            if not student_dir.is_dir():
                continue
            json_path = student_dir / "grading_result.json"
            if not json_path.exists():
                continue
            with open(json_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            paper = {
                "subject":             subject_dir.name,
                "student_name":        data.get("student_name", ""),
                "folder_name":         student_dir.name,
                "student_dir":         str(student_dir),
                "max_total_score":     data.get("max_total_score"),
                "teacher_total_score": data.get("teacher_total_score"),
                "questions":           [],
            }
            for q in data.get("questions", []):
                paper["questions"].append({
                    "question_number":    q.get("question_number"),
                    "question_type":      q.get("question_type"),
                    "image_path":         str(student_dir / q.get("image_filename", "")),
                    "max_score":          q.get("max_score", 0),
                    "teacher_score":      q.get("teacher_score"),
                    "correct_answers":    q.get("correct_answers"),
                    "recognized_answers": q.get("recognized_answers"),
                    "ideal_answer":       q.get("ideal_answer"),
                    "score_per_question": q.get("score_per_question"),
                })
            papers.append(paper)
    return papers


def encode_image(image_path):
    """将图片编码为 base64 data-URL"""
    with open(image_path, "rb") as f:
        b64 = base64.b64encode(f.read()).decode("utf-8")
    return f"data:image/png;base64,{b64}"


# ════════════════════════════════════════════════════════════
#  OpenRouter API 调用 (含指数退避重试)
# ════════════════════════════════════════════════════════════

def call_openrouter(model_id, messages, api_key, max_retries=5):
    """
    调用 OpenRouter API，内置指数退避重试机制。
    针对 429 (Rate Limit) 自动等待重试，不会崩溃。
    返回: (response_text, input_tokens, output_tokens, elapsed_seconds, error_msg)
    """
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type":  "application/json",
        "HTTP-Referer":  "https://github.com/llm-grading-benchmark",
    }
    payload = {
        "model":       model_id,
        "messages":    messages,
        "max_tokens":  2048,
        "temperature": 0,
    }

    for attempt in range(max_retries):
        try:
            t0 = time.time()
            resp = requests.post(
                OPENROUTER_API_URL,
                headers=headers,
                json=payload,
                timeout=180,
            )
            elapsed = time.time() - t0

            # ── 429 Rate Limit → 指数退避 ──
            if resp.status_code == 429:
                # 优先读取 Retry-After 头
                retry_after = resp.headers.get("Retry-After")
                if retry_after and retry_after.isdigit():
                    wait = int(retry_after)
                else:
                    wait = min(2 ** attempt * 3, 120)
                time.sleep(wait)
                continue

            # ── 5xx 服务端错误 → 重试 ──
            if resp.status_code >= 500:
                wait = min(2 ** attempt * 2, 60)
                time.sleep(wait)
                continue

            resp.raise_for_status()
            body = resp.json()

            content    = body["choices"][0]["message"]["content"]
            usage      = body.get("usage", {})
            in_tokens  = usage.get("prompt_tokens", 0)
            out_tokens = usage.get("completion_tokens", 0)
            return content, in_tokens, out_tokens, elapsed, None

        except requests.exceptions.Timeout:
            if attempt < max_retries - 1:
                time.sleep(2 ** attempt * 2)
                continue
            return None, 0, 0, 0, "TIMEOUT"

        except Exception as e:
            if attempt < max_retries - 1:
                time.sleep(2 ** attempt * 2)
                continue
            return None, 0, 0, 0, f"ERROR:{str(e)[:100]}"

    return None, 0, 0, 0, "MAX_RETRIES_EXCEEDED"


# ════════════════════════════════════════════════════════════
#  响应解析 & 评分比对
# ════════════════════════════════════════════════════════════

def parse_json_response(text):
    """从模型返回文本中提取 JSON 对象"""
    if not text:
        return None
    text = text.strip()
    text = re.sub(r'^```(?:json)?\s*\n?', '', text)
    text = re.sub(r'\n?\s*```\s*$', '', text)
    text = text.strip()

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    # 搜索最外层 { ... }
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
                    return json.loads(text[start:i+1])
                except json.JSONDecodeError:
                    start = None
    return None


def evaluate_objective(model_answers, correct_answers, recognized_answers, score_per_question):
    """评估选择题: 模型提取的答案 vs 标准答案"""
    if not model_answers or not correct_answers:
        return dict(extraction_accuracy=0, grading_score=0,
                    correct_count=0, total_count=len(correct_answers or {}))

    total = len(correct_answers)
    extraction_hits = 0
    grading_hits    = 0
    grading_score   = 0.0

    for qnum, correct_ans in correct_answers.items():
        model_ans = model_answers.get(qnum,
                        model_answers.get(str(qnum),
                            model_answers.get(int(qnum) if str(qnum).isdigit() else qnum, "")))
        model_ans   = str(model_ans).strip().upper()
        correct_ans = str(correct_ans).strip().upper()

        if recognized_answers:
            recog = str(recognized_answers.get(qnum, "")).strip().upper()
            if model_ans == recog:
                extraction_hits += 1

        if model_ans == correct_ans:
            grading_hits += 1
            if score_per_question and qnum in score_per_question:
                grading_score += float(score_per_question[qnum])

    return dict(
        extraction_accuracy=extraction_hits / total if total else 0,
        grading_score=grading_score,
        correct_count=grading_hits,
        total_count=total,
    )


def evaluate_subjective(model_score, teacher_score, max_score):
    """评估主观题: |模型分 - 教师分| 偏差"""
    if model_score is None or teacher_score is None or max_score is None:
        return dict(score_deviation=None, deviation_rate=None, accuracy=None)
    deviation      = abs(float(model_score) - float(teacher_score))
    deviation_rate = deviation / float(max_score) if float(max_score) > 0 else 0
    accuracy       = max(0.0, 1.0 - deviation_rate)
    return dict(score_deviation=deviation, deviation_rate=deviation_rate, accuracy=accuracy)


def calculate_cost(input_tokens, output_tokens, model_config):
    """根据 Token 消耗和模型单价计算成本 (USD)"""
    return ((input_tokens / 1_000_000) * model_config["input_price"] +
            (output_tokens / 1_000_000) * model_config["output_price"])


# ════════════════════════════════════════════════════════════
#  线程安全 CSV 持久化
# ════════════════════════════════════════════════════════════

CSV_FIELDS = [
    "timestamp", "model_name", "model_id",
    "subject", "student_name", "folder_name",
    "question_number", "question_type", "max_score",
    "round",
    "response_time_s", "input_tokens", "output_tokens", "cost_usd",
    "teacher_score", "model_score", "score_deviation", "accuracy",
    "extraction_accuracy", "correct_count", "total_count",
    "raw_response", "error",
]

_csv_lock = threading.Lock()


def init_csv(path):
    if not os.path.exists(path):
        with open(path, 'w', newline='', encoding='utf-8-sig') as f:
            csv.DictWriter(f, fieldnames=CSV_FIELDS).writeheader()


def append_csv(path, row):
    with _csv_lock:
        with open(path, 'a', newline='', encoding='utf-8-sig') as f:
            csv.DictWriter(f, fieldnames=CSV_FIELDS).writerow(row)


# ════════════════════════════════════════════════════════════
#  构建 API 消息体
# ════════════════════════════════════════════════════════════

def build_objective_messages(image_path):
    return [
        {"role": "system", "content": OBJECTIVE_SYSTEM},
        {"role": "user", "content": [
            {"type": "text", "text": OBJECTIVE_PROMPT},
            {"type": "image_url", "image_url": {"url": encode_image(image_path)}},
        ]},
    ]


def build_subjective_messages(image_path, question):
    prompt = SUBJECTIVE_PROMPT_TEMPLATE.format(
        question_number=question["question_number"],
        question_type=question["question_type"],
        max_score=question["max_score"],
        ideal_answer=question["ideal_answer"],
    )
    return [
        {"role": "system", "content": SUBJECTIVE_SYSTEM},
        {"role": "user", "content": [
            {"type": "text", "text": prompt},
            {"type": "image_url", "image_url": {"url": encode_image(image_path)}},
        ]},
    ]


# ════════════════════════════════════════════════════════════
#  构建任务清单 & 单任务执行函数
# ════════════════════════════════════════════════════════════

def build_tasks(papers, models, mode, rounds=1):
    """
    根据试卷和模式，构建 (paper_meta, question, model_name, model_cfg, round_num) 任务列表。
    主客观题完全分离：mode=objective 只产出选择题任务，mode=subjective 只产出主观题任务。
    rounds: 每个任务重复识别的轮次数。
    """
    tasks = []
    for paper in papers:
        meta = {
            "subject":      paper["subject"],
            "student_name": paper["student_name"],
            "folder_name":  paper["folder_name"],
        }
        for q in paper["questions"]:
            qtype = q["question_type"]

            # ── 严格分离 ──
            if mode == "objective" and qtype != "objective":
                continue
            if mode == "subjective" and qtype == "objective":
                continue

            # 主观题：跳过无标准答案 / "略"
            if qtype != "objective":
                ideal = q.get("ideal_answer")
                if not ideal or str(ideal).strip() == "略":
                    continue

            # 图片存在性检查
            if not os.path.exists(q["image_path"]):
                continue

            for model_name, model_cfg in models.items():
                for rnd in range(1, rounds + 1):
                    tasks.append((meta, q, model_name, model_cfg, rnd))

    return tasks


# ── 线程安全的进度计数器 ──
_progress_lock = threading.Lock()
_progress = {"done": 0, "total": 0, "ok": 0, "fail": 0}


def execute_single_task(task, api_key, csv_path):
    """执行单个评测任务 (供线程池调用)，线程安全地写入 CSV 并更新进度。"""
    if len(task) == 5:
        meta, q, model_name, model_cfg, round_num = task
    else:
        meta, q, model_name, model_cfg = task
        round_num = 1
    qnum  = q["question_number"]
    qtype = q["question_type"]

    # 构建消息
    if qtype == "objective":
        messages = build_objective_messages(q["image_path"])
    else:
        messages = build_subjective_messages(q["image_path"], q)

    # 调用 API
    resp_text, in_tok, out_tok, elapsed, err_msg = call_openrouter(
        model_cfg["model_id"], messages, api_key
    )
    cost = calculate_cost(in_tok, out_tok, model_cfg)

    # 构建结果行
    row = {
        "timestamp":           datetime.now().isoformat(),
        "model_name":          model_name,
        "model_id":            model_cfg["model_id"],
        "subject":             meta["subject"],
        "student_name":        meta["student_name"],
        "folder_name":         meta["folder_name"],
        "question_number":     qnum,
        "question_type":       qtype,
        "max_score":           q["max_score"],
        "round":               round_num,
        "response_time_s":     f"{elapsed:.2f}",
        "input_tokens":        in_tok,
        "output_tokens":       out_tok,
        "cost_usd":            f"{cost:.8f}",
        "teacher_score":       q.get("teacher_score", ""),
        "model_score":         "",
        "score_deviation":     "",
        "accuracy":            "",
        "extraction_accuracy": "",
        "correct_count":       "",
        "total_count":         "",
        "raw_response":        (resp_text or "")[:500],
        "error":               err_msg or "",
    }

    status = "FAIL"

    if err_msg:
        status = f"FAIL({err_msg[:20]})"
    else:
        parsed = parse_json_response(resp_text)

        if qtype == "objective":
            if parsed and isinstance(parsed, dict) and "score" not in parsed:
                ev = evaluate_objective(
                    parsed, q["correct_answers"],
                    q["recognized_answers"], q.get("score_per_question"),
                )
                row["extraction_accuracy"] = f"{ev['extraction_accuracy']:.4f}"
                row["model_score"]         = ev["grading_score"]
                row["correct_count"]       = ev["correct_count"]
                row["total_count"]         = ev["total_count"]

                ts = q.get("teacher_score")
                if ts is not None:
                    dev = abs(ev["grading_score"] - float(ts))
                    acc = max(0, 1 - dev / float(q["max_score"])) if q["max_score"] else 0
                    row["score_deviation"] = f"{dev:.1f}"
                    row["accuracy"]        = f"{acc:.4f}"

                status = f"OK {ev['correct_count']}/{ev['total_count']}"
            else:
                row["error"] = "JSON_PARSE_FAILED"
                status = "PARSE_ERR"
        else:
            if parsed and "score" in parsed:
                ms = float(parsed["score"])
                ts = q.get("teacher_score")
                row["model_score"] = ms
                if ts is not None:
                    ev = evaluate_subjective(ms, ts, q["max_score"])
                    if ev["score_deviation"] is not None:
                        row["score_deviation"] = f"{ev['score_deviation']:.1f}"
                        row["accuracy"]        = f"{ev['accuracy']:.4f}"
                status = f"OK {ms}分(师{ts}分)"
            else:
                row["error"] = "JSON_PARSE_FAILED"
                status = "PARSE_ERR"

    # 写入 CSV
    append_csv(csv_path, row)

    # 更新并打印进度
    with _progress_lock:
        _progress["done"] += 1
        if "OK" in status:
            _progress["ok"] += 1
        else:
            _progress["fail"] += 1
        done  = _progress["done"]
        total = _progress["total"]
        ok    = _progress["ok"]
        fail  = _progress["fail"]

    pct = done / total * 100 if total else 0
    print(f"  [{done:>4}/{total}] {pct:5.1f}% | {model_name:20s} | R{round_num} "
          f"{meta['subject']}/{meta['student_name']} 题{qnum} | "
          f"{status} | {elapsed:.1f}s | ${cost:.6f}",
          flush=True)

    return row


# ════════════════════════════════════════════════════════════
#  Markdown 报告生成
# ════════════════════════════════════════════════════════════

def generate_report(csv_path, report_path, report_mode="all"):
    """
    读取 CSV 结果，生成 Markdown 对比报告。
    report_mode: 'objective' / 'subjective' / 'all'
    """
    with open(csv_path, 'r', encoding='utf-8-sig') as f:
        all_rows = list(csv.DictReader(f))

    if not all_rows:
        print("  CSV 为空，无法生成报告")
        return

    # ── 按模式过滤行 ──
    if report_mode == "objective":
        rows = [r for r in all_rows if r["question_type"] == "objective"]
    elif report_mode == "subjective":
        rows = [r for r in all_rows if r["question_type"] != "objective"]
    else:
        rows = all_rows

    if not rows:
        print(f"  模式 [{report_mode}] 无数据，跳过报告")
        return

    # ── 聚合统计 ──
    stats = defaultdict(lambda: {
        "time_sum": 0, "cost_sum": 0, "calls": 0,
        "in_tok": 0, "out_tok": 0,
        "obj_correct": 0, "obj_total": 0,
        "obj_ext_acc_sum": 0, "obj_count": 0,
        "subj_dev_sum": 0, "subj_acc_sum": 0, "subj_count": 0,
        "errors": 0,
        "by_subject": defaultdict(lambda: {
            "obj_correct": 0, "obj_total": 0,
            "subj_dev_sum": 0, "subj_acc_sum": 0, "subj_count": 0,
            "time_sum": 0, "cost_sum": 0, "calls": 0,
        }),
    })

    for r in rows:
        m  = r["model_name"]
        s  = stats[m]
        bs = s["by_subject"][r["subject"]]

        elapsed = float(r["response_time_s"] or 0)
        cost    = float(r["cost_usd"] or 0)
        s["time_sum"] += elapsed
        s["cost_sum"] += cost
        s["calls"]    += 1
        s["in_tok"]   += int(r["input_tokens"]  or 0)
        s["out_tok"]  += int(r["output_tokens"] or 0)
        bs["time_sum"] += elapsed
        bs["cost_sum"] += cost
        bs["calls"]    += 1

        if r["error"]:
            s["errors"] += 1

        if r["question_type"] == "objective":
            cc = int(r["correct_count"] or 0)
            tc = int(r["total_count"]   or 0)
            s["obj_correct"] += cc
            s["obj_total"]   += tc
            bs["obj_correct"] += cc
            bs["obj_total"]   += tc
            if r["extraction_accuracy"]:
                s["obj_ext_acc_sum"] += float(r["extraction_accuracy"])
                s["obj_count"] += 1
        else:
            if r["accuracy"]:
                s["subj_acc_sum"] += float(r["accuracy"])
                s["subj_dev_sum"] += float(r["score_deviation"] or 0)
                s["subj_count"]   += 1
                bs["subj_acc_sum"] += float(r["accuracy"])
                bs["subj_dev_sum"] += float(r["score_deviation"] or 0)
                bs["subj_count"]   += 1

    model_names = list(stats.keys())
    sep = "|".join(["------"] * len(model_names))

    lines = []
    w = lines.append

    mode_label = {"objective": "客观题", "subjective": "主观题", "all": "综合"}[report_mode]
    w(f"# LLM 自动化阅卷评测报告 — {mode_label}\n")
    w(f"> 生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}  ")
    w(f"> 数据文件：`{csv_path}`  ")
    w(f"> 评测模式：**{mode_label}**  ")
    w(f"> 有效记录：{len(rows)} 条（共 {len(all_rows)} 条）\n")

    # ── 综合对比 ──
    w(f"## 一、{len(model_names)} 个模型综合对比\n")
    w("| 指标 | " + " | ".join(model_names) + " |")
    w("|------|" + sep + "|")

    def rl(label, vals):
        w(f"| {label} | " + " | ".join(vals) + " |")

    rl("平均响应时间", [
        f"{s['time_sum']/s['calls']:.2f}s" if s['calls'] else "N/A"
        for s in (stats[m] for m in model_names)])

    rl("总成本 (USD)", [f"${s['cost_sum']:.4f}" for s in (stats[m] for m in model_names)])

    rl("单次平均成本", [
        f"${s['cost_sum']/s['calls']:.6f}" if s['calls'] else "N/A"
        for s in (stats[m] for m in model_names)])

    rl("总 Token 消耗", [
        f"{s['in_tok']+s['out_tok']:,}" for s in (stats[m] for m in model_names)])

    if report_mode in ("objective", "all"):
        rl("选择题判分准确率", [
            f"{s['obj_correct']/s['obj_total']*100:.1f}%" if s['obj_total'] else "N/A"
            for s in (stats[m] for m in model_names)])
        rl("答案提取准确率 (vs OCR)", [
            f"{s['obj_ext_acc_sum']/s['obj_count']*100:.1f}%" if s['obj_count'] else "N/A"
            for s in (stats[m] for m in model_names)])

    if report_mode in ("subjective", "all"):
        rl("主观题评分准确率", [
            f"{s['subj_acc_sum']/s['subj_count']*100:.1f}%" if s['subj_count'] else "N/A"
            for s in (stats[m] for m in model_names)])
        rl("主观题平均偏差 (分)", [
            f"{s['subj_dev_sum']/s['subj_count']:.2f}" if s['subj_count'] else "N/A"
            for s in (stats[m] for m in model_names)])

    rl("API 调用次数", [str(s["calls"]) for s in (stats[m] for m in model_names)])
    rl("错误/失败次数", [str(s["errors"]) for s in (stats[m] for m in model_names)])

    # ── 分科目 ──
    all_subjects = sorted({subj for s in stats.values() for subj in s["by_subject"]})

    w("\n## 二、分科目评测详情\n")
    for subject in all_subjects:
        w(f"### {subject}\n")
        w("| 指标 | " + " | ".join(model_names) + " |")
        w("|------|" + sep + "|")

        if report_mode in ("objective", "all"):
            rl("选择题准确率", [
                f"{bs['obj_correct']/bs['obj_total']*100:.1f}%"
                if (bs := stats[m]["by_subject"].get(subject)) and bs["obj_total"]
                else "N/A"
                for m in model_names])

        if report_mode in ("subjective", "all"):
            rl("主观题准确率", [
                f"{bs['subj_acc_sum']/bs['subj_count']*100:.1f}%"
                if (bs := stats[m]["by_subject"].get(subject)) and bs["subj_count"]
                else "N/A"
                for m in model_names])
            rl("主观题平均偏差", [
                f"{bs['subj_dev_sum']/bs['subj_count']:.2f}分"
                if (bs := stats[m]["by_subject"].get(subject)) and bs["subj_count"]
                else "N/A"
                for m in model_names])

        rl("成本", [
            f"${bs['cost_sum']:.4f}" if (bs := stats[m]["by_subject"].get(subject)) else "$0"
            for m in model_names])
        rl("平均耗时", [
            f"{bs['time_sum']/bs['calls']:.2f}s"
            if (bs := stats[m]["by_subject"].get(subject)) and bs["calls"] else "N/A"
            for m in model_names])
        w("")

    # ── 成本明细 ──
    w("## 三、成本明细\n")
    w("| 模型 | Input ($/1M) | Output ($/1M) | Input Tokens | Output Tokens | 总成本 |")
    w("|------|-------------|---------------|-------------|---------------|--------|")
    for m in model_names:
        cfg = MODELS.get(m, {})
        s   = stats[m]
        w(f"| {m} | ${cfg.get('input_price','?')} | ${cfg.get('output_price','?')} "
          f"| {s['in_tok']:,} | {s['out_tok']:,} | ${s['cost_sum']:.4f} |")

    w("\n---")
    w("*本报告由 `llm_grading_benchmark.py v2.0` 自动生成*\n")

    report_text = "\n".join(lines)
    with open(report_path, 'w', encoding='utf-8') as f:
        f.write(report_text)

    print(f"  → {report_path}")
    return report_text


# ════════════════════════════════════════════════════════════
#  主评测流程 (并发版)
# ════════════════════════════════════════════════════════════

def run_benchmark(data_dir, csv_path, report_path, api_key,
                  selected_models=None, mode="all", limit=None, workers=4, rounds=1):

    if not api_key:
        print("错误: 未提供 API Key")
        print("  PowerShell:  $env:OPENROUTER_API_KEY='sk-or-...'")
        print("  或参数:      --api-key sk-or-...")
        sys.exit(1)

    # ── 加载数据 ──
    print(f"[1/4] 加载试卷: {data_dir}")
    papers = load_all_papers(data_dir)
    print(f"      共 {len(papers)} 份试卷\n")

    # ── 确定模型 ──
    if selected_models:
        models = {k: v for k, v in MODELS.items() if k in selected_models}
        unknown = set(selected_models) - set(MODELS.keys())
        if unknown:
            print(f"  警告: 未知模型 {unknown}，可选: {list(MODELS.keys())}")
    else:
        models = MODELS

    print(f"[2/4] 模型: {', '.join(models.keys())}")
    print(f"      模式: {mode} | 并发: {workers} workers | 限制: {limit or '无'} | 轮次: {rounds}")

    # ── 构建任务清单 ──
    tasks = build_tasks(papers, models, mode, rounds=rounds)
    if limit and len(tasks) > limit:
        tasks = tasks[:limit]

    print(f"      任务总数: {len(tasks)}")
    print("=" * 70)

    if not tasks:
        print("无可执行任务，退出")
        return

    # ── 初始化 ──
    init_csv(csv_path)
    _progress["done"]  = 0
    _progress["total"] = len(tasks)
    _progress["ok"]    = 0
    _progress["fail"]  = 0

    # ── 并发执行 ──
    print(f"\n[3/4] 并发评测中 ({workers} workers)...\n")
    t_start = time.time()

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {
            pool.submit(execute_single_task, task, api_key, csv_path): task
            for task in tasks
        }
        for future in as_completed(futures):
            try:
                future.result()
            except Exception as e:
                task = futures[future]
                print(f"  [异常] {task[2]}: {e}", flush=True)

    t_total = time.time() - t_start
    print(f"\n{'=' * 70}")
    print(f"  评测完成 | 耗时 {t_total:.1f}s | 成功 {_progress['ok']} | 失败 {_progress['fail']}")

    # ── 生成报告 ──
    print(f"\n[4/4] 生成报告...")

    if mode == "all":
        # 综合 + 分别生成三份报告
        base = report_path.rsplit('.', 1)[0] if '.' in report_path else report_path
        generate_report(csv_path, f"{base}_综合.md", "all")
        generate_report(csv_path, f"{base}_客观题.md", "objective")
        generate_report(csv_path, f"{base}_主观题.md", "subjective")
    elif mode == "objective":
        generate_report(csv_path, report_path, "objective")
    elif mode == "subjective":
        generate_report(csv_path, report_path, "subjective")

    print(f"\n  CSV → {csv_path}")


# ════════════════════════════════════════════════════════════
#  命令行入口
# ════════════════════════════════════════════════════════════

def main():
    parser = argparse.ArgumentParser(
        description="LLM 自动化阅卷评测脚本 v2.0 (并发版)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""\
示例 (PowerShell):
  # 小规模试跑
  python llm_grading_benchmark.py --mode objective --workers 2 --limit 5

  # 中规模并发
  python llm_grading_benchmark.py --mode all --workers 5 --limit 50

  # 全量评测
  python llm_grading_benchmark.py --workers 8

  # 仅重新生成报告
  python llm_grading_benchmark.py --report-only
        """,
    )
    parser.add_argument("--data-dir", default="./data_online/data_online",
                        help="试卷数据目录 (默认: ./data_online/data_online)")
    parser.add_argument("--csv", default="benchmark_results.csv",
                        help="CSV 结果文件路径 (默认: benchmark_results.csv)")
    parser.add_argument("--report", default="benchmark_report.md",
                        help="报告输出路径 (默认: benchmark_report.md)")
    parser.add_argument("--api-key", default=os.environ.get("OPENROUTER_API_KEY", ""),
                        help="OpenRouter API Key")
    parser.add_argument("--models", nargs="+", choices=list(MODELS.keys()),
                        metavar="MODEL",
                        help=f"指定模型，可选: {list(MODELS.keys())}")
    parser.add_argument("--mode", choices=["all", "objective", "subjective"],
                        default="all",
                        help="评测模式: all / objective / subjective")
    parser.add_argument("--workers", type=int, default=4,
                        help="并发线程数 (默认: 4)")
    parser.add_argument("--limit", type=int, default=None,
                        help="最大测试题量限制 (默认: 无限制)")
    parser.add_argument("--rounds", type=int, default=1,
                        help="每张答题卡重复识别次数 (默认: 1)")
    parser.add_argument("--report-only", action="store_true",
                        help="仅从已有 CSV 重新生成报告")

    args = parser.parse_args()

    if args.report_only:
        if not os.path.exists(args.csv):
            print(f"错误: CSV 不存在 → {args.csv}")
            sys.exit(1)
        base = args.report.rsplit('.', 1)[0] if '.' in args.report else args.report
        generate_report(args.csv, f"{base}_综合.md", "all")
        generate_report(args.csv, f"{base}_客观题.md", "objective")
        generate_report(args.csv, f"{base}_主观题.md", "subjective")
        return

    run_benchmark(
        data_dir=args.data_dir,
        csv_path=args.csv,
        report_path=args.report,
        api_key=args.api_key,
        selected_models=args.models,
        mode=args.mode,
        limit=args.limit,
        workers=args.workers,
        rounds=args.rounds,
    )


if __name__ == "__main__":
    main()
