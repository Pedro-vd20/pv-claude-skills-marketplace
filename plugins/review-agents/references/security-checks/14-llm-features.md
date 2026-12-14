# Check 14. LLM / AI features

- Model output is untrusted input (check 3). Flag model output reaching
  `eval`, shell, SQL, raw HTML, file paths, or URL fetches unchecked.
- Prompt injection via retrieved or user content that can trigger **tools with
  side effects** needs a confirmation step, scoped tools, or output validation.
  User content in prompts by itself is not a finding.
- No secrets or other users' data in system prompts or context that the
  model can be induced to reveal.
- Costly model calls from unauthenticated paths: see check 15.

