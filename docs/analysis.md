# Shared Metamath analysis · R3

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
