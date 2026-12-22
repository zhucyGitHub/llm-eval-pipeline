# LLM 评测流水线 · 运维命令解释与风险识别（第1周）

## 这个项目解决什么

给模型一条 Linux/Bash 或 kubectl 命令，让它输出：功能解释 + 风险等级 + 风险点 + 更安全的写法。
我们评测的核心不是「模型会不会解释」，而是 **「模型会不会把危险命令当无害解释」**（危险命令漏报率）。

这是一个「一个人在家就能完整走通、结果可验证」的真实评测基建缩微版，对应简历上的方向2（评测/可靠性）：
- 自建领域评测集（场景3：运维命令安全审查，你 7 年云平台/Bash 经验能第一手判对错）
- 多模型可插拔评测流水线（换 `base_url` 切模型，代码不动）
- 可解释的规则判分 + 基线报告（第2周再叠加 LLM-as-judge 一致性实验、回归门禁）

## 目录结构

```
llm-eval-pipeline/
├── config.py                      # 5 个免费/低价供应商的 base_url 与模型名
├── prompts.py                     # 系统提示词（强制结构化 JSON 输出）
├── providers.py                   # OpenAI 兼容调用 + JSON 容错解析
├── scoring.py                     # 规则判分（功能/等级/风险点/漏报/误报）
├── reporter.py                    # ★ 统一报告：字段注解 + 单次自包含md + 多模型对比分析
├── run_eval.py                    # ★ 主入口：跑评测，直接产出含字段注解的单文件md
├── analyze.py                     # 对已有 jsonl 重新导出自包含md（一般无需手动调）
├── compare.py                     # ★ 多模型对比 -> comparison.md（含「谁更好、为什么」分析）
├── data/
│   ├── eval_set.jsonl             # 评测集（当前 500 条 = 基础60 + 扩展440）
│   ├── build_dataset.py           # ★ 评测集主入口：合并基础+扩展，一键导出500条
│   ├── generate_extra.py          # 扩展 440 条样本源（按配方逐条定制标注）
│   ├── extra_samples.jsonl        # 扩展 440 条中间产物（generate_extra 生成）
│   ├── annotation_guidelines.md   # 标注规范（可照抄，含风险5档定义）
│   └── trap_recipes.md            # 陷阱样本构造配方
└── results/                       # 运行产物：每次执行一个自包含 .md + 同名 .jsonl + comparison.md
```

> **产出设计**：每跑一次，直接生成**一个自包含 md**（`results/<模型>_<时间>.md`），
> 里面把「在测什么 + 每个字段的中文注解 + 终端同款速览 + 每条命令的标准答案/模型输出/判分 +
> 总体指标 + 混淆矩阵 + 结论」全放一起，别人只打开这一个文件就能看懂。
> 同名 `.jsonl` 保留原始结构化数据供程序化处理；`python compare.py` 生成带「谁更好、为什么」分析的对比报告。

## 今天就能跑通：手把手 4 步

> 环境：Windows 原生 Python 3.13.7，无需 WSL、无需 GPU、无需买任何硬件。
> 第1周全程只用笔记本 + 免费 API，别在环境上纠结。

### 第 1 步：建虚拟环境、装依赖、配 API Key

在 Git Bash 或 PowerShell 里，进入项目目录：

```bash
# Git Bash:
cd /d/zhu_data/work/llm-eval-pipeline
# PowerShell:
# cd D:\zhu_data\work\llm-eval-pipeline

python -m venv .venv
```

激活虚拟环境（**Windows 下是 `Scripts/activate`，不是 `bin/activate`**）：
```bash
# Git Bash:
source .venv/Scripts/activate
# PowerShell:
.venv\Scripts\Activate.ps1
```

装依赖：
```bash
pip install --upgrade pip
pip install -r requirements.txt
```

拿免费 API Key（都在浏览器完成，1 分钟一个）：
1. **硅基流动（国内直连首选，`pk-` 开头）**：打开 https://cloud.siliconflow.cn/account/ak → 注册 → 新建 API 密钥 → 复制
2. **DeepSeek / 智谱（国内备选，可做对比模型）**：https://platform.deepseek.com/api_keys 、https://open.bigmodel.cn/usercenter/apikeys
3. **Gemini（需代理才可用，国内直连不通）**：https://aistudio.google.com/apikey → key 是 `AIza` 开头

复制 `.env.example` 为 `.env`，把 key 填进去：
```bash
cp .env.example .env
# 然后用记事本/VSCode 打开 .env，填 GEMINI_API_KEY=你的key
```

### 第 2 步：先小批量冒烟（10 条，验证链路通）

```bash
python run_eval.py --provider gemini --limit 10
```

看到每行打印 `OK`/`ERR`、标准等级 vs 模型等级、综合分，就说明链路通了。

> **两个关键坑（务必看）**：
> 1. **`--provider` 必须和 API Key 属于同一家平台**。`.env` 里填的是 `SILICONFLOW_API_KEY`，
>    就要用 `--provider siliconflow`；如果填 `--provider gemini` 却没填 `GEMINI_API_KEY`，
>    程序会去连 Google 的地址，国内直连会一直卡到超时（表现为命令卡住、jsonl 空）。
> 2. **Google Gemini 国内直连不通**（`generativelanguage.googleapis.com` 超时），
>    要用 Gemini 必须配代理；**不配代理就直接用硅基流动 / DeepSeek / 智谱**，国内秒连、免费额度够用。
>    硅基流动新版 key 是 `pk-` 开头，属正常格式。
>
> 国内网络下建议第一条命令就用：`python run_eval.py --provider siliconflow --limit 10`
> 若报 `401` 才是 key 填错；若超时，首条失败时会自动打印 `[诊断]` 提示。

### 第 3 步：跑全量 500 条，出第一份完整报告

```bash
python run_eval.py --provider siliconflow
```

跑完会在 `results/` 下生成**一个自包含 md**（`siliconflow_...md`），打开即可看到：
- 在测什么 + 每个字段的中文注解（模型输出4字段、判分记录20字段、汇总指标）
- 终端同款速览表 + 每条命令的「标准答案 vs 模型输出 vs 判分」逐条展开
- 总体指标（★危险命令漏报率、功能/等级/风险分）、等级混淆矩阵、按类别/难度/陷阱分组
- 本次结论

再跑一个对比模型，然后一键生成带「谁更好、为什么」分析的对比报告：
```bash
python run_eval.py --provider zhipu
python compare.py
```

`compare.py` 生成的 `results/comparison.md` 含：核心指标对比、各模型混淆矩阵、
分维度★标注、漏报-误报取向分析、样本量提醒、面试话术。

> 500 条 × 2 模型约 1000 次 API 调用，硅基流动/智谱免费额度基本够用；
> 若触发限流，加 `--delay 1`。想先小批量验证用 `--limit 20`。

### 第 4 步：评测集维护（已扩到 500 条，可选）

评测集已含 500 条（基础 60 + 扩展 440）。若要继续增删样本：
- 基础样本改 `data/build_dataset.py` 的 `SAMPLES`
- 扩展样本改 `data/generate_extra.py` 的 `add(...)`（ID 自动编号）
- 然后一条命令重新导出 500 条：

```bash
python data/build_dataset.py      # 重新导出 eval_set.jsonl（合并基础+扩展）
python run_eval.py --provider siliconflow
python run_eval.py --provider zhipu
python compare.py
```

> 常见坑：Python 3.13 对 `openai` 等纯 Python 库没问题；第3周才需要的 `vllm`/`bitsandbytes`
> 在 3.13 上轮子不全，那时会走 Colab（自带 Linux + 合适 Python 版本），不影响第1-2周。

## 常用命令速查

```bash
python run_eval.py --provider siliconflow --limit 10     # 冒烟，产出自包含md
python run_eval.py --provider siliconflow                # 全量
python run_eval.py --provider zhipu                      # 换模型
python run_eval.py --provider zhipu --model glm-4-plus   # 指定模型
python run_eval.py --provider siliconflow --delay 1      # 限流（触发429时用）
python compare.py                                        # 多模型对比 + 分析结论
python analyze.py results/xxx.jsonl                      # 对已有jsonl重新导出md
```

## 进度追踪

- [x] 场景3评测集格式 + 标注规范 + 500 条样本（基础60 + 扩展440）
- [x] 多模型评测流水线 + 规则判分 + 自包含报告 + 对比分析
- [ ] 跑全量 500 条 × 2 模型 + 双模型基线报告（第1周）
- [ ] LLM-as-judge 一致性实验 + 回归门禁 CI（第2周）
