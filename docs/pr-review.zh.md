# 在提交前审查 Metamath 的改动

[英文规则表](pr-review.md) · [复算脚本](../benchmarks/project033/README.md#historical-review-controls) · [包级规则](package-lint.md)

最值得先看的情形，是一条定理一个字也没改，所依赖的公理却变了。

在 [set.mm #5542](https://github.com/metamath/set.mm/pull/5542#discussion_r4288846481) 的 48,082 条同名定理中，19 条改动了结论或证明，15 条的公理依赖随之变化。另有 **90 条**正文未动，依赖也发生了变化。以 `acsinfd` 为例，旧证明经 `acsmap2d` 调用 `acsmapd`，用到了 `ax-inf2` 和 `ax-reg`。这三条里只有最后一条改了正文。按调用关系向上追，能把许多条提醒归到同一处改动。

## 从一次提交开始

在此分支安装开发版。准备两个版本的数据库，含有 `$[ ... $]` 时分别保留各自目录结构。

```sh
uv sync --locked --extra dev
uv run --frozen skfd lint --review-base before.mm after.mm
uv run --frozen skfd lint --review-base before.mm after.mm --json > review.json
uv run --frozen skfd lint --review-base before.mm after.mm --sarif > review.sarif
```

先看 `diagnostics` 和 `review[0].skipped`。静态检查失败会阻止相应审查。证据不足时会说明原因。规则给出的建议不改变退出码。可用 `--show-backend` 查看本次选择的后端。新增规则由 Python 路径执行。通常的 `--review` 输出保持原样。

| 默认差分规则 | 读结果时要注意什么 |
| --- | --- |
| RV009 互异声明覆盖 | 比较每一对变量。证据是当前作用域内仍生效的早先声明。支持多条合并覆盖。 |
| RV010 公理依赖差分 | 对同名定理列出新增、消失的公理及各自的直接调用证据。`body_changed` 记结论或证明变化，`frame_changed` 另记调用条件的变化。 |
| RV011 引理使用 | 分开统计调用者数和实际调用次数。任一版本不超过两个调用者就显示。用 `--review-caller-limit all` 展开。 |
| RV012 相近定理 | 保持结论、浮动假设的位置和公式、实质假设的重数及必要互异条件，报告与最早同类定理的前提排列或公理差异。 |

[#5601](https://github.com/metamath/set.mm/pull/5601#discussion_r4623981511) 在同一行保留旧的 `$d r x y R $.`、`$d r x y S $.`，追加 `$d P x y $.` 和 `$d S x y $.`。逐行检查会把前两条也当作新增。按声明比较，只有最后一条重复。新旧版本中次序问题按所属断言和声明内容抵消，换行不影响结果。调整断言位置可能改变归属。

## 两类值得单独问的问题

```sh
skfd lint --review-dv reu6f set.mm --json
skfd lint --review-axiom-bound 'nmounbseqiALT=@nmounbseqi,-ax-cc,+ax-reg,+ax-ac2' set.mm --json
```

**RV017 查这份证明到底读了哪些互异条件。** 在 [#5519](https://github.com/metamath/set.mm/pull/5519) 的审查前版本，`reu6f` 首次要求 `x` 与 `y` 互异是在第 65 步调用 `19.28v`。临时删去这一对，Metamath C 在同一步拒绝证明。这个例子没有可删项，正面证据仍见 `dv_usage`。另一例 `ac6g` 在 [#5542](https://github.com/metamath/set.mm/pull/5542) 审查前有 26 对条件，固定证明用到 10 对。临时同时去掉其余 16 对后，整库复验通过。一般情况下，别的断言仍可能需要这些条件。

**RV018 查实际依赖有没有越过给定上界。** 第二条命令直接表达了[审查者的要求](https://github.com/metamath/set.mm/pull/5542#issuecomment-6203543534)。以同版本 `nmounbseqi` 的公理集合为准，去掉 `ax-cc`，允许再用 `ax-reg` 和 `ax-ac2`。也可写成 `'myproof=ax-1,ax-2,ax-mp'` 直接列出允许集。查看 `axiom_bounds` 中的实际集合、允许集合、超出项及调用证据。三个历史版本都在上界内。

公理按 `$a` 的标签前缀选取，默认 `ax-`。重复指定 `--review-axiom-prefix` 可以自定范围。同一标签下改写公理内容，集合可能不变。以上检查不证明逻辑独立性或依赖最小性。涉及跨包依赖时，先对链接后的单库执行。任何改动仍需单独验证。

## 编辑惯例按库选用

```sh
skfd lint --review-base before.mm --review-rule RV013 --review-rule RV014 after.mm
skfd lint --review-rule RV019 --review-rule RV020 --review-rule RV021 set.mm
```

RV013 与 RV014 分别检查已知类型的排列和单字母集合变量顺序。RV015 提醒核对改动证明后的署名记录。RV016 检查只服务于一条断言的 `$e` 标签前缀。RV019 至 RV021 涉及 ALT 说明开头、贡献记录次序和正文中的 GitHub 议题链接。历史惯例有例外，这几类都须主动选择。

包作者还可通过 `avoid-dependency` 声明不推荐的导出项。普通 `--review` 将沿使用方的本地引理追踪到该项。来源歧义会明确报告。显式选择内置规则时不运行继承策略。

这些用例来自已知的审查意见，可用作回归检查。它们不能给出全部 100 个 PR 的自动审查召回率。
