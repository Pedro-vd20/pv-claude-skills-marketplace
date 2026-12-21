# Check 8. Resource lifecycle

For every resource the change acquires, find where it is released, and walk
every path between them: the normal path, each early `return`, each
`continue`/`break`, and each exception from a call in between.

- **Leak on some path:** a file, socket, DB connection, cursor, transaction,
  HTTP response body, lock, subprocess, or temp file not released when an
  early return or exception occurs.
  `f = open(p); data = parse(f); f.close()` leaks if `parse` raises. Use
  `with`, `try/finally`, `defer`, `using`, try-with-resources, or RAII.
- **Lock not released on error:** `lock.acquire(); work(); lock.release()`
  leaves the lock held forever when `work()` raises.
- **Use after close or release:**
  - returning a generator or lazy iterator that reads from a file or cursor
    the `with` block has already closed;
  - using a response body, session, or connection after it was returned to
    its pool;
  - use-after-free and use-after-move (C/C++, unsafe Rust).
- **Double release:** closing twice where that raises, or returning a
  connection to a pool twice.
- **Ownership unclear:** a function that receives a resource closes it (the
  caller still needs it), or a function that opens one returns without
  closing it and the caller doesn't know it must.
- **Unbounded growth:** a cache, listener list, registry, or map that only
  ever grows (`listeners.append(cb)` on every request; a memoization dict
  keyed by request ID). Report when it grows with traffic in a long-running
  process.
- **Goroutine, thread, and task leaks:** a goroutine blocked forever on a
  channel nobody reads; a thread started and never joined in a loop; a
  background task never awaited or cancelled; a subprocess never waited on
  (zombie).
- **Resources inside loops:** acquiring a connection or opening a file per
  iteration without releasing it in the same iteration.
- **Subprocess pipes:** reading only `stdout` while `stderr` fills its pipe
  buffer and blocks the child forever. Use `communicate()`.

**Evidence.** Name the resource, where it's acquired, the path that skips
the release, and the consequence (handle exhaustion, a held lock, memory
growth).
