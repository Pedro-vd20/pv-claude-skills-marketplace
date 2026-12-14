# Check 3. Untrusted input handling

Treat as attacker-controlled: request params, body, headers, and cookies,
uploaded content, webhook and queue payloads, third-party API responses,
database values originally written by users, and LLM output. Environment
variables, CLI flags, and deploy-time config are **trusted** unless the change
makes them user-influenced.

Flag untrusted data reaching a dangerous sink without the appropriate
safeguard:

| Sink | Safe pattern | Finding |
|---|---|---|
| SQL / NoSQL | parameterized queries, ORM query API | string concatenation, f-strings, `.raw()` / `$where` with user data |
| Shell / process | argument arrays, no shell | `shell=True`, `os.system`, `exec` with interpolated input |
| Code eval | none, ideally | `eval`, `exec`, `Function()`, `vm.run*`, dynamic `import` of user strings |
| Templates (SSTI) | fixed templates, user data as variables | rendering a template *string* that contains user input |
| HTML output (XSS) | framework autoescaping | `innerHTML`, `dangerouslySetInnerHTML`, `v-html`, `\|safe`, `mark_safe`, autoescape off, unsanitized Markdown → HTML |
| Deserialization | JSON, `yaml.safe_load` | `pickle.loads`, `yaml.load`, Java `ObjectInputStream`, `Marshal.load`, `BinaryFormatter` on untrusted bytes |
| XML | parsers with external entities disabled | XXE-enabled parsers on user XML |
| Outbound URL (SSRF) | allowlisted hosts and schemes, blocking internal/metadata IPs | `requests.get(user_url)`, URL previews, webhooks, image fetchers, where the user controls the **host or scheme** |
| File paths | resolve, then verify the result is under the allowed base | `open(base + user_path)`, `send_file(user_path)` |
| Redirects | allowlist or relative-only | `redirect(request.args['next'])`, only for auth flows (token leakage) |
| Headers / logs | strip CR/LF | user input in response headers (header injection) |
| LDAP / XPath / regex construction | escaping APIs | raw interpolation |

Also check:

- Validation happens **server-side** at the trust boundary, using allowlists
  (types, lengths, enums, formats) rather than denylists.
- Validation is not bypassed by a second code path, such as an alternate
  content type, a GraphQL alias, or a batch endpoint.
- `X-Forwarded-For`, `X-Real-IP`, and `Host` are not trusted for security
  decisions unless they come from a configured trusted proxy.
- JS: no prototype pollution via deep-merging user objects (`__proto__`,
  `constructor`).

