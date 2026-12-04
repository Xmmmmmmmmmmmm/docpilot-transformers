# 中文生成术语增强检索（2026-12-01）

问题：user-02在基线中未取到动态切片示例；中文问题不含英文API，原术语表也没有覆盖解码、提示词等词，BM25没有有效候选，融合实际退化为向量排序。

三个预定方案：原基线、只增强关键词词表、同时给向量查询增加这些词。不增加模型调用，未改语料、向量权重或原始英文词覆盖排序。

| 方案 | 原17题证据命中@5 | 平均证据召回@5 | 同主题开发探针命中@5 |
|---|---|---|---|
| baseline | 12/17 | 0.6176 | 1/8 |
| lexical_terms | 12/17 | 0.6176 | 5/8 |
| lexical_and_vector_terms | 12/17 | 0.6176 | 5/8 |

原17题中触发新增词的题数：0。指标不退步不能证明新增词对其他主题有效。

探针包含已知失败、既有回显题和6条同主题自编问题，均是开发数据；不是独立测试，也不能当问答正确率。

## 选择与边界

- 选择只增强关键词：已将目标切片片段带入前五，同时保留原向量查询，避免增加另一种编码输入变化。
- Serving只使用6个公开列出的词项，不读取题集、来源标签、题号或文件路径。不提供input_length等标准答案代码来路由。
- 新模式hybrid_bilingual显式可选，原BM25/vector/hybrid/hybrid_terms行为保留。LLM改写不是必要条件。
- 多义词、否定表达、超出词表的改写仍可能失败。只是领域小词表，不是通用翻译器。

## 目标题逐条候选

### baseline

1. docs/source/en/kv_cache.md:33-67
2. docs/source/en/quantization/overview.md:25-46
3. docs/source/en/kv_cache.md:109-153
4. docs/source/en/kv_cache.md:242-277
5. docs/source/en/cache_explanation.md:133-159

### lexical_terms

1. docs/source/en/kv_cache.md:242-277
2. docs/source/en/llm_tutorial.md:254-298
3. docs/source/en/kv_cache.md:109-153
4. docs/source/en/generation_strategies.md:183-204
5. docs/source/en/llm_tutorial.md:163-188

### lexical_and_vector_terms

1. docs/source/en/kv_cache.md:242-277
2. docs/source/en/llm_tutorial.md:254-298
3. docs/source/en/kv_cache.md:109-153
4. docs/source/en/llm_tutorial.md:163-188
5. docs/source/en/quicktour.md:104-114

## 一次真实生成验收

同题旧运行未通过=True；新运行通过=True。同原问题、提示版本、配置模型和语料，关闭模型改写与补读。
新增生成尝试1次；实际usage：{"prompt_tokens": 2656, "completion_tokens": 1251, "total_tokens": 3907}。
耗时观测：旧29.55秒，新19.364秒；单次样本不作为稳定延迟提升。
新回答：http://127.0.0.1:8765/?run=674958900ba349e69f8dc9ad1f82c8e5

三条主结论均经助手核对所引原文：decoder-only范围、BatchEncoding的input_ids.shape[1]与chat template张量的shape[1]。未执行文档中的模型代码。

这是已知失败题的开发修复，不是独立测试。新模式只生成验收了这一题；原九题基线6/9记录保留，不能把单题通过替换进去宣称新模式7/9。

## 复现

```powershell
.\.venv\Scripts\python.exe -m docpilot compare-bilingual
```

该命令只用本地索引。运行身份、词表、模型与代码hash、17题逐题结果、探针及9题候选均保存到runs/bilingual_comparison.json。

检索改进不代表生成任务已通过；真实回答验证及逐条审核另行保存，原失败运行与标签不覆盖。
