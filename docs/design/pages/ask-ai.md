# Ask AI (`#/ask-ai`, optional) (v0.2)

- **Who / question:** "Ask a question in plain words and see which queries back the answer."
- **Headline rule:** what it can and cannot answer: certified metrics from read-only query results; not individual customers, raw rows or anything outside the data. When off: "Ask AI is switched off on this portal; when it is on, ..."
- **Not configured:** the nav item is hidden; the route shows a panel: works fully without it, uses an optional language-model service switched on with an API key, nothing is sent. The variable name sits only in a collapsed note for administrators; one action to the Question board. `/api/ask` is never called.
- **Configured:** caveat banner; question form with the daily limit (no model or brand name); answer card; queries behind the answer collapsed; usage line (steps, tokens, seconds).
- **Numbers and API source:** `GET /api/status` (`ask_ai`), `POST /api/ask`. Caveats via `ctx.setMeta`.
- **States:** empty question; limit reached (button disabled); no query run (warning); truncated or stopped early; API error.
- **Screenshots:** `var/screenshots/redesign-ask-ai-1280.png`, `-390.png` (configured path with a fake API).
