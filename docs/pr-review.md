# Review a Metamath change

[中文简明指南](pr-review.zh.md) · [Analysis API](analysis.md) · [Package policy](package-lint.md) · [Reproduction](../benchmarks/project033/README.md#historical-review-controls)

## Only issues introduced by the PR

Run one of these commands from the database root with the development version
installed. Supply the base tree for the first command, the patched tree for
the second, or two independent snapshots for the third.

```sh
skfd lint --review-patch pr.diff
skfd lint --review-patch pr.diff --patch-head
skfd lint --review-delta before.mm after.mm
```

For CI, check out the PR head and fetch enough history for the merge base.
Replace `origin/develop` with the target of the PR.

```bash
set -o pipefail
git diff --no-ext-diff --no-renames --full-index origin/develop...HEAD -- set.mm changes-set.txt |
  skfd lint --review-patch - --patch-head --fail-on-new
```

- The defaults include RV001–RV007, RV009, RV022–RV026, RV032 and active
  package policies. A patch involving `set.mm` or its sibling `changes-set.txt`
  also selects RV027–RV029 when the table exists. With two snapshots, add
  `--review-changes old/changes-set.txt new/changes-set.txt` to include the table.
- Use `--review-rule RV026` to limit the gate to new forbidden dependencies.
  Explicit built-in selection replaces the defaults. Add `--review-advice` to
  search for replacements only for new conflicts. `--review-usage` includes
  history checks. Request `--review-rule RV010` separately to see all support
  changes, including reductions.
- Both versions must pass static lint. Bad input, an unusable base or a static
  error returns nonzero. `--fail-on-new` also returns nonzero on new findings
  or skipped checks. An empty diff or a text-only change outside the supported
  files yields an empty review. JSON includes evidence. SARIF marks new results
  with `baselineState: new`.

Match issues by rule, label and subject, preserving repeated occurrences.
Line shifts, resolved issues and a different path to the same forbidden
dependency do not count. A change to a lemma can break a guard on an unedited
caller. RV026 records the first new call along one witness path or the new
obligation in `evidence.first_change`. The location is the start of the
declaration. Other paths may exist. For instance, reversing the `eqabbw`
repair below introduces two violations on unchanged callers.

Use UTF-8 unified diffs with matching paths or Git `a/` and `b/` prefixes.
Creation and deletion use `/dev/null`. Hunk positions, context and supplied Git
blob IDs must match. Use `--no-renames` and omit binary and mode-only changes.
The tool reconstructs the other side in temporary storage. Independent `.mm`
files are reviewed separately. For edits to included files, specify the
root entry, e.g. `skfd lint --review-patch pr.diff main.mm`. Uncovered `.mm`
edits are errors. Project settings and installed dependencies come from the
current environment. Cold analysis reads both contexts. Repeated runs can
reuse work via `--review-cache .skfd-review-cache --review-cache-stats`.

## Compare dependencies across versions

For a contributor or maintainer preparing a pull request, start with two local
copies of the same Metamath entry. The first command answers four questions.
Which distinct-variable declarations repeat older ones? Which proofs depend
on different axioms? Which small lemmas gained or lost callers? Which
proofs now have a close variant?

```sh
skfd lint --review-base before.mm after.mm
skfd lint --review-base before.mm after.mm --json > review.json
skfd lint --review-base before.mm after.mm --sarif > review.sarif
```

Use one file, project with a declared entry, or installed Metamath unit per
side. Include closures are resolved separately. Keep each version in its own
directory when includes differ. Inputs are local and read-only. Run a verifier
on the linked database for the proof verdict. Findings here are advisory. Only the delta and patch modes offer the optional
CI gate. No review deletes a statement, establishes minimality or decides credit.

## A change invisible in a line diff

In [set.mm #5542](https://github.com/metamath/set.mm/pull/5542#discussion_r4288846481),
19 of 48,082 common theorem bodies changed. Fifteen of those edits changed
which `ax-` labels the proofs used. Another **90** theorems had different
dependencies with an unchanged body. For example, `acsinfd` used to reach
`ax-inf2` and `ax-reg` through `acsmap2d`, which in turn called `acsmapd`.
Only `acsmapd` in this short chain was edited.

The JSON observation for `acsinfd` includes these fields.

```json
{
  "removed": ["ax-inf2", "ax-reg"],
  "removed_via": {"ax-inf2": "acsmap2d", "ax-reg": "acsmap2d"},
  "body_changed": false,
  "frame_changed": false
}
```

A witness is one actual direct invocation reaching that axiom in the
corresponding version. Several paths can exist. The next hop may be an
edited theorem, a removed theorem or a direct axiom. The summary in
`review[0].comparison` separates changed bodies, theorem additions and
removals, and the two counts of axiom deltas. Inspect `diagnostics` and
`review[0].skipped` before drawing conclusions from an empty list.

## Select checks

`--review-base` selects RV009–RV012 by default. Repeat `--review-rule` to
choose an explicit list instead. The two named checks RV017 and RV018 are
added when their arguments are supplied. With a base they inspect the new
entry only. Keep at least one comparison rule for a paired review.
A single-entry run of a rule marked *pair* records a skip.

| ID | Predicate and evidence | What the reviewer decides |
| --- | --- | --- |
| RV009 | Every unordered pair in a `$d` already occurs in the union of earlier, still active groups. Reports the actual statement and all covering sites used. | Keep the group for readability or remove it after verification. |
| RV010 · pair | Compare reachable selected `$a` labels for each same-named `$p`. Report additions, removals, direct witnesses, body edits and frame changes. | Decide whether each dependency is intended. |
| RV011 · pair | New or deleted local `$p`, or changed direct invocation multiplicities by caller. Distinguishes different callers from repeated invocations. | Judge reuse, placement and whether to inline. |
| RV012 | Compare each local `$p` with its first earlier peer having identical conclusion, floating hypothesis formulas and positions, essential hypothesis multiset and mandatory distinct pairs. Show a different `$e` order or axiom set. | A variant may serve a purpose. No equivalence under variable renaming is inferred. |
| RV013 | In a typed `$d`, a `class` or `wff` follows a `setvar`. | Apply local ordering conventions. |
| RV014 | The `setvar` subsequence of a typed `$d` is out of order, with every set variable a single lowercase ASCII letter. | Review the order. Unknown types suppress RV013 and RV014 for that group. |
| RV015 · pair | A changed body retains the same nonempty list of recognized contribution, revision or proof-shortening tags. | Check whether the edit warrants a new tag. |
| RV016 | An essential hypothesis belongs to exactly one assertion but lacks its `label.` prefix. | Check naming exceptions, including compatibility with other databases. |
| RV017 | Replay a named proof and record each required active pair, its first step and the applied label. Report unused pairs separately. | Check shared scope and reverify every affected statement before changing a declaration. |
| RV018 | Check the selected support of a named theorem against a supplied upper bound. Include allowed, actual and excess labels and one witness per excess. | Decide whether to revise the proof or change the policy. |
| RV019 | An `ALT` theorem with a local unsuffixed theorem lacks the opening `Alternate proof of ~ name` or `Alternate version of ~ name`. | Confirm which proof is the original. |
| RV020 | A recognized revision or shortening tag precedes the contribution tag. | Check history. There is no automatic reassignment. |
| RV021 | A GitHub issue URL occurs in an assertion description outside backtick math. | Decide whether a durable citation would help. |

Paired mode cancels existing observations for RV009, RV012–RV014, RV016
and RV019–RV021. For a `$d` the anchor is the next assertion reached while
the group is active, or `$d` if there is none. RV009 compares a multiset of
anchors and sorted groups. Order checks retain the written order. Duplicate
counts matter. Replacing an anchor can surface an older issue. In
[#5601](https://github.com/metamath/set.mm/pull/5601#discussion_r4623981511)
two existing groups shared a changed line with two additions. Only the new
`$d S x y $.` was fully covered. The pre-existing order issues were suppressed.

## Check a written dependency claim

```sh
skfd lint --review-usage set.mm --json
skfd lint --review-base old/set.mm --review-usage new/set.mm --json
skfd lint --review-base old/set.mm --review-changes old/changes-set.txt new/changes-set.txt new/set.mm
```

These switches select the checks below. Combine them for a single paired
run. Add individual `--review-rule` IDs to include other checks. Selecting
any of RV027–RV029 explicitly limits the table checks to those IDs.
The four defaults of `--review-base` apply only without another selection.

| ID | Observation | Review decision |
| --- | --- | --- |
| RV022 | The named target differs from the preceding assertion, or there is no adjacent assertion in this file and scope. | Check placement and the intended name. |
| RV023 | A comment beginning with `$j usage` does not match the supported single-command form. | Inspect syntax or dialect. |
| RV024 | Two commands under one predecessor declare the same target and member set, or a command repeats a member. | Check for a copy error. |
| RV025 | A target or member is not a known assertion. | Check spelling, links and renames. |
| RV026 | A named `$p` reaches a forbidden local `$a`. Includes the command location, definition site and one full invocation path. | Review the proof and the promise together. |
| RV027 · pair | Within the added explicit mappings, one date and old label have multiple distinct new labels. | Confirm an intended split or correct copied rows. |
| RV028 · pair | An added row lacks its old assertion in the base or its destination in the current entry. | Check names and whether this corrects older history. |
| RV029 · pair | An assertion vanished outside a marked mathbox or moved under the same name from a mathbox to main without a corresponding added row. | Check the scope of the log and any collective notes. |
| RV030 · pair | A same-named theorem changed body and selected dependencies without a new `Revised by` or `Proof shortened by` tag. | Determine whether credit is due. |
| RV031 · pair | Such an edit dropped a still-present `$a` without a matching `usage` guard, independent of credit. | Decide whether to protect this improvement. |
| RV032 · pair | A previous guard disappeared or became invalid while both endpoints survived. Reports whether the current proof uses that dependency. | Check whether the withdrawal was intentional. |

For example, `$( $j usage 'goal' avoids 'ax-1' 'df-clel'; $)` has two
obligations. Only inter-statement comments beginning with the keyword are
read. One command per comment is supported, with single-quoted labels
separated by whitespace and a final semicolon. This is a set.mm convention.
A misplaced command still checks its written target. RV026 and RV032
include definitions and syntax axioms regardless of `--review-axiom-prefix`.
Unused compressed header slots do not contribute edges. A path concerns
this particular proof. It cannot establish mathematical necessity.

In `review[0].usage_checks`, `commands` counts occurrences and
`checked_pairs` counts distinct resolvable theorem/member pairs. Inspect
`incomplete` and `skipped` for malformed or unsupported commands, unresolved
members and unavailable graphs. Known members of a partly resolved command
are still checked. In paired reviews, RV022–RV025 cancel old findings by
content and multiplicity. RV026 reports only newly broken pairs while
counting all current and persisting violations in `--review-base`.
In patch and delta modes `violations` counts only new conflicts.
`new_incomplete` counts commands with newly unresolved checks. RV024 and
RV025 distinguish individual members, so fixing one does not resurface
an older warning for another. A different route to an
old violation alone does not produce a new finding. RV030–RV031 consider
body edits, excluding purely transitive changes. They use the same prefix
selection as RV010. For example, in #5542 RV031 identifies 15 edited proofs
and RV030 none, without requesting revisions on the 90 unchanged bodies.

Supply two regular UTF-8 files with a `DONE:` heading. Only dated rows
following that heading are used. Matching explicit rows cancel by date,
old label, destination and multiplicity, ignoring notes and whitespace.
`[same]` and `[--same--]` mean the old label survives. Hyphens indicate
deletion. RV029 also recognizes `prefix* [same]` and inclusive
`~ FIRST to ~ LAST` ranges within one old file and mathbox for promotions.
Whole-section `--- --- Moved ...` notes lack a formal member list. Moves
that still need checking are grouped by owner, with the labels and note
locations retained. Changes to names within mathboxes, historical corrections,
nonstandard table rows and reasons for moves still require human review.
In a long RV029 text sample, batch removals ending in `OLD` come last.
All locations remain in JSON and SARIF.

The [pinned controls](../benchmarks/project033/README.md#usage-and-change-log-controls)
include complete reviewed snapshots, merge results and an independent
Metamath C trace of all 3,756 explicit pairs.

## Search for a replacement proof

```sh
skfd lint --review-advice set.mm
skfd lint --review-donor set.mm iset.mm --json
```

The first command tries earlier local assertions with a literally matching
conclusion. The second also tries same-label proof templates from the named
donor. The last argument is the receiving database. Both imply
`--review-usage` and need one linked `.mm` entry on the Python backend.
They never write a proof or change a guard.

In the [pinned databases](https://github.com/metamath/set.mm/commit/633dcff125972c61cb066e9ffc226895db38858c),
`iset.mm` reaches `df-clel` through `eqabbw` in both `eqabcbw` and `ab0w`.
The corresponding proof in `set.mm` uses a missing `sbievw`. The existing
`$d ps x $.` allows `nfv` to supply `F/ x ps` for either `sbiev` or `sbie`.
Each edit to `eqabbw` alone passed Metamath C on all 16,615 proofs and
satisfied all 209 pairs. In `set.mm`, `axregszf` reaches both `df-clab` and
`df-cleq` through both `n0` and `disj1`. A direct call to `zfregs` would hit
12 forbidden labels. The expanded statement `axregscl` honors both guards
but has a different conclusion.

Read `review[0].advice` alongside the original findings.

- `conflicts` includes only new violations in patch or delta mode.
  Other modes list all current broken pairs. `first_hops` lists every direct call reaching the
  forbidden label. `guarded_helpers` lists direct calls explicitly promising
  and meeting that constraint. `sites` lists searched declarations on one path.
- Treat each `proposals` entry independently. Substitute `proof` between
  `$=` and `$.` at `site` and verify the entire database. `bridge` names
  a missing donor rule followed by a derivation using its formal arguments.
  `removes` refers to the edited site. `resolves` lists broken pairs cleared
  after recomputing all callers. RV026 remains visible. SARIF includes the
  corresponding evidence in result properties.
- `rejected` records failed attempts. For support increases, `forbidden`
  records the edited site's own guards hit by the candidate. Check
  `usage_checks.incomplete` and `skipped` for obligations outside the graph.

Local replay trusts earlier target contracts. It checks the emitted compressed
body against the original mandatory hypotheses and disjoint conditions.
Proposals may add no transitive `$a` label, including syntax and definitions.
Donor conclusions and ordered hypothesis formulas must match literally.
Hypothesis labels can differ. One missing call schema can be adapted, with
at most one extra premise supplied by an earlier assertion under a typed
renaming without essential hypotheses. Optional dummy hypotheses are outside
the search. The first 16 sites per path and 128 sites overall are eligible,
with up to 16 local and 16 donor choices per site. Donor streams and expanded
proofs are bounded at 4,096 steps with a separate expansion work limit.
Inspect `truncated` for these limits. An empty search never proves necessity.

## Bound a proof and trace its obligations

```sh
skfd lint --review-axiom-bound 'nmounbseqiALT=@nmounbseqi,-ax-cc,+ax-reg,+ax-ac2' set.mm --json
skfd lint --review-axiom-bound 'myproof=ax-1,ax-2,ax-mp' example.mm --json
skfd lint --review-dv reu6f --review-dv ac6g set.mm --json
skfd lint --review-base before.mm --review-rule RV011 --review-caller-limit all after.mm
skfd lint --review-base before.mm --review-rule RV013 --review-rule RV014 after.mm
```

The [first bound](https://github.com/metamath/set.mm/pull/5542#issuecomment-6203543534)
takes the reference proof in the same entry, removes `ax-cc` and permits two
other axioms. The second supplies the entire allowlist. An empty list after
`=` permits none of the selected labels. Repeat for different theorems.
The JSON `axiom_bounds` map records successful comparisons as well as excesses.
An unknown theorem, unknown or unselected member, or empty prefix domain
produces a skip. Malformed or conflicting bounds produce a diagnostic.

RV010, RV012 and RV018 count reachable `$a` labels beginning with `ax-` by
default. Repeating `--review-axiom-prefix` replaces that default with the union
of the supplied prefixes. This is a naming convention. Definitions and syntax
declarations can also use `$a`. A renamed label changes the set. A changed
formula under the same axiom label can leave the set unchanged. Review those
declarations directly. Use a linked database for transitive axiom analysis
and replay. Imports are opaque to these checks.

RV017 uses the fixed proof and earlier contracts. Replay counts one-based
steps, including recalls and excluding save markers. It repeats the replay
with all unread pairs removed when any are found. Errors, unavailable inputs
and more than 100,000 raw active pair occurrences produce a skip for that
target. An empty finding list may have positive evidence in `dv_usage`.
A needed pair can occur in multiple declarations. A declaration can also be
the only source of a pair unused by this theorem. RV009 and RV017 answer
different questions.

RV011 defaults to a maximum of two distinct callers on **at least one**
side. New and deleted theorems include a zero side. Use
`--review-caller-limit N` or `all`. Above 32 callers on either side, the
maps list only changed callers and retain exact totals. Saved results in a
compressed proof do not call the original assertion again. Unused table
entries contribute no calls. A body edit is a change to the conclusion or
normalized proof tokens, including the compressed header. Comments and
rewrapping of encoded letters do not count.

## Compatibility and operation

The rules are an opt-in preview on the Python path. Plain lint and the old
`--review` and `--review-target` profiles keep their selection and JSON shape.
Explicit built-in selection omits inherited policy. Run `--review` separately
for [package advice](package-lint.md). A forced native profile fails closed
on unsupported selections. `--review-cache` may reuse existing statement
blocks. Both versions are still analyzed. In one local run the #5542 pair
took 23 seconds with about 391 MiB peak RSS for the command. Costs vary with the
database, machine and selected queries.

The selection model draws on [Ruff preview rules](https://docs.astral.sh/ruff/preview/).
Use JSON for full evidence. [SARIF 2.1.0](https://docs.github.com/en/code-security/reference/code-scanning/sarif-files/sarif-support)
records findings as notes, static diagnostics as errors and skips as
invocation notifications. For a reachable forbidden label, RV026 and RV032
also include a SARIF code flow through the declaration sites in JSON
`evidence.path_sites`. Source locations may refer to an old checkout,
a package or an absolute path. Inspect paths before sharing. No upload is
performed. The text report bounds the number of examples per group.

Mingli Yuan proposed mining recurring reviews and extending the engine.
OpenAI Codex implemented the checks and ran the documented controls.
The cases were selected using known reviews. They measure regressions on
those examples. They do not estimate recall over the 100 or 1,000 PR samples or certify
community agreement on editorial policy.
