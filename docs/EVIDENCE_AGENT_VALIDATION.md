# 证据清单流程：首轮开发验证

后续进展：grounded-ledger-v2已在同题三流程对照中真实跑通，2次请求、12062 tokens，最终记录为证据不足；缺口降级触发，采样组合条件仍漏，任务未通过。见[完整对照](WORKFLOW_COMPARISON.md)和[整体计划](PROJECT_PLAN.md)。下文保留首验与修订历史。

日期：2026-12-01。新流程在独立选项中启用，旧RAG和原生工具Agent保留。开源发布按用户要求继续暂停。

## 本轮交付

- 证据清单、不可删改的问题要点、原文摘录校验、缺口路由及最终结论映射。
- 仍有缺口时的完成状态降级与缺口展示。
- CLI、网页选择与历史清单回放。
- 冻结质量协议：9开发题、10前瞻题；三种流程可按实际请求、用量、工具行为和显式审核统计。当时前瞻题尚未运行；最终批次已完成，见FINAL_PROSPECTIVE_RESULTS，来源标注先于生成。

## 真实开发验证

只运行user-03一题、新流程，预算3次请求，实际3次，无重试。耗时26.950秒，接口usage为29271 tokens。运行ID：`c6228ecff2c943a1a5de212ccd7b491e`。

执行顺序：首次检索→登记4个要点→针对p3补检索→更新清单→最终输出校验失败。工具成功1次、拒绝0次；最终未展示未经校验的回答，保留了来源、清单和执行轨迹。任务未通过，不将清单自报的supported计作答案正确。

首版没有保存被拒的候选输出及具体校验项，因此不能追认究竟是哪项格式或映射不符。该失败原始记录保持字节和hash不变。

## 后续离线修订

提示版本更新为grounded-ledger-v2：

1. 明确最终JSON格式，coverage只需提交id/status/evidence/gap的更新，未更新要点由应用保留；无需重复不可变字段和所有长摘录。完整旧格式仍严格校验。
2. 规划只拆用户所问的必要任务，避免额外加入完整示例或数学推导作为必需条件。
3. 每次响应记录usage/finish_reason；解析后的候选输出采用受限字段和长度保存，不作为有效答案展示。
4. 清单校验给出受控错误项，其他JSON/协议错误不回显原始异常内容。

这轮修订没有再次请求模型，不能称为已验证真实修复。126项Python测试和两组Node检查通过，涵盖错误摘录、删改要点、缺口指向、紧凑更新、候选记录、预算与旧行为兼容。

另用真实规划事件和人工构造的摘录式最终输出进行0API协议回放，验证紧凑格式及未解决缺口降级，摘要见`examples/evidence_agent_protocol_replay.json`。该人工输出不是模型复测结果。

全新目录/新venv安装CPU依赖，校验缓存原文与权重后重建293片段/386窗口；126项完整测试、前端检查、向量查询、HTTP回放及新协议的计划/审核重算通过，0次模型API。摘要见`examples/evidence_stage_reproducibility.json`。

## 记录与复现

- 批次：`examples/recorded/runs/quality_batch_5d0b46d250404f91b288eb563419d734.json`。
- 审核：`evaluation/quality_reviews_v1.json`；助手辅助审核，任务0/1通过。
- 零API重算摘要：`examples/evidence_agent_validation.json`。

```powershell
python -m docpilot restore-demo
python -m docpilot quality-score runs/quality_batch_5d0b46d250404f91b288eb563419d734.json
```

下一轮先对明确格式后的流程做小批次开发验证，再按冻结协议运行其余对照。保持前瞻题不参与当前调整；LangGraph持久化尚未进入本轮实现。
