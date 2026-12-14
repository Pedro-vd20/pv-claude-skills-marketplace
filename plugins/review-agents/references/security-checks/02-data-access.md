# Check 2. Data access authorization (per action, per object)

Check all three levels:

- **Object level (BOLA/IDOR):** any record fetched or mutated by an ID from the
  request is scoped to the actor. Examples: `WHERE owner_id = current_user`, a
  policy check, or tenant scoping. Signals: `get(id=request.x)`,
  `findById(req.params.id)`, followed by return or update with no ownership
  check.
- **Function level (BFLA):** admin or privileged operations check the role on
  the server side, on **every** route that reaches them, including new
  aliases, bulk variants, and export endpoints.
- **Property level (BOPLA / mass assignment):** writes accept only an allowlist
  of fields. `Model(**request.json)`, `update(req.body)`, serializer
  `fields='__all__'`, or binding request bodies straight to ORM entities lets
  a user set `role`, `owner_id`, `is_verified`, `price`. Reads return only the
  fields the actor may see.
- Multi-tenant systems: every query in the change carries the tenant scope,
  including joins, counts, search indexes, caches, and background jobs.
- The check happens on the server, at the point of access, after
  authentication. It is not only in a UI or a prior request.

