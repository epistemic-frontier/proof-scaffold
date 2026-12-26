# Review a Metamath change

[中文简明指南](pr-review.zh.md) · [Analysis API](analysis.md) · [Package policy](package-lint.md) · [Reproduction](../benchmarks/project033/README.md#historical-review-controls)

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
on the linked database for the proof verdict. A finding cannot block a build,
delete a statement, establish minimality, or decide credit.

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
invocation notifications. Source locations may refer to an old checkout,
a package or an absolute path. Inspect paths before sharing. No upload is
performed. The text report bounds the number of examples per group.

Mingli Yuan proposed mining recurring reviews and extending the engine.
OpenAI Codex implemented the checks and ran the documented controls.
The cases were selected using known reviews. They measure regressions on
those examples. They do not estimate recall over the 100 PRs or certify
community agreement on editorial policy.
