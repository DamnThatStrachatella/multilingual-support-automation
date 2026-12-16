# Optional LLM mode

Offline mode is the default. The model adapter is tested against contract fixtures and a local HTTP server; an external provider has not been evaluated.

## Configure

Set variables in the terminal that starts the dashboard. Never save a real key in source code or browser storage. Use a separate provider key with spending limits where available.

~~~powershell
$env:SUPPORT_DEMO_LLM = '1'
$env:SUPPORT_DEMO_API_BASE = 'https://api.openai.com/v1'
$env:SUPPORT_DEMO_MODEL = 'your-model-id'
$env:SUPPORT_DEMO_API_KEY = 'your-api-key'
$env:SUPPORT_DEMO_MAX_CALLS = '3'
$env:SUPPORT_DEMO_MAX_OUTPUT_TOKENS = '512'
python -B -X utf8 -m support_agent.dashboard
~~~

The endpoint is an example, not a model or pricing recommendation. Other endpoints must support the non-streaming Chat Completions contract: POST /chat/completions, messages, max_completion_tokens, and choices/message/content. HTTP is allowed only on loopback; remote endpoints require HTTPS. Redirects and environment proxies are disabled.

Remove SUPPORT_DEMO_LLM and restart to return to offline mode.

## Bounded evaluation

Preview selected requests without reading credentials or accessing the network:

~~~console
python -B -X utf8 -m eval.benchmark --plan --ids ru-receipt,en-move,es-password --max-calls 3
~~~

After configuring your endpoint:

~~~console
python -B -X utf8 -m eval.benchmark --live --ids ru-receipt,en-move,es-password --max-calls 3 --output reports/local-live.json
~~~

Use synthetic input only. These commands do not call a model unless live mode is explicitly enabled.

## Limits and failure handling

- Three attempts per process by default, including failed attempts. Restarting resets the counter. There are no automatic retries or model fallbacks.
- Default output limit: 512 tokens. Parameter support depends on the selected provider. This is not a monetary cap.
- The request includes an instruction, the current retrieval query, language, and up to three bounded source articles.
- The response must contain JSON with answer text and nonempty, known source IDs. Invalid or incomplete output escalates to a human. Valid IDs do not prove every claim is supported.
- Clarifications use templates. Risk-related actions never reach the model.
- Only numerical usage fields are displayed; API keys and raw upstream error bodies are not exposed in the dashboard.
