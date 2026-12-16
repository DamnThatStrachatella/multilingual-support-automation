# Business case and executable coverage

This repository is a representative support workflow, not a reconstruction of
the entire deployed system. Start with the actual end-to-end business tour:

~~~sh
python -B -X utf8 -m support_agent.case_tour
~~~

It runs retrieval, a two-turn clarification, unsupported-request handoff and all
four operation types against the real SQLite journal. No answers or effects in
the output are prerecorded. Financial/fulfillment effects are local simulations.

| Business requirement | Executable path | Evidence |
| --- | --- | --- |
| Find and cite a knowledge article | Combined retrieval, reranking and SupportAgent policy | case_tour; test_case_tour; retrieval benchmark; test_locale_aliases; test_ranking_saturation |
| Keep context when asking a follow-up | Journal-backed ConversationState and SupportAgent.handle | test_short_reply_after_restart; test_knowledge_and_followup_use_actual_sources |
| Hand off an uncertain or sensitive request | Sandbox.webhook queues a ticket; assign separates ownership | test_handoff; all four tour operation routes |
| Issue a paid or rented item after a trusted check | Sandbox.register with purchase/rent Request and risk_clear=True | test_issue; test_purchase_and_rental_have_one_simulated_effect |
| Do not infer financial authority from a message | Webhook ignores approved=True; register requires assignment; refund waits for a separate simulator confirmation | test_refund; test_refund_approval_is_separate_and_survives_two_restarts |
| Review a frozen/restricted account without automatically unblocking | restriction_review records review_with_check, never an effect | test_restriction; test_risk_review_does_not_unblock_or_execute |
| Avoid a second action on retry/restart | Event digest journal and persisted refund status/effects | test_duplicate_webhook; case_tour confirmation replay after reopening SQLite |
| Preserve evidence of processing | Structured observer events and benchmark reports | observability.py; eval/benchmark.py |
| Classify before routing | Typed classifier protocol and conservative rule-based implementation | test_classifier_is_explicit_and_conservative; test_invalid_classifier_fails_closed |
| Reuse only eligible public FAQ answers | Scoped exact cache after fresh retrieval/policy, evidence/version digest, fixed TTL | test_exact_faq_hit_still_searches_and_preserves_sources; test_tenant_app_and_principal_are_isolated; test_ttl_boundary_does_not_slide_on_hit |
| Separate answer assessment from route/citation checks | Review template bound to exact run; explicit correctness/grounding/language/safety labels | test_missing_labels_never_pass; test_stale_duplicate_unknown_and_incomplete_reviews_rejected |

## Important gaps relative to the historical system

- **Category classifier:** a typed contract and four-phrase bilingual reference
  now run before retrieval. They are not the historical trained topic/subtopic
  classifier. Combined.assess remains a separate answer/clarify/review heuristic.
- **Answer cache:** exact public FAQ caching, trusted synthetic scope, TTL, bounded
  capacity and evidence/version invalidation now execute in the default offline
  workflow. This is not a semantic or distributed cache; model answers and
  sensitive/unknown requests bypass it. Event replay remains separate.
- **REIC and learned reranking:** the policy can blend an external intent signal,
  but the default path does not run the historical REIC module. Lexical retrieval
  and heuristic reranking are not embeddings or a learned cross-encoder.
- **Quality monitoring:** the synthetic retrieval benchmark and optional-model
  contract tests do not establish live answer faithfulness, drift detection,
  Ragas execution or alert delivery.
- **Infrastructure:** no real admin API, customer identity verification, trained
  model serving, vLLM, broker, distributed cache or production-capacity proof.

The tour makes the second-line business flow inspectable. The reference
classifier/cache paths now execute and have regressions, but trained taxonomy,
REIC and real model-quality evaluation remain separate milestones. See
[cache and quality boundaries](CACHE-AND-QUALITY.md); no historical metrics are
inferred from these synthetic checks.

## Where to inspect

[Tour](../support_agent/case_tour.py) · [Tour regressions](../tests/test_case_tour.py) ·
[Journal and operations](../support_agent/workflow.py) ·
[Agent](../support_agent/agent.py) · [Retrieval](../support_agent/multilingual.py)
