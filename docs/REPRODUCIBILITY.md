# 复现与本地发布候选

## 三种路径

1. **标准库基础版**：Python进入项目目录，bootstrap重建完整语料，关键词检索与历史回放无需第三方包或API Key。
2. **向量版**：独立venv安装requirements-vector.txt，下载固定E5模型，再build-vectors；普通CPU，无需PyTorch/GPU。
3. **真实生成**：以上基础上配置自己的模型接口与密钥，主动启用生成/改写；平台额度独立管理。

```powershell
python -m docpilot bootstrap
python -m docpilot restore-demo
python -m docpilot prepare-review
python -m docpilot score-answers
python -m docpilot serve
```

bootstrap使用evaluation/corpus_recipe.json，下载固定提交的33份原文并校验hash，建出293片段及预期index hash。
它不依赖旧审核、旧向量或历史运行。已有原文缓存时使用`--source-dir <data/raw/固定提交>`，不联网。
索引序列化显式固定为UTF-8、两空格缩进、CRLF，保留既有快照hash，不依赖宿主系统默认换行；带hash的JSON/JSONL与许可证通过.gitattributes保留原始字节。
旧stage-expansion/expand-corpus保留用于迁移历史10篇语料，不作为新机器初始化入口。

restore-demo只恢复examples/recorded中的公开整理样例，验证文件hash与标签身份；已有不同内容时拒绝覆盖。样例是历史真实运行，不冒充现场生成。

## 模型与依赖

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-vector.txt
.\.venv\Scripts\python.exe -m docpilot prepare-model
.\.venv\Scripts\python.exe -m docpilot build-vectors
.\.venv\Scripts\python.exe -m docpilot ask '怎样只解码模型新生成的回复，不输出前面的提示词？' --backend hybrid_bilingual --cache-only
```

Python 3.11+为依赖要求，当前实际验证环境为Windows/Python 3.13。requirements-vector.lock.txt记录本机完整依赖快照，跨平台不承诺所有wheel一致。
本轮完整依赖快照来自独立新venv的实际安装结果，替代旧开发环境快照；非Windows环境优先使用三项顶层依赖并独立验证。
首次模型下载约470MB权重加tokenizer；下载与模型生成API是不同操作。缓存验证不能证明另一台机器网络一定可用。

## 验证

```powershell
python -m unittest discover -s tests -v
node --test tests/web.test.cjs tests/review-parser.test.cjs
```

Node仅用于开发检查，不是应用运行依赖。未安装向量组件时，相应向量测试会明确跳过；不能把跳过当作通过了向量推理。
score-answers只聚合显式审核标签，运行文件和来源身份变动会报错。原始模型数据、价格、时延等不从目标值推算。

## 打包

```powershell
python -m docpilot export-demo
python -m docpilot package
python scripts/verify_archive.py build/docpilot-v0.1.0-candidate.zip
```

包只包含源码、文档、评测标注、来源配方、上游许可证和整理的历史样例，不含.env、venv、完整raw缓存、模型权重或随机运行日志。
每个文件在RELEASE_MANIFEST.json记录hash。打包会拒绝发现的本机已配置密钥值，但仍应在外发前人工审查资料。
此命令只生成本地候选zip，不上传GitHub、不发送给他人。

## 仍需区分的证据

本机测试通过、独立目录复现、跨机器复现、GitHub CI、独立人工试用是不同事项。每一项只有实际执行后才记为完成，不用一个成功截图代替。

```powershell
python -m docpilot check-release --vector
# 或使用已有原文缓存复核：
python -m docpilot check-release --vector --source-dir <固定提交的raw根目录>
```

check-release创建新目录和新venv，移除子进程模型密钥及Python路径覆盖，校验基础版、测试、CPU向量和历史HTTP回放。日志与报告在build/repro-*/中。
它不修改系统环境变量，模型缓存以hash验证后复用；没有复制原venv的site-packages。第一次模型权重下载与跨机器/Linux安装仍需分别验证。

## 最终交付复现（2026-12-01）

```powershell
python -m docpilot check-release --agent --vector --source-dir data/raw/8cb5963cc22174954e7dca2c0a3320b7dc2f4edc
```

该检查从本地源码包解压新目录，创建无模型密钥的新venv，重新安装可选依赖，校验缓存原文/权重并重建索引，执行完整测试、前瞻审核重算和新历史记录HTTP回放。它不发起模型请求，也不验证首次权重下载。Windows/Python 3.13的本次结果见 `examples/final_reproducibility.json`；远程CI尚未运行。

以下可在还未安装向量/Agent依赖时重算已保存结果：

```powershell
python -m docpilot restore-demo
python -m docpilot quality-score runs/quality_batch_final_prospective_20261201.json
```

54份整理记录包含10道前瞻原始运行、两份原始批次、离线合并摘要与真实恢复摘要。SQLite状态库不分发，历史摘要回放不等于恢复原始线程。
