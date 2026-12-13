# Project 031 · Proof engineering and program verification

[中文版](031-program-verification-boundary.zh.md) · [Program Verification](https://github.com/epistemic-frontier/program-verification) · [Project 030](030-incremental-proof-checking.en.md)

2026-12-13 · Architecture proposal. This document records the vision, responsibilities and first integration checks. The change is documentation only.

## 1. Vision

A mathematician should be able to hand a lemma to another author. A programmer changing a function should be able to tell which guarantees survive and which need new proofs. Both rely on proofs that people and agents can construct, compose, diagnose and independently replay without trusting the original authoring process. ProofScaffold provides this shared infrastructure.

Each field retains its own judgment. Mathematical researchers decide whether the formal statement captures their question. Program verification also asks whether a particular source revision satisfies a specification under an execution model. Following [Project 030 §1](030-incremental-proof-checking.en.md), Proof Lab continues to handle mathematical tasks. [Program Verification](https://github.com/epistemic-frontier/program-verification) owns the corresponding work for programs.

## 2. Why separate these responsibilities

Consider a Boolean conjunction function. Change the assignment on its true branch from `r = y` to `r = x`. The old Metamath file is byte-for-byte identical and still verifies. The new function returns True on (True, False). Validating a proof and accepting a claim about this revision require different evidence.

The criterion is **which changes invalidate each judgment**. These responsibilities need not correspond one-to-one to packages.

| Layer | Owner | Question | Revisit when |
|---|---|---|---|
| Formal checking | Metamath verifiers | Does the proof follow from its declarations, hypotheses and distinct-variable conditions? | Proof bytes, environment or checker changes |
| Proof engineering | ProofScaffold | How do we construct, link, trace, incrementally check, rebuild and audit proofs against supplied policies? | Contracts, dependencies, workspace or acceptance policies change |
| Logic and mathematics | metamath-prelude, metamath-logic, selected libraries or a set.mm fragment | Which definitions, axioms, lemmas, types, hypothesis orders and variable constraints are available? | Theory version, representation or axiom commitments change |
| Program semantics and logic | program-verification | What is a state or an execution? Which semantics and premises justify each Hoare rule? | Evaluation order, exceptions, termination or state model changes |
| Language front end and verification conditions | Language modules in program-verification | Which programs belong to the fragment? What statements follow as obligations from a program and its specification? | Source, language version, contract, translator or fragment changes |
| Application acceptance | Each downstream project | Which object and cases does the proof cover? What assumptions, finite evidence and open questions remain? | Task intent, subject identity, scope or evidence changes |

In [the white paper §3](../WHITEPAPER.zh-CN.md), Python hosts the proof builder. Here Python can also be the language being studied. Another builder could produce the same proof, while changing the studied language's evaluation rules may change the theorem. ProofScaffold's public proof interfaces need no knowledge of Python conditionals, mutable objects or exceptions.

## 3. Two examples of the boundary

**Sequential composition.** Let R and S describe normal completion of two blocks. A downstream theory can derive this inference in first-order logic.

$$
\frac{P(s)\land R(s,m)\to I(m)\qquad I(m)\land S(m,t)\to Q(t)}
{P(s)\land \exists m\,(R(s,m)\land S(m,t))\to Q(t)}.
$$

Proof engineering preserves the two ordered hypotheses and the distinct-variable conditions. Program logic interprets m as an intermediate state and justifies relational composition for sequential execution. This reasoning gives partial correctness. Exception freedom and termination require separate obligations.

**Boolean branch.** The consumer derives `pybothvc` from restricted source and a conjunction specification and supplies a theorem contract and proof. Proof tools check the statement and replay the derivation. The consumer must recompute the target from the designated source, compare it to the proved statement and report formal and translation evidence separately. A source digest detects stale evidence. Translation soundness requires its own argument.

These proofs can evolve independently. The branch proof does not need to import the composition rule.

## 4. Collaboration and acceptance

1. **Define the task downstream.** Pin source, specification, semantics, translator and theory inputs. Distinguish normal return, exception freedom and termination. Retain the mapping from source locations to obligations.
2. **Use shared proof tools.** Supply expected theorems, axiom policy and proof material to a versioned ProofScaffold. Use the [proof API design in 013](../references/013-proof-api-for-verification-construction-search-and-exchange.en.md) and [checking levels in 030](030-incremental-proof-checking.en.md). Record candidate checks, single-verifier replay and release acceptance separately.
3. **Decide the application claim downstream.** Check source correspondence, coverage of every required obligation and the scope of the formal record. Even after L4, explain the evidence for translation soundness and the execution model.
4. **Recheck what changed.** Regenerate obligations after an implementation edit. A stable theorem contract and environment may allow proof reuse under 030. The claim for the new program still needs acceptance.

Dependencies run from the program project to the proof tools. Installing, testing and releasing ProofScaffold must work without fetching the consumer. Each project owns its CI, versions and backlog. A consumer may compare pinned and candidate releases.

## 5. When a change belongs here

Remove the application vocabulary and ask whether an independent proof-engineering problem remains. Examples include losing hypothesis order on import, dropping distinct-variable conditions across modules or failing to locate a bad step. Provide a small reproduction with pinned inputs, expected behavior, observed failure and a negative control. Try the existing interfaces first.

Program states, Hoare calculus, weakest preconditions, invariant discovery, source analysis and program-level verdicts stay downstream. Theory-specific typing issues belong to their library. This proposal preserves the open questions in [027 §§6 and 12](027-prelude-boundary-rfc.en.md) and [the sixteen roots in 028](028-top-level-knowledge-release-units.en.md). It leaves Prelude and the publishing model for program theories unchanged.

## 6. First checks

- Here, keep builds and interfaces unchanged. Mathematical tasks require no program semantics objects.
- In a clean downstream checkout, replay the sequence and Boolean examples with fixed dependencies and no upstream source edits or runtime registry patches.
- Negative controls should distinguish a stale proof after a program edit, missing distinct-variable conditions, a missing obligation and an extra axiom. Identify the failing layer.
- Proving the verification-condition generator sound for a restricted language remains a research objective. The initial examples and finite enumeration supply starting evidence.
