# Workflow map: executable behavior and evidence

This maps the README diagrams to the current implementation. It does not claim that every historical subsystem is present in this reference.

## Exact FAQ cache branch

~~~mermaid
flowchart TD
    Routed["Fresh retrieval and policy permit an answer"] --> Eligible{"Exact FAQ, trusted scope, language, versions and evidence match?"}
    Eligible -->|No| Generate["Produce answer without reusable cache entry"]
    Eligible -->|Yes| Lookup{"Unexpired cache entry?"}
    Lookup -->|Hit| Cached["Return cached extract and saved source IDs"]
    Lookup -->|Miss or cache read failure| Generate
    Generate --> Nonempty{"Non-empty answer?"}
    Nonempty -->|No| Escalate["Escalate to human review"]
    Nonempty -->|Yes| Extract{"Eligible extract and exact expected source?"}
    Extract -->|Yes| Store["Store bounded TTL entry; write failure does not block response"]
    Extract -->|No| Answer["Return answer with source IDs"]
    Store --> Answer
~~~

A model-generated answer always bypasses storage. A cached answer cannot skip fresh retrieval, source/version checks or policy. This reference does not use a semantic or distributed cache. Non-empty-answer validation is not a factual-accuracy evaluator.

## Traceability

| Diagram branch | Current implementation | Behavioral evidence |
| --- | --- | --- |
| Matching event replay and conflicting-payload rejection | Sandbox.webhook, event ID + digest + saved response | tests/test_workflow.py: test_duplicate_webhook; tests/test_case_tour.py: test_all_four_operations_require_assignment_and_detect_webhook_replay |
| Context, language and follow-up | SupportAgent.handle; Journal.get/save | tests/test_workflow.py: test_short_reply_after_restart; tests/test_case_tour.py: test_knowledge_and_followup_use_actual_sources |
| Classification, fresh search, policy, hit/miss/bypass | SupportAgent._route/_cache_key; RuleClassifier; AnswerCache | tests/test_classification_cache.py: test_exact_faq_hit_still_searches_and_preserves_sources; test_review_and_clarification_cannot_hit_cache; test_cache_failures_do_not_prevent_uncached_answer |
| Scope, version, evidence, TTL and capacity | SupportAgent._cache_key; AnswerCache | tests/test_classification_cache.py: test_tenant_app_and_principal_are_isolated; test_language_and_version_invalidate; test_changed_evidence_and_explicit_clear_invalidate; test_ttl_boundary_does_not_slide_on_hit; test_lru_capacity_evicts_oldest |
| Assignment and trusted back-office inputs | Sandbox.assign/register, not webhook message fields | tests/test_case_tour.py: test_all_four_operations_require_assignment_and_detect_webhook_replay |
| Purchase/rental effect or manual review | Sandbox.register with risk_clear is True | tests/test_case_tour.py: test_purchase_and_rental_have_one_simulated_effect; test_risk_review_does_not_unblock_or_execute |
| Refund confirmation, restart and no second effect | Sandbox.confirm_refund; persisted task/effect records | tests/test_case_tour.py: test_refund_approval_is_separate_and_survives_two_restarts |
| Restriction review without unblocking | Sandbox.register, restriction branch | tests/test_case_tour.py: test_risk_review_does_not_unblock_or_execute |
| Verification of local outcomes | case_tour.require and regression assertions | tests/test_case_tour.py; tests/test_workflow.py |

## Boundaries that change how the diagrams should be read

- Incoming field validation is performed before the event-journal lookup; the diagrams omit individual validation-error edges.
- Classifier and policy failures, empty clarification, state-access failures and an empty generated answer fail closed to review. The README shows the principal route, not every exception edge.
- A queued handoff is not an approval. Assignment and risk inputs belong to the separate trusted back-office simulator. This is not real operator authentication or automated fraud adjudication.
- A restriction review records a result, including a missing check; it never unblocks or creates a business effect.
- Purchase/rental and refund confirmation commit local task/effect changes within SQLite transactions. No remote exactly-once execution, payment reconciliation or durable external-service receipt is claimed.
- Event replay returns the persisted response. Refund-confirmation replay returns already_processed. These are distinct from FAQ answer caching.
- The tour and tests verify stored outcomes; there is no separate runtime remote-result verifier in this implementation.
- Observer records and offline evaluation are not a live monitoring/alerting deployment.

[Agent](../support_agent/agent.py) · [Journal and operations](../support_agent/workflow.py) · [Business tour](../support_agent/case_tour.py) · [Historical coverage](CASE-MAP.md)
