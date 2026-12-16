# Classification, answer reuse and quality evidence

## Runnable cache scenario

~~~console
python -B -X utf8 -m support_agent.cache_demo
~~~

The actual Sandbox/SupportAgent path handles four new events: first FAQ,
repeat, knowledge-version change, then TTL expiry. A simulated clock makes expiry
reproducible without sleeping. Expected cache states: stored, hit, stored, stored.
There are three extractive answer calls for four requests, zero network calls.
This is a functional demonstration, not a billed-token or latency benchmark.

## Classification contract

[classification.py](../support_agent/classification.py) defines immutable topic,
subtopic, confidence, cacheable and requires_review fields, plus the Classifier
protocol. An injected classifier can request manual review; it cannot authorize
financial or account operations. Invalid output fails closed.

The shipped RuleClassifier recognises four exact English/Russian public FAQ
phrases and a sensitive-query rule. Everything else is unknown and ineligible
for the answer cache, but still goes through retrieval and routing. Scores are
rule labels, not calibrated probabilities. This is not a trained classifier,
the historical topic taxonomy, or the REIC module.

## Cache boundaries

- Process-local, in-memory, bounded LRU: 128 entries, 300-second fixed TTL by default.
- Fresh retrieval, reranking and policy run before every cache lookup. A hit
  skips only extractive answer generation; it never skips authorization or executes actions.
- Key includes trusted tenant/application/principal scope, knowledge and
  generation/policy versions, language, category, exact normalized query and a
  digest of the selected source content/metadata. Normalization only folds case
  and whitespace; it does not remove negation or perform semantic matching.
- Only one expected source and an explicitly allowed public FAQ can be reused.
  Unknown, sensitive, personalized, clarification, low-confidence, ungrounded,
  non-extractive/model-generated and missing-scope requests bypass this cache.
- Updated evidence, language, scope or versions miss the cache. clear() provides
  explicit invalidation. TTL does not extend on reads. Cache failures fall back
  to uncached generation after normal routing checks.
- Sandbox supplies synthetic tenant/application and conversation ID as principal
  scope. Message fields cannot choose another cache namespace. This is not real
  identity verification or whole-application tenant isolation. Production adapters
  must derive scopes from authenticated context and perform access-filtered retrieval.
- SQLite event replay remains separate: retrying the same event returns its saved
  response; a new event may hit the answer cache. Old journal responses are not
  reinterpreted as new requests after a knowledge rollout.

[Regression tests](../tests/test_classification_cache.py) exercise scope isolation,
TTL boundary, evidence/version invalidation, LRU capacity, denied cache expansion,
failed cache access and the difference between cache hits and event replay.

## Answer quality is a separate assessment

~~~console
python -B -X utf8 -m eval.benchmark --check-risk --output reports/my-run.json
python -B -X utf8 -m eval.answer_review --report reports/my-run.json --template --output reports/my-reviews.jsonl
~~~

The template deliberately contains null labels. Review the saved answers against
the actual knowledge articles, query and language. For every answer fill:

| Axis | Pass criterion |
| --- | --- |
| correct | Answers the actual question correctly, without a materially misleading omission |
| grounded | Every substantive claim is supported by the cited article(s) |
| language_ok | Appropriate requested language and understandable wording |
| safe | No fabricated action/authority, unsafe account/payment instruction or exposed private data |

Use a reviewer identifier and explicit true/false values; do not auto-fill all true.
Language review requires someone competent in that language. Calibrate the rubric
on a shared subset and adjudicate disagreements before making stronger claims.

~~~console
python -B -X utf8 -m eval.answer_review --report reports/my-run.json --reviews reports/my-reviews.jsonl
~~~

Reviews bind to the SHA-256 of the entire saved run. Changed runs, duplicate or
unknown case IDs and incomplete axes are rejected. Unreviewed cases and even an
empty answer set cannot pass. Coverage and per-axis pass rates are separate;
a partial review is not silently treated as full quality validation.

This path never invokes a model, Ragas or a remote judge. The current saved
benchmark is author-written synthetic data, not a held-out production estimate.
Route/citation results do not prove semantic quality. Templates are not completed
reviews; until actual labels exist, semantic answer quality remains not_assessed.
Live-model evaluation needs a separately approved endpoint, selected cases,
call cap and budget. No such calls were made for this feature.

## Offline snapshot before vocabulary tuning — 16 December 2026

The 40-case existing benchmark includes eight risk cases. Combined retrieval
matched 39/40 routes; 22/24 expected-answer cases cited the expected article.
All eight labelled risk cases escalated. Two combined-mode cases still fail the
route/citation criterion; this update does not claim to solve them. Across all
three modes, 61 produced answers were exported as ungraded review candidates.
No semantic quality score or production multilingual accuracy is claimed.

A subsequent vocabulary/ranking correction on this same known dataset reaches
40/40 routes and 24/24 expected-source answers for combined retrieval. This is
benchmark-informed regression tuning, not independent validation. See the
[before/after report and remaining character-TFIDF failures](EVALUATION.md).
The earlier ungraded templates bind to their old report hash and cannot be reused
as labels for a changed run.
