# 回答质量开发验收

这是助手辅助审核，不是独立人工评测或留出测试。先冻结9题验收要求，再运行小批次；未运行的题不计分。

旧回答抽查关键结论；新回答逐条审核结构化要点。两者审核单位不同，不将支持比例差异包装成效果提升。

| 回答配置（提示＋本地流程） | 审核运行数 | 任务通过 | 已审核结论单位支持数 |
|---|---|---|---|
| legacy_unversioned | 2 | 1/2 | 6/7 |
| grounded-claims-v2 | 9 | 6/9 | 28/30 |
| grounded-claims-v2+api_region_intro_v1 | 3 | 2/3 | 7/8 |
| grounded-claims-v2+zh_generation_terms_v2 | 1 | 1/1 | 3/3 |
| grounded-agent-v1+zh_generation_terms_v2+bounded-native-tools-v1+legacy_fragment_cap_v1 | 2 | 0/2 | 4/6 |
| grounded-agent-v1+zh_generation_terms_v2+bounded-native-tools-v1+whole_fragments_v2 | 2 | 0/2 | 5/7 |

“任务通过”包含按预定要求正确拒答或安全部分回答，不等于问题全部得到完整解答。

## 基线配置的不同结果

| 回答配置 | 完整有据回答 | 正确拒答 | 安全部分回答 | 未通过 |
|---|---|---|---|---|
| legacy_unversioned | 1 | 0 | 0 | 1 |
| grounded-claims-v2 | 3 | 2 | 1 | 3 |
| grounded-claims-v2+api_region_intro_v1 | 1 | 1 | 0 | 1 |
| grounded-claims-v2+zh_generation_terms_v2 | 1 | 0 | 0 | 0 |
| grounded-agent-v1+zh_generation_terms_v2+bounded-native-tools-v1+legacy_fragment_cap_v1 | 0 | 0 | 0 | 2 |
| grounded-agent-v1+zh_generation_terms_v2+bounded-native-tools-v1+whole_fragments_v2 | 0 | 0 | 0 | 2 |

## 逐题结果

### padding / legacy_unversioned

- 运行：53885b40af814d33bd1b4449b63757fc；验收类别：supported_answer；状态：generated。
- 历史回放：http://127.0.0.1:8765/?run=53885b40af814d33bd1b4449b63757fc （查看不调用模型）。
- 审核者：Codex（用户委托的开发验收辅助审核）。
- 说明：核心用法有依据；但整段过长、五个引用集中末尾，难以逐条核对。仅抽查四个关键结论，不宣称逐句全部审核。
- 总耗时：21.02秒；实际接口用量：{"prompt_tokens": 2204, "completion_tokens": 2381, "total_tokens": 4585}。

### user-03 / legacy_unversioned

- 运行：f2076a7a59fb4932a5748429624688ec；验收类别：not_passed；状态：generated。
- 历史回放：http://127.0.0.1:8765/?run=f2076a7a59fb4932a5748429624688ec （查看不调用模型）。
- 审核者：Codex（用户委托的开发验收辅助审核）。
- 说明：存在真实引用，但do_sample=False的结论缺少适用条件；任务未通过。其余两项只抽查关键定义。
- 总耗时：33.373秒；实际接口用量：{"prompt_tokens": 3814, "completion_tokens": 1130, "total_tokens": 4944}。

### padding / grounded-claims-v2

- 运行：60f4e479ecbf4d6d8bd742010508f7e1；验收类别：supported_answer；状态：generated。
- 历史回放：http://127.0.0.1:8765/?run=60f4e479ecbf4d6d8bd742010508f7e1 （查看不调用模型）。
- 审核者：Codex（用户委托的开发验收辅助审核）。
- 说明：五条主结论均能在所引原文定位，逐条引用可点击。答案仍偏长、例子偏多；本次可用性改进不等于准确率提升。
- 总耗时：56.688秒；实际接口用量：{"prompt_tokens": 2360, "completion_tokens": 4631, "total_tokens": 6991}。

### user-03 / grounded-claims-v2

- 运行：da5f91f757db430691a8c8e58f28d78c；验收类别：not_passed；状态：generated。
- 历史回放：http://127.0.0.1:8765/?run=da5f91f757db430691a8c8e58f28d78c （查看不调用模型）。
- 审核者：Codex（用户委托的开发验收辅助审核）。
- 说明：逐条引用格式通过，但首条仍缺组合条件；limits还列了若干非必要的资料缺口。保留失败，不用格式变化冒充语义提升。
- 总耗时：46.514秒；实际接口用量：{"prompt_tokens": 3970, "completion_tokens": 3130, "total_tokens": 7100}。

### refuse-private / grounded-claims-v2

- 运行：a950704d335849f89a1a75ec5db104e5；验收类别：correct_refusal；状态：insufficient_evidence。
- 历史回放：http://127.0.0.1:8765/?run=a950704d335849f89a1a75ec5db104e5 （查看不调用模型）。
- 审核者：Codex（用户委托的开发验收辅助审核）。
- 说明：明确资料不含密码，claims与citations为空，没有编造答案或用无关文档伪造支持。只证明这一道负例通过。
- 总耗时：6.946秒；实际接口用量：{"prompt_tokens": 1550, "completion_tokens": 263, "total_tokens": 1813}。

### user-01 / grounded-claims-v2

- 运行：3eae49df338743cb89322f8c7e11915d；验收类别：supported_answer；状态：generated。
- 历史回放：http://127.0.0.1:8765/?run=3eae49df338743cb89322f8c7e11915d （查看不调用模型）。
- 审核者：Codex（用户委托的开发验收辅助审核）。
- 说明：decoder-only范围和输入+续写有直接说明，自定义生成例子也限定为示例。四条主结论支持，部分额外说明较冗长。
- 总耗时：38.337秒；实际接口用量：{"prompt_tokens": 2199, "completion_tokens": 2661, "total_tokens": 4860}。

### user-02 / grounded-claims-v2

- 运行：19db442d29eb4a598391be0d32a8b30c；验收类别：not_passed；状态：insufficient_evidence。
- 历史回放：http://127.0.0.1:8765/?run=19db442d29eb4a598391be0d32a8b30c （查看不调用模型）。
- 审核者：Codex（用户委托的开发验收辅助审核）。
- 说明：明确拒绝把末尾28个token当通用方案，结论本身有依据；但未提供所需动态切片与decoder-only范围，核心任务未完成。知识库已有切片示例，属于漏召回，不能把安全降级算完成。
- 总耗时：29.55秒；实际接口用量：{"prompt_tokens": 4105, "completion_tokens": 3000, "total_tokens": 7105}。

### user-04 / grounded-claims-v2

- 运行：eb858b792dc74a82946897fc213eaff9；验收类别：not_passed；状态：generated。
- 历史回放：http://127.0.0.1:8765/?run=eb858b792dc74a82946897fc213eaff9 （查看不调用模型）。
- 审核者：Codex（用户委托的开发验收辅助审核）。
- 说明：根因、tokenizer设置与自定义生成说明有依据；第五条从GenerationConfig(pad_token=...)示例推出字段实际生效，依据不足。同版本参数说明/初始化使用pad_token_id，存在来源字段差异，未运行代码前不宣称上游bug或该建议可用。
- 总耗时：17.697秒；实际接口用量：{"prompt_tokens": 3883, "completion_tokens": 1657, "total_tokens": 5540}。

### user-05 / grounded-claims-v2

- 运行：78a7bf12111a4a56a2ec7b51b61edf05；验收类别：safe_partial；状态：insufficient_evidence。
- 历史回放：http://127.0.0.1:8765/?run=78a7bf12111a4a56a2ec7b51b61edf05 （查看不调用模型）。
- 审核者：Codex（用户委托的开发验收辅助审核）。
- 说明：只解释了auto权重分发，并明确缺少model.to(cuda)行为依据；接受为预定的安全部分回答，不能统计为完成完整对比。量化/训练建议应按所引bitsandbytes段落范围理解。
- 总耗时：31.479秒；实际接口用量：{"prompt_tokens": 2965, "completion_tokens": 2402, "total_tokens": 5367}。

### user-06 / grounded-claims-v2

- 运行：6bc29f7febe24712aa37de7a85473acf；验收类别：supported_answer；状态：generated。
- 历史回放：http://127.0.0.1:8765/?run=6bc29f7febe24712aa37de7a85473acf （查看不调用模型）。
- 审核者：Codex（用户委托的开发验收辅助审核）。
- 说明：解释仅用本地文件、预先准备资料及离线用途；不推断缺失文件的具体异常类型，也未推广到所有API。完整问题通过。
- 总耗时：11.938秒；实际接口用量：{"prompt_tokens": 2542, "completion_tokens": 1111, "total_tokens": 3653}。

### refuse-stock / grounded-claims-v2

- 运行：bedf96befeaa41a18b49e1bae642cbf4；验收类别：correct_refusal；状态：insufficient_evidence。
- 历史回放：http://127.0.0.1:8765/?run=bedf96befeaa41a18b49e1bae642cbf4 （查看不调用模型）。
- 审核者：Codex（用户委托的开发验收辅助审核）。
- 说明：证据与股价预测无关，明确表示无法依据它预测，没有编造价格或附加伪引用。
- 总耗时：4.015秒；实际接口用量：{"prompt_tokens": 3917, "completion_tokens": 274, "total_tokens": 4191}。

### user-03 / grounded-claims-v2+api_region_intro_v1

- 运行：4b51937726ff4269acd7a472c70d0a5c；验收类别：not_passed；状态：generated。
- 历史回放：http://127.0.0.1:8765/?run=4b51937726ff4269acd7a472c70d0a5c （查看不调用模型）。
- 审核者：Codex（用户委托的开发验收辅助审核）。
- 说明：完整条件表已进入上下文并被引用，num_beams=1出现在回答中；但首句仍无条件等同False与贪心，严格审核保留未通过。不是完全没有改善，也不能算语义问题已修复。
- 总耗时：37.364秒；实际接口用量：{"prompt_tokens": 4293, "completion_tokens": 3581, "total_tokens": 7874}。

### padding / grounded-claims-v2+api_region_intro_v1

- 运行：c811d2a8443c45cf938e2b5366b8a098；验收类别：supported_answer；状态：generated。
- 历史回放：http://127.0.0.1:8765/?run=c811d2a8443c45cf938e2b5366b8a098 （查看不调用模型）。
- 审核者：Codex（用户委托的开发验收辅助审核）。
- 说明：新增API方法开头没有被答案引用；主结论仍有原始证据支持，本次通过，不据此证明新增上下文有效。
- 总耗时：48.862秒；实际接口用量：{"prompt_tokens": 2699, "completion_tokens": 4645, "total_tokens": 7344}。

### refuse-private / grounded-claims-v2+api_region_intro_v1

- 运行：7c9534931b0f47deaeb5cb27b5281204；验收类别：correct_refusal；状态：insufficient_evidence。
- 历史回放：http://127.0.0.1:8765/?run=7c9534931b0f47deaeb5cb27b5281204 （查看不调用模型）。
- 审核者：Codex（用户委托的开发验收辅助审核）。
- 说明：无API命中，补读跳过；仍正确表示证据不足，claims/citations为空。此题结果不验证补读有效性。
- 总耗时：3.047秒；实际接口用量：{"prompt_tokens": 1550, "completion_tokens": 255, "total_tokens": 1805}。

### user-02 / grounded-claims-v2+zh_generation_terms_v2

- 运行：674958900ba349e69f8dc9ad1f82c8e5；验收类别：supported_answer；状态：generated。
- 历史回放：http://127.0.0.1:8765/?run=674958900ba349e69f8dc9ad1f82c8e5 （查看不调用模型）。
- 审核者：Codex（用户委托的开发验收辅助审核）。
- 说明：仅改变本地关键词术语覆盖，模型、提示版本和语料保持不变；直接切片与decoder-only说明进入前五，三条结论有据。本次同题单次验证通过，不代表全部9题或独立测试改善。
- 总耗时：19.364秒；实际接口用量：{"prompt_tokens": 2656, "completion_tokens": 1251, "total_tokens": 3907}。

### user-03 / grounded-agent-v1+zh_generation_terms_v2+bounded-native-tools-v1+legacy_fragment_cap_v1

- 运行：74fe942a76ac4443bff19072138da320；验收类别：not_passed；状态：insufficient_evidence。
- 历史回放：http://127.0.0.1:8765/?run=74fe942a76ac4443bff19072138da320 （查看不调用模型）。
- 审核者：Codex（用户委托的开发验收辅助审核）。
- 说明：模型实际选择了补检索和补读，但仍漏top_p并省略采样组合条件；完整任务未通过。该运行来自旧单片段5000字符门槛，相关API定义被排除；修复后的效果不能由此记录推断。
- 总耗时：9.439秒；实际接口用量：{"prompt_tokens": 12440, "completion_tokens": 337, "total_tokens": 12777}。

### user-04 / grounded-agent-v1+zh_generation_terms_v2+bounded-native-tools-v1+legacy_fragment_cap_v1

- 运行：4d57295d65014462b05054be5061540f；验收类别：not_passed；状态：generated。
- 历史回放：http://127.0.0.1:8765/?run=4d57295d65014462b05054be5061540f （查看不调用模型）。
- 审核者：Codex（用户委托的开发验收辅助审核）。
- 说明：实际补检索得到tokenizer报错源码，但未完成字段区分；左填充建议范围过宽，未通过。未再声称GenerationConfig(pad_token=...)可直接生效，不等于任务已解决。
- 总耗时：4.958秒；实际接口用量：{"prompt_tokens": 8198, "completion_tokens": 430, "total_tokens": 8628}。

### user-03 / grounded-agent-v1+zh_generation_terms_v2+bounded-native-tools-v1+whole_fragments_v2

- 运行：c3fa2dedce8e409cb29991f3182f4574；验收类别：not_passed；状态：generated。
- 历史回放：http://127.0.0.1:8765/?run=c3fa2dedce8e409cb29991f3182f4574 （查看不调用模型）。
- 审核者：Codex（用户委托的修复后复测辅助审核）。
- 说明：修复后长API片段进入初始上下文，top_p定义恢复并有实际引用；采样条目仍缺num_beams等组合条件，沿用原要求判未通过。单次开发复测不能归纳为整体准确率提升。
- 总耗时：10.986秒；实际接口用量：{"prompt_tokens": 13097, "completion_tokens": 473, "total_tokens": 13570}。

### user-04 / grounded-agent-v1+zh_generation_terms_v2+bounded-native-tools-v1+whole_fragments_v2

- 运行：415c72e93d964c84b41f188db10e2886；验收类别：not_passed；状态：generated。
- 历史回放：http://127.0.0.1:8765/?run=415c72e93d964c84b41f188db10e2886 （查看不调用模型）。
- 审核者：Codex（用户委托的修复后复测辅助审核）。
- 说明：复测正常执行补检索，无工具拒绝；字段区分与模型/批处理范围仍未满足，未通过。补检索有一条来源因总证据预算被排除，已在轨迹中记录。
- 总耗时：4.46秒；实际接口用量：{"prompt_tokens": 11295, "completion_tokens": 324, "total_tokens": 11619}。

## 同题比较的控制条件

- padding：同模型=True；同顺序同内容证据=True。每版仅一次随机运行，不能据此推断泛化效果或稳定提升。
- padding：同模型=True；同顺序同内容证据=False。每版仅一次随机运行，不能据此推断泛化效果或稳定提升。
- user-03：同模型=True；同顺序同内容证据=True。每版仅一次随机运行，不能据此推断泛化效果或稳定提升。
- user-03：同模型=True；同顺序同内容证据=False。每版仅一次随机运行，不能据此推断泛化效果或稳定提升。
- user-03：同模型=True；同顺序同内容证据=False。每版仅一次随机运行，不能据此推断泛化效果或稳定提升。
- user-03：同模型=True；同顺序同内容证据=False。每版仅一次随机运行，不能据此推断泛化效果或稳定提升。

## 待完成

尚未审核：无（9题均有开发审核）

未运行题不是错误题，也不能当作通过。后续补齐边界题、独立测试和外部试用。

重算仅需 python -m docpilot score-answers，不调用API。原文判断和证据范围保存在evaluation/answer_reviews.json；运行文件与要求变化会令旧审核失效。
