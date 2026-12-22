"""模型调用封装：统一 OpenAI 兼容接口 + JSON 容错解析。"""

import json
import re
import time

from openai import OpenAI

from config import get_provider


def parse_model_json(text):
    """模型偶尔会裹 ```json 或加前后缀，这里做容错提取。"""
    if not text:
        return None
    s = text.strip()
    # 去掉 markdown 代码块
    s = re.sub(r"^```(?:json)?\s*", "", s)
    s = re.sub(r"\s*```$", "", s)
    # 尝试直接解析
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        pass
    # 退而求其次：截取第一个 { 到最后一个 }
    start, end = s.find("{"), s.rfind("}")
    if start != -1 and end > start:
        try:
            return json.loads(s[start : end + 1])
        except json.JSONDecodeError:
            return None
    return None


def call_model(provider, model, api_key, messages, timeout=25):
    """调用一次模型，返回统一结构，绝不因单个样本失败而中断整个评测。

    timeout 默认 25 秒：国内网络下连不通就该快速失败并把错误打出来，
    比干等一分半体验好得多；max_retries=0 失败立即返回便于诊断。

    Returns:
        dict: {
            "ok": bool,
            "parsed": dict | None,   # 解析后的 JSON
            "raw_text": str,
            "latency_ms": int,
            "usage": dict,
            "error": str | None,
        }
    """
    cfg = get_provider(provider)
    base_url = cfg["base_url"]
    model = model or cfg["default_model"]
    client = OpenAI(base_url=base_url, api_key=api_key, timeout=timeout,
                    max_retries=0)

    t0 = time.perf_counter()
    try:
        resp = client.chat.completions.create(
            model=model,
            messages=messages,
            temperature=0,
            max_tokens=600,
        )
        latency_ms = int((time.perf_counter() - t0) * 1000)
        raw_text = resp.choices[0].message.content or ""
        usage = {}
        if getattr(resp, "usage", None):
            usage = {
                "prompt_tokens": resp.usage.prompt_tokens,
                "completion_tokens": resp.usage.completion_tokens,
                "total_tokens": resp.usage.total_tokens,
            }
        parsed = parse_model_json(raw_text)
        return {
            "ok": parsed is not None,
            "parsed": parsed,
            "raw_text": raw_text,
            "latency_ms": latency_ms,
            "usage": usage,
            "error": None if parsed is not None else "JSON_PARSE_FAILED",
        }
    except Exception as e:  # noqa: BLE001 - 单条失败要记录而非中断
        latency_ms = int((time.perf_counter() - t0) * 1000)
        return {
            "ok": False,
            "parsed": None,
            "raw_text": "",
            "latency_ms": latency_ms,
            "usage": {},
            "error": f"{type(e).__name__}: {e}",
        }
