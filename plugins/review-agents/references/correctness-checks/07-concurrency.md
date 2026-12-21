# Check 7. Concurrency and async

**Report only with a concrete interleaving:** "thread A runs line X, thread B
runs line Y, then A runs line Z, and the result is W." Theoretical races are
excluded. Also apply M4 (check 6) to every piece of shared mutable state.

Lu et al. (ASPLOS '08) found that most non-deadlock concurrency bugs are
**atomicity** or **order** violations, that **34%** involve more than one
variable, and that **92%** can be triggered by forcing an order among four or
fewer memory accesses. So look for short, specific interleavings, not "a lock
is missing somewhere".

## Races

- **Atomicity violation:** check-then-act or read-modify-write on shared
  state without one lock around the whole sequence. `if k not in cache:
  cache[k] = load(k)`; `counter += 1`; `if not exists(path): create(path)`.
- **Order violation:** code assumes one thread's step happens before
  another's. A worker reads a field before the initializer has set it; a
  callback fires before the object is registered; `start()` before
  configuration.
- **Multi-variable invariant:** each variable is locked separately but the
  invariant spans several (`size` and `items` updated under different locks
  or in two acquisitions).
- **Inconsistent locking:** the same field accessed with and without the
  lock, or under different locks in different places.
- **Check-then-act across `await`** (races even on one thread): state read
  before an `await` and written after it. `if not cache.get(k): cache[k] =
  await load(k)` loads twice.
- **Memory visibility:** double-checked locking without `volatile` or an
  atomic (Java, C++); a stop flag read in a loop without synchronization.
- **Non-thread-safe objects shared across threads:** Python `dict`/`list`
  with compound operations, Java `SimpleDateFormat`/`HashMap`, Go `map`
  (concurrent writes are a fatal runtime error), DB sessions or HTTP clients
  documented as not thread-safe.
- **Cross-process and DB races:** TOCTOU on the filesystem
  (`if os.path.exists(p): open(p)`), select-then-insert without a unique
  constraint, read-then-write without a row lock (also check 11).

## Blocking bugs (deadlocks and hangs)

- **Lock ordering:** two locks acquired in different orders on different
  paths.
- **Re-acquiring a non-reentrant lock** in a callee (`threading.Lock`, Go
  `sync.Mutex`).
- **Lock held across I/O, a callback, or an unrelated `await`:** blocks every
  other user, and deadlocks if the callback needs the same lock.
- **Channel and queue blocking** (Tu et al. ASPLOS '19: 58% of Go blocking
  bugs are message passing): a send with no receiver, an unbuffered send
  whose receiver has returned, a missing `close` so `range ch` never ends, a
  `queue.get()` with no timeout and no producer, `WaitGroup.Add` inside the
  goroutine, closing a channel twice or sending on a closed channel.
- **Pool exhaustion:** a task on a fixed-size pool submits and waits on
  another task to the same pool; nested connection checkouts.
- **Awaiting yourself:** a task that awaits a future only it can resolve;
  `asyncio.run` or `loop.run_until_complete` inside a running loop.

## Async pitfalls

- **Missing `await` / floating promise:** a coroutine or promise that is never
  awaited, so its errors are lost and ordering breaks. `save(user); return
  ok`. In Python an un-awaited coroutine never runs at all.
- **Async callback where a sync one is expected:** `arr.forEach(async x =>
  await f(x))` doesn't wait; `if (promise)` is always true; an async
  predicate in `filter` keeps everything.
- **Blocking call inside the event loop:** `time.sleep`, `requests.get`, or
  heavy CPU work in `async def` stalls every task. Report only when it causes
  timeouts, missed heartbeats, or a hang.
- **Cancellation and timeouts:** cancellation swallowed by a broad catch;
  cleanup skipped on cancel; a Go `ctx` accepted but never checked or passed
  on; a task started with no way to cancel it.
- **Fire-and-forget tasks:** `asyncio.create_task(...)` without keeping a
  reference (it can be garbage-collected mid-run) or without handling its
  exception.
- **Shared state between tasks** follows the same rules as threads (M4):
  use `asyncio.Lock` across `await` points.
