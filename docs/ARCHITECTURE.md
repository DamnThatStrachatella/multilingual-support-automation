# Architecture

## Request lifecycle

1. **Validate the event.** The webhook accepts event/conversation IDs, text, and an optional language. Reusing an event ID with a different payload is rejected.
2. **Open a journal transaction.** SQLite stores the event and its result together. A file-backed database persists across restarts; the CLI uses an in-memory journal by default.
3. **Retrieve and decide.** The agent restores conversation context, retrieves articles, reranks candidates, and applies the answer/clarify/escalate policy.
4. **Answer or hand off.** Offline answers come from articles. The optional model only phrases answers; it cannot authorize actions.
5. **Review action inputs.** Queueing, assignment, checking, approval, and execution are distinct states. Action inputs come from server-side fixtures, not a customer's message.
6. **Record the effect.** Refunds require explicit approval. Repeated events or approvals do not create a second simulated effect. Restriction reviews never automatically unblock an account.

## Design choices

- **Offline first.** Reviewers can run the complete workflow without credentials or paid requests.
- **Transparent retrieval.** BM25, character TF-IDF, a small multilingual lexical pivot, and reciprocal rank fusion provide a reproducible baseline. The reranker is heuristic; unfamiliar synonyms and nearby topics remain failure modes.
- **One routing policy.** Confidence thresholds, clarification state, and post-generation checks live outside model prompts. Missing evidence and empty answers cannot silently become successful responses.
- **Explicit model limits.** Model calls are opt-in, bounded per process, and have timeouts. Redirects, automatic retries, and automatic model fallback are disabled. This is not an account-wide spending cap.
- **Inspectable state.** The journal makes replay handling visible. It does not guarantee exactly-once delivery to an external payment system.

## Trade-offs

The webhook holds a SQLite transaction during processing, including an optional model call. Concurrency and locking need redesign for production traffic. The dashboard is a loopback-only single-user interface, not an operator authentication service.

Redis, n8n, a payment provider, tenant isolation, neural retrieval, and production monitoring are not included. Unused encoder interfaces are extension points, not verified integrations.

## Evaluation boundaries

The policy harness uses fixed documents and answers. The end-to-end suite exercises actual local retrieval. Both use small synthetic datasets created alongside the implementation; neither is an independent production benchmark. See [evaluation](EVALUATION.md) and [security](../SECURITY.md).

