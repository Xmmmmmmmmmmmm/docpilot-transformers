# 2026-11-30 模型连接故障排查

## 证据与定位

- 本地检索正常，已有失败记录均保留5条检索来源，失败发生在模型调用阶段。
- Python未检测到代理环境变量，但从Windows系统配置发现HTTP/HTTPS代理指向127.0.0.1:7897。
- 对配置中DashScope基础地址做不携带密钥的HEAD探测：系统代理路线12.07秒超时；直连0.47秒收到HTTP404。404只表示该基础路径没有HEAD资源，说明TLS/HTTP链路可达，不证明鉴权或聊天接口成功。
- 修复前做一次真实生成诊断，通过系统代理约68.2秒后超时，未取得usage。不能认定没有产生服务端用量。
- 截图中的通用HTTP500没有历史栈记录，不能追溯确定当时的具体Python异常类型；已确认代理路线会超时，原异常分支还遗漏了连接重置/中断等网络错误。

## 修复

1. 增加项目级DOCPILOT_PROXY_MODE=system/direct；当前本机.env设为direct。
2. 每次模型请求使用独立opener；没有改Windows代理、全局opener或TLS校验。
3. 统一捕获超时、URLError、连接重置、TLS与HTTP响应中断；返回安全分类，不自动重试/更换模型。
4. 模型失败保留检索来源、调用尝试次数与运行记录，避免再次误导为索引问题。
5. 未预期的HTTP500保存异常类型与栈位置并提供错误编号，不记录密钥、异常原文或局部变量。

## 修复后的真实验证

- 通过本地网页使用的同一HTTP接口，backend=hybrid_terms、generate=true、rewrite=false。
- 问题：do_sample、temperature和top_p分别怎样影响生成结果？
- run_id：f2076a7a59fb4932a5748429624688ec。
- 状态：generated；model_calls=1；3个引用；warning/model_error均为空。
- 总耗时33.373秒（包括本地检索和模型请求，不是纯模型延迟基准）。
- 服务端返回usage：prompt_tokens=3814，completion_tokens=1130，total_tokens=4944。
- 完整结果保存在runs/f2076a7a59fb4932a5748429624688ec.json，不作为独立测试成绩或答案正确率。

连接成功和引用ID合法不等于全部结论都有充分证据；下一步仍需答案支持关系审核。
