# Shared Metamath analysis · R5

[Review principles](../references/018-deterministic-review.en.md) · [R3 engineering record](../projects/033-deterministic-review.en.md) · [R4 lifetimes](../projects/033-analysis-cache.en.md) · [R5 statement blocks](../projects/033-statement-blocks.en.md) · [Propose a rule](../CONTRIBUTING.md#review-rules)

The public boundary is a read-only query protocol. A client chooses the facts it
needs for **one entry**, including its ordered include closure. This is a source
analysis. Only a verifier may issue a proof verdict. The protocol is experimental.
Storage, object identities, and the order of dictionary allocations are private.

## Facts and identity

| Query | Domain and meaning |
| --- | --- |
| `declarations` | Ordered local `$a`, `$p` and `$e` sites, formula tokens including typecode. A site is a location, never a cross-version identity. |
| `description` | Last leading comment, with token lines. Links can point forward. |
| `has_assertion` | Local and direct native import names. Hypotheses do not supply documentation targets. |
| `contract` | `proof.slice.Contract`, including actual ordered mandatory hypotheses and mandatory disjoint pairs. |
| `earlier` | First literal matching `$p` in import order, then local order. Ignore hypothesis labels, preserve variable names and interleaved hypothesis order. |
| `references` | Written proof labels. A compressed header can contain unused slots. |
| `direct_calls` | Explicit invocations of assertions with counts, in first-use order. Neither hypothesis steps nor recalls of saved results count. |
| `callers`, `closure` | Reverse edges and reachability among **local** assertions only. A local `$p` root counts itself. Imported declarations are traversal boundaries. |
| `owner`, `constant_owner`, `provider` | Explicit mathbox evidence for labels or constants, and unambiguous direct package attribution for call spellings. Package and mathbox identities are independent. |

Names are relative to an entry and its resolved environment. Retain the names
and payload digests of direct providers in import order. A qualified label
`unit::label` resolves against that unit. Do not guess ownership of ambiguous
bare labels. Raw operations and formulas use the tokens of the input dialect.
Only the optional set.mm recognizers attach meaning to `->` or `/\`.

## Query contract

`Queries` is the backend boundary. The source implementation consumes the
existing statement iterator once. Use immutable values and read-only maps across
the boundary. Clients may ask for a subset of `Fact`. Explicit proof calls
require the mandatory frame, even when the rule never inspects that frame.
A request for a missing capability raises `Unavailable`. A missing key in a
complete relation means there is no such fact. In particular a failed decoder
must never produce an empty graph that looks complete.

Adapters for linked LIR or a verified knowledge snapshot must advertise only
what they can supply. A deduplicated dependency table cannot reconstruct call
multiplicity. Linked labels alone cannot reconstruct source comments. No
builder execution, knowledge database build, or proof verification is required
for the source path. The existing linker, verifier and knowledge index provide
independent comparisons for the shared semantics.


## Use a snapshot and develop a rule

```python
from pathlib import Path
from skfd.analysis import Fact, Queries, analyze
from skfd.lint import Context, Plan, Rule, plan

selection = plan(select=["RV002", "RV006"], targets=["result"])
q: Queries = analyze(Path("main.mm"), requested=selection.requires)
report = selection.run(q)
if Fact.CALLS not in q.unavailable:
    print(q.direct_calls("result"), q.closure("result"))
print(report.to_dict())

def check(ctx: Context) -> None:
    for d in ctx.theorems():
        if ctx.facts.direct_calls(d.site.label).get("old"):
            ctx.emit(d.site, "Check this call to old")

local = Plan((Rule("LOCAL01", "local-check", (Fact.CALLS,), check),))
print(local.run(q).findings)
```

This example assumes a self-contained entry with a theorem named `result`.
Supply `root`, `imports` and `pins` explicitly for installed direct providers.
`analyze` accepts source input. Use the project-aware CLI for static diagnostics.
A client planning several runs can request the union of their fact sets.
`Plan.run` never reads a path or repeats a parse. Monolithic or included source
is scanned once for static checks and collection. Each direct provider summary
is built at most once per CLI invocation. The reverse graph is lazy. Proof bodies
and verifier stacks are discarded. Persistent storage is opt-in.

A built-in contributes a stable ID, a mnemonic, the facts it needs and a
trusted callable to `skfd.lint.rules.RULES`. Run it via `--review-rule ID`.
Test a positive, a near miss, an unavailable fact and a stable source location.
When possible, compare the underlying fact to the linker or the verified index.
A new check needs no parser hook. Promote a derived relation into the shared
layer when it has a domain meaning and can serve another consumer.

| Check | Required facts before dependency expansion |
| --- | --- |
| RV001, RV002 | Descriptions |
| RV003 | Descriptions and known names |
| RV004 | Earlier literal matches and owners |
| RV005 | Frames and direct calls |
| RV006 | Direct calls and owners |
| RV007 | Owners and the always-present declaration formulas |
| RV008 | Direct calls plus explicit goal labels |

`CALLS` implies `NAMES` and `FRAMES`. `MATCHES` implies `FRAMES`.
`REFERENCES` can be queried even when slot decoding fails. Descriptions
apply to assertions, contracts to assertions, and proof queries to theorems.
An unavailable capability causes the affected rules to be recorded in
`skipped`. Review observations do not set exit status.

## Lifetimes

`Plan.reads` is the union of declared rule inputs. `Plan.requires` adds the
relations needed during construction. For instance, RV006 reads calls and
owners. It needs names and frames during construction. The CLI projects
each contract while scanning and can discard it immediately for this plan.
For RV005, `callers_for(q, labels)` performs one restricted reverse scan
after selecting candidates. It also works on R3 backends with only `callers`.
RV008 requests a full reverse graph.

An ordinary `analyze` call keeps all requested and prerequisite relations.
`Plan.run` borrows the returned snapshot. Reordering targets or running a
second plan never invalidates it. Drop the snapshot when its last user is
done. Internally the CLI gives `Plan.consume` ownership of a completed
collector. It releases each relation at its last declared use. Later views
of a retired relation raise `Unavailable`. References already handed out
keep their original data. Declarations and report provenance survive the
plan. A rule must declare each relation it queries.

## Incremental reuse

```python
from pathlib import Path
from skfd.analysis import AnalysisCache, analyze
from skfd.lint import plan

cache = AnalysisCache(Path.home() / ".cache" / "skfd-review")
review = plan()
snapshot = analyze(Path("main.mm"), requested=review.requires, cache=cache)
report = review.run(snapshot)
print(cache.stats)
```

```sh
skfd lint --review-cache "$HOME/.cache/skfd-review" --review-cache-stats --json main.mm
```

The cache flag implies review. Statistics go to stderr. The Python counters
accumulate for the lifetime of the handle. `hits` and `misses` count compressed
proof requests, including reuse within a run. `writes` counts successful row
inserts, `evictions` counts rows removed at commit, and `errors` counts cache
problems. `provider_hits` and `provider_misses` concern direct MM summaries.
For an independent run omit the cache flag or Python argument.

Use a private directory **outside** source and installed packages. Treat
the cache as source material. Alongside provider summaries with paths and
labels, it can store local formulas, descriptions and complete proof tokens.
Integrity checks detect accidental
damage. Anyone able to replace these files could fabricate evidence. Delete a
damaged cache or use another directory. Unavailable storage falls back to fresh
analysis. The static checker, package resolver and selected rules still run on
every entry. The verifier never uses these caches. See the [invalidation
table](../projects/033-analysis-cache.en.md) and [replay instructions](../benchmarks/project033/README.md).

### Interpreting statement block statistics

R5 reuses local blocks on the same opt-in path when the plan requires
`Fact.FRAMES`. The regular reader handles files under 16 KiB. All local
files are read on each run. Lexing and contract projection can be skipped
independently. Process the entire expanded statement stream in order, including
the effects of changed declarations on later names, links, matches and calls.

| Counter | Unit |
| --- | --- |
| `block_hits`, `block_misses` | Exact lexical keys found and missing. Relative lines are relocated at the current path. |
| `scope_misses` | Lexical hits whose incoming frame stack has changed. Recompute projections until the next boundary with a matching stack. |
| `frames_reused`, `frames_built` | Assertions restored from ordinals and disjoint pairs, or projected from active hypotheses. Includes and short files may require fresh projections. |
| `block_writes`, `block_evictions` | Successful inserts or replacements, and rows evicted at commit. A rolled-back insert still counts as a write. |
| `block_fallbacks` | File tails handed to the streaming reader after an uncertain cut or unsuccessful trial parse. |

The counters are operational observations. A lexical hit with a scope miss
contributes to **both** counts. A newly projected contract may equal the old
one. A rule finding may stay unchanged even if its input contracts changed.

## Evolution

An independent implementation can supply `Queries` and run the same `Plan`
against the same fixtures. Cross-language exchange still needs a versioned
schema, stable entry identity including the resolution environment, ordered
streams and explicit missing capabilities. Python object layout and CLI report
JSON are private implementation choices for that purpose. The CLI JSON is a
diagnostic format. It omits most facts needed to evaluate new rules.

See [inherited rules](package-lint.md) for the smaller, data-only surface
available to dependency authors.
