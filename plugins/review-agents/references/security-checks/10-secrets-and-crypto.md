# Check 10. Secrets & cryptography

- No credentials, API keys, private keys, or tokens committed as literals. No
  **insecure fallback secrets** (`os.getenv("SECRET_KEY", "dev")`,
  `process.env.JWT_SECRET || "changeme"`). Seeded default admin accounts must
  not be reachable in production.
- Passwords are hashed with bcrypt, scrypt, argon2, or PBKDF2, never with
  md5, sha1, or unsalted SHA-256.
- Security tokens come from a CSPRNG (`secrets`, `crypto.randomBytes`), not
  `random` or `Math.random`.
- Use authenticated encryption (AES-GCM, ChaCha20-Poly1305). No ECB, no static
  IVs, no homegrown crypto.
- MAC and token comparisons are constant-time (`hmac.compare_digest`,
  `crypto.timingSafeEqual`).
- TLS verification is never disabled outside clearly test-only code.

