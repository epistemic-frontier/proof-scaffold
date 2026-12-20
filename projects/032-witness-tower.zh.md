# 项目 032 · 用见证塔筛选引理和规则

[English](032-witness-tower.en.md) · [前提重数](032-proof-cost.zh.md) · [引理发现](032-lemma-extraction.zh.md)

2026 年 12 月 19 日 · 本地研究版

一条证明路径转回同一个问题时，终点、权重和产生它们的标架可能分别发生变化。先确定调用者必须保留到哪一层，再判断共用、输送和反证各自是否适用。通过筛选的规则仍按现有的高度、展开工作量或前提重数排序。

## 如何运行

```sh
skfd proof-cost witness examples/witness/ray.json
skfd proof-cost witness examples/witness/turn.json
skfd proof-cost witness examples/witness/mid.json
skfd proof-cost witness examples/witness/block.json
skfd proof-cost witness examples/witness/repair.json
```

探查命令只读取给定的图，`snapshot_checked=false`。实际提取要传入固定的完整数据库。随附例子对应 set.mm 与上一轮 balanced 后缀拼接得到的字节，SHA-256 为 `d419060e5b0d8d17d3a5b62aa6dbccea268c0f71d95797ce843d8f43c64613c9`。

```sh
skfd proof-cost extract "$DB" --minimum 2 --depth 12 --limit 1 --witness examples/witness/mid.json
skfd proof-cost extract "$DB" --minimum 2 --depth 12 --limit 1 --only ppmid1 ppmid2 --align-roots
skfd proof-cost extract "$DB" --minimum 2 --depth 12 --limit 1 --only ppmid1 ppmid2
```

第二行独立打开有序树根对齐。第三行保留原算法。三者共用预算、成本核算和验算。另加 `--shrink-bytes` 会强制要求字节数也下降。使用 `--output` 时只允许新建文件。完整格式见[使用说明](../src/skfd/skills/proofscaffold-prove/references/witness.md)。

## 共用条件

用有限集合表示候选，图上的每条边给出一个置换。以顶点 0 为根，沿生成树计算到各顶点的输送 $U_v$。若本层的前缀投影为 $\pi$，上一层存活的根值集合为 $S$，则本层存活集等于

$$
\pi^{-1}(S)\cap\bigcap_v U_v^{-1}(C_v)
\cap\bigcap_{e:v\to w\ {\rm 非树边}}
\operatorname{Fix}(U_w^{-1}T_eU_v).
$$

第一层省去第一项。树上所有选择都由根值决定，非树边给出余下的全部条件。因此取公共不动点在这个有限模型内是充要的。不同路径只需分别存在答案时，应把它们放在各自分支。不能把这种场景编码成共享一个内层变量。

可选的最后一层把同一根值对应的所有标架写成坐标三元组 $[p,m,q]$。逐行求解 $m=sp+tq$，要求 $s+t=1$ 且两权重非负。检验整条射线的正缩放时，要求所有坐标共用一个正因子，经过点与终点保持不变。各行取全部解、单一解或空集。单行不可行，或两行强制的权重不同，便足以解释失败。正权重冲突会给出比值相除所得的回路乘子。边界冲突免除法处理。

## 两组例子

| 输入 | 最深可共用层 | 结果 |
|---|---|---|
| A4 同向缩放 `ray` | 输送后权重 | 终点为 $V$，标架因子 $1/2$，半权重变成 $(2/3,1/3)$ |
| A4 旋转 `turn` | 无向直线 | 同一条直线上的两端被半转交换 |
| A10 两条对角线 `mid` | 原权重 | 两次都用 $(1/2,1/2)$，开放变化的端点与证明参数 |
| A10 最后一段 `block` | 已选端点对 | $a=b=11/5$ 时，回路乘子 $1/400$，第二权重差 $19/21$ |
| 放宽盘的范围 `repair` | 原权重 | $(6,6)$ 与 $(10,4)$ 各自有解。这两组端点不在原盘内 |

A4 的 8 个目标中有 40 个普通重复模式。3 个已有同族陈述，37 个没有足够多获益调用者。A10 对角线中，原算法省 119 条，加入按分支深度对齐后省 133 条，后缀从 31,443 降到 31,310，增加 735 字节。对齐单独开启时输出相同。净增的 14 条来自结构搜索。见证检查负责决定这种共享是否符合所声明的目标。最后一段的拒绝限定于需要同一对权重的提取请求，仍可单独研究各自的局部引理。

## 适用边界

调用者声明候选域、投影、边、标架与规则要求。系统不从任意 Metamath 公式推断这些数学语义。有限域穷尽性和标注与原定理的对应关系须另行检查。回路与坐标矛盾可以给出某个共享要求的反例。将结果升级为否定定理，仍需满足反证规则的全部前提。

`rules` 中的正向条件指定必须可达的层。负向条件指定首个失败层和具体原因，要求此前可行的每个前缀都以同一原因失败。不同原因混杂、局部许可为空、后续层无值都不会单独触发统一的反证规则。缺少标注的规则不参与候选排序。规则仍须同一有序接口并在使用处可见。若没有满足 `--nonincrease` 的安全替代，返回空选择。无此文件时保留原行为。

从区间定义自动恢复共享关系的结果见[量词作用域实验](032-quantifier-scopes.zh.md)。
