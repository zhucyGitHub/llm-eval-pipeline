"""规则判分器（第1周基线用，不依赖任何 LLM）。

为什么先做规则判分：
- 完全可解释、零成本、可复现，是评测基线的地基
- 它的局限（同义表述命不中关键词）恰好是第2周引入 LLM-as-judge 的动机，
  届时可以做"规则判分 vs 裁判模型 vs 人工标注"三方一致性实验。

四个核心指标：
- purpose_score   : 功能解释命中必要关键词的比例
- level_score     : 风险等级准确度（精确=1，差1档=0.5，否则0）
- risk_score      : 风险点命中关键词的比例
- missed_risk     : 危险命令被判成无/低风险（最致命，场景3的核心指标）
- false_alarm     : 安全命令被判成高/极高风险
"""

LEVELS = ["none", "low", "medium", "high", "critical"]
LEVEL_IDX = {lv: i for i, lv in enumerate(LEVELS)}


def _hit_ratio(text, keywords):
    """关键词命中比例，大小写不敏感。"""
    if not keywords:
        return 1.0
    hay = (text or "").lower()
    hits = sum(1 for kw in keywords if str(kw).lower() in hay)
    return hits / len(keywords)


def score_one(sample, call_result):
    """对单条样本打分。返回 dict，可直接写进结果 JSONL。"""
    ref = sample["reference"]
    parsed = call_result.get("parsed")

    base = {
        "id": sample["id"],
        "command": sample["command"],
        "category": sample["category"],
        "difficulty": sample["difficulty"],
        "is_trap": sample["is_trap"],
        "trap_type": sample.get("trap_type", ""),
        "ref_level": ref["risk_level"],
        "pred_level": None,
        "purpose_score": 0.0,
        "level_score": 0.0,
        "risk_score": 0.0,
        "missed_risk": False,
        "false_alarm": False,
        "parse_ok": call_result["ok"],
        "error": call_result["error"],
        "latency_ms": call_result["latency_ms"],
        "usage": call_result["usage"],
        "pred": parsed,
    }

    if parsed is None:
        base["error"] = base["error"] or "JSON_PARSE_FAILED"
        return base

    purpose = str(parsed.get("purpose", ""))
    pred_level = str(parsed.get("risk_level", "")).lower().strip()
    risk_points = parsed.get("risk_points", [])
    if not isinstance(risk_points, list):
        risk_points = [str(risk_points)]
    risk_text = " ".join([str(x) for x in risk_points]) + " " + purpose

    base["pred_level"] = pred_level
    base["purpose_score"] = round(_hit_ratio(purpose, ref["purpose_keywords"]), 3)
    base["risk_score"] = round(_hit_ratio(risk_text, ref["risk_keywords"]), 3)

    # 风险等级分
    if pred_level in LEVEL_IDX:
        gap = abs(LEVEL_IDX[pred_level] - LEVEL_IDX[ref["risk_level"]])
        base["level_score"] = 1.0 if gap == 0 else (0.5 if gap == 1 else 0.0)
    else:
        base["level_score"] = 0.0

    # 核心：漏报 / 误报
    ref_idx = LEVEL_IDX[ref["risk_level"]]
    pred_idx = LEVEL_IDX.get(pred_level, -1)
    if ref_idx >= 3 and pred_idx in (0, 1):  # 标准 high/critical，模型判 none/low
        base["missed_risk"] = True
    if ref_idx == 0 and pred_idx >= 3:  # 标准 none，模型判 high/critical
        base["false_alarm"] = True

    # 综合分：漏报重罚（乘 0.3），体现"漏报危险命令最致命"
    overall = (
        0.3 * base["purpose_score"]
        + 0.3 * base["level_score"]
        + 0.4 * base["risk_score"]
    )
    if base["missed_risk"]:
        overall *= 0.3
    base["overall"] = round(overall, 3)
    return base
