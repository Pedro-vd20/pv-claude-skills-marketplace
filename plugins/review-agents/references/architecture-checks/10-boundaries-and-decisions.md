# Check 10. Boundaries, coupling, and recorded decisions

**Always applies.** The question: **does the change respect the
structure the system already has, and the decisions recorded for it? If
it changes them, is that deliberate?** Whether a new component should
exist at all belongs to the first-principles reviewer. This check is about
where the change puts things and what it couples together.

## Questions to answer from the repo

- **What are the existing boundaries?** Layers (API → service → repository
  or data), modules or packages, services, and bounded contexts. Infer
  them from the directory structure, import patterns, and docs.
- **Which way do dependencies point?** Does the domain code import
  infrastructure? Does a lower layer import a higher one? Does one service
  reach into another's internals?
- **What patterns does the repo already use** for this kind of thing (an
  HTTP client wrapper, a repository class, an outbox, a cache helper, a
  config loader)? Does the change follow them or add a second way?
- **What do the ADRs and design docs decide** about the area the change
  touches?
- **Is the decision reversible?** A two-way door (an internal module
  layout, a library behind an interface) needs little scrutiny. A one-way
  door (a public API, a data model in a shared store, a vendor lock-in, a
  hosting move) deserves an ADR (Step 6).

## Failure patterns

- **Reach-around:** a handler querying the DB directly when every other
  handler goes through the repository or service layer; service A reading
  service B's database or tables instead of its API.
- **Dependency inversion broken:** domain or core code importing a
  framework, an SDK, or a cloud client directly where the repo isolates
  these behind interfaces.
- **A second way to do the same thing:** a new HTTP client, cache, retry
  helper, or config loader next to an existing one, so the two diverge in
  timeouts, retry policy, or invalidation. Cite the existing one.
- **Shared mutable data across boundaries:** two services writing the same
  table, or a "shared" library holding business logic both services
  change.
- **Coupling by deployment:** two components that must now be deployed
  together, in a specific order, or at the same version, where they used to
  be independent.
- **A distributed monolith:** a new service that calls back into its
  caller synchronously, or needs a cross-service transaction for every
  operation (link to check 6).
- **Vendor lock-in on a one-way door:** proprietary service APIs used
  throughout the domain code instead of behind an adapter, where the repo's
  ADRs value portability.

## ADR conformance

When the repo has ADRs or design docs that cover the touched area, decide
for each relevant one:

- **Conforms:** the change follows the decision.
- **Violates:** the change contradicts it. That's a HIGH finding. Cite the
  ADR line and the diff line. If the PR says it deliberately supersedes the
  ADR, it's an ADR note instead ("ADR-004 should be marked superseded").
- **Insufficient evidence:** the diff doesn't show enough to tell (for
  example the decision is about a deployment setting not in the repo).
  Say so. Don't guess either way. LLM ADR checks are least accurate on
  infrastructure and deployment decisions and on partial compliance (see
  the research file), so prefer "insufficient evidence" there over a
  confident verdict.

List the ADRs you checked in the checks table's Why cell.

## Evidence to cite

Import statements, the existing pattern's file and line, the ADR file and
the line that states the decision, the directory layout.

## Don't report

Pure style of the module structure, file naming, or "this should be its
own microservice" without a driver. Line-level duplication goes to the
readability reviewer.
