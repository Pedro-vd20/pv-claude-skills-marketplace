# Check 1. Hosting and deployment topology

**Always applies.** This check fills the context sheet's Q1 row. Most other
checks depend on it: "is this in-memory map a bug?" has no answer until you
know how many copies of the process run.

## Questions to answer from the repo

- **Where does it run?** Public cloud (AWS, Azure, GCP; which managed
  services), a VM or bare-metal server, a container platform (Kubernetes,
  ECS, Cloud Run, App Service, Fly, Heroku), serverless functions, an edge
  runtime, a desktop or mobile app on the user's machine, a CLI, or a
  browser.
- **How many copies run at once?** Replicas, autoscaling min and max,
  function concurrency, one process per user (desktop), or several worker
  processes per container (gunicorn `--workers`, `pm2 -i`, uvicorn
  workers). **Worker processes count as replicas**: process memory isn't
  shared between them.
- **Is the runtime ephemeral?** Containers and serverless lose local disk
  and memory on restart or scale-in, while VMs and desktops keep them.
- **Where is it, physically?** Region and zone count, and the data's region
  against its users' region and its dependencies' region.
- **How does a new version reach it?** Rolling update, blue/green, canary,
  recreate, manual copy, an app-store or auto-updater release. During a
  rolling deploy, **two versions run at once**.
- **What does the change move?** Something from one hosting model to
  another, such as a desktop feature that now calls a server, a cron job
  moved into the web process, or a service split into a function.

## Failure patterns

- **The code assumes one process; the deployment runs many.** Module-level
  state, local files, in-process schedulers, and in-memory rate limiters,
  in an app whose Dockerfile runs 4 gunicorn workers or whose Deployment
  has `replicas: 3`.
- **The code assumes a durable local disk; the runtime is ephemeral.**
  Uploads, SQLite, or generated files written to the container filesystem
  or `/tmp` on serverless, then read on a later request (which may land on
  another instance, or after a restart).
- **Serverless or edge limits ignored:** execution time, payload size, cold
  start on a latency-sensitive path, no long-lived connections or
  background threads after the response, and per-invocation connection
  setup exhausting a DB's connection limit.
- **Desktop or local app assumptions:** a single-user tool that now writes
  to a shared network drive (concurrent writers), and an app that assumes
  always-online network access. Auto-update must migrate local data files,
  and older clients stay in the field for months.
- **Placement:** a DB or cache in a different region from the service that
  calls it on every request; a "multi-AZ" service whose only DB is
  single-AZ; all replicas able to land on one node (no anti-affinity or
  topology spread) when availability is a driver.
- **IaC vs. reality:** resources the code expects (a bucket, a queue, a
  secret) aren't defined in the repo's IaC, or are defined with different
  names or settings than the code reads. Note it; don't guess what exists
  in the cloud.

## Evidence to cite

`Dockerfile` CMD/ENTRYPOINT (worker counts), Kubernetes `replicas`,
`HorizontalPodAutoscaler`, `strategy`, `affinity`/`topologySpreadConstraints`,
`PodDisruptionBudget`; Terraform `count`/`for_each`, `min_size`/`max_size`,
`availability_zones`, `region`; serverless `memorySize`, `timeout`,
`reservedConcurrency`; Procfile process types; desktop updater config.

## Don't report

Hosting choices themselves ("should be on Kubernetes") unless a driver
shows the choice can't meet it.
