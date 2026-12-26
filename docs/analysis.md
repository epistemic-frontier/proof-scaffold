# Shared Metamath analysis · R26

[Review principles](../references/018-deterministic-review.en.md) · [R3 engineering record](../projects/033-deterministic-review.en.md) · [R4 lifetimes](../projects/033-analysis-cache.en.md) · [R5 statement blocks](../projects/033-statement-blocks.en.md) · [R6 dependencies](../projects/033-frame-dependencies.en.md) · [R7 call graph](../projects/033-call-graph.en.md) · [R8 descriptions](../projects/033-description-dependencies.en.md) · [R9 static checks](../projects/033-static-checks.en.md) · [R10 name visibility](../projects/033-static-visibility.en.md) · [R11 reader storage](../projects/033-static-index.en.md) · [R12 index recovery](../projects/033-index-recovery.en.md) · [R13 index retention](../projects/033-index-retention.en.md) · [R14 sparse readers](../projects/033-index-projection.en.md) · [R15 reader choice](../projects/033-reader-choice.en.md) · [R16 joint queries](../projects/033-joint-queries.en.md) · [R17 command costs](../projects/033-lint-cost.en.md) · [R18 Rust baseline](../projects/033-native-baseline.en.md) · [R19 resident blocks](../projects/033-resident-blocks.en.md) · [R20 memory](../projects/033-memory-layout.en.md) · [R21 semantics](../projects/033-semantic-kernel.en.md) · [R22 MM front end](../projects/033-mm-frontend.en.md) · [R23 unit IR](../projects/033-unit-ir.en.md) · [R24 linking](../projects/033-link-planning.en.md) · [R25 proof operations](../projects/033-proof-operations.en.md) · [R26 integration](../projects/033-kernel-integration.en.md) · [Propose a rule](../CONTRIBUTING.md#review-rules)

The public boundary is a read-only query protocol. A client chooses the facts it
needs for **one entry**, including its ordered include closure. This is a source
analysis. Only a verifier may issue a proof verdict. The protocol is experimental.
Storage, object identities, and the order of dictionary allocations are private.

## Compare two entries · development preview

Each revision is one ordinary snapshot. The [review plan](pr-review.md)
requests only the relations used by its selected checks. `Fact.DISTINCT`
requires frames and adds `distinct_clauses()` with scoped witnesses.
`Fact.PROOFS` adds `proof_digest(label)`. For local replay request frames
and pass the same `probe` labels to `analyze` and `plan`. `demand(label)`
is unavailable for an unrequested theorem. Alternate backends should mark
missing relations unavailable and decline replay if they do not capture it.

```python
from pathlib import Path
from skfd.analysis import analyze
from skfd.lint import plan

checks = plan(select=("RV009", "RV010", "RV011", "RV012"))
old = analyze(Path("before.mm"), requested=checks.requires)
new = analyze(Path("after.mm"), requested=checks.requires)
report = checks.run(new, base=old)
print(report.comparison, report.skipped)
```

Use `checks = plan(delta=True)` in the example above for the
[PR defaults](pr-review.md#only-issues-introduced-by-the-pr), or
`plan(delta=True, select=("RV003", "RV026"))` to choose specific rules.
Supply a baseline built with the same fact requirements and requested probes.
This compares individual obligations independently of their line numbers.
In particular, callers can introduce a new issue without an edit to the
statement where the issue is reported. A missing baseline is an error.

A review shares a lazy table of transitive support bitsets in a common
label space. Local callers are collected for changed columns only. Reuse
is scoped to this request. A changed call can alter the result for an
unchanged proof several steps later. Cross-revision matching is by exact
label. An unavailable call relation disables dependent observations.

`Fact.DIRECTIVES` adds `directives()`. Each inter-statement `$j` comment
retains its file, line, compact text and the preceding assertion site, if
any. A scope boundary, non-assertion statement or include breaks adjacency.
Block boundaries and intervening comments do not. Only a plan requesting
the relation adds this event stream to cached lexical blocks. A plan
selecting RV022 alone needs no proof decoding. RV026 and RV032 propagate
the union of the explicitly mentioned local `$a` labels, in a separate
bitset domain from the prefix-selected history checks. Only a requested
witness traverses the graph to reconstruct one route.

For table comparisons, read both files once and supply the resulting
immutable change log to the plan.

```python
from skfd.analysis import ChangeLog

log = ChangeLog.compare(Path("old/changes-set.txt"), Path("new/changes-set.txt"))
checks = plan(select=("RV027", "RV028", "RV029"), changes=log)
old = analyze(Path("old/set.mm"), requested=checks.requires)
new = analyze(Path("new/set.mm"), requested=checks.requires)
report = checks.run(new, base=old)
```

RV027 reads the table alone. RV028 also uses assertion names and kinds
from the two declaration maps. RV029 requests `Fact.OWNERS`. A missing
change log or base yields a skip in the API. The CLI rejects incomplete
table arguments before analysis. The API requires explicit tables. The CLI patch mode also checks an
existing `changes-set.txt` next to `set.mm` by default.

## Native selection in 0.3.1

Install `proof-scaffold` normally. Supported CPython targets receive the
extension in `skfd`. Other targets can use the same release's portable
wheel. See the [release policy](../RELEASE.md) for the build matrix.

```sh
skfd lint --review --json --show-backend set.mm
skfd lint --review-backend python --json set.mm
skfd lint --review-backend native --json --review-target idi set.mm
```

The bundled default accelerates a single standalone UTF-8 `.mm` JSON
review with default rules and optional targets. `--show-backend` explains
the decision on stderr. Text output, active includes, multiple inputs,
project configuration, explicit dependencies, rule selection, package
policy and persistent cache requests stay with Python. Plain lint stays
unchanged. `--review-backend` implies review. `auto` also admits a compatible
separate companion. `native` requires the complete profile and reports
`SK001` if unavailable. `python` bypasses the extension for that review.
A native diagnostic, rejected proof, broken import or execution failure
does not start a second analysis.

```python
from skfd.kernel import negotiate, using_kernel

choice = negotiate("resident", "review")
if choice.backend == "native":
    session = choice.require_native().Resident()
    status, report, timings = session.lint("set.mm", ["idi"])
```

`using_kernel("auto")` selects proof editing and call counting together
for a local context. Create attempts inside that context. Each attempt
and its forks retain their implementation. `using_kernel("python")`
selects the reference operations. Legacy default proof dispatch keeps
the closed candidate shortcut and its existing budget and hole policy.
Session ownership and final independent verification remain unchanged.

## Native review in 0.3.0

`proof-scaffold[native]` exposes `proof_scaffold_native.lint(path, targets)`
and `proof_scaffold_native.Resident().lint(path, targets)`. Pass a UTF-8
file path as a string and a list of labels (use `[]` for no target selection).
Keep one session per writer. Both return a status, UTF-8 JSON bytes with
a final LF and five nonnegative stage durations in seconds. Treat the timings
as profiling data. Only ordinary diagnostics change the report status.
The reader normalizes input newlines. I/O failures, invalid UTF-8 and active
includes raise `ValueError`. Use the regular Python CLI for resolution,
project configuration, package rules and disk caching. Installing the extra
leaves the CLI review path and proof acceptance policy unchanged.

## Research lineage

The R18 Rust experiment implements a single-file subset under
[benchmarks](../benchmarks/project033/README.md#r18-rust-baseline). Its integer
identities expire with one input. Active includes still require Python. The
standalone benchmark retains a private full-fact export for differential tests.

R19 adds a single-writer Rust session for that same subset. Only the last
accepted input supplies reusable blocks. The session rebinds rows and notes,
reruns global review and rejects incomplete facts. PyO3 exposes one call per
request in the private benchmark wheel. See the [controls](../benchmarks/project033/README.md#r19-resident-histories)
for full, overlapping replacement and moving block histories.

R20 reuses one normalized source buffer and the declaration and hypothesis
vectors. The input reader compares complete blocks before overwriting any
old bytes they need. A byte match still needs all R19 guards at a balanced
parser edge. Unread old rows are outside the queryable prefix. If either
writer overtakes its source rows, parse the block again. Borrowed strings
end at freeze. No probe code is linked into the benchmark wheel. See the
[measurement protocol](../benchmarks/project033/README.md#r20-resident-memory).

R21 specifies [shared semantics](../references/019-semantic-kernel.en.md)
for the v0.3.x work. Its [differential tests](../benchmarks/project033/README.md#r21-semantic-contract)
distinguish written references from executed calls and public assertion
frames from the full context of a local check. Unit order must be established
before resolving compressed slots. The prototype lives under benchmarks.
The Rust review snapshot still lacks the complete input for linking.

R22 adds a [private MM reader](../benchmarks/project033/README.md#r22-mm-front-end-and-shared-input).
Python pins authorized inputs. Rust produces ordered events with raw byte spans.
A Linux experiment shares one read-only source image across independent workers.
Project 030 proof checkpoints keep their own environment and proof bindings.
A coordinator checks packet freshness, session revisions and graph changes
before integrating edits. The public native review entry points above retain
their single-file limits.

R23 gives [ordered units](../benchmarks/project033/README.md#r23-ordered-units-and-shared-sessions)
from the Builder and the native reader one scope and assertion algorithm.
Immutable, versioned sections hold qualified IDs, ordered slots and links to
local contexts. An experimental Linux reader can open private proof sessions
on one independently verified monolith. Only the coordinator commits changes.
An exact revision hit reuses a sealed image. An unseen revision rebuilds it.
The public v1 hashes still use Python serialization. Relocation and compressed
proof execution remain outside this reader.

R24 makes the Python linker and browser share visibility ordering before
contract extraction. A written compressed label can affect visibility even
when it contributes no call. The [private Rust linker](../benchmarks/project033/README.md#r24-link-planning-and-emission)
consumes resolved units or one native closure. It returns an immutable image
with the emitted MM, relocated names, source sites and browser edges.
Reverify new bytes and bind new tasks before integrating candidate edits.
The production CLI continues to use the Python linker.

R25 shares the Rust proof walker across review, linking and local replay.
The packed Project 030 checker and the [private operations experiment](../benchmarks/project033/README.md#r25-proof-operations-and-local-replay)
use the same integer formula evaluator. Only an explicit research context
selects batched decoding of uncached, resolved package calls and the editable
checker. Each worker keeps its own stack. The coordinator checks revisions,
cycles and policy. Identical calls and review reports can accompany different
proof verdicts. Keep independent verification bound to the actual bytes.

R26 puts these operations and the R22–R24 entry points in one negotiated
binary. The installed [three-worker replay](../benchmarks/project033/README.md#r26-installation-and-dispatch)
loads it independently in each worker. Python owns file admission, immutable
image transfer, revision checks and publication. The experimental MM front
end, unit construction and linking adapters remain in the benchmark tree.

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

A clean body guard checks external proof names at every relevant scope
depth. A pass bypasses all reader data. For the same ordered proofs,
compare the relative order of proof sites, scope instructions and
referenced local declarations. Check the old external groups at the
current entry and include any changed local names. A collision, unmatched
scope exit or unknown layout requires considering all names.

For a certified view and at least two known suspects, resolve the
available positions and intersect all remaining names with each live
proof header or ordinary proof in one pass. Deduplicate repeated
occurrences within a proof. Check both scheduled and newly encountered
references, even when one has already failed. Only successful visibility
checks survive to the next row, and an intervening pop expires them. The
original reference loop reports the first failing name in source order.
All sites, including those already visible, contribute to the next guard
when an external name replaces a former local.

For `k` suspects on their first joint request, look up and save local
positions only when `2 <= k <= 8` and the view contains at least `16*k`
proofs. A complete live pass can save positions even if a current
binding failed. A partial pass supplies no new projections or replacement
guard. Wider and shorter requests use just the statement stream. A
repeated pair in the same walk can promote shared columns as in R15.
With all positions available only scheduled checks are needed.

For a single name or a repeated pair, try in-memory and direct segment columns
first. Each contains positions in an immutable segment.
Map only the selected spans to the current order. A partial result is
insufficient. On a miss, look for saved positions for the exact ordered
proof sequence and label. A second unresolved request for the same name
in a walk may try the shared packed column once, comparing complete
labels on up to four pages. Remember up to 64 recent names with their
first view lengths. Sum the two observed lengths to guess the starting
pack band. Start at bands 0, 1, 2 or 3 for sums below 128, below 512,
below 2,048 or larger, respectively. Search cyclically, including the
lower bands on a miss. New views can repeat rows or mix segments.
Only a complete label match followed by projection through the current
spans supplies evidence. This estimate requires no persisted summary.

For a remaining single-name query, screen each canonical proof text for a space followed
by the name. Every written proof reference has that prefix. Split just
the candidates and test exact membership in the compressed header
(including unused labels) or ordinary proof. Return all matching proof
sites in order. An empty result for a suspect is inconsistent. Fall back
to live tokens in this case or without a usable view. Never infer absence from a missing column.

Only a previously certified sequence can supply local positions. A view
of at least 32 proofs can save up to 64 matching ordinals per name,
encoded as unsigned 16-bit gaps. Allow 16 such writes per walk. Never
promote a fragment to a segment column. Run visibility tests at first use,
on expiry and after a failed use even when the positions are cached.

On split, merge, reorder or replacement, locate unchanged rows by the
full digest of the proof label and body. A point hit suggests the next
ordinal. A digest page can confirm it without another bucket lookup.
A mismatch or missing page falls back to point lookup. Two failed
predictions suspend speculation until two point hits are adjacent.
Small batches and old segments keep exact point entries. For large
batches a short tag suggests one or more positions. Every candidate
needs a full digest match on its page before use. A missing page
disables the corresponding route.
A stored sequence view supplies its own ordinals and syntax evidence.
Recover the distinct written names from current tokens only on the paths
that need them, including unused compressed header slots. Recheck at the
current proof sites.
Remember success only until a live scope exit drops that name. Rebuild
missing rows from known syntax or take the ordinary path if syntax evidence
is unavailable. A missing name invokes the original loop in source order
before activating the theorem. Only clean blocks can contribute new rows.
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
| `static_reader_hits` | Hits on sequence views. Whole-body passes bypass this lookup. |
| `static_layout_hits` | Views whose proof and scope order permits testing an earlier body guard. Changed local sites still add candidates. |
| `static_name_checks` | Distinct name tests scheduled at proof sites, including row checks after sharing successes. Excludes guard sets, index construction and the original ordered loop. |
| `static_proofs_indexed`, `static_pairs_indexed` | New proof rows and distinct written names per new row staged from clean blocks. Repeated names count once within a proof. |
| `static_segments_written`, `static_columns_written` | Segments and segment/name columns submitted to the cache. Check errors and evictions separately for persistence. |
| `static_column_reads`, `static_column_pairs` | Column loads and positions decoded before filtering through current spans. In-memory hits add neither. |
| `static_column_bytes` | Value bytes read during successful column loads, including checksums and other pages considered in a successful packed search. |
| `static_columns_packed`, `static_packs_written` | Logical names assigned to packs and physical pages submitted to the cache. The first is included in `static_columns_written`. |
| `static_pack_reads`, `static_pack_bytes`, `static_pack_hits` | Loaded pages, their stored value bytes and exact label hits. Includes pages searched unsuccessfully. Byte counts overlap `static_column_bytes`. |
| `static_pair_streams`, `static_pair_rows` | Two-name requests requiring a joint pass and the proof rows visited, including long and partially resolved pairs. |
| `static_joint_streams`, `static_joint_mixed` | Joint passes, including pairs, and the subset combining previously resolved positions with live tokens. Fully resolved requests add neither. |
| `static_joint_names`, `static_joint_rows`, `static_joint_pairs` | Unresolved names, proof rows visited once per joint pass, and distinct live matches per proof. Scheduled hits do not contribute to the last count. |
| `static_band_skips`, `static_band_wraps` | Sum of lower bands deferred at search entry and searches that returned to band zero. The first count includes bands subsequently visited on wraparound. Neither counts physical reads. |
| `static_projection_rows`, `static_projection_candidates`, `static_projection_pairs` | Proof texts screened per name, candidates split and exact distinct (name, proof position) matches on local recovery. |
| `static_projection_hits`, `static_projection_bytes` | Usable saved lists and value bytes read while looking them up. These bytes also count toward `static_read_bytes`. |
| `static_projection_writes`, `static_projection_write_bytes`, `static_projection_evictions` | Saved lists submitted, stored value bytes written and local lists removed on commit. Included in static totals. |
| `static_routes_written` | Compact route buckets submitted for publication. |
| `static_route_reads`, `static_route_entries`, `static_route_hits` | Nonempty compact route buckets loaded, entries in those buckets and positions confirmed via full digest comparison. Includes bucket reads for publication. |
| `static_locator_buckets`, `static_locator_entries` | Distinct point buckets requested per index, including misses and publication, and complete entries unpacked from them. |
| `static_digest_pages`, `static_predicted_rows` | Successful digest page loads and exact successor matches. The latter are a subset of reused positions. |
| `static_rows_reused`, `static_row_pairs` | Positions reused on the row path and distinct written names in them. |
| `static_replayed_rows` | Proofs whose names are recovered from live tokens using existing syntax evidence. Includes reused positions and syntax-only hits. |
| `static_row_pages` | Retained for comparing older versions. R12 through R16 load no forward name pages. |
| `static_dense_scans` | Joint passes when more than two names are suspect. Structural misses also use tokens without incrementing this counter. |
| `static_read_bytes`, `static_write_bytes` | Stored value lengths of successful static reads and writes, including guards and checksums. These exclude keys, SQLite page overhead and source reads. |
| `static_writes`, `static_evictions` | Records written or evicted across the static table. |
| `static_pack_evictions`, `static_eviction_batches` | Physical pack rows removed and nonempty static DELETE statements on commit. One statement may remove many rows. |
| `static_budget_scans` | Exact passes over static value sizes, including bootstrap and reconciliation after replacements. |
| `static_reclaimed_bytes` | Stored value bytes evicted on commit. Excludes overwritten values, keys and SQLite overhead. |

The private `static_v1` table keeps its 24 MiB value budget and 2 MiB
per-record limits. On first static publication, reconcile sizes and install
transactional insert and update charges. Each charge counts the entire new
value. Replacements and deletes can overstate the total. Reconcile before
evicting. Keep at most 128 local lists after commit. On crossing this
limit, remove a batch to leave the newest 96. On actual byte overflow,
discard local lists first. If still over budget, remove packed pages in increasing recovery
bands, oldest first within each band. Aim for one eighth free within the
last necessary band. Stop before entering another band just for headroom.
If all packs are exhausted, take the required oldest core records. When
no packs were removed in the transaction, retain the one-eighth target
only until 128 FIFO rows have been removed. Enforce the hard byte limit
even if that requires more rows. SQLite may reuse freed pages without
shrinking the file.
Existing clean body guards and R9/R10 syntax evidence
remain usable. R11 views, columns and point lookups also work. Old name
pages age out with the rest of the table. R11 segments lack digest pages.
A whole-body pass does not backfill them. Damaged, missing or oversize
records can increase work. Use a fresh private directory to measure a cold
build, or omit caching to check a result independently. See
[entry conditions](../projects/033-static-checks.en.md),
[reader invalidation](../projects/033-static-visibility.en.md),
[storage and projection](../projects/033-static-index.en.md),
[recovery and eviction](../projects/033-index-recovery.en.md),
[retention costs](../projects/033-index-retention.en.md),
[local recovery](../projects/033-index-projection.en.md),
[reader choice](../projects/033-reader-choice.en.md) and
[joint queries](../projects/033-joint-queries.en.md).

## Evolution

An independent implementation can supply `Queries` and run the same `Plan`
against the same fixtures. Cross-language exchange still needs a versioned
schema, stable entry identity including the resolution environment, ordered
streams and explicit missing capabilities. Python object layout and CLI report
JSON are private implementation choices for that purpose. The CLI JSON is a
diagnostic format. It omits most facts needed to evaluate new rules.

See [inherited rules](package-lint.md) for the smaller, data-only surface
available to dependency authors.
