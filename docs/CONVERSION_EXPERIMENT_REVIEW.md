# Conversion experiment review

Use **Specialists → Conversion Experiment Review → Conversion Experiment Review**. The existing guided workbench exposes five numeric fields and four optional confirmations. This is a bounded explicit analysis, not automatic chat routing, a runtime A/B assignment service, or an action runner.

- Enter aggregate control and variant visitors and successes. Every visitor must be a distinct randomized analysis unit with at most one binary conversion.
- Enter a positive, prespecified practical threshold in **percentage points**. For example, 2 pp means increasing 10% conversion to at least 12% is materially useful.
- Set each of four confirmations to Yes only if actually verified: randomized assignment, independent unique units, fixed horizon with a single prespecified outcome, complete comparable measurement. Any No (default) means descriptive counts/rates/effect only; no p-value or confidence interval.
- Example synthetic review: control 100/1000, variant 180/1000, minimum worthwhile threshold 2 pp, all confirmations Yes. Output: 10% vs 18%, +8 pp, nominal 95% interval wholly above +2 pp and equality-test rejection. This supports a practical improvement conditional on design; it does not automatically authorize release.
- Small or extreme success/failure counts: the normal-approximation test is withheld; the approximate score interval is labelled as such. If an exact test is needed, use a suitable independently validated method instead of interpreting a missing p-value as failure to reject.

## Statistical contract

Effect is variant rate minus control rate. The nominal 95% interval uses Newcombe's method 10 (hybrid of Wilson score intervals without continuity correction) for the difference of independent binomial proportions; no Wald or relative-lift interval. References: [Newcombe, 1998, PMID 9595617](https://pubmed.ncbi.nlm.nih.gov/9595617/); [NIST TN 2106, §2.1.1](https://nvlpubs.nist.gov/nistpubs/TechnicalNotes/NIST.TN.2106.pdf) for pooled two-proportion normal approximation test.

Equality test: two-sided pooled z, alpha 0.05, with conservative requirement that all four observed AND null-expected cell counts are at least 10. The interval and z test are different approximate procedures and may disagree near a threshold; practical improvement/decline requires both equality-test rejection and interval completely beyond the chosen threshold. An interval within the practical range is not formal equivalence (TOST was not applied), and inconclusive does not mean no effect. Very small floating-point p-values that underflow are represented using an upper bound, not a reported exact zero.

This is fixed-horizon aggregate-only decision support, not sequential testing, clustered or matched inference, automatic sample-ratio mismatch detection, adjustment for multiple outcomes/subgroups, causal proof, or production rollout. Aggregate counts cannot verify randomization, unique IDs, attrition, exposure balance or business guardrails. The tool never connects to a data source, executes arbitrary code, changes a project, or contacts a provider.

## Verification

No new runtime dependency. Nine local standard-library test methods cover 4,225 small 2x2 count combinations plus invalid, zero, extreme, asymmetry, design and practical-significance cases. One hundred seeded synthetic reference comparisons independently checked Wilson limits with SciPy binomtest and uncorrected two-by-two chi-square p-values. SciPy was used only in local QA, not required by the app or CI tests. API metadata, invocation and invalid input regression is included for repository CI; browser tests, full CI and production release remain separate gates.
