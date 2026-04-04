#!/usr/bin/env python3
"""答案解析 + 对比 + 统计指标计算"""
import json, re, math


# ── JSON 解析 ─────────────────────────────────────────────────────────
def parse_json(text):
    """从模型返回文本中提取 JSON 对象"""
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
    # 回退：提取第一个完整 JSON 对象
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
                    obj = json.loads(text[start:i + 1])
                    if isinstance(obj, dict):
                        return obj.get('answers', obj) if 'answers' in obj else obj
                except Exception:
                    start = None
    return {}


def extract_answers(content):
    """从模型返回内容中提取答案字典"""
    answers = parse_json(content)
    if 'answers' in answers and isinstance(answers['answers'], dict):
        return answers['answers']
    return answers


# ── 答案对比 ──────────────────────────────────────────────────────────
def compare_answers(model_answers, recognized_answers):
    """
    对比模型答案与标准答案。

    返回:
        (hits, total, detail_dict)
        detail_dict: {题号: {"model": "A", "actual": "B", "match": False}}
    """
    hits = 0
    total = len(recognized_answers)
    detail = {}
    for qnum in sorted(recognized_answers.keys(), key=lambda x: int(x)):
        ra = recognized_answers[qnum].upper()
        ma = str(model_answers.get(qnum, model_answers.get(str(qnum), ''))).strip().upper()
        match = (ma == ra)
        if match:
            hits += 1
        detail[qnum] = {"model": ma, "actual": ra, "match": match}
    return hits, total, detail


# ── 统计指标 ──────────────────────────────────────────────────────────
def calc_accuracy(hits, total):
    """准确率百分比"""
    return hits / total * 100 if total else 0


def calc_std_dev(values):
    """计算标准差"""
    n = len(values)
    if n < 2:
        return 0.0
    mean = sum(values) / n
    variance = sum((x - mean) ** 2 for x in values) / (n - 1)
    return math.sqrt(variance)


def calc_success_rate(success_count, total_count):
    """成功率百分比"""
    return success_count / total_count * 100 if total_count else 0


def summarize_model(model_name, all_results, baseline_name=None, baseline_summary=None):
    """
    汇总单个模型在所有轮次/学生上的表现。

    参数:
        model_name: 模型名称
        all_results: 该模型所有调用结果的列表
        baseline_name: 对照模型名称
        baseline_summary: 对照模型的汇总结果（用于计算 vs 对照差异）

    返回: dict 包含各项统计指标
    """
    successes = [r for r in all_results if 'error' not in r]
    errors = [r for r in all_results if 'error' in r]

    total_count = len(all_results)
    success_count = len(successes)

    if not successes:
        return {
            "model": model_name,
            "accuracy": 0,
            "correct": 0,
            "total": 0,
            "std_dev": 0,
            "success_rate": 0,
            "success_count": 0,
            "total_count": total_count,
            "avg_time": 0,
            "total_cost": 0,
            "vs_baseline": None,
            "elimination": ["API全部失败"],
        }

    total_correct = sum(r['correct'] for r in successes)
    total_questions = sum(r['total'] for r in successes)
    accuracy = calc_accuracy(total_correct, total_questions)

    # 每次调用的准确率（用于计算标准差）
    per_call_acc = [calc_accuracy(r['correct'], r['total']) for r in successes]
    std_dev = calc_std_dev(per_call_acc)

    success_rate = calc_success_rate(success_count, total_count)
    avg_time = sum(r['time'] for r in successes) / success_count

    # 费用
    total_cost = 0
    for r in successes:
        cost_str = r['cost'].replace('¥', '').split(' ')[0]
        total_cost += float(cost_str)

    avg_cost = total_cost / success_count if success_count else 0
    # 性价比 = 准确率 / 单次均价（¥），均价为0时设为0
    cost_perf = accuracy / avg_cost if avg_cost > 0 else 0

    # vs 对照差异
    vs_baseline = None
    if baseline_summary and baseline_summary['accuracy'] > 0:
        vs_baseline = accuracy - baseline_summary['accuracy']

    # 淘汰判定
    elimination = []
    if baseline_summary and vs_baseline is not None and vs_baseline < -5:
        elimination.append(f"准确率低于对照{abs(vs_baseline):.1f}个百分点")
    if std_dev > 5:
        elimination.append(f"标准差{std_dev:.1f}%>5%")
    if success_rate < 90:
        elimination.append(f"成功率{success_rate:.0f}%<90%")

    return {
        "model": model_name,
        "accuracy": accuracy,
        "correct": total_correct,
        "total": total_questions,
        "std_dev": std_dev,
        "success_rate": success_rate,
        "success_count": success_count,
        "total_count": total_count,
        "avg_time": avg_time,
        "total_cost": total_cost,
        "avg_cost": avg_cost,
        "cost_performance": cost_perf,
        "vs_baseline": vs_baseline,
        "elimination": elimination,
    }
