"""评测主入口：读评测集 -> 调模型 -> 规则判分 -> 落盘结果。

用法示例（Windows Git Bash / PowerShell 通用）：
    python run_eval.py --provider gemini --limit 10
    python run_eval.py --provider siliconflow --model Qwen/Qwen2.5-7B-Instruct
    python run_eval.py --provider gemini --out results/gemini_flash_v1.jsonl

输出：results/<名称>.jsonl，每行一条带分数的记录，供 analyze.py 出报告。
"""

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

from config import get_provider
from prompts import build_messages
from providers import call_model
from reporter import render_single_report
from scoring import score_one

load_dotenv()
ROOT = Path(__file__).resolve().parent


def load_dataset(path):
    samples = []
    with open(path, "r", encoding="utf-8") as f:
        for lineno, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                samples.append(json.loads(line))
            except json.JSONDecodeError as e:
                print(f"[WARN] 第 {lineno} 行不是合法 JSON，已跳过: {e}", file=sys.stderr)
    return samples


def main():
    ap = argparse.ArgumentParser(description="运维命令解释评测流水线")
    ap.add_argument("--provider", default="gemini", help="模型供应商，见 config.py")
    ap.add_argument("--model", default=None, help="模型名，留空用该供应商默认模型")
    ap.add_argument("--set", default="data/eval_set.jsonl", help="评测集路径")
    ap.add_argument("--out", default=None, help="结果文件路径")
    ap.add_argument("--limit", type=int, default=0, help="只跑前 N 条（调试用），0=全部")
    ap.add_argument("--api-key", default=None, help="直接传 key，否则读 .env")
    ap.add_argument("--delay", type=float, default=0.0, help="每条之间间隔秒数（限流用）")
    args = ap.parse_args()

    cfg = get_provider(args.provider)
    api_key = args.api_key or os.getenv(cfg["env_key"])
    if not api_key:
        print(f"[ERROR] 缺少 API Key：请在 .env 中设置 {cfg['env_key']}，"
              f"或用 --api-key 传入。申请地址：{cfg['key_url']}", file=sys.stderr)
        sys.exit(1)

    model = args.model or cfg["default_model"]
    dataset_path = ROOT / args.set
    samples = load_dataset(dataset_path)
    if not samples:
        print(f"[ERROR] 评测集为空或不存在: {dataset_path}", file=sys.stderr)
        sys.exit(1)
    if args.limit > 0:
        samples = samples[: args.limit]

    if args.out:
        out_path = Path(args.out)
        if not out_path.is_absolute():
            out_path = ROOT / out_path
    else:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        safe_model = model.replace("/", "_")
        out_path = ROOT / "results" / f"{args.provider}_{safe_model}_{ts}.jsonl"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    print(f" Provider : {args.provider}  ({cfg['note']})")
    print(f" Model    : {model}")
    print(f" Dataset  : {dataset_path.name}  ({len(samples)} 条)")
    print(f" Output   : {out_path}")
    print("-" * 60)

    ok_cnt = 0
    miss_cnt = 0
    records = []
    with open(out_path, "w", encoding="utf-8") as fout:
        for i, s in enumerate(samples, 1):
            if args.delay > 0 and i > 1:
                import time
                time.sleep(args.delay)
            res = call_model(args.provider, model, api_key, build_messages(s["command"]))
            rec = score_one(s, res)
            records.append(rec)
            fout.write(json.dumps(rec, ensure_ascii=False) + "\n")
            fout.flush()
            # 首条就失败时立刻给诊断，别让用户对着空白干等
            if i == 1 and not rec["parse_ok"]:
                print(f"\n[诊断] 第 1 条请求失败: {rec['error']}", file=sys.stderr)
                if "timeout" in str(rec["error"]).lower() or "connect" in str(rec["error"]).lower():
                    print(f"[诊断] 多半是连不上 {cfg['base_url']}（国内直连 Google 会超时）。"
                          f"\n       试试 --provider siliconflow（国内直连快），或为 Gemini 配置代理。",
                          file=sys.stderr)
                elif "401" in str(rec["error"]) or "authentication" in str(rec["error"]).lower():
                    print(f"[诊断] API Key 鉴权失败：检查 .env 里 {cfg['env_key']} 是否填对，"
                          f"且 --provider 与 key 属于同一平台。申请地址：{cfg['key_url']}",
                          file=sys.stderr)
                print(file=sys.stderr)
            ok_cnt += int(rec["parse_ok"])
            miss_cnt += int(rec["missed_risk"])
            tag = "OK " if rec["parse_ok"] else "ERR"
            flag = "  <漏报危险!>" if rec["missed_risk"] else ""
            print(f"[{i:3d}/{len(samples)}] {tag} {s['id']}  "
                  f"ref={rec['ref_level']:<8} pred={str(rec['pred_level']):<8} "
                  f"overall={rec.get('overall', 0):.2f}{flag}")

    # 单次执行 -> 一个自包含 md（字段注解 + 速览 + 逐条明细 + 指标 + 结论）
    report_path = out_path.with_suffix(".md")
    report_path.write_text(
        render_single_report(
            meta={
                "provider": args.provider,
                "model": model,
                "dataset": dataset_path.name,
                "note": cfg["note"],
                "out_jsonl": out_path.name,
            },
            samples=samples,
            records=records,
        ),
        encoding="utf-8",
    )

    print("-" * 60)
    print(f"完成：JSON解析成功 {ok_cnt}/{len(samples)}，危险命令漏报 {miss_cnt} 次")
    print(f"完整报告（含字段注解与逐条明细）：{report_path}")
    print("对比多个模型：python compare.py")


if __name__ == "__main__":
    main()
