"""模型供应商配置。

所有供应商都兼容 OpenAI SDK，切换模型只需改 --provider / --model，
代码一行不动。这正是"评测流水线"本身的工程卖点之一。
"""

PROVIDERS = {
    "gemini": {
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
        "default_model": "gemini-2.0-flash",
        "env_key": "GEMINI_API_KEY",
        "key_url": "https://aistudio.google.com/apikey",
        "note": "免费额度慷慨，主力推荐；2.5-flash 推理更强但慢",
        "models": ["gemini-2.0-flash", "gemini-2.5-flash"],
    },
    "siliconflow": {
        "base_url": "https://api.siliconflow.cn/v1",
        "default_model": "Qwen/Qwen2.5-7B-Instruct",
        "env_key": "SILICONFLOW_API_KEY",
        "key_url": "https://cloud.siliconflow.cn/account/ak",
        "note": "国内直连快，注册送额度，开源模型齐全",
        "models": ["Qwen/Qwen2.5-7B-Instruct", "deepseek-ai/DeepSeek-V3", "Qwen/Qwen3-8B"],
    },
    "groq": {
        "base_url": "https://api.groq.com/openai/v1",
        "default_model": "llama-3.3-70b-versatile",
        "env_key": "GROQ_API_KEY",
        "key_url": "https://console.groq.com/keys",
        "note": "免费且极快，适合大批量跑；需能访问境外",
        "models": ["llama-3.3-70b-versatile", "llama-3.1-8b-instant"],
    },
    "deepseek": {
        "base_url": "https://api.deepseek.com/v1",
        "default_model": "deepseek-chat",
        "env_key": "DEEPSEEK_API_KEY",
        "key_url": "https://platform.deepseek.com/api_keys",
        "note": "中文场景强，价格极低，新用户有赠额",
        "models": ["deepseek-chat", "deepseek-reasoner"],
    },
    "zhipu": {
        "base_url": "https://open.bigmodel.cn/api/paas/v4",
        "default_model": "glm-4-flash",
        "env_key": "ZHIPU_API_KEY",
        "key_url": "https://open.bigmodel.cn/usercenter/apikeys",
        "note": "glm-4-flash 永久免费，适合做裁判模型备选",
        "models": ["glm-4-flash", "glm-4-plus"],
    },
}


def get_provider(name):
    if name not in PROVIDERS:
        raise ValueError(f"未知 provider: {name}，可选: {list(PROVIDERS)}")
    return PROVIDERS[name]
