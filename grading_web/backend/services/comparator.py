"""答案对比服务：提取结果 vs 教师标注"""
import difflib
from backend.services.data_loader import load_grading


def compare_extraction(subject: str, folder: str, extraction_results: list[dict]) -> dict:
    """
    将多个模型的提取结果与 grading_result.json 中的教师标注对比。
    返回结构化的对比数据。
    """
    grading = load_grading(subject, folder)
    if not grading:
        return {"error": "无法加载 grading_result.json"}

    # 建立 question_number -> grading question 的映射
    q_map = {}
    for q in grading.get("questions", []):
        q_map[str(q.get("question_number", ""))] = q

    comparisons = []

    # 按 question_number 分组 extraction_results
    by_question = {}
    for r in extraction_results:
        qn = str(r.get("question_number", ""))
        if qn not in by_question:
            by_question[qn] = {}
        by_question[qn][r["model_name"]] = r

    for qn, models_data in by_question.items():
        q_info = q_map.get(qn, {})
        q_type = q_info.get("question_type", "unknown")

        if q_type == "objective":
            comp = _compare_objective(qn, q_info, models_data)
        else:
            comp = _compare_subjective(qn, q_info, models_data)
        comparisons.append(comp)

    # 汇总统计
    stats = _calc_stats(comparisons, extraction_results)
    return {"comparisons": comparisons, "stats": stats}


def _compare_objective(qn: str, q_info: dict, models_data: dict) -> dict:
    """选择题对比：逐小题比较"""
    recognized = q_info.get("recognized_answers", {})  # 教师标注的学生答案
    correct = q_info.get("correct_answers", {})

    items = []
    for sub_q in sorted(recognized.keys(), key=lambda x: int(x) if x.isdigit() else 0):
        teacher_ans = recognized.get(sub_q, "")
        correct_ans = correct.get(sub_q, "")
        model_answers = {}
        model_matches = {}

        for model_name, r in models_data.items():
            extracted = r.get("extracted_answers") or {}
            model_ans = extracted.get(sub_q, extracted.get(str(sub_q), ""))
            model_answers[model_name] = model_ans
            # 与教师标注的学生答案对比（提取准确率）
            model_matches[model_name] = _normalize_answer(model_ans) == _normalize_answer(teacher_ans)

        items.append({
            "sub_question": sub_q,
            "teacher_answer": teacher_ans,
            "correct_answer": correct_ans,
            "model_answers": model_answers,
            "model_matches": model_matches,
        })

    return {
        "question_number": qn,
        "question_type": "objective",
        "max_score": q_info.get("max_score"),
        "teacher_score": q_info.get("teacher_score"),
        "items": items,
    }


def _compare_subjective(qn: str, q_info: dict, models_data: dict) -> dict:
    """主观题对比：文本 diff"""
    teacher_text = q_info.get("extracted_text", "") or ""
    # 清理 HTML 标签
    import re
    teacher_clean = re.sub(r'<[^>]+>', '', teacher_text)

    diffs = {}
    for model_name, r in models_data.items():
        model_text = r.get("extracted_text", "") or ""
        diff = _text_diff(teacher_clean, model_text)
        diffs[model_name] = {
            "model_text": model_text,
            "diff": diff,
            "similarity": _similarity(teacher_clean, model_text),
        }

    return {
        "question_number": qn,
        "question_type": "subjective",
        "max_score": q_info.get("max_score"),
        "teacher_score": q_info.get("teacher_score"),
        "teacher_text": teacher_clean,
        "ideal_answer": q_info.get("ideal_answer", ""),
        "model_diffs": diffs,
    }


def _normalize_answer(ans: str) -> str:
    if not ans:
        return ""
    return "".join(sorted(ans.upper().strip()))


def _text_diff(text_a: str, text_b: str) -> list[dict]:
    """逐词 diff，返回 [{type: equal|insert|delete|replace, text_a, text_b}]"""
    a_words = list(text_a)
    b_words = list(text_b)
    sm = difflib.SequenceMatcher(None, a_words, b_words)
    result = []
    for op, a1, a2, b1, b2 in sm.get_opcodes():
        result.append({
            "type": op,
            "text_a": "".join(a_words[a1:a2]),
            "text_b": "".join(b_words[b1:b2]),
        })
    return result


def _similarity(a: str, b: str) -> float:
    if not a and not b:
        return 1.0
    return round(difflib.SequenceMatcher(None, a, b).ratio(), 4)


def _calc_stats(comparisons: list, extraction_results: list) -> dict:
    """汇总各模型的提取准确率和性能指标"""
    model_stats = {}

    for r in extraction_results:
        mn = r["model_name"]
        if mn not in model_stats:
            model_stats[mn] = {
                "total_cost": 0, "total_time": 0, "total_tokens": 0,
                "count": 0, "errors": 0,
            }
        s = model_stats[mn]
        s["total_cost"] += r.get("cost_usd", 0)
        s["total_time"] += r.get("elapsed_seconds", 0)
        s["total_tokens"] += r.get("input_tokens", 0) + r.get("output_tokens", 0)
        s["count"] += 1
        if r.get("error"):
            s["errors"] += 1

    # 从 objective comparisons 计算提取准确率
    for comp in comparisons:
        if comp.get("question_type") != "objective":
            continue
        for item in comp.get("items", []):
            for mn, matched in item.get("model_matches", {}).items():
                if mn not in model_stats:
                    continue
                if "correct" not in model_stats[mn]:
                    model_stats[mn]["correct"] = 0
                    model_stats[mn]["total_questions"] = 0
                model_stats[mn]["total_questions"] += 1
                if matched:
                    model_stats[mn]["correct"] += 1

    # 计算准确率
    for mn, s in model_stats.items():
        total_q = s.get("total_questions", 0)
        s["extraction_accuracy"] = round(s.get("correct", 0) / total_q, 4) if total_q > 0 else None
        s["avg_time"] = round(s["total_time"] / s["count"], 2) if s["count"] > 0 else 0
        s["avg_cost"] = round(s["total_cost"] / s["count"], 6) if s["count"] > 0 else 0

    return model_stats
