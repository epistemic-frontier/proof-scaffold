# Project 033 · R9 incremental static checking

[中文](033-static-checks.zh.md) · [R8](033-description-dependencies.en.md) · [Review principles](../references/018-deterministic-review.en.md) · [R10 name visibility](033-static-visibility.en.md)

22 December 2026 · Native experiment, opt-in with `--review-cache`. Preserve the static gate, all eight rule predicates, public queries and independent verification.

## Acceptance

Compare complete CLI output and status against R8. Check all three pinned databases, a comment-only edit and removal of an earlier declaration with a distant reader. Inspect the original proof encoding checker independently. Require the old MM005 location and message, no review for an erroneous entry and full recovery after undo. Include unused compressed names, changes to hypothesis lifetimes, invalid syntax, imported labels and storage failure. Report work, latency and space separately.

## Boundary

Reuse only clean body checks on lexical blocks. Check proof references at their point of use. Keep scope transitions, duplicate declarations, inclusion, diagnostics and review admission live. Do not store issue lists or proof verdicts. Continue to defer cross-language exchange.

## Which facts survive an edit?

R8 permits forward links in prose. A proof name must be visible at its
point of use, even in an unused compressed header slot. The final domain
of description names and the R7 graph of actual calls both lose evidence
needed here. Review both versioned keys whenever a reusable predicate changes.

1. **Block bodies.** Once the R5 reader has certified a boundary, hash the
   ordered labels, operators and space-joined bodies. Keep scope directives
   and omit comments, layout and absolute positions. For an unchanged body
   require the entry conditions below. Record all explicit references,
   both ordinary proof names and compressed headers.
2. **Individual proof syntax.** On a new block or failed guard, hash the
   label and complete `$p` body, including formula, `$=`, header and encoding
   tokens. A hit covers proof delimiters, completeness, encoding syntax and
   unexpected directives. Still resolve names in order before making the
   theorem itself active. Stop on the first bad reference as before. Run
   the original checks on a syntax miss.

`Source` and lint share one reader and transaction. Only blocks adding no
issues supply new evidence. Group full 32-byte proof digests into 256 buckets
by first byte. Flush after traversal. If a merged bucket exceeds 1,024
items, keep just the new batch. The `static_v1` value budget is 24 MiB.
Each record has a 2 MiB limit before and after compression. See the
[counter definitions](../docs/analysis.md#interpreting-static-checks).

## Sufficient conditions for block reuse

At entry let D be all declared labels, A the active subset, I the known
import names and L the labels declared in this block. Begin with identical
body text that previously passed.

- L must be disjoint from D and I. This excludes entry collisions. A
  successful use of a name in L must have followed its local declaration.
  Its expiry relative to its uses is fixed by the unchanged scope instructions.
- Increment k only on closing a scope already present at entry. Opening
  and closing scopes within the block leaves k unchanged. Keep empty groups.
  Require enough incoming scopes for every such close, preserving the root.
- Let Hₖ contain hypotheses expiring when the k innermost incoming scopes
  close. Let Rₖ contain external names read at that stage. Require
  **Rₖ ⊆ I ∪ (A ∖ Hₖ)** for each k. External names can lose visibility only
  through incoming scope exits. A repeated read can share a check within
  a stage. The same name at another stage must qualify separately.

This condition establishes the visibility needed for body reuse. Keep
the root restriction on `$c`, duplicate checks, label registration, scope
stack, include expansion and final errors live at current locations.
A depth change can make a constant illegal. Removing a mandatory hypothesis
can leave valid syntax with an out-of-range slot. Call analysis still
detects that case and the affected rules skip. Proof validity remains a
separate verifier decision.

Use ordinary static checks for blocks with includes, physical files smaller
than 16 KiB and uncertain reader tails. Included files qualify independently.
Dynamic Python exports disable this optimization for the entry. Missing,
unavailable or damaged storage permits fresh computation. Use a private
directory under the user's control.

## Counterexamples and results

The [replay](../benchmarks/project033/README.md#r9-static-checks) observes
encoding checks and entry to individual proof name checks. Rebound counts
only previously checked syntax. Whole-block hits still check external sets.

| Input | Block-only syntax checks | Two-level syntax checks | Rebound | Outcome |
| --- | ---: | ---: | ---: | --- |
| Main database, warm | 0 | 0 | 0 | 975 findings |
| Edit the description of `idi` | 0 | 0 | 0 | One extra RV003 |
| Unused root `$f` | 40 | 0 | 40 | 975 findings, zero new frames |
| Delete `df-topgen` | 270 | 0 | 270 | MM005 at line 315605 |
| Append it at EOF and prepend two lines | 258 | 0 | 258 | MM005 at line 315607 |
| Restore original | 0 | 0 | 0 | 975 findings |
| Real #5436 change | 925 | 4 | 921 | 934 to 933 findings |

Originally `df-topgen` was on line 212009 and `tgval` on line 315606.
Restoring the name at EOF is too late. Both failures return status 1 and
suppress review for the affected entry. A separate matrix places each of
three names globally, at one of three hypothesis depths or nowhere.
Check all 125 combinations over three proofs crossing two scope exits.

The five-pair warm median changed from 15.297 to 13.438 seconds. Cold time
rose from 40.578 to 42.068 seconds and storage by 3,956,736 bytes.
The full source, declaration replay and entry conditions still cost work.
A useful next control is to reduce the 270 rebindings for `df-topgen` to
the actual readers while accounting for the cost of a reverse index.

Restoring each pre-edit cache before timing the complete #5436 change
gave medians of 12.696 and 12.657 seconds over five pairs. All five trials
repeated four syntax checks. The 0.3% difference does not demonstrate
consistent latency gains on edited input. Keep caching opt-in.
