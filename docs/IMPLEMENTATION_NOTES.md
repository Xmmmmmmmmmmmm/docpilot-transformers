# 历史实现与实验说明

当前入口与交付步骤以根目录README为准。以下保留开发过程与细节。

# DocPilot：Transformers 中文技术文档助手

实际完成进度见 [docs/PROGRESS.md](PROGRESS.md)。证据审核入口：http://127.0.0.1:8765/review 。
开发集已补齐助手辅助标注与失败分析，见 [docs/DEVELOPMENT_ANALYSIS.md](DEVELOPMENT_ANALYSIS.md)。

当前阶段：**S3：关键词检索 + 本地多语言向量检索 + RRF 融合**。
英文改写复选框保留。尚未实现多轮 Agent、自动代码验证或第二个文档版本。
2026-11-30语料已扩充为30篇指南+3份API来源，293片段、386向量窗口。迁移与前后对照见 [扩充记录](CORPUS_EXPANSION.md)。
没有配置 API 时，只展示真实原文，不模拟中文生成效果。

## 快速开始（PowerShell，Python 3.11+）

关键词基础版只使用 Python 标准库。向量版使用下文的独立 `.venv`，不要求 PyTorch、GPU、Node 或 Docker。

```powershell
Set-Location '<project-directory>'
python -m docpilot sync
python -m docpilot build
python -m docpilot ask '批量处理不同长度的文本时，如何填充和截断？'
python -m docpilot serve
```

在浏览器打开 http://127.0.0.1:8765 。停止服务使用 Ctrl+C。
首次 sync 下载十篇英文官方文档；后续检索不需要联网。扩充版本请使用stage-expansion/expand-corpus，禁止用基础sync静默覆盖扩充语料。

## 千问 / OpenAI 兼容 API

```powershell
Copy-Item .env.example .env
notepad .env
```

本机已配置 `DASHSCOPE_API_KEY` 环境变量，项目可以直接复用它：

```dotenv
DOCPILOT_API_KEY=
DOCPILOT_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
DOCPILOT_MODEL=qwen3.8-flash
```

密钥不必写进 `.env`。密钥读取顺序为：项目专用 `DOCPILOT_API_KEY`（进程环境优先，其次 `.env`）→ `DASHSCOPE_API_KEY`（进程环境优先，其次 `.env`）。
`OPENAI_API_KEY` 不自动作为回退，避免误用其他服务商密钥。
其他配置为非空进程环境变量优先，其次 `.env`。
新设置的 Windows 用户环境变量需要重新打开终端/应用，已有进程不会自动继承。

```powershell
python -m docpilot doctor
```

该命令只显示密钥是否配置、地址和模型，不显示密钥，也不发起收费调用。
Base URL 填平台控制台所示的 OpenAI Chat Completions 兼容地址，**不含 `/chat/completions`**。
模型填 API model ID，例如平台文档实际给出的 `qwen3.8-flash`；不要根据展示名猜测。
本程序不验证是否使用免费额度，也不自动切换到其他计费通道。
若是阿里云百炼，Key、地域、计费产品和 Base URL 必须匹配；若是第三方平台，应使用其自身地址。

官方接口说明：https://help.aliyun.com/zh/model-studio/compatibility-of-openai-with-dashscope

```powershell
python -m docpilot ask '如何填充和截断文本？' --generate
```

或在网页勾选“调用模型生成中文回答”。只在主动选择生成时调用 API。
模型输出来源 ID 会校验；这不等于自动验证每项结论都被引用支持。
API 未配置、额度用尽或模型输出无效时，显示明确错误或保留原文，不伪造答案。
2026-11-26 已通过实际 `qwen-max` 文档问答验证：生成成功，引用 ID 校验通过。一次运行报告 2,209 Tokens；这不是每次请求的固定消耗，也不证明使用了免费额度。
这里只完成接口与最小问答验收，没有完整答案质量评测。

同日按用户要求将默认模型改为 `qwen3.8-flash`；用户确认有效额度及用完即停后，已做一次小规模改写与回答验证，详见 `docs/S2_QUERY_REWRITE.md`。
免费额度是按具体模型、地域和有效期计算的；在电脑端百炼控制台确认该模型额度，并开启“免费额度用完即停”。
切换本地 model 参数不会自动开启平台保护。账户欠费也可能阻止有免费额度的模型调用。
程序不自动回退到其他模型。未确认前可以保持网页生成选项不勾选，只运行本地检索。
规则：https://help.aliyun.com/zh/model-studio/new-free-quota

## 文档与版本

- 版本：Transformers **v4.57.1**，选择它作为固定教学快照，不表示它是最新版本。
- 不可变提交：`8cb5963cc22174954e7dca2c0a3320b7dc2f4edc`。
- 来源：官方 `huggingface/transformers` 仓库 `docs/source/en/`。
- `data/manifest.json` 保存文件 SHA256、来源、下载时间。
- `data/index.json` 保存片段版本、提交、标题、文件路径、起止行和原文。
- `data/UPSTREAM_LICENSE` 保存来源许可证。
- API autodoc 未展开，本项目知识库不覆盖完整 API 文档。
- 超长代码块保持完整并标记 oversized；不宣称所有片段都满足固定 token 大小。

## 当前检索方法及限制

BM25 + 小型中文到英文术语表。它是透明、低成本的对照基线，**不是通用跨语言语义检索**。
纯中文且不在术语表的问题可能没有结果；请加入英文 API 词重试。
`--no-expand` 可关闭术语表用于对照。`--rewrite` 可启用千问查询改写。`--backend vector` 可以直接用原始中文做本地语义检索，不需要先调用千问。
BM25 分数不表示置信度；无匹配不表示原始文档没有答案。

## S2：英文查询改写与缓存

```powershell
# 可能调用一次改写模型；再加 --generate 则最多另调用一次回答模型。
python -m docpilot ask '句子有长有短，怎样拼成同一个批次送进模型？' --rewrite
# 只使用已有缓存，不联网；中文未命中缓存时回退术语表。
python -m docpilot ask '句子有长有短，怎样拼成同一个批次送进模型？' --rewrite --cache-only
# 三组检索对照，永不调用模型；未缓存题目明确统计为 cache miss。
python -m docpilot eval --cases evaluation/dev_v2.jsonl
```

网页新增“用模型改写英文检索词”，默认关闭，与生成回答开关相互独立。
模型/地址/文档版本/问题/提示词版本组成缓存键，七天有效，缓存命中不再次计入历史 Token。
保留原始问题中的 API 标识符；改写只用于检索，生成仍回答原始问题。
解析失败或接口失败时不保存无效改写，回退术语检索；不自动重试或换模型。
`runs/` 记录改写状态、英文查询、实际调用次数、分阶段用量及总用量。

## S3：本地多语言向量检索

本机已建立独立 `.venv`。使用下面的解释器启动，才能使用向量功能：

```powershell
.\.venv\Scripts\python.exe -m docpilot serve
```

网页的检索方式可选择“关键词／多语言向量／融合”。**改写复选框保留，默认不勾选**。
向量模式可直接处理中文问题；不勾生成与改写时不消耗任何千问额度。
已有旧服务需 Ctrl+C 后用上述命令重启，否则旧进程不会加载新的后端代码。

```powershell
# 首次在其他电脑安装/下载；本机已安装，无需重复。
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-vector.txt
.\.venv\Scripts\python.exe -m docpilot prepare-model
.\.venv\Scripts\python.exe -m docpilot build-vectors

# 本地中文向量查询，不联网、不调用千问。
.\.venv\Scripts\python.exe -m docpilot ask '句子有长有短，怎样拼成同一个批次送进模型？' --backend vector
# 按排名融合，不相加两种量纲不同的原始分数。
.\.venv\Scripts\python.exe -m docpilot ask 'padding 和 truncation 怎么用？' --backend hybrid
# 相同开发题的五种对照，全部不调用模型 API。
.\.venv\Scripts\python.exe -m docpilot eval --cases evaluation/dev_v2.jsonl --vector
```

- Embedding：官方 `intfloat/multilingual-e5-small`，固定模型提交，384 维，MIT。
- 使用官方 ONNX 导出、ONNX Runtime CPU、Hugging Face Tokenizers；没有训练自己的模型。
- 首次下载约 470 MB 权重与 tokenizer，后续查询仅访问本机文件；不自动联网下载。
- query/passage 前缀按模型要求使用；掩码平均池化、L2 归一化、余弦排序。
- 每个窗口最多 512 token，64 token 重叠，每个窗口重新加 passage 前缀；按父片段最大相似度聚合去重。
- 当前293个片段、386个窗口，使用 NumPy 精确搜索，无需额外数据库。规模扩大后再考虑 ANN 索引。
- 模型权重、文档索引、向量文件记录 SHA256；文档内容、模型或预处理变化需要重新 build-vectors。
- 向量结果不代表原文一定有答案，余弦分数不表示概率；无答案处理仍需人工评测。

模型说明：https://huggingface.co/intfloat/multilingual-e5-small

## 模型网络连接与代理

Python可能自动读取Windows系统代理。若本地检索成功、生成时超时，请先区分模型连接问题与文档索引问题。
在项目自己的`.env`中设置`DOCPILOT_PROXY_MODE=direct`可让模型请求直连；`system`遵循系统/环境代理。
不修改Windows代理，不关闭TLS证书验证，也不会自动在两种线路之间重试。更改后重启本地服务。
`python -m docpilot doctor`显示当前模式，不显示密钥。

网络失败会保留来源并返回`generation_failed`与可定位的错误类型。
未预期的服务错误使用错误编号，对应`runs/errors/<编号>.json`；仅记录异常类型和栈位置，不写密钥、异常原文或局部变量。
本次排查与真实调用结果见 [网络故障记录](NETWORK_FIX_20261130.md)。

## 可选英文词覆盖排序

网页检索方式增加“融合检索＋英文词覆盖排序（实验）”。它从BM25与向量各20条候选融合去重，按原问题英文词在片段正文中的精确覆盖数重排；相同覆盖数保留RRF次序。
仅用用户原问题，不把模型改写新增的词作为排序依据；没有可用英文词时保留原融合顺序。这一步无需模型API。

```powershell
.\.venv\Scripts\python.exe -m docpilot ask 'do_sample、temperature 和 top_p 分别怎样影响生成结果？' --backend hybrid_terms
.\.venv\Scripts\python.exe -m docpilot compare-ranking
```

在扩充后同一语料和17道已审核正向开发题上，至少一条证据命中@5由RRF的11/17变为12/17；不是答案正确率或独立测试成绩。
该规则也可能提升只提到参数的示例，不能判断支持关系，保留为可选模式。逐题结果和未采用的对照见 [排序实验](RANKING_EXPERIMENT.md)。

## 中文生成术语增强检索

网页新增“中文术语增强融合检索”（hybrid_bilingual）。在原融合及英文词覆盖排序基础上，关键词侧增加6个声明式中英词项：解码、提示词、原始输入、新生成、回复、输入长度。
向量查询仍用原问题，不调用翻译API；Serving不读取题集、答案标签或指定文档路径。旧检索模式及原默认值保留。

```powershell
# 只检索，不调用千问。
.\.venv\Scripts\python.exe -m docpilot ask '怎样只解码模型新生成的回复，不输出前面的提示词？' --backend hybrid_bilingual --cache-only
# 本地重算三种方案、17题回归和同主题开发探针。
.\.venv\Scripts\python.exe -m docpilot compare-bilingual
```

目标动态切片片段进入前五；一次同模型/提示版本的真实生成正确给出输入宽度切片和decoder-only限制，经助手辅助审核通过。
原17题仍12/17，但没有触发新增词项，不能据此宣称泛化提升。同主题开发探针1/8→5/8也不是独立测试正确率。
新模式尚未完成全部9题生成验收，原基线6/9保留。见 [术语增强对照](BILINGUAL_RETRIEVAL.md)。

## 人工证据审核（本轮新增）

访问 `/review`，逐题读取完整原文、填写答案要点和最小证据行号，保存草稿或审核通过。
仅批准的题计入证据评分；当前20题已做助手辅助标注，来源在reviewer/notes中明确记录，不代表独立人工评测。
支持多个来源、行号校验、语料和题集 hash 身份校验。所有操作均本地完成，不调用模型。
详见 [操作说明](EVIDENCE_REVIEW.md)。

```powershell
.\.venv\Scripts\python.exe -m docpilot prepare-review
.\.venv\Scripts\python.exe -m docpilot score-evidence
.\.venv\Scripts\python.exe -m docpilot analyze-dev
```

## 回答质量验收与逐条引用

新回答使用`grounded-claims-v2`：最多6条要点，每条独立引用，另列适用范围与证据缺口。
结构校验拒绝虚构ID、无引用结论和无说明拒答；只保留规定字段，模型输出不能覆盖运行编号、调用计数或用量。
这些校验不判断结论是否被原文支持，语义审核独立记录。

网页每条引用可以跳转到对应证据。结果提供`/?run=<运行编号>`链接，读取已有运行不调用模型；旧格式结果仍可查看。

```powershell
# 默认只显示验收计划，API调用为0。
.\.venv\Scripts\python.exe -m docpilot accept-answers
# 明确执行最多3次尝试，每题1次，关闭改写、不自动重试。
.\.venv\Scripts\python.exe -m docpilot accept-answers --cases padding user-03 refuse-private --generate --max-calls 3
# 从已批准的审核重算报告，不调用API。
.\.venv\Scripts\python.exe -m docpilot score-answers
```

9题开发验收要求在`evaluation/answer_cases.jsonl`；审核在`evaluation/answer_reviews.json`，绑定题集hash、运行文件hash和证据行范围。
基线9题已全部实际运行并完成助手辅助审核：3题完整有据回答、2题正确拒答、1题安全部分回答、3题未通过。
按预定要求接受6/9包含拒答及部分回答，不能当作完整回答正确率。见 [首轮验收总结](ACCEPTANCE_SUMMARY.md)。
这是开发诊断，不能报告为独立测试正确率，也不能从两组不同分母推断准确率提升。
逐题结果见 [回答质量报告](ANSWER_QUALITY_REPORT.md)，操作与局限见 [验收说明](ANSWER_ACCEPTANCE.md)。

## API上下文补读实验

`--read-context`可从已经命中的API区域补读开头定义。最多增加2条完整片段、合计5000字符，保留原前五条顺序；只读已导入且hash一致的原文，不自动下载或执行源码。
这是固定的本地步骤，不是自主Agent。补读自身不调用模型，但新增上下文可能增加生成输入用量。

```powershell
# 只检索和补读，不调用API。
.\.venv\Scripts\python.exe -m docpilot ask 'do_sample、temperature 和 top_p 分别怎样影响生成结果？' --backend hybrid_terms --read-context --cache-only
# 重算已冻结对照，不调用API。
.\.venv\Scripts\python.exe -m docpilot compare-context
```

同模型同提示同原五条证据的3题对照中，任务通过数仍为2/3。采样题新增并引用了组合条件，但首句仍有歧义，保留未通过。
因此该步骤只作为CLI/HTTP显式实验选项，不默认开启，也未增加日常网页开关。详见 [上下文对照记录](CONTEXT_EXPERIMENT.md)。

## 验证

```powershell
python -m unittest discover -s tests -v
python -m docpilot eval
python -m docpilot eval --cases evaluation/dev_v2.jsonl
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

`evaluation/dev.jsonl` 是作者编写的开发样例。当前指标仅为目标文件 hit@5，**不能当作答案正确率或留出测试成绩**。
`evaluation/dev_v2.jsonl` 增加到 20 道开发题：18 道文件定位题、2 道需人工检查的无答案题。文件级标签仍需继续细化为具体证据范围。
不得把根据这些题调节后的结果包装成泛化效果。
下一阶段人工标注真实证据片段、无答案题与跨章节题，再冻结独立测试集。

## 目录与阅读顺序

1. `docpilot/corpus.py`：数据下载、完整性检查、切分与来源。
2. `docpilot/retrieval.py`：BM25、中文术语扩展、版本过滤。
3. `docpilot/service.py`：证据组织、模型接口、引用 ID 校验、运行记录。
4. `docpilot/__main__.py`：CLI 和本地 HTTP 服务。
5. `web.html`：最小网页。
6. `tests/`：来源行号、版本隔离、引用、调用边界检查。
7. `docs/ROADMAP.md`：后续开发和学习验收。
8. `docpilot/rewrite.py`：改写、缓存与检索回退。
9. `docpilot/llm.py`：统一模型接口，单次请求不自动重试。
10. `docpilot/vector.py`：ONNX 推理、窗口编码、索引身份、余弦搜索与 RRF。
11. `docpilot/ranking.py`、`docpilot/ranking_experiment.py`：原问题英文词覆盖排序与同题组开发对照。
12. `docpilot/answering.py`、`docpilot/acceptance.py`、`docpilot/answer_review.py`：逐条引用、显式调用预算与审核聚合。
13. `docpilot/history.py`、`web.js`：本地历史回放与安全文本展示。
14. `docpilot/context.py`、`docpilot/context_experiment.py`：有界本地补读及同题对照；保留未改善结果。
15. `docpilot/bilingual.py`、`docpilot/bilingual_experiment.py`：声明式术语覆盖及离线对照，不使用题号/文件路由。

`runs/` 保存本地问题、片段、结果、耗时和实际 API usage；不保存密钥。
网页仅用于本机开发，默认绑定 127.0.0.1，没有多用户认证或生产部署承诺。

## 开源与贡献边界

本阶段应用代码独立实现，没有复制 Kotaemon、DeepSearcher 或 KamaClaude 的代码。
选择轻量实现是为了让第一阶段可读、可运行；后续按需要引入现成组件，避免搭建完整产品框架的学习成本。
思想参考及后续阅读：
- Kotaemon：问答与引用界面 https://github.com/Cinnamon/kotaemon
- DeepSearcher：有界补检索 https://github.com/zilliztech/deep-searcher
- KamaClaude：工具循环 https://github.com/youngyangyang04/KamaClaude

上游文档和示例保持原项目许可；再分发时保留 LICENSE 和适用声明。
不将模型、检索库、参考项目或官方文档算作个人原创。

## 最终版建议阅读顺序

1. corpus.py / retrieval.py / vector.py：来源、窗口、融合与术语。
2. service.py / answering.py / llm.py：本地问答、结构校验、外部模型传输。
3. agent.py / agent_tools.py：模型选择动作、工具白名单与预算。
4. durable_agent.py / durable_store.py / durable_demo.py：LangGraph集成、请求副作用日志及独立进程证明。
5. quality_eval.py / prospective.py：冻结协议、来源范围命中与显式语义审核。

原生Agent、持久化执行图和证据清单实验是不同入口；证据清单尚未证明质量优势，当前持久化入口复用原生工具策略。不要把三者描述成已融合的任意自主规划系统。
