# 项目 032 · 共享证明依赖图与数学概念索引

[English](032-knowledge-index.en.md) · [查询指南](../src/skfd/skills/proofscaffold-prove/references/knowledge.md) · [证明成本](032-proof-cost.zh.md)

第一阶段解决一个协作问题。人审阅某个定理、智能体寻找可用定理时，双方可以用同一份数据核对每条判断。一个进程读取一份固定快照，标签采用输出的 Metamath 名称，数字编号只在快照内有效。不同数据库分开建库。

## 0.2.1 的证明工具

网页和 MCP 共享十项查询。另有十五项证明工具仅通过标准输入输出提供。每次调用都要提交 `index_info.snapshot`。新索引保存原始换行信息，旧索引在能恢复相同 SHA-256 时仍然可用。不能复原时须重新建立索引。客户端不能传入本地文件路径、验证器命令或 Python 工程。

对普通证明，`skfd proof-cost optimize` 与 `proof_optimize` 使用[相同的搜索参数](../src/skfd/skills/proofscaffold-prove/references/optimize.md)。用 `only` 或 `prefix` 指定范围，二者必选其一。`lock` 只固定证明正文，`protect` 同时冻结其依赖闭包。默认的 `uniform` 检查会拒绝增加前提使用次数或引入新公理依赖的方案。用 `proof_diff` 复核变化，再独立验证候选合卷。

复现[四十个目标的联合搜索](032-joint-witness-design.zh.md)时，先由 `witness_scopes` 发现候选，再把三条有序规则和相同的四个额外目标交给 `witness_design`。核对摘要和完整报告后，在原数据库副本末尾追加一次生成的证明。做引理抽取时，先用 `proof_extract` 取得候选合卷，再以它的摘要调用 `proof_diff` 检查旧声明和所有调用者。协作时，`proof_team` 生成任务包、检查回件并预演合卷。宿主负责实际分派和独立验收。

运行 `python -m pytest --no-cov tests/feature/test_proof_mcp.py tests/feature/test_proof_optimize.py` 可重放协议、快照、合卷和安装检查。某个宿主完全未安装指南时只作提示。已经安装却有缺页或改动时，自检会以非零状态退出，并在 `skill_issues` 列出具体文件。

## 使用方法

```bash
skfd index build set.mm -o target/set.sqlite
skfd harness doctor --index target/set.sqlite
skfd serve --index target/set.sqlite
```

宿主通过标准输入输出运行 `skfd mcp --index /绝对路径/target/set.sqlite`。诊断命令也会返回本机可用的启动参数。它启动实际的 MCP 子进程，核对握手、工具、快照和随包指南，并分别报告项目中 Codex 与 Claude 指南的状态。宿主和项目 030 保留原有的权限管理、任务分派与验收职责。

可信项目可运行 `skfd --root 项目根目录 index build 单元名`。驱动器会执行工作区构建模块，链接所选单元及其依赖，保留声明位置。原有的 `skfd serve 单元名` 会临时建库。读取已建索引时无需执行构建代码。网页默认仅监听本机，第一阶段不提供远程 MCP 和认证服务。

建库时用随包验证器检查证明，保存有序的必要假设、互异条件、源码行和可选注释。只有完成检查才会发布 SQLite 文件。命令行遇到有效的 `$[ file.mm $]` 指令时，先经链接器递归展开，再建立索引。路径边界与证明依赖的写法见 `skfd skill show interop`。源文件 SHA-256 标识输入或链接产物，快照标识还计入模式版本、源名称、位置、说明和嵌入的笔记。传递数据库时应另核对文件摘要。更新后重启读取进程。

## 三种证据

| 查询 | 如何生成 | 可以推断什么 |
| --- | --- | --- |
| 直接依赖 | 对证明实际调用的断言去重，默认包括语法规则 | 选定证明至少调用过该标签一次。压缩头中未使用的标签不产生边。 |
| 类间蕴含 | 同一类变量上形如 `|- ( X e. C -> X e. D )` 的断言，无额外逻辑假设及互异限制 | 路径在该类蕴含图上步数最少。 |
| 候选定理 | 在前件、逻辑假设、合取分量和条件假设的后件中识别显式类归属 | 命中了某项条件。还须核实对象、选择子、代入与其余前提。 |

识别器使用 set.mm 的记号和此前声明的零元类语法。其他项目可能有依赖图而无可识别的类。两个概念检索工具均要求给定 `before`，严格限于该标签之前，`exclude` 仅排除直接选用的标签。完整快照仍可见原证明、后续断言和全局统计。盲测需另建受限视图。

选择 `rngacl`，只看逻辑断言，原证明确实用了 `syl3an1`、`grpcl`、`rnggrp`。点选识别出的类 `Rng`，输入目标 `Grp`，保留截止标签 `rngacl`，排除 `rnggrp`，就会得到 `rngabl`、`ablgrp` 两步。随后可查候选 `grpcld` 的完整条件。要断言成本下降，还要构造并验证替代证明，计入全部逻辑输送。

## 复核

运行 `python -m pytest tests/feature/test_knowledge_index.py tests/feature/test_skill_install.py --no-cov` 可检查压缩证明中的保存与复用、假设作用域、跨模块来源、截止条件、快照替换、两端等价、异常输入、指南安装和诊断子进程。运行命令行无须额外安装 MCP SDK。
