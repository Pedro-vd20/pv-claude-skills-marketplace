# Check 8. Operability and evolvability of the deployment

From the operational excellence pillar: the change must be deployable,
observable, and reversible. The review question: **can this be rolled
out, watched, and rolled back without downtime or data damage, while old
and new versions run side by side?**

## Questions to answer from the repo

- **Do old and new versions coexist?** During a rolling deploy, canary, or
  with desktop and mobile clients that update slowly, both versions read
  and write the same DB, queue, and cache, and call each other's APIs.
- **Is the migration reversible, and in what order does it run?** Expand,
  migrate, then contract. Does the code that needs the new schema deploy
  after the migration, and does the old code still work with it?
- **Can the change be rolled back?** After the new version writes data in
  a new format, can the old version still read it?
- **How will anyone know it is working?** Logs, metrics, traces, and
  alerts for the new component, queue, or job: queue depth, consumer lag,
  error rate, cache hit rate.
- **Is the infrastructure reproducible?** Is it defined in IaC rather than
  clicked together? Is config per environment, rather than hardcoded?

## Failure patterns

- **Breaking schema change in one step:** a column renamed or dropped, a
  type changed, or `NOT NULL` added in the same release as the code that
  depends on it, so the old version (still running mid-deploy) breaks, and
  rollback is impossible.
- **Breaking API or event contract:** a field removed or renamed, its
  meaning changed, or a new required field, with consumers (other
  services, old clients, events already in the queue) not yet updated.
  Events in flight and in DLQs are in the old format.
- **New data format the old version can't read:** a new cache value
  format, a serialized blob, or a desktop app's local file, so rolling
  back or a mixed fleet corrupts reads.
- **Migration runs in the app's startup** on every replica at once
  (racing), or blocks startup past the readiness timeout.
- **New component with no signals:** a queue with no depth or age alarm, a
  worker with no error metric, a cron with no "last success" check. These
  fail silently.
- **Manual or out-of-band infrastructure:** code depends on a resource
  that isn't in the IaC, or IaC creates it with settings that differ by
  environment in ways the code doesn't expect.
- **Config that can't change without a redeploy,** or a secret or endpoint
  baked into an image, where the drivers need fast changes (failover to
  another region, rotating a key).
- **Feature flag missing for a risky, hard-to-reverse change** where the
  repo has a flag system and uses it for similar changes.

## Stock scenarios to walk

Mid-deploy, with half the pods on each version; rollback one hour after
the deploy; messages produced by v1 consumed by v2 and the reverse; an
old desktop client talking to the new server; the new job silently
failing for a day.

## Evidence to cite

Migration files and how they run (job, init container, startup), API and
event schemas and their versioning, deploy strategy, dashboards or alert
definitions in the repo, feature-flag usage elsewhere.
