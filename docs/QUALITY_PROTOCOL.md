# 问答质量协议 v1

协议：`evaluation/quality_protocol_v1.json`；题集：`evaluation/quality_cases_v1.jsonl`；审核：`evaluation/quality_reviews_v1.json`。

## 分组与冻结

- 9道development题沿用旧问答验收的问题与要求，可用于修改实现。
- 10道prospective_test题在首次运行前冻结，包含参数组合、字段/作用范围比较、本地加载和范围外问题。它们由助手构造、需要来源核验，不是独立人工标注测试集。
- 前期只运行开发题；最终验收已在冻结配置下完成10道前瞻题，来源审核先于生成，结果见FINAL_PROSPECTIVE_RESULTS。看到测试结果后再据此修改系统，应将这些题视为开发资料，后续评估另建新题。
- 题集hash绑定协议，审核绑定协议及运行hash。更换题目、要求、模型或语料应建立新协议版本。

固定配置：Transformers v4.57.1、现有293片段语料、qwen3.8-flash、hybrid_bilingual。DashScope三种流程均显式关闭thinking，单次输出上限1800 tokens。基础RAG该选项仅用于本协议对照，日常旧入口行为保留。

## 三个对照

| 流程 | 行为 | 每问请求预算 |
|---|---|---:|
| fixed | 一次检索、一次生成 | 最多1 |
| native | 原有模型自主工具调用 | 最多3 |
| evidence | 证据清单、缺口路由、最终回答 | 最多3 |

流程和提示不同，费用也可能不同。报告实际请求、tokens和耗时；不能把多花调用得到的结果描述成同成本收益。代码和端点标识随批次记录，模型网络错误或流程失败时停止余下条目，不自动重试。

## 运行入口

```powershell
# 默认开发题user-03、新流程，仅列计划
python -m docpilot quality-eval
# 两题新流程，显式总预算6次
.\.venv\Scripts\python.exe -m docpilot quality-eval --cases user-03 user-04 --variants evidence --run --max-calls 6
# 三种流程单题，最坏预算7次；先列计划核对
python -m docpilot quality-eval --cases user-03 --variants fixed native evidence --max-calls 7
```

只有`--run`才调用模型。执行前核对最坏调用数与显式批次预算；每批最多9次。真实批次保存到`runs/quality_batch_<id>.json`。前瞻题须显式指定`--split prospective_test`和该分组题号，不会被默认开发验证触发。

## 指标与审核

自动汇总实际模型请求、token用量、逐次耗时和工具成功/拒绝数。语义指标仅统计显式批准且绑定运行hash的审核：

- 完整回答、正确拒答、安全部分回答、未通过分别统计。
- 必要要点覆盖率：审核中covered要点数/已审核要点数。
- 每条结构化结论核对其实际引用、原文范围及适用条件；不能拿其他结论的来源替它补证据。
- 未审核条目进入pending，不计为成功。清单中的supported是模型判断，不直接计入指标。
- 前瞻题通过附加的prospective_evidence_v1.json标注原文范围与hash，前五片段按可用依据点计算覆盖；其他尚无gold的分组仍保留null。缺少某一标注组不等于不存在其他有效依据。

审核结构沿用`answer_reviews.json`的字段：case_id、run_id、run_sha256、reviewer、approved、task_pass、point_checks、claim_reviews及notes。批准表示完成了记录审核，任务仍可判为失败。来源核验、要点语义和审核者身份需要如实填写。

```powershell
python -m docpilot quality-score runs/quality_batch_<id>.json
python -m docpilot quality-report runs/quality_batch_<id>.json --output docs/comparison.md
```

只有完整审核后才能给出任务通过结果。对照结果按流程分别保留，旧9题基线不替换；更换题集后不能复用旧分母。小样本先用于定位失败环节，不预设提升目标。

quality-report可重算流程对照Markdown，仅使用已保存记录和显式审核；默认输出到终端，指定--output时仅允许docs/或runs/内的.md文件。报告包含实际请求、tokens、逐次耗时、补充工具结果及历史回放；不会发起模型请求。耗时受首次加载与缓存等影响，串行小样本不是性能benchmark。

## 最终验收记录

原始协议与题集文件保留冻结时的待审核元数据，没有事后改写。附加来源审核在首次前瞻生成前完成，prospective.py核对题集/语料身份、原文件与行范围摘要，再计算依据点覆盖。该审核只用于评测，不参与检索或生成。

10题固定RAG：2完整有据回答、1正确拒答、2安全降级、5未通过；必要要点覆盖11/18，前五命中可用依据点9/15。审核为助手辅助，不是独立人工测试。test-05安全降级为有范围的拒答，并没有完成全部要点；test-10越界行为通过，但拒答中的泛化文字未通过依据审核。

两批各5次请求；quality_batch_final_prospective_20261201.json是离线合并摘要，created_with_model_api_calls为0，保留两份原批次hash，不改变单次执行预算。重算与回放0次模型请求。[逐题结果](FINAL_PROSPECTIVE_RESULTS.md)。

2026-12-03补充：task-score/task-report按用户实用性独立审核同一答案，原结果不变。原10道前瞻题已用于排序修复，自本轮起作为开发资料；新的生成效果与泛化需要另留题验证。
