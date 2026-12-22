"""多模型对比：把 results/*.jsonl 放一起，输出带「谁更好、为什么」分析的 comparison.md。

用法：
    python compare.py                                  # 对比 results 下所有结果文件
    python compare.py results/a.jsonl results/b.jsonl  # 指定文件

报告渲染逻辑统一在 reporter.py。
"""

import sys
from pathlib import Path

from analyze import load_records
from reporter import render_comparison

ROOT = Path(__file__).resolve().parent
RESULTS = ROOT / "results"


def main():
    if len(sys.argv) > 1:
        files = []
        for p in sys.argv[1:]:
            pp = Path(p)
            if pp.is_absolute():
                files.append(pp)
            elif pp.exists():
                files.append(pp)
            else:
                files.append(RESULTS / pp.name)
    else:
        files = sorted(
            (p for p in RESULTS.glob("*.jsonl") if not p.name.startswith("report_")),
            key=lambda p: p.stat().st_mtime,
        )
    if not files:
        print("[ERROR] results/ 下没有结果文件，先跑 python run_eval.py", file=sys.stderr)
        sys.exit(1)

    model_data = []
    for p in files:
        parts = p.stem.split("_")
        provider = parts[0] if parts else "unknown"
        model = "_".join(parts[1:-2]) if len(parts) >= 4 else (parts[1] if len(parts) > 1 else "unknown")
        # 还原 Qwen_Qwen2.5 -> Qwen/Qwen2.5（文件名把 "/" 替换成了 "_"）
        if model.startswith("Qwen_Qwen"):
            model = "Qwen/" + model[len("Qwen_"):]
        name = f"{provider} / {model}"
        model_data.append((name, load_records(p)))

    text = render_comparison(model_data)
    out = RESULTS / "comparison.md"
    out.write_text(text, encoding="utf-8")
    print(f"对比报告已生成: {out}")
    print("\n" + text)


if __name__ == "__main__":
    main()
