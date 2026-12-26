# Inherited review rules · experimental version 1

[Review principles](../references/018-deterministic-review.en.md) · [Compatibility and tests](../projects/033-deterministic-review.en.md)

A native Metamath proof package can publish deterministic advice. A consumer
running `skfd lint --review` obtains that advice from its installed dependency
graph. Ordinary `lint`, `format` and `verify` do not run inherited rules. Only
the consumer decides whether a finding affects its workflow.

## Publish

Place `skfd-lint.toml` at the package root beside the project descriptor.
Include it as data beside the descriptor when packaging a wheel.

```toml
version = 1

[[rule]]
id = "old-api"
kind = "avoid-call"
value = "old"

[[rule]]
id = "fmt"
kind = "proof-encoding"
value = "compressed"
```

Install the directory or a descriptor-bearing wheel with `skfd install`.
The installer validates the sidecar and includes its exact bytes in the
installed payload digest. Changing a declaration changes the pin, even if the
proofs have not changed. A raw `.mm` install picks up no adjacent policy.
Unknown fields, duplicate IDs and unsupported kinds are rejected. This file
cannot name an executable, Python module or callback.

* `avoid-call` concerns the publisher's own exported assertion. Only an actual
  direct invocation counts. An unused compressed slot, a local homonym or a
  call to another provider does not count. A transitive rule cannot widen
  visibility. A label from a non-direct provider is outside the call domain.
  Use `provider::label` to disambiguate a bare name in a proof.
* `avoid-dependency` (development preview) extends the same check along
  actual calls to earlier local theorems. It reports the provider, export,
  one next hop and the length of that path. Other packages remain opaque.
  The path need not be the shortest. Duplicate declarations merge by kind,
  provider and value. Direct and transitive policies remain distinct and
  may both apply to a direct call.
* `proof-encoding` accepts `compressed` or `uncompressed`. Its scope is every
  local theorem of the entry being reviewed. A global preference can
  legitimately conflict with another package preference.

For example, a provider can expand the scope of `old-api` by replacing
its record with the following one. Upgrade readers **before** publishing
this new kind. Older readers, including 0.3.1, reject unknown kinds.
Changing back also requires updating the dependency pin.

```toml
version = 1

[[rule]]
id = "old-api"
kind = "avoid-dependency"
value = "old"
```

## Resolve

The resolver walks declared native proof imports, starting with the direct
imports selected for the entry. Python units are opaque boundaries. It never
loads a builder or fetches a dependency. A package appears once, including in a
diamond. Each incoming dependency pin is still checked. A label used in a
proof and the origin of a rule are separate identities.

| Situation | Outcome |
| --- | --- |
| Different providers use the same local ID | Retain both qualified `unit::id` records and their payload digests. |
| Identical predicate, scope and value | Emit once under the lexicographically first active ID. Other records say `merged` and identify it. |
| Opposite encoding preferences | Report all participants and values in `skipped["proof-encoding"]`. Suspend only that group. |
| Unknown or ambiguous call origin | Mark the affected rule `unavailable` rather than attributing a call to an arbitrary package. |
| Cycle, missing transitive unit or incompatible transitive pins | Skip the whole inherited phase, with `skipped["inherited"]`. A partial graph could conceal a conflict. Built-ins still run. |
| Missing or invalid direct import | Existing static diagnostics take precedence. |

The store resolves one payload per unit name. Checking both edges of a diamond
detects incompatible pins. It does not install parallel versions or solve a
version constraint system. Unpinned edges use the selected installed payload.
Treat the whole dependency graph as part of a reproducible review environment.

## Decide locally

If `a::fmt` asks for compressed proofs and `b::fmt` asks for uncompressed
proofs, neither wins by dependency order or distance. Select the former by
disabling the latter in the consuming source project's `pyproject.toml`.

```toml
[tool.skfd.lint]
ignore-inherited = ["b::fmt"]
```

Alternatively run `skfd lint --review --ignore-inherited b::fmt . --json`.
Local and command-line ignores are combined before resolving conflicts. Local
ignores are never exported. They match a qualified ID across payload updates.
A review of an installed unit has no consuming source descriptor, so use the
flag there. To request specific built-ins alone, use `--review-rule RV002`,
repeatable. A `--review-target` also requests RV008.

Each report with exported policies includes `inherited`. Inspect `status` and
`skipped` before interpreting a lack of findings. Status `active` means the rule
was selected, even if its applicability domain is empty. Advisory findings and
policy conflicts do not alter ordinary static lint success.

## Limits

The three predicate families have explicit equality and conflict semantics.
No claim of general consistency is made for future rules. Before adding a kind,
specify its applicability, evidence, comparison key and combination operation.
For example, bounds on the same metric could intersect, with an empty
intersection reported as a conflict. Overlapping edits would need a separate
check. This version offers no fixes and no package-supplied executable rules.
