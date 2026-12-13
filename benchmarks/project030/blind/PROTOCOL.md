# Project 030 · Blind implication trial 1

Register the questions by SHA-256 **before opening A**. Compare a fresh
planner's decomposition with bounded symbolic search at `caab7e0`. Score
transfer to B before releasing the setter's two reference proofs. Publish
the first pair, including any failure. No replacement problem, enlarged
budget, extra hint or new lemma after the freeze.

## Separation and order

1. A setter with no repository or solver context creates A (three premises),
   B (four) and a separate key containing fully expanded proof terms. Each
   file is compact sorted-key JSON with no trailing newline and a fresh
   32-byte nonce in hex. Record the three digests in `commitment.json`.
2. Open only A. A fresh planner sees its premises and goal and the calculus.
   It proposes a binary tree with numbered leaves and up to two distinct
   nonprimitive, ordered two-input rules. Every proposed rule must occur.
   Each fresh proof author sees only one rule statement and the calculus.
   Solving roles have no tools or shared conversation. One submission per
   role. The coordinator may serialize or rename variables, never repair a
   mathematical answer. Retain the submitted plan and terms.
3. Publish A, the planner's answer and the proof authors' answers before
   opening B. Freeze exactly the proved nonprimitive contracts used on A.
   Evaluate B automatically with only those contracts plus primitive
   detachment. Publish the B result before opening the key.
4. Reveal and check the reference terms separately. Check both questions
   for premise necessity (a classical countermodel per deletion) and
   failure of detachment alone. Flag any invalid challenge. Do not silently
   exclude it.

The host is trusted to enforce disclosure order. Fresh contexts and explicit
input restrictions provide procedural isolation on a shared machine. Git
history, nonces and digests allow checking the order and integrity of the
published data. They cannot prove ignorance or independence of training data.
The setter deliberately chose a related pair. This is one transfer trial.

## Rules and scoring

Atoms `p` through `z` are rigid in problems. Arrays `[a,b]` denote implication.
Use each premise occurrence exactly once. A postfix application `uv@` takes
the argument first and then the implication. Primitive detachment is `xy@`.
For each proposed ordered rule, use leaves `x` and `y` once, in that order,
and at most two fresh axiom leaves in total from

- `K` proving `a → (b → a)`
- `S` proving `(a → (b → c)) → ((a → b) → (a → c))`.

Require a principal contract up to variable renaming, with all proof and
output variables supplied by the inputs. Use the existing [search](../lemma_discovery.py)
unchanged for enumerating splits and ranking. Count all valid plans under
detachment alone, the two previous pilot rules plus detachment, the frozen
vocabulary plus detachment, and the full budget-two catalog. Remove each
frozen rule separately from the frozen vocabulary and repeat. Report how
many B plans survive. Also score the first ranked A plan of the full
catalog on B, freezing its nonprimitive rules independently of the planner.

**Primary outcome.** The proposed A tree and all its rules check, and at
least one B plan checks using a frozen nonprimitive rule, with zero
detachment-only plans for B. A reference proof need not match the selected
tree. Verify the actual Metamath proofs with mmverify and metamath-knife
under the [four approved declarations](../discovery/axioms.policy). Check
that the two caller contracts match the opened questions. Record a separate
size comparison in normal RPN labels, paying once for every frozen helper.
Size savings and superiority to earlier rules are separate questions.
