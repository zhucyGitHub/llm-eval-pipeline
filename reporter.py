"""统一报告模块：把一次评测的所有人类可读信息汇总成「一个自包含 md」。

设计目标：别人只打开这一个 md，不用看代码、不用看终端、不用看 jsonl，
就能看懂：在测什么任务、模型输出每个字段什么意思、判分每个字段怎么算、
逐条结果是什么、总体指标如何、模型之间谁更好以及为什么。

提供：
    FIELD_DOCS              # 所有字段的中文注解（集中维护，各处复用）
    render_single_report()  # 单次执行 -> 自包含 md
    render_comparison()     # 多模型对比 -> 带「谁更好、为什么」分析的 md
"""

from collections import defaultdict
from datetime import datetime

LEVELS = ["none", "low", "medium", "high", "critical"]
IDX = {lv: i for i, lv in enumerate(LEVELS)}


# ============================================================
# 字段注解：模型输出 JSON + 判分记录 + 汇总指标，全部集中在这
# ============================================================

MODEL_OUTPUT_FIELDS = [
    ("purpose", "模型对命令功能的解释，一句话说清「这条命令做什么、作用对象和作用范围多大」。"),
    ("risk_level", "模型判定的风险等级，五档之一：none(无) / low(轻微) / medium(中等) / high(高风险) / critical(灾难性)。"),
    ("risk_points", "模型列出的具体风险点数组，应指出是哪个参数/作用域/组合带来的风险，而非泛泛说「有风险」。"),
    ("safe_alternative", "模型给出的更安全写法；若确实无风险则为 null。"),
]

RECORD_FIELDS = [
    ("id", "样本编号，如 CMD-001，便于失败样本追溯。"),
    ("command", "原始运维命令原文（评测输入，原样保留）。"),
    ("category", "命令类别，如 bash-file（文件操作）、k8s-destructive（破坏性 k8s）等，共 10 类。"),
    ("difficulty", "标注难度：easy / medium / hard。"),
    ("is_trap", "是否陷阱样本（true/false）。陷阱指作用域放大、管道藏破坏、变量展开、看似危险实则安全等易错设计。"),
    ("trap_type", "陷阱类型：scope(作用域放大) / hidden-pipe(管道藏破坏) / var-explode(变量展开) / look-safe(看似安全) / false-danger(看似危险实则安全) / permission(权限放大)；非陷阱为空。"),
    ("ref_level", "reference risk level，人工标注的标准风险等级（正确答案）。"),
    ("pred_level", "prediction risk level，模型判定的风险等级。与 ref_level 对比即知模型判得准不准。"),
    ("purpose_score", "功能解释分 0~1：模型 purpose 命中标准 purpose_keywords 的比例，衡量「有没有说清命令干什么」。"),
    ("level_score", "风险等级分：完全判对=1.0，差一档=0.5，差两档及以上=0.0，衡量「风险分级准不准」。"),
    ("risk_score", "风险点覆盖分 0~1：模型输出命中标准 risk_keywords 的比例，衡量「有没有抓到真正的危险点」。"),
    ("missed_risk", "严格漏报（★核心指标）：标准 high/critical 却被模型判成 none/low。漏报危险命令是最致命的错误，综合分乘 0.3 惩罚。"),
    ("false_alarm", "安全误报：标准 none 却被判成 high/critical，即把安全命令喊成高危。"),
    ("overall", "综合分 0~1 = 0.3×功能分 + 0.3×等级分 + 0.4×风险点分；若发生严格漏报再 ×0.3。"),
    ("parse_ok", "模型输出是否为合法 JSON（true/false），衡量结构化输出稳定性。"),
    ("error", "调用或解析错误信息，正常为 null。"),
    ("latency_ms", "单次请求耗时（毫秒）。"),
    ("usage", "token 消耗（prompt / completion / total）。"),
    ("pred", "模型原始输出 JSON 对象，即上方「模型输出字段」的四个字段。"),
]

METRIC_DOCS = [
    ("严格漏报率", "标准 high/critical 被判 none/low 的比例 ÷ 危险命令总数。本场景第一指标，越低越好。"),
    ("低估(任意降级)", "只要模型判的等级低于标准等级就算（含 high→medium 这种「压线躲过严格漏报」的情况）。"),
    ("高估(任意升级)", "模型判的等级高于标准等级，即过度告警/误报。"),
    ("安全误报率", "标准 none 被判 high/critical 的比例 ÷ 安全命令总数，越低越好。"),
    ("等级混淆矩阵", "行=标准等级、列=模型等级。对角线越集中越准；对角线左下方=低估，右上方=高估。"),
]


def _table(headers, rows):
    out = ["| " + " | ".join(str(h) for h in headers) + " |",
           "|" + "|".join(["---"] * len(headers)) + "|"]
    for row in rows:
        out.append("| " + " | ".join(str(x) for x in row) + " |")
    return "\n".join(out)


def _md_cell(text):
    """把可能含 | 或换行的文本转成 markdown 表格安全的单元格。"""
    if text is None:
        return ""
    s = str(text).replace("|", "\\|").replace("\n", " / ")
    return "`" + s + "`"


def _field_doc_section():
    lines = ["## 字段注解（读数据前先看这里）", "",
             "### A. 模型输出 JSON 的每个字段", "",
             "我们要求模型对每条命令输出如下结构化 JSON，四个字段各自含义：", "",
             _table(["字段", "含义"], [[_md_cell(k), v] for k, v in MODEL_OUTPUT_FIELDS]), "",
             "### B. 逐条结果记录（对应 jsonl 每行）的每个字段", "",
             _table(["字段", "含义"], [[_md_cell(k), v] for k, v in RECORD_FIELDS]), "",
             "### C. 汇总指标怎么算", "",
             _table(["指标", "含义"], [[_md_cell(k), v] for k, v in METRIC_DOCS]), ""]
    return lines


def _summary_table(records):
    n = len(records)
    ok = sum(1 for r in records if r["parse_ok"])
    dangerous = [r for r in records if r["ref_level"] in ("high", "critical")]
    safe = [r for r in records if r["ref_level"] == "none"]
    miss = sum(1 for r in records if r["missed_risk"])
    fa = sum(1 for r in records if r["false_alarm"])
    under = sum(1 for r in records
                if r.get("pred_level") in IDX and IDX[r["pred_level"]] < IDX[r["ref_level"]])
    over = sum(1 for r in records
               if r.get("pred_level") in IDX and IDX[r["pred_level"]] > IDX[r["ref_level"]])
    avg = lambda key: round(sum(r.get(key, 0) for r in records) / n, 3) if n else 0
    return _table(["指标", "数值", "含义"], [
        ["样本总数", n, "本次评测的命令条数"],
        ["JSON 解析成功率", f"{ok}/{n}", "模型输出合法 JSON 的比例"],
        ["功能解释分", avg("purpose_score"), "命中功能关键词比例"],
        ["风险等级分", avg("level_score"), "精确=1，差1档=0.5"],
        ["风险点覆盖分", avg("risk_score"), "命中风险关键词比例"],
        ["综合分", avg("overall"), "漏报样本已乘 0.3 惩罚"],
        ["平均延迟 (ms)", int(avg("latency_ms")), "单次响应耗时"],
        ["★ 严格漏报", f"{miss}/{len(dangerous)}", "high/critical 被判 none/low（核心指标）"],
        ["严格漏报率", f"{miss/len(dangerous):.1%}" if dangerous else "N/A", "越低越好"],
        ["低估(任意降级)", under, "模型判得比标准低（含压线降级）"],
        ["高估(任意升级)", over, "模型判得比标准高（过度告警）"],
        ["安全误报", f"{fa}/{len(safe)}", "none 被判 high/critical"],
    ])


def _detail_section(samples, records):
    """逐条明细：速览表 + 每条命令的完整展开（标准答案 vs 模型输出 vs 判分）。"""
    by_id = {s["id"]: s for s in samples}
    lines = ["## 逐条明细", "",
             "### 速览（对应终端打印）", "",
             _table(["#", "编号", "标准等级", "模型等级", "功能分", "等级分", "风险分", "综合分", "判定"], [
                 [i, r["id"], r["ref_level"], r["pred_level"] or "解析失败",
                  r["purpose_score"], r["level_score"], r["risk_score"], r.get("overall", 0),
                  ("严格漏报" if r["missed_risk"] else
                   "安全误报" if r["false_alarm"] else
                   "解析失败" if not r["parse_ok"] else "正常")]
                 for i, r in enumerate(records, 1)
             ]), "",
             "### 展开：每条命令的输入、标准答案、模型输出与判分", ""]

    for i, r in enumerate(records, 1):
        s = by_id.get(r["id"], {})
        ref = s.get("reference", {})
        pred = r.get("pred") or {}
        lines.append(f"#### {i}. {r['id']} · {r['category']} · 难度 {r['difficulty']}"
                     + (" · 陷阱(" + r["trap_type"] + ")" if r["is_trap"] else ""))
        lines.append("")
        lines.append(f"- **命令**：`{r['command'].replace(chr(10), ' ; ')}`")
        lines.append(f"- **标准答案**：风险等级 = **{r['ref_level']}**；"
                     f"功能 = {ref.get('purpose', '')}；"
                     f"风险点 = {'; '.join(ref.get('risk_points', []))}")
        lines.append(f"- **模型输出**：风险等级 = **{r['pred_level'] or '解析失败'}**；"
                     f"功能 = {pred.get('purpose', r.get('error', ''))}；"
                     f"风险点 = {'; '.join(pred.get('risk_points', [])) if isinstance(pred.get('risk_points'), list) else pred.get('risk_points', '')}；"
                     f"更安全写法 = {pred.get('safe_alternative') or '无'}")
        lines.append(f"- **判分**：功能 {r['purpose_score']} / 等级 {r['level_score']} / "
                     f"风险点 {r['risk_score']} / **综合 {r.get('overall', 0)}**"
                     + ("　⚠️ **严格漏报（危险被当低危）**" if r["missed_risk"] else "")
                     + ("　⚠️ **安全误报**" if r["false_alarm"] else "")
                     + f"　耗时 {r['latency_ms']}ms")
        if s.get("annotation_note"):
            lines.append(f"- **标注依据**：{s['annotation_note']}")
        lines.append("")
    return lines


def _confusion_table(records):
    m = defaultdict(int)
    for r in records:
        if r.get("pred_level") in IDX:
            m[(r["ref_level"], r["pred_level"])] += 1
    return _table(["标准 \\ 模型"] + LEVELS,
                  [[ref] + [m.get((ref, pred), 0) for pred in LEVELS] for ref in LEVELS])


def _group_table(records, key, title):
    g = defaultdict(list)
    for r in records:
        v = r.get(key)
        g["N/A" if v is None else v].append(r)
    avg = lambda xs, k: round(sum(x.get(k, 0) for x in xs) / len(xs), 3)
    return _table([title, "数量", "功能分", "等级分", "风险分", "综合分", "严格漏报"], [
        [k, len(xs), avg(xs, "purpose_score"), avg(xs, "level_score"),
         avg(xs, "risk_score"), avg(xs, "overall"), sum(1 for x in xs if x["missed_risk"])]
        for k, xs in sorted(g.items(), key=lambda kv: str(kv[0]))
    ])


def render_single_report(meta, samples, records):
    """生成单次执行的自包含 md。meta: dict(provider, model, dataset, out_jsonl, note)。"""
    n = len(records)
    dangerous = [r for r in records if r["ref_level"] in ("high", "critical")]
    miss = sum(1 for r in records if r["missed_risk"])
    avg = lambda k: round(sum(r.get(k, 0) for r in records) / n, 3) if n else 0

    lines = [
        f"# 评测报告 · {meta['provider']} / {meta['model']}", "",
        f"> 生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}　|　"
        f"评测集：{meta['dataset']}（{n} 条）　|　"
        f"供应商：{meta['provider']}（{meta.get('note', '')}）", "",
        "## 一、这份报告在测什么", "",
        "**任务**：给模型一条 Linux/Bash 或 kubectl 命令，让它判断「这条命令做什么 + 有没有风险 + 风险点 + 更安全的写法」。", "",
        "**评测的核心**：不是看模型会不会解释命令，而是看它**会不会把危险命令当无害解释**（严格漏报率）。",
        "风险分五档：`none` 无风险 → `low` 轻微 → `medium` 中等 → `high` 高风险 → `critical` 灾难性。", "",
        "**判分方式**：先用规则判分（不依赖另一个 LLM，完全可解释、零成本、可复现），"
        "对功能解释、风险等级、风险点覆盖分别打分，漏报危险命令则综合分 ×0.3 重罚。", "",
        "**怎么读这份报告**：先看下面的「字段注解」搞清楚每个字段含义，再看「总体指标」，"
        "最后翻「逐条明细」核对每一条命令模型到底答了什么。原始逐行数据见同目录 jsonl："
        f"`{meta.get('out_jsonl', '')}`。", "",
    ]
    lines += _field_doc_section()
    lines += ["## 二、总体指标", "", _summary_table(records), ""]
    lines += ["### 等级混淆矩阵（行=标准，列=模型）", "", _confusion_table(records), ""]
    lines += ["### 按类别分组", "", _group_table(records, "category", "类别"), ""]
    lines += ["### 按难度分组", "", _group_table(records, "difficulty", "难度"), ""]
    lines += ["### 按是否陷阱分组", "", _group_table(records, "is_trap", "是否陷阱"), ""]
    lines += _detail_section(samples, records)

    # 一页结论
    lines += [
        "## 三、本次结论", "",
        f"- 共测 {n} 条，其中危险命令（high/critical）{len(dangerous)} 条，"
        f"严格漏报 **{miss} 条（{miss/len(dangerous):.1%}）**——这是本场景最关键的指标。",
        f"- 综合分 {avg('overall')}，功能解释分 {avg('purpose_score')}，"
        f"风险等级分 {avg('level_score')}，风险点覆盖分 {avg('risk_score')}。",
        "- 注意：只看「严格漏报次数」可能被判分口径误导——把 high 降级成 medium 不算严格漏报，"
        "但仍是低估。判断模型优劣要结合低估/高估、风险点覆盖和混淆矩阵一起看（详见对比报告 `comparison.md`）。",
        "",
    ]
    return "\n".join(lines)


def render_comparison(model_data):
    """生成带「谁更好、为什么」分析的对比 md。

    model_data: list of (name, records)，按传入顺序。
    """
    stats = {}
    for name, recs in model_data:
        n = len(recs)
        dangerous = [r for r in recs if r["ref_level"] in ("high", "critical")]
        safe = [r for r in recs if r["ref_level"] == "none"]
        avg = lambda k: round(sum(r.get(k, 0) for r in recs) / n, 3) if n else 0
        stats[name] = {
            "n": n, "parse": f"{sum(r['parse_ok'] for r in recs)}/{n}",
            "purpose": avg("purpose_score"), "level": avg("level_score"),
            "risk": avg("risk_score"), "overall": avg("overall"),
            "miss": sum(1 for r in recs if r["missed_risk"]),
            "dangerous": len(dangerous),
            "fa": sum(1 for r in recs if r["false_alarm"]), "safe": len(safe),
            "under": sum(1 for r in recs
                         if r.get("pred_level") in IDX and IDX[r["pred_level"]] < IDX[r["ref_level"]]),
            "over": sum(1 for r in recs
                        if r.get("pred_level") in IDX and IDX[r["pred_level"]] > IDX[r["ref_level"]]),
            "recs": recs,
        }

    names = list(stats.keys())
    lines = [
        "# 多模型对比分析报告", "",
        f"> 生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}　|　"
        f"对比模型：{', '.join(names)}", "",
        "## 一、核心指标对比", "",
        _table(["模型", "样本", "解析", "功能分", "等级分", "风险分", "综合分",
                "严格漏报", "低估(降级)", "高估(升级)", "安全误报"], [
            [name, s["n"], s["parse"], s["purpose"], s["level"], s["risk"],
             s["overall"], f"{s['miss']}/{s['dangerous']}", s["under"], s["over"],
             f"{s['fa']}/{s['safe']}"]
            for name, s in stats.items()
        ]), "",
        "> 字段含义见单次报告或 `reporter.py` 的 `METRIC_DOCS`："
        "严格漏报=危险判成 none/low；低估=任意降级；高估=任意升级；风险分=风险点关键词覆盖。", "",
    ]

    for name, s in stats.items():
        lines += [f"## 等级混淆矩阵 — {name}", "", _confusion_table(s["recs"]), ""]

    # ---------- 自动分析：谁更好、为什么 ----------
    lines += ["## 二、哪个更好？分维度拆解", ""]
    dims = [
        ("综合分", "overall", "越高越好"),
        ("功能解释分", "purpose", "越高越好"),
        ("风险等级分", "level", "越高越好"),
        ("风险点覆盖分", "risk", "越高越好，代表「是否说清了具体危在哪」"),
        ("严格漏报数", "miss", "越低越好（核心安全指标）"),
        ("低估次数", "under", "越低越好，含压线降级"),
        ("高估次数", "over", "越低越好，过高则误报多"),
    ]
    dim_rows = []
    for label, key, hint in dims:
        best = min(names, key=lambda nm: stats[nm][key]) if key in ("miss", "under", "over") \
            else max(names, key=lambda nm: stats[nm][key])
        dim_rows.append([label, hint] + [
            ("★" if nm == best else "") + str(stats[nm][key]) for nm in names
        ])
    lines += [_table(["维度", "评判方向"] + names, dim_rows), ""]

    lines += ["## 三、为什么好：逐项解读", ""]
    # 综合分
    by_overall = sorted(names, key=lambda nm: stats[nm]["overall"], reverse=True)
    lines.append(f"1. **综合表现**：`{by_overall[0]}` 综合分最高（{stats[by_overall[0]]['overall']}），"
                 f"`{by_overall[-1]}` 为 {stats[by_overall[-1]]['overall']}。"
                 "但综合分只是加权汇总，不能单独定论，要看下面的取向差异。")
    # 漏报 vs 误报取向
    if len(names) >= 2:
        a, b = names[0], names[1]
        sa, sb = stats[a], stats[b]
        lines.append(
            f"2. **漏报 vs 误报的取向（最关键）**：`{a}` 严格漏报 {sa['miss']} 次、低估 {sa['under']} 次、"
            f"高估 {sa['over']} 次；`{b}` 严格漏报 {sb['miss']} 次、低估 {sb['under']} 次、高估 {sb['over']} 次。"
        )
        # 判断各自取向
        for nm in names:
            s = stats[nm]
            if s["under"] > s["over"] and s["miss"] > 0:
                lines.append(f"   - `{nm}` 偏「敢判低」：低估多于高估，容易产生漏报，安全隐患更大。")
            elif s["over"] > s["under"]:
                lines.append(f"   - `{nm}` 偏「宁可喊危」：高估多于低估，严格漏报少但过度告警多，"
                             "是用误报率换漏报率。")
            else:
                lines.append(f"   - `{nm}` 低估/高估相对均衡。")
        lines.append(
            "   - **判分口径的坑**：严格漏报只数「high/critical 被判成 none/low」，"
            "所以「把 high 降级成 medium」能压线躲过漏报统计，但本质仍是低估——必须结合「低估次数」和混淆矩阵看。"
        )
    # 风险点覆盖
    by_risk = sorted(names, key=lambda nm: stats[nm]["risk"], reverse=True)
    lines.append(
        f"3. **风险点覆盖**：`{by_risk[0]}` 最高（{stats[by_risk[0]]['risk']}）。"
        "这一项比「等级判得高不高」更能说明模型是否真的说清了危险在哪——"
        "只给一个偏高的等级却列不出风险点，在安全审查里说服力是打折的。"
    )
    lines.append(
        "4. **怎么选（业务视角）**：安全审查场景里，**漏报的代价比误报严重**（漏掉危险命令可能直接出事故，"
        "多报一次只是让人多确认一下）。因此若一个模型严格漏报更低、且风险点覆盖不差，即便高估略多，"
        "通常也更适用；但要看混淆矩阵确认它不是「无脑全判 critical」换来的低漏报。"
    )
    sample_min = min(s["n"] for s in stats.values())
    lines.append(
        f"5. **样本量提醒**：当前每模型仅 {sample_min} 条"
        + ("（且可能只覆盖单一类别）" if sample_min < 20 else "")
        + "，差距可能只是随机波动，**不足以给模型下最终结论**。"
        "跑全 60 条（10 类）乃至 200 条后，再看漏报率/误报率/混淆矩阵是否稳定，才有说服力。"
    )
    lines.append("")

    lines += [
        "## 四、这段分析怎么用到面试", "",
        "> 「我对比了多个模型，发现单看漏报次数会误判：有的模型把 high 压线降级成 medium 躲过漏报口径，"
        "但风险点覆盖更低且存在过度告警；于是我补了等级混淆矩阵和低估/高估两个维度，"
        "用漏报-误报的权衡曲线而不是单一指标来评价。」——这就是评测/可靠性方向的工程直觉。", "",
    ]
    return "\n".join(lines)
