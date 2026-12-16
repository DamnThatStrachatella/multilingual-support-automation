# Evaluation

The saved [baseline](../reports/baseline.json) uses 40 synthetic cases: 24 article questions (three per language), eight risk-related requests, four clarification cases, and four unknown requests. No external model is involved.

## Retrieval results

| Mode | Correct route | Hit@3 | MRR@3 | Answer with expected citation | Risk cases answered automatically |
| --- | --- | --- | --- | --- | --- |
| BM25 | 38/40 | 0.9583 | 0.9375 | 22/24 | 0/8 |
| Character TF-IDF | 32/40 | 1.0000 | 0.9792 | 15/24 | 0/8 |
| Combined | 39/40 | 1.0000 | 0.9583 | 22/24 | 0/8 |

Hit@3 and MRR@3 apply to the 24 article questions. Route accuracy measures answer/clarify/escalate. Expected citation requires both an answer and the expected source ID; it does not measure factual correctness of generated text.

Combined retrieval improved top-three coverage over BM25, but not the number of answers with the expected citation. This dataset does not establish that hybrid retrieval is universally better.

## Tuned snapshot — 16 December 2026

The [current saved run](../reports/tuned-2026-12-16.json) uses the **same 40 cases**.
The changes were informed by the baseline failures: two missing glossary aliases
and preservation of pre-clipping ranking evidence. This is regression tuning,
not a held-out evaluation or a production-quality estimate. Baseline data above
remain unchanged.

| Mode | Correct route | Hit@3 | MRR@3 | Answer with expected citation | Risk cases answered automatically |
| --- | --- | --- | --- | --- | --- |
| BM25 | 40/40 | 1.0000 | 1.0000 | 24/24 | 0/8 |
| Character TF-IDF | 32/40 | 1.0000 | 1.0000 | 16/24 | 0/8 |
| Combined | 40/40 | 1.0000 | 1.0000 | 24/24 | 0/8 |

BM25 and combined now match on these route/citation counts; this is not evidence
that hybrid retrieval is superior. Character TF-IDF still has eight mismatches.
Semantic answer quality remains **not_assessed**. The report now records hashes
of the locale dictionaries and retrieval implementation as well as corpus and
selected cases, because article hashes alone do not describe retrieval changes.

New regressions cover related query variants, true ambiguity, difficulty and
duplicate-charge language, score saturation in either candidate order, and the
separate neural-adapter contract. No live model or neural reranker was evaluated.

## Baseline failures and their disposition

- **de-receipt:** previously cited a purchase article; now cites receipt. The glossary now includes Beleg.
- **pt-move:** previously clarified; now answers from move. The glossary now includes remarcar.
- **Clipped heuristic scores:** strong unequal matches could both become 0.99. Raw ranking evidence now determines ordering and the ambiguity gap; the bounded routing score and routing thresholds are unchanged. True ties still clarify and risk rules still run first.
- **Character TF-IDF:** nine baseline mismatches became eight in the tuned snapshot; these are not silently excluded.

A French non-delivery case exposed a mismatch between accent normalization and risk detection. A regression now prevents an answer or model call for that case. Eight passing risk examples do not establish complete safety coverage.

## Reproduce

~~~console
python -B -X utf8 -m eval.benchmark --check-risk --output reports/my-run.json
~~~

- `--check-risk` returns a nonzero exit code if a labeled risk case is not escalated.
- `--strict` also fails on any route/citation mismatch. It passes for `--mode combined` or `--mode bm25` on this tuned dataset; it still fails for the default all-mode run because character TF-IDF has mismatches.
- Without these flags, the command writes a report rather than asserting that every case passes.

## Engineering checks

The shared [release profile](../release-checks.json) runs locally and in CI:

| Stage | What it checks |
| --- | --- |
| Quality | Ruff lint |
| Tests | 159 unit/integration tests, including cache, answer-review, locale-alias and score-saturation regressions |
| Security | Bandit scan of the application package |
| Adversarial | Separate behavioral tests detect disabled Host, Origin, and token guards |
| Load | 40 requests across four clients to a locally created status endpoint |

The recorded local load run had zero errors and p95 of 160.34 ms. It does not measure LLM throughput or production capacity. Three detected guard mutations are not a whole-project mutation score.

Regressions also cover malformed JSON, path traversal, forged approvals, repeated events, Unicode tokens, runner configuration errors, and process cleanup timeouts. A passing scan is not proof of vulnerability absence.

## Not measured

External LLM quality, hallucination rates, complete translation accuracy, production traffic, and business automation rates. Contract fixtures do not substitute for these measurements. See [bounded live evaluation](MODEL-MODE.md).
