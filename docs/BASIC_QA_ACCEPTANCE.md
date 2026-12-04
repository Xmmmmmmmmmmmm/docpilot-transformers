# 问答流程对照报告

协议：docpilot-quality-v1；分组：development；模型：qwen3.8-flash；后端：hybrid_bilingual。

本批实际请求 1 次，上限 1 次。报告生成调用模型 0 次。

| 流程 | 运行数 | 已审核 | 任务通过 | 模型请求 | tokens | 逐次耗时（秒） | 补充工具成功/拒绝 |
|---|---:|---:|---|---:|---:|---|---|
| 固定RAG | 1 | 1 | 1/1 | 1 | 4150 | 9.712 | 0/0 |

任务通过按显式审核统计，完整回答、正确拒答、安全部分回答分别保留。模型自报的覆盖状态不参与计分。
本批为串行小样本观察，首次加载、缓存及网络变化会影响耗时；表中耗时不用于宣称稳定性能优势。

## 逐题记录

### padding / 固定RAG

状态：generated；提示：grounded-claims-v2。

[历史回放](http://127.0.0.1:8765/?run=cded0129dbb74408b1bc218142bddb1a)（服务启动后读取本地记录，0次模型请求）。

审核者：Codex（用户委托的流程对照辅助审核）。

常规填充/截断题覆盖三个预定要点，六条结论逐条核对实际引用，按当前标准tokenizer和已使用倍数参数的上下文审核通过；未执行示例代码。

- padding：covered；区分按批次最长与max_length指定长度填充，含可核对的参数用法。
- truncation：covered；说明最长优先、max_length与序列对策略。
- conditions：covered；保留模型无最大长度及标准tokenizer范围说明；倍数约束按使用该参数的语境理解。

## 复现

批次文件：`quality_batch_3c332b91abb24e9d8684d224cf87eeda.json`。

题集SHA256：`0b0085d39b198fc6164ec447058805bcc1e8e9c584553f6cd0eb5ba4aee07e13`。

协议SHA256：`f51f6658d2e787aff9b18fdb2d9e5a1f5f716193a3cbc36e812de20d8787c81f`。

运行hash、代码hash、请求选项与端点标识保存在批次JSON中；审核绑定原始运行。
检索证据召回率在gold行范围未标注前保留为空。
