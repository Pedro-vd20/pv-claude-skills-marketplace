# Check 6. Least privilege

- New IAM policies, roles, DB grants, OAuth scopes, API tokens, and service
  accounts grant only the actions and resources the change needs. Flag `*`
  actions or resources, `AdministratorAccess`, `GRANT ALL`, `repo`-wide or
  org-wide tokens, and `permissions: write-all`.
- Separate credentials for separate concerns. A read-only feature should not
  reuse a read-write credential.
- New privileged code paths are reachable only by the roles that need them
  (overlaps with check 2, BFLA).
- LLM agents and tools get only the tools they need. Destructive or
  irreversible tool actions require confirmation (excessive agency).

