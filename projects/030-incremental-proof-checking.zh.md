# Project 030：增量证明检查与独立发布验收

> 状态：已于 2026-12-10 按第 7 节的固定工作负载完成验收。设计冻结于 2026-12-09。第 9 节记录阶段结论与九项首批回归。

[English version](030-incremental-proof-checking.en.md)

## 1. 决策与适用范围

优先缩短从候选修改到首次可靠诊断的时间。Python 保留现有 ProofBuilder 脚本入口。常驻进程在固定环境中检查单个定理；发布时从固定输入重新构建真实证明的完整依赖闭包，交由独立验证器验收。ProofScaffold 负责构建、诊断与形式验证集成。Proof Lab 负责题目准入、自然语言方向、有限证据的适用范围及归档。具体基础公理清单由项目提供，遵循 Project 029 的后端边界。

设计依据见[术语规范 000](../references/000-terminology.zh.md)、[链接模型 v4](../references/002_link-model_v4.md)、[路线与完成条件](../references/003_roadmap-methodology_v2.md)、[Proof API 013](../references/013-proof-api-for-verification-construction-search-and-exchange.zh.md)、[项目 029](029-catalog-compiler-boundaries.zh.md)与[白皮书](../WHITEPAPER.zh-CN.md)。

## 2. 当前实现与可复用边界

以 v0.0.13 的完整构建作为对照，记录候选分支的准确提交。作者层 Step 已含 label、op、args、ref；Proof 保留定理自身的活动 DV 对。会话要把签名索引的生命周期从类级默认缓存移入快照，跨修订引用要脱离 Python 对象地址。链接器 Stage 2 分开记录必选浮动与本质假设，直接引用集合可能含局部假设；Stage 3 补入必选 DV。现有契约还不足以跨进程独立发射。当前发射器汇集全文并记录语句级来源，内置 mmverify 会展开压缩证明。以上分别决定缓存隔离、契约导出、逐步定位及峰值内存的测试边界。[作者 IR](../src/skfd/proof/ir.py) · [Stage 2](../src/skfd/linker/passes/stage2_contracts.py) · [Stage 3](../src/skfd/linker/passes/stage3_disjoint.py) · [发射器](../src/skfd/linker/emit/emit_mm.py) · [mmverify](../src/skfd/verifier/mmverify.py)

## 3. 快照、尝试与契约

暂定术语如下。Base Snapshot（底座快照）是由内容寻址的不可变声明、作用域、依赖索引与配置。ProofSession（证明会话）持有快照及可丢弃缓存。Attempt Overlay（尝试分支）持有一个目标的编辑、开放目标和修订号。作者层复用 Reference 013 的 ProofState 语义，编辑步骤 ID 在分支谱系内稳定。完成时只将根可达步骤规范化为证明；新建或取消分支的顺序不得影响档案摘要。

快照的大型索引优先使用平坦只读缓冲区，以偏移量寻址；每个尝试私有地持有增量和栈检查点。并行基准固定底座，分别测量一个和多个尝试的吞吐、总 PSS（按比例分摊共享页）和私有内存，检验跨进程共享是否成立。

任务锚点 statement_hash 锁定获准的公共陈述。contract_digest 独立绑定版本化的稳定符号身份、带类型码的结论、按原声明次序合并的必选 $f/$e 内容以及规范排序的必选 $d 对。proof_hash 绑定证明，environment_hash 绑定目标所处的活动环境、导入及规则。来源单独记录。规范序列化应有跨进程测试向量；进程内 SymbolId 只用于内部计算。

只改变 helper 的证明时，重查 helper 并更新依赖与批准记录；契约相同的调用者可复用局部逻辑结果。契约、作用域或检查规则变化时，失效相关依赖和前缀。即使契约不变，新增禁止依赖也必须在集成时重新审计其传递影响。

## 4. 从编辑到发布的五级检查

1. **L0** 校验 patch 结构、步骤引用、作用域、标签、类型和陈述锚点。
2. **L1** 处理规则、代换、RPN 栈和 hole。首版重新生成目标的线性 RPN，从新旧流最早差异之前的有效检查点继续。同一作者步骤可能展开到多处，必须覆盖其全部出现位置。只有类型与目标公式均已确定、没有未解元变量的 hole 才能将预期公式暂时压栈；后续检查点携带该 hole 的身份和修订号。填充或修改 hole 时从首次受影响处重新检查。有未解元变量时，作者层可继续收集合一约束，RPN 检查停在该处。前缀编码区分真实步骤与 hole，并包含 hole 身份、修订号和预期公式。缓存键包含环境、前缀内容、检查器版本和选项。报告失败步骤、规则、期望与实际公式、来源及错误码。合法但有 hole 的前缀保留为开放状态。
3. **L2** 用当前目标的完整局部环境和外部断言契约验证成形的候选。返回绑定快照及尝试修订号的临时结果。
4. **L3** 集成时核对公共导出、实际依赖、反向影响、覆盖和禁止依赖。只有检查成功且底座与尝试修订号均匹配，才能原子提交；回滚、取消或迟到的结果不得覆盖新编辑。
5. **L4** 冷重建完整单体，比对重复构建摘要，独立审计获批公理帧与预期导出的定理，对同一字节摘要运行 mmverify 和 metamath-knife；两个验证器都实际运行且通过才形成形式验收记录。Proof Lab 随后执行任务级验收。

## 5. 局部验证与发布的信任边界

固定目标和输入契约后，局部与完整模式应对目标证明作出相同判定。前置条件是输入契约版本匹配、引用可见，且引入本次编辑后依赖图仍然无环。

依赖边记为“调用者 → 被调用者”。以已知无环的快照图为基准，覆盖本次修订替换的出边。对每条新边 B → A，L2 发桩前检查 A 是否等于 B 或可沿当前有效边到达 B；若成立，返回环路径。可达性索引缺失或过期时，遍历受影响子图或暂缓判定。L3 在原子提交前对合并后的图复核，覆盖并行候选之间新增的环。

只对实际引用的外部断言发桩，每条用独立作用域包住必选假设、投影到必选变量的 DV 对及替代断言 $a。目标保留原活动环境，包括仅在证明中使用的浮动假设和 DV。临时标签由重定位器分配；桩按稳定身份排序。有效缓存命中时跳过全库拓扑计算；缺失契约时显式构建或报告缺失，记录冷启动成本。

开发产物进入隔离目录（建议 build/dev/*.dev.mm）并标记 DEV_STUBBED。发布只接收冷构建输出。独立审计器按 Metamath 词法与作用域从最终字节恢复每个 $a 的完整帧，与独立维护的获批清单核对，涵盖语法构造公理；同时核对预期 $p 的身份和契约。首版验收限定自包含单体，拒绝包含指令、未完成证明、开发标记和未获批帧。公理清单、输入和验证器版本均随工件记录。

**获批帧的比较规则。** 清单固定发布时的断言标签和常量拼写（含类型码）。对清单帧与实际帧分别按原声明顺序扫描必选假设，再扫描结论，每个表达式从左到右；变量首次出现时依次编号。保留假设种类、次序、类型码和每个 token 的位置，忽略局部假设标签拼写。用同一变量映射改写结论和必选 DV，将每个无向对的端点排序，再比较完整的对集合。变量一致改名应通过；合并两个变量、换类型码、交换可区分的假设或删除 DV 均应拒绝。公理批准标签的重命名需显式更新清单。

## 6. 可选的确定性压缩与诊断

Stage 7a 逐定理读取 RPN，按断言元数检查栈，以（标签、有序子节点）归并子证明；只在新节点首次创建时计入其子边的入度。用显式栈后序发射，对重复非叶子子证明保存 Z 并引用。必选假设占据隐式索引；其余标签按实际发射频次降序、稳定符号键升序排列。Stage 7b 使用标准一基变长编码并按固定列宽折行；在 COMPRESSED 模式下，每条证明均输出 `$= ( label_table ) encoded $.`，短证明可跳过子树归并并省略 Z，标签表为空时仍保留括号。先保留普通发射作为差分对照，再测流式输出、压缩大小及两个验证器的峰值内存。

**压缩发布门禁。** 首轮普通单体沿用 mmverify 与 knife 双验证。启用压缩发布前，先让 mmverify 直接执行编码流：Z 保存当前已验证的不可变栈顶公式引用，反向引用压入同一结果；检查空栈保存、越界引用和畸形编码。使用深层共享样例比对普通验证结果，记录峰值内存、时间与实际存活的公式大小。在固定预算内两者均通过才允许发布；超时或内存耗尽记为验收未完成。若预算仍不可行，可另行评审 knife 与官方 C 验证器 metamath 的组合，并在同一交付字节和错误语料上验证后再变更 L4 策略。

失败时保留原始压缩字节。若定位到定理，恢复其环境并以普通 RPN 和逐步来源映射重放。两条路径均失败时报告最早可定位的证明步骤；仅压缩失败时报告编码差异；缺少定理标签时报告工件级错误。发布快路径可关闭逐步映射，定位索引与重放所需输入的开销单独计量。

## 7. 实施顺序与验收

1. **基线与发布裁判。** 固定一个真实下游长定理、一个 helper、候选序列、硬件和工具版本。保存普通单体摘要、预期导出及依赖、双验证结果，建立独立公理审计的有效和无效样例。分段测量加载、编译、链接、发射及验证。
2. **最小 Python 切片。** 单会话、单目标，支持 replace_steps 和 fill_hole。比较 A 每次冷构建、B 常驻且重查整个目标切片、C 在 B 上仅增加线性 RPN 前缀缓存。待实测收益后再评估作者 DAG 到多个 RPN 区间的增量索引。退出条件为热路径完整重建次数为零、未变化前缀可复用、目标判定与对照一致，最终干净重建可复现。
3. **扩展与实测。** 再加入去重、并行、取消和资源预算；单独评估普通与压缩发布。报告首次可靠诊断 p50/p95、不同候选吞吐、重查步数／编辑步数、缓存命中、峰值内存和最终双验证耗时。模型耗时另计。提案中的 1–5 ms、5–10 倍压缩和约 40 秒历史观察均待固定语料复测。
4. **可选 PyO3。** 在 C 的 profile 中选择一个热点，以整批 patch 或定理切片跨语言调用，复用常驻数据。对相同工作负载做 Python/Rust 差分；只有端到端收益可重复、正确性与确定性通过，才扩大迁移。

### 首批回归用例

| 输入或扰动 | 预期可观察结果 |
|---|---|
| 修复后缀一步；同时开两个含不同同名 lemma 的会话 | 复用有效前缀，签名彼此隔离，最终陈述与完整脚本一致 |
| N4 类作用域失效、N6 类浮动输入互换 | 标出失效引用或首次可观察到公式不匹配的规则及期望／实际输入 |
| 必选假设交错、跨模块 DV 违规、目标使用辅助变量 | 恢复声明顺序；两条路径都拒绝违规替换，都接受合法辅助变量 |
| 破坏 helper 证明而保留契约；另测引入禁止依赖 | 调用方局部结果可复用；分别由完整验证和依赖审计拒绝 |
| 取消旧尝试、乱序完成、分别保留已具象及含元变量的 hole | 旧结果不能提交；仅已具象者可建立临时栈检查点，两者均不得通过 L2 |
| 一致改名变量及局部假设标签；另测换类型码、删前提或必选 DV、去标记后注入桩 | 首例通过，其余由独立公理审计拒绝 |
| 深度超过 5000 的证明、共享子树、更换符号分配顺序、索引 20/21 | 无递归溢出；固定输入得到相同字节；20/21 分别编码为 T/UA |
| 已有 A → B，候选 B 引用仍有旧契约的 A | L2 发桩前报告 B → A → B，不产生临时通过记录 |
| 篡改反向索引，普通重放通过 | 归为编码故障，保留失败字节 |

## 8. 评审与兼容

评审优先确认契约规范表示、L2 等价的前提、发布允许的公理帧来源，以及可重放的基准语料。沿用现有脚本和项目验证入口，实验能力通过显式选项接入；首轮格式带版本号。各实现 PR 说明输入／输出、不变量、正常与对抗测试、确定性及诊断证据。正式发布按既有标签与 CI 流程办理。[贡献指南](../CONTRIBUTING.md) · [工程约定](../AGENT.md) · [发布政策](../RELEASE.md)

## 9. 实施验收记录（2026-12-10）

性能实验的核查基线为 ProofScaffold `c3f3387` 和 Proof Lab `5c568f4`。以下结论适用于固定输入及所列用例。

| 第 7 节阶段 | 验收判断与依据 |
| --- | --- |
| 1 · 基线与发布裁判 | 已验收。5,117 步的 `minimp-syllsimp` 和 helper `mp2b` 有固定输入、导出、公理策略、单体摘要、分段计时及双验证记录。[复现命令和结果](../benchmarks/project030/README.md) |
| 2 · 最小 Python 切片 | 已验收。A 冷构建、B 常驻重查、C 前缀复用使用固定候选。B/C 热检查在已有会话内运行；提交后的冷重建另行比对摘要。[基准](../benchmarks/project030/README.md) · [冷重建测试](../tests/feature/test_workspace_integration.py) |
| 3 · 扩展与实测 | 固定语料已完成实测，九项首批回归均有测试证据。已记录去重、并行、取消、预算、诊断延迟、吞吐、重查步数、内存和普通／压缩发布。24 个挂起槽位的对照覆盖 576 个终态；已测挂起时 PSS，并另行记录编辑与恢复阶段的进程 RSS 峰值。两个定理的恢复峰值中位数从默认模式的 51.54／52.97 MiB 降至紧凑模式的 40.17／40.53 MiB。[阶段测量与限制](https://github.com/epistemic-frontier/proof-lab/blob/9c8420d7402937b2692a22d4a52d8707cea02b2c/tasks/task_06_dining_cryptographers/reports/project030-window.md#worker-rss-peaks-during-editing-and-resumption)[Task 06 报告](https://github.com/epistemic-frontier/proof-lab/blob/5c568f46d1324d7262e40655769c32c51e4dddb4/tasks/task_06_dining_cryptographers/reports/project030-window.md) |
| 4 · 可选 PyO3 | 首个按检查点分块的原型已完成差分验收。Task 06 两个定理的混合候选往返耗时分别为 Python 的 58.7 和 54.6 倍（六组成对比值的中位数）。576 个终态与归档一致，两种模式的最终单体和冷重建摘要相同，双验证均通过。此原型仅作复现，生产路径继续使用 Python，暂停扩大原生迁移。[对照与边界](https://github.com/epistemic-frontier/proof-lab/blob/196fe7b238b3f8ace4d99c78d4bc5cc66d0651ca/tasks/task_06_dining_cryptographers/reports/project030-window.md#python-and-pyo3-checkpoint-block-replay) |

在 25 个操作数替换候选上，C 在编辑点前重查 714 步，编辑点至诊断执行 19,139 步。[前后缀工作量](../benchmarks/project030/README.md#work-before-and-after-the-first-changed-instruction)

### 首批回归的证据与缺口

| RFC 输入 | 可观察结果与证据 |
| --- | --- |
| 后缀修复、同名签名隔离 | 前缀复用，两个会话的签名隔离。 [test_incremental_attempt](../tests/feature/test_incremental_attempt.py) |
| N4 作用域、N6 输入次序 | 失效引用被拒绝，首次可观察的前提不匹配定位到规则。 [test_incremental_attempt](../tests/feature/test_incremental_attempt.py) |
| 假设交错、DV、辅助变量 | 分别覆盖交错帧、跨模块 DV 和目标桩重放。 [test_compressed_emit](../tests/linker/test_compressed_emit.py) · [test_module_disjoint_contract](../tests/linker/test_module_disjoint_contract.py) · [test_incremental_attempt](../tests/feature/test_incremental_attempt.py) |
| helper 证明变坏或引入禁止依赖 | 已覆盖未改导出的传递依赖复审。同一用例先双验证底座，再损坏 helper 的证明；调用方零步命中缓存，两个完整验证器均拒绝新工件。[组合回归](../tests/feature/test_workspace_integration.py) [test_dependency_workspace](../tests/feature/test_dependency_workspace.py) |
| 取消、迟到结果、两种 hole | 撤销或过期的候选不能提交，开放 hole 不能形成闭合证明。 [test_candidate_queue](../tests/feature/test_candidate_queue.py) · [test_incremental_attempt](../tests/feature/test_incremental_attempt.py) |
| 帧改名、篡改、额外公理 | 独立审计接受一致改名，拒绝未获批或改变的帧。 [test_axiom_audit](../tests/feature/test_axiom_audit.py) |
| 深证明、共享、稳定排序、20/21 | 6,000 层链、两组符号 ID、共享子树与混合进制边界均有断言。 [test_compressed_emit](../tests/linker/test_compressed_emit.py) |
| 候选或并发提交成环 | 检查环路径，合并相反方向的边时只允许一次提交。 [test_dependency_workspace](../tests/feature/test_dependency_workspace.py) |
| 压缩反向引用损坏 | 将第二个保存结果的引用改指第一个有效槽位，两个验证器均拒绝；单定理普通重放通过，诊断为编码故障，失败字节完整保留。[组合回归](../tests/feature/test_workspace_integration.py) [test_compressed_replay](../tests/driver/test_compressed_replay.py) · [test_mmverify](../tests/feature/test_mmverify.py) |

来源定位按入口验收。Task 04 的作者源码修复保留 Python 位置；仅有发射字节的重放使用定理标签和 RPN 偏移。[Task 04 源码修复](https://github.com/epistemic-frontier/proof-lab/blob/5c568f46d1324d7262e40655769c32c51e4dddb4/tasks/task_04_hats/reports/project030-source-repair.md)

### 结项复核

结项基线为 ProofScaffold `2f500cc` 与 Proof Lab `4adf631`。按仓库的完成条件，第 4–6 节给出各检查阶段的输入、输出和不变量，上表列出正常、对抗、确定性和诊断回归。Python 增量流程通过固定语料验收；可选 PyO3 原型触发第 7 节的性能停止条件。[仓库完成条件](../references/003_roadmap-methodology_v2.md#8-definition-of-done-dod)

在新目录中使用固定底座、独立策略和归档的两个 Task 06 修复重新执行 `integrate`。交付的单体为 993,150 字节，SHA-256 为 `25254758059b41ea591dd6e2b7b122b02f22440c3ee74eb114e3113abe18eb7b`。冷重建复现相同摘要，审计核对了 58 个公理帧和 6 个导出帧，mmverify 和 knife 均通过。验证记录与归档一致。[机器可读验收记录](https://github.com/epistemic-frontier/proof-lab/blob/4adf631bc18a8f9a8b4ded700698f2acce2bafa4/artifacts/task_06/project030-middle/native-comparison.json)
