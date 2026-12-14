# Check 1. Service-to-service authentication & authorization

- Every inbound internal endpoint, queue consumer, or webhook receiver
  authenticates the caller (mTLS, signed tokens, HMAC signature with
  constant-time compare, cloud IAM). "It's on the internal network" is not
  authentication.
- Tokens are validated for signature, issuer, expiry, **and audience**. A token
  minted for service A must not be accepted by service B.
- Authorization uses the **originating user's** permissions when acting on
  their behalf, not the calling service's broad rights. This is the "confused
  deputy" problem: a service with admin rights performing a user-requested
  action without checking that user's rights.
- Outbound calls use scoped credentials and verify TLS (`verify=False` and
  `rejectUnauthorized: false` are findings).
- Responses from other services and third-party APIs are untrusted input. They
  go through check 3 before reaching a sink.
- Webhook receivers verify signatures **before** parsing or acting, and reject
  replays (timestamp or nonce).

