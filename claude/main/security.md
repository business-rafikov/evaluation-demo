# Security

Completed step by step. [progress.md](progress.md) shows what exists already.

| Risk | Protection |
| --- | --- |
| A tested system reads the answer key | No volumes in its container. The request has only the three contract fields |
| A tested system reaches the internet or the provider | Demo containers are on an internal network and have no provider key |
| Requests to internal addresses | Only hosts listed in `.env`. Redirects are not followed |
| Instructions hidden in a tested answer | The judge gets answers as marked data, has no tools, and its output is validated by code. Covered by tests |
| The judge recognizes a system | Neutral names. Limitation: the writing style can still give a system away |
| Stolen or guessed API key | Keys only in `.env`, constant-time comparison, request limit per key |
| Secrets in files | Secrets are referred to by variable name. Logs and reports are checked by a test |
| Very large input or output | Size limits before parsing |
| Uncontrolled spending | See [costs.md](costs.md) |
