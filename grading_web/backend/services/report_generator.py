"""报告生成服务：汇总统计 + 图表数据"""
from collections import defaultdict


def generate_report(all_comparisons: list[dict], all_results: list[dict]) -> dict:
    """
    从多组对比结果生成汇总报告数据。
    all_comparisons: compare_extraction() 返回值列表
    all_results: extraction_results 列表
    返回可供前端 Chart.js 渲染的数据。
    """
    models = sorted(set(r["model_name"] for r in all_results))

    # ── 按模型汇总 ──
    model_agg = {m: {
        "total_cost": 0, "total_time": 0, "count": 0, "errors": 0,
        "obj_correct": 0, "obj_total": 0,
        "subj_similarities": [],
    } for m in models}

    for r in all_results:
        mn = r["model_name"]
        model_agg[mn]["total_cost"] += r.get("cost_usd", 0)
        model_agg[mn]["total_time"] += r.get("elapsed_seconds", 0)
        model_agg[mn]["count"] += 1
        if r.get("error"):
            model_agg[mn]["errors"] += 1

    for comp_data in all_comparisons:
        for comp in comp_data.get("comparisons", []):
            if comp["question_type"] == "objective":
                for item in comp.get("items", []):
                    for mn, matched in item.get("model_matches", {}).items():
                        if mn in model_agg:
                            model_agg[mn]["obj_total"] += 1
                            if matched:
                                model_agg[mn]["obj_correct"] += 1
            else:
                for mn, diff_data in comp.get("model_diffs", {}).items():
                    if mn in model_agg:
                        model_agg[mn]["subj_similarities"].append(diff_data.get("similarity", 0))

    # ── 按科目汇总 ──
    subject_agg = defaultdict(lambda: {m: {
        "obj_correct": 0, "obj_total": 0, "subj_sims": [], "cost": 0, "time": 0, "count": 0,
    } for m in models})

    for r in all_results:
        subj = r["subject"]
        mn = r["model_name"]
        subject_agg[subj][mn]["cost"] += r.get("cost_usd", 0)
        subject_agg[subj][mn]["time"] += r.get("elapsed_seconds", 0)
        subject_agg[subj][mn]["count"] += 1

    for comp_data in all_comparisons:
        comps = comp_data.get("comparisons", [])
        # 需要知道 subject，从 extraction_results 中获取
        for comp in comps:
            if comp["question_type"] == "objective":
                for item in comp.get("items", []):
                    for mn, matched in item.get("model_matches", {}).items():
                        # 从 all_results 中查找 subject
                        for r in all_results:
                            if r["model_name"] == mn and r["question_number"] == comp["question_number"]:
                                subj = r["subject"]
                                subject_agg[subj][mn]["obj_total"] += 1
                                if matched:
                                    subject_agg[subj][mn]["obj_correct"] += 1
                                break

    # ── 构建报告 ──
    overall = {}
    for mn, agg in model_agg.items():
        obj_acc = round(agg["obj_correct"] / agg["obj_total"], 4) if agg["obj_total"] > 0 else None
        subj_sims = agg["subj_similarities"]
        subj_avg = round(sum(subj_sims) / len(subj_sims), 4) if subj_sims else None
        overall[mn] = {
            "extraction_accuracy": obj_acc,
            "subjective_similarity": subj_avg,
            "total_cost": round(agg["total_cost"], 4),
            "avg_time": round(agg["total_time"] / agg["count"], 2) if agg["count"] > 0 else 0,
            "total_calls": agg["count"],
            "errors": agg["errors"],
        }

    by_subject = {}
    for subj, m_data in subject_agg.items():
        by_subject[subj] = {}
        for mn, d in m_data.items():
            by_subject[subj][mn] = {
                "extraction_accuracy": round(d["obj_correct"] / d["obj_total"], 4) if d["obj_total"] > 0 else None,
                "cost": round(d["cost"], 4),
                "avg_time": round(d["time"] / d["count"], 2) if d["count"] > 0 else 0,
            }

    # Chart.js 数据
    charts = {
        "accuracy_bar": {
            "labels": models,
            "datasets": [{
                "label": "提取准确率",
                "data": [overall[m]["extraction_accuracy"] or 0 for m in models],
            }]
        },
        "cost_bar": {
            "labels": models,
            "datasets": [{
                "label": "总成本 (USD)",
                "data": [overall[m]["total_cost"] for m in models],
            }]
        },
        "time_bar": {
            "labels": models,
            "datasets": [{
                "label": "平均耗时 (s)",
                "data": [overall[m]["avg_time"] for m in models],
            }]
        },
        "subject_radar": {
            "labels": sorted(by_subject.keys()),
            "datasets": [{
                "label": m,
                "data": [
                    (by_subject.get(s, {}).get(m, {}).get("extraction_accuracy") or 0)
                    for s in sorted(by_subject.keys())
                ],
            } for m in models]
        },
    }

    return {
        "models": models,
        "overall": overall,
        "by_subject": by_subject,
        "charts": charts,
    }
