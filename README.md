# Multilingual Support Automation

[Business logic and executable coverage](docs/CASE-MAP.md) — what this reference implements, where it is tested, and what remains outside its scope.

A support workflow that retrieves knowledge, asks follow-up questions, escalates uncertainty, and keeps sensitive actions behind human approval.

Python · hybrid retrieval · conversation state · SQLite event journal · local dashboard · optional LLM adapter

[![Multilingual support automation: triage, retrieval, controlled actions and quality monitoring](docs/assets/multilingual-support-automation.gif)](docs/assets/multilingual-support-automation.gif)

**Architecture explainer · 75 seconds · synthetic examples.** The animation illustrates the broader historical system; it is not a recording or a benchmark of this reference. The runnable code implements the workflows listed below. [Implementation map and boundaries](docs/CASE-MAP.md).

## Quick start

Requires Python 3.10+. No packages, API keys, or Docker are needed for offline mode.

~~~console
python -B -X utf8 -m support_agent.dashboard --offline
~~~

Open http://127.0.0.1:8765 and try three scenarios:

1. **Knowledge lookup** — get an answer with its source.
2. **Clarification** — resolve an ambiguous request across two turns.
3. **Payment issue** — escalate, review, approve a simulated refund, then replay the approval without a second effect.

For the command-line demo:

~~~console
python -B -X utf8 -m support_agent.demo
python -B -X utf8 -m support_agent.demo --lang es "¿Dónde puedo descargar la factura?"
~~~

For a complete second-line business walkthrough (purchase, rental, refund and restriction review), run:

~~~console
python -B -X utf8 -m support_agent.case_tour
~~~

This uses the actual journal and operation workflow, checks unsafe/missing risk results, and replays refund confirmation across two restarts. Effects are simulated.

## Features

- **Retrieval:** BM25 and character TF-IDF, combined through reciprocal rank fusion and heuristic reranking.
- **Eight languages:** English, Russian, Spanish, German, French, Portuguese, Turkish, and Latvian.
- **Conversation state:** follow-up questions retain the original request context.
- **Classification:** replaceable typed topic contract with a conservative rule-based reference.
- **Answer reuse:** scoped, bounded exact-FAQ cache with TTL, evidence/version invalidation and risk bypass; fresh retrieval still runs.
- **Controlled actions:** simulated purchase/rental fulfillment, refunds, and account-restriction reviews. Refunds require a separate approval.
- **Replay protection:** SQLite transactions track event IDs, payload conflicts, decisions, and simulated effects.
- **Optional generation:** a Chat Completions adapter with bounded calls, source-ID validation, and no automatic retries or model fallback.
- **Inspection:** the dashboard exposes retrieval results, routing decisions, processing events, and numerical model usage.

## Architecture

These diagrams describe the **current executable reference**, not every component of the historical system shown in the animation. All second-line effects are local simulations.

### 1. Intake, retrieval, cache and response

~~~mermaid
flowchart TD
    Incoming["Incoming event"] --> Journal{"Event ID and payload digest"}
    Journal -->|Matching saved event| Replay["Return saved response; no new processing"]
    Journal -->|Reused ID with different payload| Conflict["Reject conflicting event"]
    Journal -->|New event| Context["Load conversation context and language"]
    Context --> Classify{"Topic classification and review flags"}
    Classify -->|Review required| Handoff["Queue human handoff"]
    Classify -->|Continue| Retrieval["Hybrid retrieval and heuristic reranking"]
    Retrieval --> Policy{"Answer, clarify or review?"}
    Policy -->|Clarify| Followup["Ask a follow-up question"]
    Policy -->|Review| Handoff
    Policy -->|Answer permitted| Cache{"Eligible exact FAQ and cache lookup"}
    Cache -->|Hit| Answer["Return answer with source IDs"]
    Cache -->|Miss or bypass| Generate["Grounded extract or optional bounded LLM"]
    Generate --> Valid{"Non-empty answer?"}
    Valid -->|No| Handoff
    Valid -->|Yes| Store["Cache only eligible exact-source extracts"]
    Store --> Answer
    Followup --> Persist["Commit dialog state and event response"]
    Answer --> Persist
    Handoff --> Persist
    Persist -.->|Follow-up arrives as a new event| Incoming
~~~

Fresh retrieval and routing run **before** FAQ cache lookup. Cache eligibility binds trusted scope, language, policy/knowledge versions and evidence; TTL and capacity are bounded. Sensitive, unknown and generated-model answers do not enter this cache. [Detailed cache path and source mapping](docs/WORKFLOW-MAP.md).

### 2. Assigned second-line operations

The handoff queues a ticket; it does not itself authorize a business action. A trusted back-office simulator supplies the customer, reference, operation and risk result after assignment.

~~~mermaid
flowchart TD
    Ticket["Queued ticket"] --> Assigned["Operator assigns the ticket"]
    Assigned --> Inputs["Trusted customer, reference, operation and risk result"]
    Inputs --> Type{"Operation"}
    Type -->|Account restriction| Review["Record review or missing check; never unblock"]
    Type -->|Purchase, rental or refund| Risk{"risk_clear is exactly True?"}
    Risk -->|No or missing| Manual["Manual review; no effect"]
    Risk -->|Yes| Choice{"Requested operation"}
    Choice -->|Purchase| Purchase["Simulated purchased-item delivery"]
    Choice -->|Rental| Rental["Simulated rental-item delivery"]
    Choice -->|Refund| Await["Wait for separate human confirmation"]
    Await --> Match{"Stored refund, customer, reference and status match?"}
    Match -->|No| Reject["Reject confirmation"]
    Match -->|Already processed| Replayed["Return already_processed; no second effect"]
    Match -->|Eligible| Refund["Simulated refund"]
    Purchase --> Commit["Commit task status and effect atomically in SQLite"]
    Rental --> Commit
    Refund --> Commit
    Commit -.-> Verification["Tour and tests inspect stored effects and replay after restart"]
~~~

The final dotted edge is **verification by the runnable tour and regression tests**, not an unimplemented remote verification service. Event-response replay and refund-confirmation replay are separate persisted paths. [Implementation and behavioral evidence](docs/WORKFLOW-MAP.md).

### Inspection and assessment

Structured observer events expose classification, retrieval, policy, cache and decisions. Synthetic retrieval benchmarks and separately labeled answer reviews assess selected behavior; this reference does **not** run historical Ragas monitoring, drift alerts, a trained spam/topic model, REIC, vLLM or a real admin API. [Historical versus runnable coverage](docs/CASE-MAP.md).

| Component | Entry point |
| --- | --- |
| Agent orchestration | [agent.py](support_agent/agent.py) |
| Multilingual retrieval | [multilingual.py](support_agent/multilingual.py) |
| Journal and action workflow | [workflow.py](support_agent/workflow.py) |
| Model adapter | [model_api.py](support_agent/model_api.py) |
| Retrieval benchmark | [benchmark.py](eval/benchmark.py) |
| Classifier and cache | [classification.py](support_agent/classification.py), [cache.py](support_agent/cache.py) |
| Independent answer review | [answer_review.py](eval/answer_review.py) |

## Run the checks

~~~console
python -B -X utf8 -m unittest discover -s tests -t . -v
python -B -X utf8 -m eval.benchmark --check-risk --output reports/my-run.json
~~~

Try the actual cache-hit/invalidation walkthrough with `python -B -X utf8 -m support_agent.cache_demo`. [Cache boundaries and independent answer-quality assessment](docs/CACHE-AND-QUALITY.md).

The 40-case synthetic benchmark compares three retrieval modes. It reports both successes and known failures; it is not a production-quality estimate. [Results and methodology](docs/EVALUATION.md).

For the full local/CI pipeline:

~~~console
python -m pip install ruff==0.17.7 bandit==1.9.4
python tools/release_gate.py --project . --config release-checks.json --output .security/my-run --allow-local-execution
~~~

The pipeline runs lint, tests, static security checks, three guard-mutation checks, and a bounded local HTTP load test. Use a fresh output directory for each run. These tools run trusted commands; they are not an OS sandbox.

## Optional LLM mode

Offline mode extracts answers from articles. LLM mode generates an answer from retrieved sources through an explicitly configured endpoint. See [model setup and call limits](docs/MODEL-MODE.md).

The adapter is covered by contract tests and a local HTTP fixture. External-provider compatibility and generated-answer quality have not been evaluated.

## Scope

This is a runnable portfolio demo using synthetic data and simulated operations. The offline retriever uses lexical features, not neural embeddings. Its scores are heuristics, not calibrated probabilities.

Do not expose the dashboard to the Internet or enter customer data. Operator authentication, tenant isolation, real payments, and production capacity are outside this demo. [Security boundaries](SECURITY.md).

## Project layout

~~~text
support_agent/      agent, retrieval, model adapter, journal, dashboard
examples/           synthetic policy-evaluation cases
eval/               benchmarks, mutation checks, local load test
tests/              unit and integration tests
tools/              local/CI check runner
reports/            saved benchmark result
docs/               architecture, evaluation, model setup
.github/workflows/  Windows/Linux CI on Python 3.10 and 3.12
~~~
