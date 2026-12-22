# Reference 018 · Evidence and authority in deterministic review

[中文](018-deterministic-review.zh.md) · [Terminology 000](000-terminology.en.md) · [Project 033](../projects/033-deterministic-review.en.md)

22 December 2026 · Proposed principles for the R3 prototype and its rule authors. Each library and the Metamath community retain authority over their contribution policies.

## 1. What may the tool decide?

A lemma has one local caller. That caller invokes it twice. A tool can show both declarations, the count and the lemma's frame. The author can then consider whether separate hypotheses would serve that caller better than a conjunctive input. The intended use of the lemma matters to that decision.

**Automate an observation only when it has an explicit predicate, can be recomputed from specified inputs and can be traced to evidence.** Repeating the same score on every run cannot by itself justify an assessment of writing quality. A reader should be able to confirm or disprove each observation.

| Decision | Authority | Consequence |
| --- | --- | --- |
| Does the source pass ordinary static checks? | Ordinary lint | Report input errors and determine static check status. |
| Does a specified condition hold? | Review rule | Give a location, observation and relevant supporting sites for inspection. |
| Is the proof valid in the given environment? | Metamath verifier | Give a verdict within the scope actually checked. |
| Should the project accept, move, remove or publish the work? | Authors, maintainers and project acceptance procedures | Weigh mathematical intent, library policy, dependencies and independent verification. |

A valid proof can attract all eight findings. A source with no findings can fail to prove its stated conclusion. Keep regression examples for both. Review must leave the source intact, confer no axiom approval and never raise the acceptance level defined in [Project 030](../projects/030-incremental-proof-checking.en.md).

## 2. Bound the claim by the evidence

Review one entry and its ordered include closure. Retain the resolved providers, revision evidence, rule selection and target order. Names and line numbers locate a particular input. A cross-version claim needs its own explicit comparison relation.

| Supported observation | Limits on interpretation |
| --- | --- |
| An earlier theorem has an identical literal frame, preserving hypothesis order, variable spelling and mandatory disjoint pairs. | Whether one proof can replace the other and whether the dependency is desirable require separate decisions. |
| A proof invokes an assertion twice. | A compressed table may contain unused labels. A recall of a saved result adds no original invocation. |
| An assertion falls outside the selected local proof closures. | Other goals, public interfaces or future work may still need it. |
| A formula uses a constant declared in a different marked mathbox. | Syntax using existing symbols and the community's permission to use the reference are separate questions. |

A negative claim such as “no local callers” requires a complete relation over the stated domain. From the request and report together, readers must be able to distinguish an unselected rule, a check skipped for insufficient evidence and a completed check with no match. Never guess an ambiguous provider. An invalid target prevents reporting the complement of a partial union.

[Reference 013](013-proof-api-for-verification-construction-search-and-exchange.en.md) addresses proof interfaces. [Reference 016](016-mathbox-community-practice.md) records community practice. [Reference 017](017-ontology-first-knowledge-organization.md) explains why dependency edges alone cannot decide classification. They also cannot establish authorship or mathematical value.

## 3. Packages may offer advice. Consumers decide.

A package author knows the package's interface. Each recommendation must identify its scope. A check for calls to an old theorem concerns assertions the publisher actually supplies. Transitive advice cannot make new names visible. An encoding preference for all local proofs has a much wider scope.

1. **Establish origin.** Address a rule by provider and rule ID, retaining the selected payload digest. Check every incoming pin in a diamond. Suspend inheritance on an incomplete or inconsistent graph since it may conceal one side of a conflict.
2. **Check compatibility.** Apply local exclusions first. Compare predicates, domains and values. Coalesce identical advice and retain its origins. List mutually exclusive demands on the same domain and suspend that group. Independent checks continue. Dependency order and distance confer no authority.
3. **Keep the decision local.** Exclusions apply only to the consumer. A dependency cannot convey executable review code, automatic edits, a build veto or axiom approval. Enforcing advice as mandatory policy requires an explicit consumer decision.

R3 implements two declaration kinds. Their composition is defined in the [package guide](../docs/package-lint.md). Opt-in global preferences and separate policy digests remain open questions. No general compatibility result for executable plugins follows.

## 4. When does a lesson qualify as a rule?

Record the following before implementation. A lesson that cannot yet answer these questions belongs in the human review guide.

- State a falsifiable claim, the applicable syntax and the objects covered.
- Identify the minimum facts, their locations and the response to missing evidence.
- Give a match, a near miss that changes only the decisive condition, and an input that invalidates the evidence.
- Draft the message, identify the decision left to the author and explain interactions with existing rules.
- Provide a stable identifier. Explain older reports, migration and withdrawal. Preserve failing controls.

For example, the RV005 predicate makes it possible to distinguish one caller invoking a lemma twice from two callers invoking it once each. [Project 033](../projects/033-deterministic-review.en.md) records the current predicates, tests and outstanding work.
