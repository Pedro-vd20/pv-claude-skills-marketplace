# Check 8. PII & sensitive-data exposure

PII includes names, emails, phone numbers, addresses, government IDs, dates of
birth, precise location, IP addresses tied to users, health and financial data,
and anything a privacy regulation would cover. Treat credentials, session
tokens, API keys, password hashes, and reset links as sensitive alongside PII.

- **Loggers:** new log, print, or trace statements do not include PII or
  credentials. That covers whole request or response bodies, full user
  objects, auth headers, cookies, and query strings with tokens. Logging the
  whole request headers counts as dangerous. Logging a user ID or a URL path
  generally does not. Check that the repo's redaction layer, if any, actually
  covers the new fields.
- **API responses:** return only the fields the client needs. Flag returning
  whole ORM entities or `to_dict()` / `__all__` serializers that now include
  newly added sensitive columns. Flag password hashes, internal flags, or
  other users' data in list endpoints.
- **Schemas & DTOs:** new fields holding PII are marked or classified per repo
  convention, excluded from default serialization, and encrypted at rest where
  the repo does so for similar data.
- **Errors:** stack traces, SQL errors, internal paths, or `str(exception)`
  must not reach clients.
- **Other channels:** analytics events, error-tracker payloads (Sentry
  breadcrumbs), exports, emails, URLs (PII in query strings ends up in access
  logs), and LLM prompts sent to third parties.

