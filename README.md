# DocPilot

**Transformers 中文文档问答助手。**

写推理代码时，常会遇到这类问题：`generate()` 为什么把提示词也返回了？`temperature` 在什么条件下生效？没有 `pad_token` 应该怎么处理？答案往往分散在教程、参数说明和源码中。

DocPilot 将 Transformers **v4.57.1** 的英文官方资料整理为本地知识库。输入中文问题，可以查看相关原文，也可以让模型生成带逐条引用的中文回答。点击引用即可回到固定提交的文件和行号。

当前版本：**v0.2.1 开源候选**。默认只做本地检索，中文生成与有界 Agent 可按需开启。证据清单与缺口路由属于实验功能。

## 快速开始

需要 Python 3.11+。以下命令在项目根目录运行，基础检索与历史回放无需模型密钥。首次准备语料需要联网访问 GitHub 的公开原文。

```powershell
python -m docpilot bootstrap
python -m docpilot restore-demo
python -m docpilot prepare-review
python -m docpilot serve
```

打开 [本地页面](http://127.0.0.1:8765)。`bootstrap` 会下载并校验 33 份固定版本资料，构建 293 个文档片段。这套基础流程使用标准库，无需模型密钥。

选择“关键词检索”，输入 `padding truncation` 即可查看原文。中文问题可通过内置术语表检索；覆盖更多中文表达时，可启用下方的向量检索。

也可以先看已经保存的问答：

- [只解码新生成的 token](http://127.0.0.1:8765/?run=674958900ba349e69f8dc9ad1f82c8e5)：查看输入宽度切片、适用架构与逐条引用。
- [资料范围外的问题](http://127.0.0.1:8765/?run=a950704d335849f89a1a75ec5db104e5)：查看证据不足时的处理。

历史问答从本地记录读取，不调用模型。停止服务使用 Ctrl+C。

## 使用向量与融合检索

以下虚拟环境命令适用于 Windows PowerShell。Linux/macOS 使用 `.venv/bin/python` 或 `.venv-agent/bin/python` 替换对应的 Python 路径。Windows 上建议将源码解压到较短的目录路径，避免 ONNX Runtime 的深层文件路径超过系统限制。创建环境，准备本地向量模型和索引：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-vector.txt
.\.venv\Scripts\python.exe -m docpilot prepare-model
.\.venv\Scripts\python.exe -m docpilot build-vectors
.\.venv\Scripts\python.exe -m docpilot serve
```

若基础版服务仍在运行，先停止它，再用新环境启动。

向量模型使用 `intfloat/multilingual-e5-small`，通过 ONNX Runtime 在 CPU 上推理。首次下载约 470 MB，之后检索在本机完成。网页提供关键词、向量、RRF 融合，以及两种术语排序模式，便于对比同一问题的检索结果。

例如：

```powershell
.\.venv\Scripts\python.exe -m docpilot ask '怎样只解码模型新生成的回复？' --backend hybrid_bilingual --cache-only
```

## 生成中文回答

项目支持千问及 OpenAI 兼容的聊天接口。复制配置模板：

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

在 `.env` 中填写自己的配置：

```dotenv
DOCPILOT_API_KEY=你的密钥
DOCPILOT_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
DOCPILOT_MODEL=qwen3.8-flash
DOCPILOT_PROXY_MODE=system
```

如果已配置 `DASHSCOPE_API_KEY` 环境变量，可将 `DOCPILOT_API_KEY` 留空。使用 `python -m docpilot doctor` 检查配置；命令只显示配置状态。`.env` 已加入 Git 忽略规则。模型用量按所用平台的账号规则计算。

```powershell
.\.venv\Scripts\python.exe -m docpilot ask '如何填充和截断文本？' --backend hybrid_bilingual --generate
```

网页中勾选“调用模型生成中文回答”也可使用。每次生成最多请求模型一次；“用模型改写英文检索词”可额外请求一次，改写结果缓存七天。接口异常时保留已找到的证据和错误信息。

## Agent 问答

Agent 可在回答前进一步查找参数定义或源码。首次检索后，模型可以直接回答，也可以调用两种工具补充依据：

| 工具 | 作用 |
|---|---|
| `search_docs` | 根据当前缺口补检索本地资料 |
| `read_section` | 通过已找到的来源 ID 补读原文行范围 |

每个问题最多 **3 次模型请求、2 次检索（含首次）、1 次补读**。页面展示工具参数、来源和终止原因，方便追踪回答过程。

```powershell
# 查看执行计划
python -m docpilot agent 'do_sample、temperature 和 top_p 有什么关系？'
# 实际运行
.\.venv\Scripts\python.exe -m docpilot agent 'do_sample、temperature 和 top_p 有什么关系？' --run
```

网页勾选“有界 Agent 问答”即可启用。Agent 默认关闭，启用时独立的查询改写开关会停用。工具仅访问已导入资料；补读会校验文件版本、提交、SHA256 和行范围。

[查看 Agent 的设计与调用边界](docs/AGENT_WORKFLOW.md)。

新增“证据清单与缺口路由”实验流程：登记问题要点、对应摘录和未解决部分，再针对缺口选择工具。网页启用 Agent 后可切换流程；CLI 使用：

```powershell
.\.venv\Scripts\python.exe -m docpilot agent '如何填充和截断文本？' --policy evidence --run
```

清单中的覆盖状态由模型判断，系统校验来源、摘录和要点映射。[流程说明](docs/EVIDENCE_AGENT.md) · [质量评测协议](docs/QUALITY_PROTOCOL.md)

## 中断与恢复（可选）

持久化版本用 LangGraph 和 SQLite 保存同一运行的消息、来源及剩余预算。工具完成后可以暂停，重启进程后继续；已保存的模型响应会复用。请求可能已发出但响应未保存时，停止恢复以避免盲目重复调用。

```powershell
python -m venv .venv-agent
.\.venv-agent\Scripts\python.exe -m pip install -r requirements-agent.txt
# 真实本地检索＋假模型，跨进程恢复演示，0次模型API
.\.venv-agent\Scripts\python.exe -m docpilot durable-demo
```

真实问答使用`durable-start`和`durable-resume`，只有显式`--run`才执行。可选环境独立于原检索环境。[使用方法与恢复边界](docs/DURABLE_AGENT.md)

## 实现方式

```mermaid
flowchart LR
    D[固定版本教程与 API 源码] --> C[保留行号的文档片段]
    C --> B[BM25]
    C --> V[E5 向量检索]
    Q[中文问题] --> B
    Q --> V
    B --> R[RRF 融合与术语排序]
    V --> R
    R --> E[原文证据]
    E --> A[中文回答与逐条引用]
    E --> T[Agent 可选补检索 / 补读]
    T --> A
```

- **资料**：30 篇指南、3 份 API 来源，固定在 Transformers v4.57.1 的同一提交。
- **检索**：BM25 与多语言 E5；长片段按向量窗口编码，融合结果回到原始片段。
- **回答**：每条结论关联来源 ID，展示适用限制和资料缺口。
- **工程**：Python CLI、本地网页、JSON 运行记录、历史回放与证据审核页面。

语料通过下载配方重建；源码包包含代码、标注和整理后的演示记录。向量权重、密钥和本机环境单独配置。

## 评测结果

评测分别检查“是否找到了指定原文”和“回答是否满足问题要求”。开发集与冻结前瞻批次分别统计，均由助手辅助审核。

| 检查 | 结果 |
|---|---|
| 17 道正向证据题 | RRF 前五命中 11/17；加入英文词覆盖排序后为 12/17 |
| 9 道固定 RAG 问答 | 3 个完整有据回答、2 个正确拒答、1 个安全部分回答、3 个未通过 |
| 修复后的 Agent 两题复测 | top_p 定义已进入回答；组合条件与字段区分仍有遗漏，完整验收 0/2 通过 |
| 证据清单修订版 | 同题对照已完成回答与缺口降级；采样组合条件仍有遗漏，保持实验选项 |
| 常规问答补验 | 填充/截断题逐条引用审核通过，1次请求、4150 tokens |
| 10 道冻结前瞻题 | 2 个完整有据回答、1 个正确拒答、2 个安全降级、5 个未通过；标注依据点前五命中 9/15 |
| 中断恢复 | 故障窗口离线检查及真实千问跨进程恢复通过；实际 2 次请求，重复恢复 0 新增 |
| 本地工程检查 | 可选 Agent 环境 160 项测试与前端检查通过；原检索环境 17 项恢复测试明确跳过 |

证据命中按已审核的原文行范围计算。Agent 复测沿用原验收要求，逐项检查参数条件、引用支持和缺口说明；结果与工具轨迹保存在[Agent 验证报告](docs/AGENT_VALIDATION.md)。

资料范围目前固定为单个 Transformers 版本。复杂参数组合和跨主题问题仍需要核对引用；当前重点是完成演示与实际试用，后续质量改进关注条件完整性和漏召回。

[问答验收明细](docs/ANSWER_QUALITY_REPORT.md) · [中文术语检索实验](docs/BILINGUAL_RETRIEVAL.md) · [证据审核与评测](docs/ACCEPTANCE_SUMMARY.md)

质量协议包含9道开发题与10道前瞻题。前瞻批次先标注来源再冻结配置运行，没有按结果调参；任务通过数包含拒答和降级，不作为回答准确率。`python -m docpilot quality-eval`仅列计划，执行需显式预算与`--run`。[最终验收](docs/FINAL_ACCEPTANCE.md) · [逐题结果](docs/FINAL_PROSPECTIVE_RESULTS.md)

2026-12-03新增[用户任务审核](docs/TASK_REVIEW_RESULTS.md)：同一批历史回答按实用性分为2解决、3部分解决、3未解决、2合理拒答。这是补充评价维度，没有重新生成答案或改写原严格结果。

本轮另修复不等长文本的检索意图与并列排序；原10题已用于开发，标注依据点命中9/15→11/15，另外17道开发题无命中退步。尚未复测生成。[开发收尾](docs/DEVELOPMENT_CLOSEOUT.md) · [六次学习与面试训练](docs/PROJECT_LEARNING.md)

[三流程同题对照](docs/WORKFLOW_COMPARISON.md)记录实际调用、用量和逐条审核；[整体阶段计划](docs/PROJECT_PLAN.md)说明当前范围与剩余工作。

## 开发与复现

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
node --test tests/web.test.cjs tests/review-parser.test.cjs
python -m docpilot score-answers
```

Node 用于前端测试。未安装向量依赖时，相关 Python 测试会跳过。

打包与校验：

```powershell
python -m docpilot package --version 0.2.1-rc.1 --output build/docpilot-v0.2.1-rc.1.zip
python scripts/verify_archive.py build/docpilot-v0.2.1-rc.1.zip
```

完整环境复现使用 `python -m docpilot check-release --agent --vector`，会在新目录创建无密钥的虚拟环境，重建数据、安装 CPU 依赖并检查检索和回放。已有原文缓存时可添加 `--source-dir data/raw/8cb5963cc22174954e7dca2c0a3320b7dc2f4edc`。

完成本地工程验收后，可按[所有者清单](docs/OWNER_ACCEPTANCE.md)练习演示、追踪代码并收集试用反馈。

更多文档：[系统架构](docs/ARCHITECTURE.md) · [演示流程](docs/DEMO.md) · [复现说明](docs/REPRODUCIBILITY.md) · [开发笔记](docs/IMPLEMENTATION_NOTES.md)

## 许可证与致谢

应用代码采用 [MIT](LICENSE) 许可证。Transformers 官方资料和源码摘录按 Apache-2.0 保留来源与许可证，详见[第三方说明](THIRD_PARTY_NOTICES.md)。向量模型使用 multilingual-e5-small，推理由 NumPy、ONNX Runtime 和 Tokenizers 提供。项目开发使用了 AI 编码辅助。
