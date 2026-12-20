# Discovering witness transports from rules

A reversal may change the hidden arguments of a rule. Treat an application as a relation between public values and completions. A transport must carry every admissible completion to an admissible completion over the reversed public value. A reversible transport must also square to the identity. This is a statement about values of variables and the positions of premises. Metamath proof terms retain their derivations.

## Reproduce

```sh
skfd proof-cost scope input.mm
skfd proof-cost reverse-study input.mm --premises --output mirrors.mm
skfd proof-cost reverse-study input.mm --output coordinates.mm
```

All input files must be self-contained. Use `--sha256` to pin the input. Each study checks the original and concatenated database before writing a fresh suffix. Each command starts with the original input. Keep studies separate from cost estimates. The MCP `witness_scopes` response shares the CLI's `premise_reversals` and `witness_reversals` hints. Only the study generates proofs.

## Propositional rules

The first study scans verified proofs with 2–6 wff variables, 2–8 essential hypotheses, no distinct-variable conditions and up to 128 tokens per formula. The fragment includes negation, conjunction, disjunction, implication and biconditional. It enumerates involutions of the variables in the conclusion preserving both the unordered formula tree and its truth table. Simultaneous swaps are allowed. The held-out variables are the wff variables occurring only in the hypotheses.

1. Extend each candidate over the private variables. Match premise positions first by literal formula, then by complete truth profiles. For a fixed profile class of size n there are I(n) involutions where I(0)=I(1)=1 and I(n)=I(n−1)+(n−1)I(n−2). Two exchanged classes must have the same size n and contribute n! choices. All classes contribute multiplicatively. Also test the conjunction of the hypotheses when individual profiles fail.
2. If variable renaming fails, enumerate the sets of satisfying private assignments. Equal sizes on every public pair are necessary and sufficient for some involutive transport. Match by rank in each pair, including the complementary truth class. Try a single context-independent action first. For one private bit search all expressions with at most two connectives for a simple total involution, checking all assignments. The bound limits term synthesis. It does not limit the validity of the cardinality test.
3. If only nonemptiness is preserved, try a public selector for each new private bit. A selector can lose information. If the target is empty, report an explicit obstruction. Scope hints are proposals. Check `proof`, `inverse` and `obstruction` in the study output separately. A missing term or proof is inconclusive about provability.
4. Rebuild the required hypotheses by substitution, verified unary or binary rules, or a classical case split. The last step uses the original rule. A nonlinear change of hidden values also receives a separate double-reversal proof when invertible. Each obstruction deduction verifies a signed list of the two finite fibers, in bit order. Reading off their cardinalities is a separate finite argument. There is no assertion about the impossibility of proving the conclusion by other means.

For `rbsyl` the only constant action on the hidden bit exchanges its values. For `bitrid` the ambient action may be conditional. Under `impel` a selector can exist even when the sizes differ. For `3syljci` an empty target can occur. The study may use any earlier assertion in the verified input for a bridge. It is an append-only experiment and cannot justify inserting an instance earlier in the database.

## Coordinates

The second study requires the two logical interfaces for branching and pairing, a nonzero factor interface and a shared interval parameter. Their complete types, declarations and binder structure are checked before applying supported RPN plans. The search reads the open equation from the contract. It normalizes a scalar residual N−tD and computes the induced matrix on (N,D) for each role permutation by two independent coefficient columns. It checks every monomial and rejects poles and failures to preserve the carrier. The recognized scalar fragment is deliberately limited. Other field identities and nonlinear or higher-dimensional reconstructions may exist.

The same solver reads scalar triple product expansions. A unanimous inferred sign table guides bracket orbit selection in scope discovery. Conflicting tables suppress this suggestion. Databases without a matching expansion keep the cyclic default. The inferred matrices are conditional equation identities until their assumptions have been discharged. In particular a transformation on the projective line may fail on the closed unit interval.

## Frozen control

On the `set.mm` snapshot of SHA-256 `c05f5acd17e5d41a699627a4cd081f9df4c3e3a09f0647b52a29e0ed410b86ff`, 494 rules were eligible and 186 gave 310 public reversals. Only 116 involved hidden variables. Of these, 80 admitted reversible actions, 27 admitted only reselection and 9 had an empty target. The full run generated 198 reversed instances, 22 inverse identities and 139 signed fiber checks. The two-way tests check individual involutions. Relations between different generators require a separate composition test.
