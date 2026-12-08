# Review desk (`#/review-desk`, `?report=<file>`) (v0.2)

- **Who / question:** a human reviewer: "Can I trust this report produced by the analysis workflows?"
- **Headline rule:** list: "N reports on the desk: D are drafts waiting for a person to review, and all/P of N pass the evidence check." Detail: status, reviewer, and whether the evidence check passes with how many numbers re-checked.
- **Layout:** list: 4 tiles (drafts, reviewed, published, evidence check passes), one intro line, report cards each ending with one action ("Review this report"). Detail: 4 tiles (status, evidence check, numbers cited, created); report text as the main column, evidence check + review control in the side stack; evidence table below.
- **Numbers and API source:** `GET /api/reports`, `GET /api/reports/{name}`, `GET /api/status` (`review_actions_enabled`), `POST /api/reports/{name}/review`. Caveats via `ctx.setMeta`.
- **Safety:** minimal Markdown renderer, all text via `textContent`; HTML shown as text, unsafe links dropped. `[E#]` chips jump to the evidence row.
- **Review control:** disabled with the honest explanation (a tripwire against accidental self-review, not a security boundary); the CLI command and the admin switch sit in a collapsed panel.
- **Exempt from the plain-words test:** the report body and the evidence table (the document under review, with its metric ids and query names).
- **Screenshots:** `var/screenshots/redesign-review-desk-1280.png`, `redesign-review-detail-1280.png` (and `-390`).
