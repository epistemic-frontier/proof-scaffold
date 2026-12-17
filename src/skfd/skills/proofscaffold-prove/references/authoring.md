# Author from a pinned database

Read the seed as bytes. Use the SHA-256 from its verification record. Select the labels actually needed for the current derivation. The returned environment has the target's active hypotheses and disjoint-variable conditions, plus contracts for the selected earlier assertions. It starts with an empty proof. A missing, out-of-scope or later label raises an error listing the unavailable references.

For example, the implication-chain fixture has target `mp2`, an assertion `mp`, and hypotheses proving `p` and `p → q`. Given the seed bytes and their verified digest:

```python
from skfd.proof import TheoremSlice, apply_rule

env = TheoremSlice.for_authoring(
    seed, "mp2", verified_sha256=verified_digest, references=["mp"]
)
contract = env.imports["mp"]
inputs = [apply_rule(env, h) for h in ("wp", "wq", "two.p", "two.pq")]
assert apply_rule(env, "mp", inputs) == ("|-", "q")
```

Supply one token sequence per mandatory hypothesis in `contract.hypotheses` order. An active hypothesis takes zero operands. Keep the child derivations with each resulting formula so the final RPN can emit the children in order followed by the rule label. On `RuleApplicationError`, inspect `exc.diagnostic` for the rule, offset, code, and available expected and actual tokens. A single application checks the supplied formulas. The enclosing proof establishes that each operand was derived.

For this example, a complete candidate uses the intermediate `q` and the remaining implication:

```python
from skfd.proof.session import ProofSession

rpn = "wq wr wp wq two.p two.pq mp two.qr mp".split()
attempt = ProofSession(env).start_attempt()
attempt.replace_steps(0, 0, tuple(rpn), revision=0)
result = attempt.check()
assert result.status == "accepted_locally", result.diagnostic
```

Submit the selected proof through the task's integration and independent verification path. A compressed seed works for contract lookup. Project 030 file handoff currently requires a self-contained seed with normal RPN proofs. Use the project's whole-database judge when it supplies a compressed seed and its own submission procedure.

## Choosing a derivation

If several rules fit, use [proof costs and reuse](proof-cost.md) to rank them with the actual premise costs. For an existing target, check an RPN sketch with `skfd proof-cost advise` or look for an earlier lemma with `skfd proof-cost reuse`. Submit only steps that fit the task's scope and dependency policy.

When several targets repeat an internal derivation and the project permits new declarations, follow [automatic lemma extraction](extract.md). In a Python project, carry accepted changes back to the constructors and verify the rebuilt artifact. Generated monoliths are temporary.
