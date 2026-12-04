# LangGraph 与 SQLite：中断后继续同一运行

持久化版本复用现有原生工具Agent的提示、检索器、Toolbox与回答校验，将执行拆成LangGraph节点。SQLite保存检查点，额外的请求日志用于控制外部模型调用。当前提供CLI入口；原网页与日常问答入口保持原有行为。

## 先运行零API演示

已完成README中的bootstrap后，安装可选环境：

```powershell
python -m venv .venv-agent
.\.venv-agent\Scripts\python.exe -m pip install -r requirements-agent.txt
.\.venv-agent\Scripts\python.exe -m docpilot durable-demo
```

这会启动多个独立Python子进程，使用真实本地语料的BM25检索和明确标记的假模型，禁止socket连接。输出应包含：

- 工具后暂停：模拟模型轮次1、检索2次。
- 新进程恢复后：模拟模型轮次2、检索仍为2次。
- 重复恢复已完成任务不新增调用。
- 恢复后的回答与不中断的同一测试夹具一致。
- 请求进行中强制退出：恢复被阻止，未盲目重试。
- 响应已写入日志、图节点尚未提交时强制退出：恢复复用响应，不再次调用。

演示数据库、各次模拟调用记录和summary在`build/durable-demo-<id>/`。实际模型API调用为0；该演示验证恢复行为，不是问答效果实验。原检索环境可继续使用，两个依赖环境独立。

## 使用已配置的模型

配置仍从环境变量或本项目.env读取。真实执行需要显式`--run`：

```powershell
# 仅查看计划，0次模型请求，默认关键词后端
.\.venv-agent\Scripts\python.exe -m docpilot durable-start 'padding truncation'
# 实际开始；若模型选择工具，工具完成后暂停，若直接回答则结束
.\.venv-agent\Scripts\python.exe -m docpilot durable-start 'padding truncation' --pause-after-tool --run
# 用输出中的32位run_id替换占位符
.\.venv-agent\Scripts\python.exe -m docpilot durable-status <run_id>
.\.venv-agent\Scripts\python.exe -m docpilot durable-resume <run_id>
# 显式继续，可能请求模型；预算包含暂停前已使用部分
.\.venv-agent\Scripts\python.exe -m docpilot durable-resume <run_id> --run
```

已准备向量模型和索引时，可在start指定`--backend hybrid_bilingual`。总预算为模型1–3轮、检索最多2次（含首次）、补读最多1次，沿用18000字符来源池；恢复命令不接受重置预算或替换问题的参数。

模型轮次按保守的预算预留计数；若在发出前中断，也可能占用一轮。不能从该计数推断最终账单，未知投递状态会单独展示。单次网络超时60秒；暂停可以跨进程、跨时间，本版不承诺全流程的累计墙钟期限。

## 图与持久化边界

```mermaid
flowchart LR
    A[本地检索] --> B[预留模型轮次]
    B --> C[请求日志: in_flight]
    C --> D[调用模型 / 复用已存响应]
    D --> E[解析回答或工具调用]
    E -->|工具| F[执行只读工具]
    F --> G[同步SQLite检查点 / 可暂停]
    G --> B
    E -->|最终回答| H[引用校验并结束]
```

LangGraph提供StateGraph调度和SqliteSaver检查点，调用使用同步持久化。静态断点位于工具节点之后，恢复使用同一thread_id和`invoke(None)`。库支持的检查点与持久化概念见[官方文档](https://docs.langchain.com/oss/python/langgraph/persistence)。

应用提供以下约束：

| 边界 | 行为 |
|---|---|
| 已保存工具结果 | 从下一节点继续，不重做已完成检索 |
| 已保存模型响应 | 用(run_id, sequence)查找请求日志并复用响应 |
| 请求可能已发出、无响应记录 | 返回blocked_uncertain_request，停止自动恢复 |
| 原始错误/非法输出 | 记录受控错误码，不自动重试 |
| 同一运行并发恢复 | 单机操作系统文件锁拒绝重入；进程退出后锁自动释放 |
| 身份变化 | 语料/index/manifest、模型、端点、已绑定的恢复/工具/回答/传输源码和三项持久化库版本不匹配时拒绝继续 |
| 凭据轮换 | 不写入检查点、不参与身份hash；恢复读取当前配置 |
| 配置密钥出现在问题或响应 | 拒绝写入该内容 |

请求日志先落盘再调用服务商；完成响应先落盘再交给图节点。两份记录弥补了“外部请求”和“本地检查点”无法原子提交的窗口。没有服务商幂等协议时，不能承诺外部请求恰好执行一次；本实现以不自动重复未知请求为优先策略。

## 文件与数据

- `data/checkpoints/docpilot.sqlite3`：检查点、初始状态与请求日志；锁文件位于同目录locks中。整个目录已忽略，不进入源码包。
- `runs/<run_id>.json`：真实运行的公开格式摘要，可由现有网页回放；不含内部消息历史。
- `build/durable-demo-*/fixture_records`：假模型输出，与真实模型运行分开保存。
- `durable_store.py`：SQLite请求日志及单机进程锁。
- `durable_agent.py`：图节点、预算、身份绑定、恢复与摘要。
- `durable_demo.py`：独立进程与强制退出场景的零API证明。

检查点保存可见消息、来源和工具状态，不序列化API配置或隐藏推理。持久化调用显式禁用LangSmith追踪，离线演示也在环境追踪开关开启时禁止网络连接。

## 验收与边界

本机Windows/Python 3.13可选环境完成151项测试，pip check通过；基础环境17项可选恢复测试明确跳过。最终验收另做真实千问跨进程恢复：首进程工具后暂停累计1次请求，新进程完成累计2次，第三进程重复恢复仍为2次；检索计数始终为2。记录见runs/live_durable_acceptance_20261201.json，9207 tokens为累计总量，不重复相加。这是恢复集成验收，不计入问答语义得分。

上一批源码包在新目录、新venv安装可选依赖，通过146项测试及重建/回放；新增前瞻评测后的完整复现摘要见examples/final_reproducibility.json。原文和权重使用hash校验缓存；没有重测首次权重下载或远程CI。查看[跨进程证明](../examples/durable_recovery_validation.json)与[独立环境摘要](../examples/durable_stage_reproducibility.json)。

从源码包新建环境的完整检查入口为`python -m docpilot check-release --agent --vector`。该命令重新安装可选依赖、重建语料/向量并执行恢复检查，不调用模型；有原文缓存时可指定`--source-dir data/raw/8cb5963cc22174954e7dca2c0a3320b7dc2f4edc`。

本版为单机本地恢复，提供最新检查点的继续执行；没有多机调度、任意历史分叉或服务商账单核对功能。中断恢复不修复已有采样条件等语义问题。10题前瞻来源审核与冻结验收已完成，下一阶段转入本人演示与外部试用。
