# 在提交前审查 Metamath 的改动

[英文规则表](pr-review.md) · [复算脚本](../benchmarks/project033/README.md#historical-review-controls) · [包级规则](package-lint.md)

最值得先看的情形，是一条定理一个字也没改，所依赖的公理却变了。

在 [set.mm #5542](https://github.com/metamath/set.mm/pull/5542#discussion_r4288846481) 的 48,082 条同名定理中，19 条改动了结论或证明，15 条的公理依赖随之变化。另有 **90 条**正文未动，依赖也发生了变化。以 `acsinfd` 为例，旧证明经 `acsmap2d` 调用 `acsmapd`，用到了 `ax-inf2` 和 `ax-reg`。这三条里只有最后一条改了正文。按调用关系向上追，能把许多条提醒归到同一处改动。

## 只检查本次改动引入的问题

在安装了本分支开发版的环境里，进入数据库根目录。已有统一格式的补丁时，在改动前的工作树运行第一条。已检出 PR 分支时运行第二条。手头只有两个版本时用第三条。

```sh
skfd lint --review-patch pr.diff
skfd lint --review-patch pr.diff --patch-head
skfd lint --review-delta before.mm after.mm
```

在 CI 中检出 PR 的实际提交，并取到目标分支的共同祖先。以下 Bash 示例假定目标分支为 `origin/develop`。替换为本次 PR 的目标分支即可。

```bash
set -o pipefail
git diff --no-ext-diff --no-renames --full-index origin/develop...HEAD -- set.mm changes-set.txt |
  skfd lint --review-patch - --patch-head --fail-on-new
```

- 默认检查 RV001–RV007、RV009、RV022–RV026、RV032 及生效的包级规则。补丁模式遇到同目录的 `set.mm` 和 `changes-set.txt` 时还检查 RV027–RV029，即使只改了其中一个文件。两个独立版本可用 `--review-changes old/changes-set.txt new/changes-set.txt` 指定表。
- 如只阻止新增的禁用依赖，追加 `--review-rule RV026`。加 `--review-advice` 只为新增冲突搜索替换证明。显式指定内置规则会替代默认选择。`--review-rule RV010` 可另看公理依赖的增减，包括依赖减少。`--review-usage` 还会提示修订记录和可新增的承诺。
- 静态检查失败或补丁不匹配时返回非零。旧版须能通过静态检查，否则无法建立基准。`--fail-on-new` 还会在有新增提示或规则跳过时返回非零。空差异、只有无关文本的差异正常通过。`--json` 输出逐项证据，`--sarif` 将新增提示标记为 `baselineState: new`。

### “新增”怎样判定

按规则、标签和具体问题比较，保留重复次数。只移行、只改写周围文字、已经修复的问题都不会重报。某条定理违反同一条禁用承诺，换一条路径仍算旧问题。反过来，改动一个引理就可能让未改动的调用方违反承诺。RV026 的 `evidence.first_change` 给出一条证据路径上的首个新增调用，或新增的承诺。位置指向声明起始行。若有多条路径，这个位置未必是唯一修复点。

例如，撤销下文 `iset.mm` 的 `eqabbw` 修复，新增的两项冲突分别位于 `eqabcbw` 和 `ab0w`。正向应用同一修复，新增冲突为零。另一个例子是 [#4950](https://github.com/metamath/set.mm/pull/4950)，新版全量审查仍有 9 处 RV022 提示。只选 RV022–RV026 做增量审查，结果为零。默认选择还给出两条关于标签改名的提示，分别是 RV004 和 RV029。

### 输入范围

命令只读源文件，用临时副本还原另一侧。支持 UTF-8 统一文本差异、标准 Git 路径和 `/dev/null` 创建或删除。要求补丁的坐标、上下文和所附 Git 对象号匹配。请用 `git diff --no-renames` 输出，排除二进制差异和纯权限变化。对独立的多份 `.mm` 自动逐个比较。改动被包含文件时请指定完整入口，例如 `skfd lint --review-patch pr.diff main.mm`。入口未覆盖的 `.mm` 改动会报错。项目配置和已安装依赖取自当前环境。

首次运行仍读取两侧的上下文。重复审查可用 `--review-cache .skfd-review-cache` 复用分析结果，用 `--review-cache-stats` 查看复用量。该模式由 Python 后端执行。证明有效性仍需验证器判定。

## 查看两版之间的全部依赖变化

在此分支安装开发版。准备两个版本的数据库，含有 `$[ ... $]` 时分别保留各自目录结构。

```sh
uv sync --locked --extra dev
uv run --frozen skfd lint --review-base before.mm after.mm
uv run --frozen skfd lint --review-base before.mm after.mm --json > review.json
uv run --frozen skfd lint --review-base before.mm after.mm --sarif > review.sarif
```

先看 `diagnostics` 和 `review[0].skipped`。静态检查失败会阻止相应审查。证据不足时会说明原因。在 `--review-base` 模式下，建议不改变退出码。可用 `--show-backend` 查看本次选择的后端。新增规则由 Python 路径执行。通常的 `--review` 输出保持原样。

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

## 注释说没用，证明真的没用吗

```sh
skfd lint --review-usage set.mm --json
skfd lint --review-base old/set.mm --review-usage new/set.mm --json
skfd lint --review-base old/set.mm --review-changes old/changes-set.txt new/changes-set.txt new/set.mm
```

这三个例子分别检查单库声明、前后版本的证明和修订记录、变更表与数据库。后两个选项可以合用。单独指定 `--review-base` 仍选择 RV009 至 RV012。要同时看某条原有规则，可加 `--review-rule`。

以 [iset.mm 的 eqabcbw](https://github.com/metamath/set.mm/blob/633dcff125972c61cb066e9ffc226895db38858c/iset.mm#L20603) 为例，`$( $j usage 'eqabcbw' avoids 'df-clel'; $)` 表示这份证明没有用到 `df-clel`。RV026 给出了一条实际调用路径。

`eqabcbw → eqabbw → eqabb → abid1 → eqabi → eqabdv → clelsb1 → eleq1 → df-clel`

[ab0w](https://github.com/metamath/set.mm/blob/633dcff125972c61cb066e9ffc226895db38858c/iset.mm#L31451) 又调用了 `eqabcbw`，两条提示共享同一段路径。修改底层证明后需要重算，仍可能有别的路径。Metamath C 对三个数据库的 71,289 条证明全部验证通过。这里要核对的是依赖声明。能否找到避开这个定义的另一份证明，仍是另一个问题。

| 规则 | 触发条件和证据 |
| --- | --- |
| RV022–RV025 | 目标与前一条断言不符或缺少相邻断言、指令格式超出支持范围、重复声明或成员、找不到断言。每条提示有源位置。 |
| RV026 | 从指令指定的 `$p` 沿实际调用到达禁用的 `$a`。完整路径见 `evidence.path`，各步声明位置见 `path_sites`，SARIF 也可逐步跳转。位置不规范仍按所写标签核验。 |
| RV027 | 新增的显式映射中，同一日期的同一旧名指向多个不同新名。保留每个目标的行号，供核对是否有意拆分。 |
| RV028 | 新行的旧名在旧库中找不到，或新名在新库中找不到。补登历史也可能触发。 |
| RV029 | 正文区删除了断言，或同名断言从有标记的 mathbox 移到正文区，新增记录未能逐项对应。 |
| RV030 | 同名定理的结论或证明有改动，所选公理依赖发生变化，又没有新增 `Revised by` 或 `Proof shortened by` 记录。 |
| RV031 | 在这样的改动中去掉了仍存在的依赖，尚未用 `usage` 保护。与是否已有署名记录分别判断。 |
| RV032 | 定理和受保护的 `$a` 还在，旧声明消失或失效。区分仍然避开与重新使用，后者给出路径。 |

仅解释语句之间、以 `$j usage` 开头的单指令注释。每个标签用单引号括起，标签之间用空白分隔，以分号结束。`usage_checks.commands` 是出现次数，`checked_pairs` 是可核验的不同标签对数。格式不支持或只能核验一部分时，查看 `incomplete` 与 `skipped`。对比两个版本时，RV026 只报告新增冲突。`--review-base` 的摘要分别计入当前的全部冲突与延续的冲突。补丁和增量模式下，`violations` 只计新增冲突，`new_incomplete` 统计含新增未核验项的指令数。RV030、RV031 默认只看 `ax-`，可改前缀。RV026、RV032 始终依据指令明确点名的 `$a`，包括定义和语法公理。

变更表须提供前后两个普通 UTF-8 文件。只读 `DONE:` 之后可识别的日期行。按日期、旧名、去向及重复次数抵消旧记录，忽略说明和空白。`[same]` 和 `[--same--]` 表示保留原名，横线表示删除。RV029 对同名迁移还识别 `prefix* [same]` 和旧版同文件、同一 mathbox 内的正向闭区间 `~ FIRST to ~ LAST`。整节迁移说明没有逐项列出成员，按原 mathbox 合并提示，证据中保留所有标签。mathbox 内改名后移出、自由文字中的成员关系仍须人工核对。RV029 的文本示例较多时，批量清理的 `OLD` 后缀标签排在其他改动之后。JSON 与 SARIF 保留全部位置。

在 [#5257](https://github.com/metamath/set.mm/pull/5257) 中，变更表写成 `t1e1ALT`，数据库迁出的标签是 `1t1e1ALT`。RV028 和 RV029 分别从两侧给出线索。[#5289](https://github.com/metamath/set.mm/pull/5289) 随后更正了该行。参见[完整回放方法](../benchmarks/project033/README.md#usage-and-change-log-controls)。

## 有冲突，能不能只换证明

```sh
skfd lint --review-advice set.mm
skfd lint --review-donor set.mm iset.mm --json
```

第一条查本库中结论逐字相同的较早断言。第二条再把指定文件中同名定理的证明当作线索，目标库是最后的 `iset.mm`。两条都会检查 `$j usage`。需要一个已链接的 `.mm` 入口，使用 Python 后端。命令只读源文件。默认审查不做这项搜索。

在[固定版本](https://github.com/metamath/set.mm/commit/633dcff125972c61cb066e9ffc226895db38858c)，`iset.mm` 的 `eqabcbw` 和 `ab0w` 都经 `eqabbw` 到达 `df-clel`。另一库的 `eqabbw` 用到了目标库没有的 `sbievw`。现有互异条件 `$d ps x $.` 允许用 `nfv` 证明 `F/ x ps`，再把这个前提交给 `sbiev` 或 `sbie`。两个方案各自只替换 `eqabbw` 的证明，均经 Metamath C 验证全部 16,615 个证明，209 对承诺均满足。

`set.mm` 中，`axregszf` 经 `n0` 和 `disj1` 两条分支用到 `df-clab` 和 `df-cleq`。直接引用 `zfregs` 会命中 12 项禁用依赖。已有的 `axregscl` 满足这两项限制，但结论是展开的量词式。建议保留它作为审查起点。搜索空结果本身无法证明必要性。

### 如何读建议

- `review[0].advice.conflicts` 在补丁或增量模式只列新增冲突。其他模式列出当前全部冲突。`first_hops` 是能到达禁用标签的全部直接调用。`guarded_helpers` 是已经声明且满足同一限制的直接调用。`sites` 是选定路径上纳入搜索的定理。
- `proposals` 中每条独立使用。只将 `site` 的 `$=` 与 `$.` 之间换成 `proof`，再验证全库。`bridge` 用供体引理的形参说明缺失调用如何转换。`removes` 是修改点减少的 `$a`，`resolves` 是重新计算所有调用方后消失的冲突对。原 RV026 提示仍然保留。SARIF 将对应数据放入结果的 `properties`。
- `rejected` 说明拒绝原因。`forbidden` 列出扩大依赖的候选会命中的修改点自身的禁用项。检查 `usage_checks.incomplete` 及 `skipped`，未解析的承诺不计入复核。

局部重放只信任目标库较早断言的契约。它用原定理的必需假设及互异条件检查实际输出的压缩证明，拒绝增加任何传递 `$a` 依赖的方案，包括语法公理和定义。跨库复用要求结论和有序假设的公式相同，可改假设标签。最多补一种缺失调用，最多用一次无实质假设的断言经变量改名补一个前提。不搜索可选哑变量。每条路径取前 16 个修改点，总计最多 128 处。每处各试至多 16 个本地方案和 16 个供体转换，供体最多 4,096 步，展开另有限额。`truncated` 标出触及上限的运行。未触及上限也只覆盖上述搜索范围。

## 一千次合并的回放范围

按固定提交的第一父链逐次比较 `set.mm` 与 `changes-set.txt`。RV022 至 RV025、RV027 至 RV029 共在 173 个 PR 中产生 1,005 条提示。其中 704 条是删除 `OLD` 后缀标签。单独移开这类记录后，还有 107 个 PR、301 条提示。不能把批量清理都计作漏记。也不能只查改过变更表的 PR。575 次只改数据库、未改表的合并中，RV029 还标出了 27 个同名迁出和 110 个未带 `OLD` 后缀的删除。

RV026 的全库对照使用上述固定版本。RV030 至 RV032 使用选定的前后版本及小型回归用例。各组覆盖范围不同。

## 编辑惯例按库选用

```sh
skfd lint --review-base before.mm --review-rule RV013 --review-rule RV014 after.mm
skfd lint --review-rule RV019 --review-rule RV020 --review-rule RV021 set.mm
```

RV013 与 RV014 分别检查已知类型的排列和单字母集合变量顺序。RV015 提醒核对改动证明后的署名记录。RV016 检查只服务于一条断言的 `$e` 标签前缀。RV019 至 RV021 涉及 ALT 说明开头、贡献记录次序和正文中的 GitHub 议题链接。历史惯例有例外，这几类都须主动选择。

包作者还可通过 `avoid-dependency` 声明不推荐的导出项。普通 `--review` 将沿使用方的本地引理追踪到该项。来源歧义会明确报告。显式选择内置规则时不运行继承策略。

这些用例来自已知的审查意见，可用作回归检查。这些结果没有测量 100 个或 1,000 个 PR 的自动审查召回率。
