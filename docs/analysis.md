# Shared Metamath analysis · R10

[Review principles](../references/018-deterministic-review.en.md) · [R3 engineering record](../projects/033-deterministic-review.en.md) · [R4 lifetimes](../projects/033-analysis-cache.en.md) · [R5 statement blocks](../projects/033-statement-blocks.en.md) · [R6 dependencies](../projects/033-frame-dependencies.en.md) · [R7 call graph](../projects/033-call-graph.en.md) · [R8 descriptions](../projects/033-description-dependencies.en.md) · [R9 static checks](../projects/033-static-checks.en.md) · [R10 name visibility](../projects/033-static-visibility.en.md) · [Propose a rule](../CONTRIBUTING.md#review-rules)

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

### Reading description syntax

`skfd.analysis.descriptions.markup(q)` needs `Fact.DESCRIPTIONS` and returns
an immutable index by local assertion label. Each value pairs a base line
with the first word, the last unmatched opening backtick offset (or `None`)
and every raw tilde occurrence outside math. Add the base to each offset to
recover the source line. Offset zero is valid. The target may be empty or
unsuitable for lookup. Rules still decide whether the description and
spelling qualify. `q.description(label)` keeps returning absolute token lines.

`skfd.analysis.descriptions.absent_names(q, targets)` needs `Fact.NAMES`.
Supply a frozenset of spellings after include expansion. The result is the
subset for which `q.has_assertion` is false. Preserve the original occurrences
for reporting. Imported ownership, proof-time visibility and ambiguity are
separate queries. Backends with only the original R3 protocol work through
both helpers. Native snapshots construct the syntax index on first use and
share it across RV001, RV002 and RV003. The CLI can release it after the last
reader. Skipped rules never turn unavailable data into negative evidence.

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
`Plan.run` never reopens the source or repeats the Metamath parse. With an
explicit cache it may read and write derived facts in the cache directory.
Static checks and collection share a statement stream. Each direct provider summary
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
For RV005, `callers_for(q, labels)` queries a restricted reverse relation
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
slot histogram requests, including reuse within a run. Restored call rows
bypass these requests. `writes` counts successful slot row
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

On the same opt-in path, plans requiring `Fact.FRAMES` can reuse local
blocks and individual assertion projections. All local files are read.
The regular reader handles files under 16 KiB. Even those files and blocks
containing includes can reuse individual projections. The full expanded
statement stream still determines names, links, matches and calls.

R6 first checks the entry stack restricted to the block's possible inputs.
A match allows direct restoration. Otherwise each assertion can use a
separate record of the floating lookups it made, including absent bindings,
the ordered named hypotheses and mandatory disjoint pairs. Recheck these
dependencies in the current scope. Project afresh if the record is missing
or any dependency changed. The key for lexical blocks changed to encode
new positional semantics. Existing slot histograms and import summaries
remain usable. The extra private table is disposable.

| Counter | Unit |
| --- | --- |
| `block_hits`, `block_misses` | Exact lexical keys found and missing. Relative lines are relocated at the current path. |
| `scope_misses` | Lexical hits whose restricted incoming stack differs. Check individual assertions in the block. Blocks without assertions and blocks containing includes have no entry check. |
| `frames_reused`, `frames_built` | All restored projections, or calls to `Contract.from_active` for local assertions. |
| `frame_checks` | Candidates found and checked separately after the block path did not supply a projection. |
| `frames_rebound` | Successful individual checks, included in `frames_reused`. The difference `frames_reused - frames_rebound` counts direct block restorations. |
| `frame_writes`, `frame_evictions` | Successful writes of individual records and rows removed on commit. |
| `block_writes`, `block_evictions` | Successful inserts or replacements, and rows evicted at commit. A rolled-back insert still counts as a write. |
| `block_fallbacks` | File tails handed to the streaming reader after an uncertain cut or unsuccessful trial parse. |

The counters are operational observations. A lexical hit with a scope miss
contributes to **both** counts. A newly projected contract may equal the old
one. A rule finding may stay unchanged even if its input contracts changed.

### Interpreting call graph statistics

When a plan needs `Fact.CALLS` and a database is available, R7 enables
graph reuse at the first local proof if the entry is at least 16 KiB or
more than one file has already entered the include graph. Smaller entries
that start with a local proof still use the slot cache. This is a cost
heuristic. It never determines whether an existing fact is valid.

The unit of reuse is a caller's ordered row of explicit assertion counts.
Check proof tokens, the implicit prefix length in compressed proofs and
the current resolution of every explicit reference. This includes unused
header entries and proof-only hypotheses. A row contains spellings.
Resolve providers, owners, source locations and traversal boundaries live.

| Counter | Unit |
| --- | --- |
| `calls_reused`, `calls_built` | Validated rows and freshly computed rows, including ordinary proofs. Only successful rows count. |
| `binding_misses` | Rows whose proof inputs matched but an explicit reference had changed class or disappeared. |
| `graph_reused`, `graph_built` | Ordered reverse pages restored intact or transposed from current rows. |
| `graph_writes`, `graph_evictions` | Successful SQLite writes and records evicted at commit, including entry directories. Oversize pages can be built without being written. |

A directory for the previous entry path locates candidates even if callers
have moved between pages. The ordered labels of a page determine its key.
A different entry path, a lost directory or an evicted page can cost reuse.
The directory never establishes that a candidate is still valid.

For example, a warm run can have `calls_reused = 48618` and `hits = 0`.
An edit to one header can require one new row, one reused histogram and
one reverse page rebuild. Counters include work completed before a failure.
An unavailable call relation never exposes a partial index. A released
relation drops both orientations together. Queries for up to 128 labels
use the indexed pages when present. Dense queries still scan the forward
rows. Reachability is computed on demand for the current goals.

### Interpreting description statistics

```sh
skfd lint --review-rule RV001 --review-rule RV002 --review-rule RV003 \
  --review-cache "$HOME/.cache/skfd-review" --review-cache-stats --json main.mm
```

With explicit caching, a description plan without frames can reuse lexical
blocks for entries of at least 16 KiB. Its block keys differ from those with
projection data. No frame or call graph is required for the three rules.

| Counter | Unit |
| --- | --- |
| `texts_scanned`, `texts_reused` | Distinct normalized texts parsed or restored per index. |
| `descriptions_shared` | Additional assertions sharing one of those texts, including empty comments. |
| `targets_checked`, `targets_reused` | Distinct spellings checked or retained per batch, whether found or absent. |
| `doc_writes`, `doc_evictions` | Database records for syntax buckets and entry membership, counted together. |

Identical texts can move across labels, entries or lines. The index stores
relative lines. Name reuse is scoped to the last batch at an entry and
validated against the current visible assertion domain. A complete ordered
sequence of single-file block keys can certify the local part. Direct exports
are always compared independently. A multi-file entry, a reader fallback or
a changed sequence triggers local domain reconstruction. New queries and
membership changes are resolved even if their readers did not move.
Full reuse still reads source, visits occurrences and emits current findings.
The value budget of `docs_v1` is 16 MiB, with a 2 MiB limit per record.

### Interpreting static checks

`skfd lint --review-cache DIR --review-cache-stats --json main.mm`
shares the native statement stream with the static checker even if the
selected rules need no frames. The static gate runs before admitting an
entry to review. An error in one entry does not suppress other entries.
`analyze` alone has no such gate. No rule or verifier consumes a cached
static verdict.

Only uninterrupted blocks in physical files of at least 16 KiB can reuse
clean body checks. The imports must have known native exports. Keep the
ordinary checks for smaller files, uncertain reader tails, blocks with
include directives and entries with dynamic providers. Included files can
qualify separately. Scope changes, label registration, duplicates, local
constants, include resolution and final scope balance always run live.

For an unchanged block, validate all external proof names at each relevant
scope depth, including unused names in compressed headers. On an edit or
guard failure, use the ordered sequence of `$p` labels and bodies to find
the proofs reading each spelling. When only unrelated declarations change,
reuse the previous external groups after validating the relative order of
proof sites, scopes and referenced declarations. Always check those groups
against the current environment. If a label collides or a scope exit cannot
be matched, consider every indexed name.

Check a candidate at its first read and again after its scope expires.
A missing name also schedules the next read, since a declaration can
intervene. For the affected proofs, check references in the original
order before activating the theorem's own label. A new proof without
syntax evidence takes the full path. An edited proof sequence may require
reindexing other headers even when none of those proofs are affected.
The compression alphabet and shape can stay valid even when an implicit
slot disappears. Graph construction and proof verification keep their
own checks.

| Counter | Unit |
| --- | --- |
| `static_blocks_reused` | Clean body records whose entry conditions still hold. |
| `static_guard_misses` | Body records found but no longer applicable. New body keys do not count. |
| `static_bodies_checked`, `static_bodies_reused` | Non-scope statement bodies reaching the checker, including proofs. Scope and registration work still runs on a hit. |
| `static_proofs_checked`, `static_proofs_reused` | The `$p` subset. A fresh proof need not reach the compressed encoding check. |
| `static_proofs_rebound` | Reused syntax followed by the original ordered name loop, stopping on the first error. |
| `static_proofs_guarded` | Reused syntax whose names passed via the reader index without the ordered loop. Subtract both this counter and `static_proofs_rebound` from `static_proofs_reused` for whole-block reuse. |
| `static_reader_hits` | Previously checked proof sequences with a stored mapping from name to reader ordinals. Ordinary whole-block hits bypass this lookup. |
| `static_layout_hits` | Reader hits that can apply a previous body guard to the current proof sites. Some external names may still fail. |
| `static_name_checks` | Scheduled spelling checks at individual proof sites. Excludes block set tests, indexing work and the ordered name loop. |
| `static_proofs_indexed` | Proof rows added to the name index, including fresh rows published from clean blocks. Independent of the number of names or syntax checks. |
| `static_writes`, `static_evictions` | Database records written or evicted, counting body records, proof digest buckets and reader indexes. |

The private `static_v1` table has a 24 MiB value budget and a 2 MiB
per-record limit before and after compression. Only blocks adding no
diagnostics contribute fresh evidence. A failed entry may contain clean
blocks. Use an independent directory or omit caching to check a result.
Earlier clean body records and individual digests remain usable. A missing
reader row can be reconstructed from the current body and syntax evidence.
See [entry conditions](../projects/033-static-checks.en.md) and
[reader invalidation](../projects/033-static-visibility.en.md).

## Evolution

An independent implementation can supply `Queries` and run the same `Plan`
against the same fixtures. Cross-language exchange still needs a versioned
schema, stable entry identity including the resolution environment, ordered
streams and explicit missing capabilities. Python object layout and CLI report
JSON are private implementation choices for that purpose. The CLI JSON is a
diagnostic format. It omits most facts needed to evaluate new rules.

See [inherited rules](package-lint.md) for the smaller, data-only surface
available to dependency authors.
