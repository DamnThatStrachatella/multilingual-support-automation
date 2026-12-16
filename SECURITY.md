# Security

This is a local demo with synthetic data and simulated operations. Do not expose it to the Internet or use it for real customer requests.

## Boundaries

- No production endpoints, credentials, customer data, or payment integrations are included.
- The dashboard binds to 127.0.0.1 and validates Host, Origin, and a random per-process API token. These guards are not operator authentication or tenant isolation.
- Refund approval is a separate workflow step tied to a journaled request. The demo does not establish a payment-security boundary.
- Replay protection is local; it does not guarantee exactly-once external delivery.
- Restriction reviews cannot automatically unblock accounts.
- SQLite stores synthetic context in plaintext.
- External model calls are opt-in, bounded per process, and have no automatic retries. Keys remain server-side.
- The check runner executes trusted local commands. It is not a sandbox and must not run untrusted code with access to private files or credentials.

## Reporting

Do not post credentials, personal data, or exploitable details in public issues. [Report a vulnerability privately](https://github.com/DamnThatStrachatella/multilingual-support-automation/security/advisories/new) using GitHub private vulnerability reporting.

