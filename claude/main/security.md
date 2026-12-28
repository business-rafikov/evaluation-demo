# Security

| Risk | Protection |
| --- | --- |
| A tested system reads the answer key | No volumes in its container. The request has only the three contract fields |
| A tested system reaches the internet or the provider | Demo containers are on an internal network and have no provider key |
| Requests to internal addresses | Only hosts listed in `.env`. Redirects are not followed |
| Others read data or keys on the way | Hosts on the internet need `https://`. Plain `http://` works only on the same computer, between containers and in private networks. A run config that breaks this rule is refused before the first call |
| Instructions hidden in a tested answer | The judge gets answers as marked data, has no tools, and its output is validated by code. Covered by tests |
| The judge recognizes a system | Neutral names. Limitation: the writing style can still give a system away |
| Stolen or guessed API key | Keys only in `.env`, constant-time comparison, request limit per key |
| Secrets in files | Secrets are referred to by variable name. Logs and reports are checked by a test |
| A run config sends a secret to a system | Only variables named `SYSTEM_KEY_...` can be used as system keys |
| Text from outside in reports and label files | HTML and table marks are escaped. Cells can't start a spreadsheet formula |
| Very large input or output | Size limits before parsing |
| Uncontrolled spending | See [costs.md](costs.md) |

## API keys

| Key | Who uses it |
| --- | --- |
| `EVALUATOR_API_KEYS` | Clients of the API |
| `EVALUATOR_INTERNAL_KEY` | Only the AI demo system, only for the internal endpoint. The default is public, so the service refuses to start with it when real AI calls are on |
| `runs/.local_key` | The command-line tool on the same machine. New at every start |
| `ANTHROPIC_API_KEY` | Only the service, for the provider |
| `SYSTEM_KEY_...` | Keys of external tested systems and judges |

Before real use on a network, put the service behind HTTPS. It listens only on
`127.0.0.1` by default.
