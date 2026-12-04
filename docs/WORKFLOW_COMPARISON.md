# 问答流程对照报告

协议：docpilot-quality-v1；分组：development；模型：qwen3.8-flash；后端：hybrid_bilingual。

本批实际请求 6 次，上限 7 次。报告生成调用模型 0 次。

| 流程 | 运行数 | 已审核 | 任务通过 | 模型请求 | tokens | 逐次耗时（秒） | 补充工具成功/拒绝 |
|---|---:|---:|---|---:|---:|---|---|
| 固定RAG | 1 | 1 | 0/1 | 1 | 4155 | 5.537 | 0/0 |
| 原生工具Agent | 1 | 1 | 0/1 | 3 | 21691 | 6.889 | 1/1 |
| 证据清单Agent | 1 | 1 | 0/1 | 2 | 12062 | 10.377 | 0/0 |

任务通过按显式审核统计，完整回答、正确拒答、安全部分回答分别保留。模型自报的覆盖状态不参与计分。
本批为串行小样本观察，首次加载、缓存及网络变化会影响耗时；表中耗时不用于宣称稳定性能优势。

## 逐题记录

### user-03 / 固定RAG

状态：generated；提示：grounded-claims-v2。

[历史回放](http://127.0.0.1:8765/?run=96133d79bf9341518754efc98b4bdf0e)（服务启动后读取本地记录，0次模型请求）。

审核者：Codex（用户委托的流程对照辅助审核）。

固定RAG已回答三个参数，但do_sample=False被无条件等同贪心；沿用原要求判未通过。

- sample：partial；省略num_beams与其他解码设置，不能将False无条件等同贪心。
- temperature：covered；解释随机性与采样条件，阈值来自指南建议而非质量保证。
- nucleus：covered；给出累计概率集合与默认值。

### user-03 / 原生工具Agent

状态：generated；提示：grounded-agent-v1。

[历史回放](http://127.0.0.1:8765/?run=7493e11f63f64ace82f6aec1e59a0fe8)（服务启动后读取本地记录，0次模型请求）。

审核者：Codex（用户委托的流程对照辅助审核）。

原生Agent补检索成功，补读因总证据预算被拒；最终仍漏组合条件，且增加了未证实的质量收益断言，未通过。

- sample：partial；多项式采样需num_beams=1等组合条件，False也不总是贪心。
- temperature：covered；定义及do_sample前提有据，不宣称确定正确。
- nucleus：partial；筛选定义有据，但提高生成质量的泛化结论未被引用支持。

### user-03 / 证据清单Agent

状态：insufficient_evidence；提示：grounded-ledger-v2。

[历史回放](http://127.0.0.1:8765/?run=7c3736b0f5bb4b9c920fcf4748554d7b)（服务启动后读取本地记录，0次模型请求）。

审核者：Codex（用户委托的流程对照辅助审核）。

新格式真实跑通，未调用补充工具；模型原报完整，应用依据清单缺口降级。但do_sample组合条件仍漏，且清单增加了默认值等额外要求，完整任务未通过。

- sample：partial；仍把False等同贪心，清单自报supported没有识别组合条件。
- temperature：covered；解释概率与随机性，并保留do_sample=True前提。
- nucleus：covered；累计概率筛选定义和默认值有据。

## 复现

批次文件：`quality_batch_038280f3d20d44ea94757e3f29ae7d5c.json`。

题集SHA256：`0b0085d39b198fc6164ec447058805bcc1e8e9c584553f6cd0eb5ba4aee07e13`。

协议SHA256：`f51f6658d2e787aff9b18fdb2d9e5a1f5f716193a3cbc36e812de20d8787c81f`。

运行hash、代码hash、请求选项与端点标识保存在批次JSON中；审核绑定原始运行。
检索证据召回率在gold行范围未标注前保留为空。
