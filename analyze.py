"""对已有结果 jsonl 重新生成自包含 md 报告（与 run_eval.py 产出格式一致）。

用法：
    python analyze.py                      # 自动取 results 下最新的 jsonl
    python analyze.py results/xxx.jsonl    # 指定文件

注意：run_eval.py 跑完已自动生成同名 .md，通常无需再手动调用本脚本；
本脚本用于「想基于已有 jsonl 重新导出报告」的场景（如改了字段注解/报告模板）。
报告渲染逻辑统一在 reporter.py，避免多处维护导致不一致。
"""

import json
import sys
from pathlib import Path

from reporter import render_single_report

ROOT = Path(__file__).resolve().parent
RESULTS = ROOT / "results"
DEFAULT_SET = ROOT / "data" / "eval_set.jsonl"


def load_records(path):
    recs = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                recs.append(json.loads(line))
    return recs


def load_samples(path):
    return [json.loads(l) for l in open(path, "r", encoding="utf-8") if l.strip()]


def main():
    if len(sys.argv) > 1:
        path = Path(sys.argv[1])
        if not path.is_absolute():
            path = RESULTS / path if (RESULTS / path).exists() else Path(path)
    else:
        files = sorted(RESULTS.glob("*.jsonl"), key=lambda p: p.stat().st_mtime)
        if not files:
            print("[ERROR] results/ 下没有结果文件，先跑 python run_eval.py", file=sys.stderr)
            sys.exit(1)
        path = files[-1]
    if not path.exists():
        print(f"[ERROR] 找不到 {path}", file=sys.stderr)
        sys.exit(1)

    records = load_records(path)
    samples = load_samples(DEFAULT_SET)
    # 从文件名还原 provider/model（如 siliconflow_Qwen_Qwen2.5-7B-Instruct_2026...）
    parts = path.stem.split("_")
    provider = parts[0] if parts else "unknown"
    model = "_".join(parts[1:-2]) if len(parts) >= 4 else (parts[1] if len(parts) > 1 else "unknown")
    if model.startswith("Qwen_Qwen"):
        model = "Qwen/" + model[len("Qwen_"):]

    text = render_single_report(
        meta={
            "provider": provider,
            "model": model,
            "dataset": DEFAULT_SET.name,
            "note": "",
            "out_jsonl": path.name,
        },
        samples=samples,
        records=records,
    )
    out = path.with_suffix(".md")
    out.write_text(text, encoding="utf-8")
    print(f"报告已生成: {out}")


if __name__ == "__main__":
    main()
