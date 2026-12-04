# 开源候选审阅

DocPilot v0.2.1 的候选包包含应用源码、测试、公开安装说明、固定语料配方及整理后的历史演示。当前候选状态由本地验收报告记录。

- 基础演示按 [README](../README.md) 准备固定语料后即可检索与回放，历史记录无需重新生成。
- [第三方说明](../THIRD_PARTY_NOTICES.md) 标明应用代码、上游摘录及可选依赖的范围。
- [开发收尾](DEVELOPMENT_CLOSEOUT.md) 和 [双维度审核](TASK_REVIEW_RESULTS.md) 保留回答质量和检索改进的边界。历史前瞻题已进入开发资料。
- 发现问题时请提供可公开的问题、版本、检索方式及复现步骤。反馈中省略密钥和私人运行记录。

源码包内的 RELEASE_MANIFEST.json 提供文件清单与 SHA256。用 scripts/verify_archive.py 核验下载包。
