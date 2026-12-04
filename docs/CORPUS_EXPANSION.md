# 语料扩充验收（2026-11-30）

## 已完成

- 从10篇指南扩充到30篇指南，增加3份API来源文件。
- 保持Transformers v4.57.1固定提交，未混入其他框架版本。
- API来源仅用AST定位类文档、共享参数说明与指定方法源码，随后作为文本读取；没有执行下载的Python代码。
- 新索引293个片段、386个向量窗口，使用原Multilingual E5-small模型与原检索算法。
- 所有旧原文hash保持一致；因此旧正向证据的路径与行号仍然有效。
- 对已经新增资料的offset_mapping旧无答案结论，显式退回草稿，不自动继续当作正确标签。

## 可复现命令

```powershell
.\.venv\Scripts\python.exe -m docpilot stage-expansion
.\.venv\Scripts\python.exe -m docpilot expand-corpus
```

已扩充时expand-corpus会返回already_expanded，不重复迁移。
基础sync不允许静默将扩充语料降回10篇。
如果迁移过程中报错，流程会用备份恢复原manifest、索引、向量、标注和已存在的报告。

## 原状态快照

`data/snapshots/20261130T023614090545Z_baseline10/` 保存原manifest、片段、向量、审核任务、标注和报告。
原raw文件未改动，新增raw另行保存。迁移记录在runs/corpus_migration.json。
用户6题扩充前的检索结果在快照acceptance_before.json；扩充后在runs/acceptance_expanded.json。
这些候选仍未批准成独立测试标签，没有生成虚构测试成绩。

## 同一证据题组对照

固定17道已有正向标注，不把新offset_mapping草稿混进分母：

| 方式 | 扩充前证据命中@5 | 扩充后证据命中@5 |
|---|---|---|
| BM25+术语 | 11/17 | 11/17 |
| 向量 | 12/17 | 10/17 |
| RRF | 11/17 | 11/17 |

这是开发集、助手辅助证据标注，不是问答正确率。语料改变了，不能将差异称作算法提升。
向量结果下降表明新增候选会产生干扰；后续应检查排序、候选选择和证据片段，而非继续盲目加文档。
完整JSON：runs/corpus_comparison.json。

## 用户六个问题的当前状态

- 提示词回显/仅解码新增回复：原知识库已含直接说明和切片示例，继续可用。
- 采样：新GenerationConfig文档补入temperature和top_p定义，生成策略页说明do_sample。
- pad_token：新源码能定位到缺失padding token的检查，结合既有示例；仍需按具体模型判断，不能自动套用eos修复。
- device_map：自动分配资料及PreTrainedModel.to源码已加入；完整的PyTorch/Accelerate移动与offload限制仍需进一步核验，不能保证仅凭这些就覆盖所有场景。
- local_files_only：原资料仍有效，新增资料不保证检索一定优先返回原段落。

本轮没有调用千问，没有做真实回答质量评测。不要将“资料已加入”当作“回答一定正确”。

## 下一步

1. 在审核页查看v2-17的新来源草稿，若确认说明与行号足够，再批准。其他既有标注无需全部重填。
2. 检查新增资料造成的漏召回，保留基线做排序改进实验。
3. 为六个验收问题补齐来源和回答要求，然后另设明确预算做小规模生成验收。
4. 这些题已用于选择资料，作为开发/验收案例；独立测试另行冻结。
