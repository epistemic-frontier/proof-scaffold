# 同时选择见证坐标与共享引理

本实验接续[从规则发现反向运动](032-witness-reversal.zh.md)。一条规则有两个至四个可见命题变量、一个只在前提中出现的隐藏变量、两至四项前提，无相异变量条件。程序支持 `ph ps ch th ta` 和相应的 set.mm 命题逻辑规则。外部对合加上恒等必须闭合成群。

```sh
skfd proof-cost scope basis.mm
skfd proof-cost coherent-study basis.mm --source sylan9bb sylan9bbr 3bian12i --certificate --output coordinates.mm
skfd proof-cost coherent-study basis.mm --source sylan9bb sylan9bbr 3bian12i --also-prove '( ( ch <-> ( ta <-> ( ph <-> ( ch <-> ps ) ) ) ) <-> ( ph <-> ( ta <-> ps ) ) )' --output shared.mm
```

`witness_scopes` 与 `proof-cost scope` 在 `coherent_lifts` 下给出多生成元情形的候选数。实际计价和证明生成由 `coherent-study` 完成。`--sha256` 可以锁定输入。输出是原库的追加片段，必须使用新路径。

## 闭路和坐标

可逆的布尔见证输送都可写成 $u\mapsto u\oplus c_g(x)$。逐轨道检查纤维双射和全部乘法关系，再组合轨道解。输入的可见变量从低位向高位排列。每个非恒等动作生成一次规则应用，每对非恒等动作生成一条无条件合成恒等式。三种模式均在所有赋值上要求合成律。

- `action` 允许稳定子交换同一纤维里的见证。
- `admissible` 要求每个非空纤维的稳定子作用平凡。
- 默认的 `coordinates` 把该条件扩至全部布尔赋值。

在一条轨道上选代表 r。令 $b(gr)=c_g(r)$，当且仅当稳定子的翻转全为零时该式良定义。于是 $b(gx)\oplus b(x)=c_g(x)$。`coordinates` 把每条轨道的基点取为零。`frame.invariant_bit` 表示同一个提升下的短读数 $u\oplus b(x)$，允许逐轨道改变常数。展示公式的长度独立于证明图的指令数。

## 成本及可复验范围

每个真值表采用固定语法。前提支持按基数最小、原次序优先选择。证明器在直接引用、等价推理、条件推理、已有合约和分类讨论之间选择。`--encoding polynomial` 和 `factored` 提供对照。`--also-prove` 可反复加入独立必证公式。

一个规范化节点出现 n 次时，内联体成本 B，调用含参数成本 C。若节点本身是必证恒等式，置 r 为 1，辅助引理置 0。正次数的总价为 $\min(nB,B+(n-r)C)$。另计每次原规则应用的私有指令。节点须保持证明角色、前提次序和目标，只允许变量双射改名。`--premise-cost N` 每条原前提到重建前提的依赖另收 N。原始指令数看 `delta`，加权值看 `weighted.objective`。

`--sharing` 的四种策略是全部内联 `inline`、按规则各自优化 `separate`、先固定局部结果再共享 `local-then-share`、默认全图联合优化 `dag`。分支限界对未选节点的每次使用按体和调用中的较小值给下界。预算耗尽报错。追加后重新验证整库并逐条实测指令数。

上述三条规则在命题逻辑切片上共有 4,096 组全域坐标提升。基础目标最少 1,961 步。加入示例中的既有恒等式作为待证目标，`3bian12i` 最优读数从 `ps XOR ta` 转为 `ps XOR ph`。先固定再共享需 2,245 步，联合优化需 2,055 步。固定完整快照和切片给出同一段联合证明。最优性以所列有限候选和固定证明语法为限。命令不会改动原证明，也不保证能把新增引理移至库中更早的位置。
