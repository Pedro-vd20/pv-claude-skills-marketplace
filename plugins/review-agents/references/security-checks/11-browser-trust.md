# Check 11. Browser trust boundaries

- **CSRF:** state-changing requests authenticated by cookies have CSRF
  protection (token or `SameSite=Lax/Strict` plus no state-changing GETs).
  Stateless bearer-token APIs are exempt.
- **CORS:** flag `Access-Control-Allow-Origin` that echoes the request Origin
  or uses a regex prefix or suffix match, combined with
  `Allow-Credentials: true`. Flag `*` on endpoints that return user data.
- **Cookies:** session cookies are `HttpOnly`, `Secure`, and have an
  appropriate `SameSite`.
- **`postMessage` / WebSockets:** receivers check the origin. WebSocket
  upgrades authenticate and check the Origin.
- **Auth tokens:** not newly placed in `localStorage` when the repo uses
  `HttpOnly` cookies.

