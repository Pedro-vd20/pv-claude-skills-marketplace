# Check 5. Error handling and external boundaries

The biggest lever in this whole review. In Yuan et al. (OSDI '14), **92%** of
catastrophic failures in five widely used distributed systems came from
incorrect handling of errors the code *explicitly signalled*, and **35%** were
trivial patterns: empty or log-only handlers, aborting on an overly general
exception, and handlers containing a `TODO`. So check not only that errors
are caught, but that they are **handled correctly**.

## Missing handling

- **Uncaught exceptions** from any callee that can raise for ordinary
  conditions: parsing (`int(s)`, `json.loads`), lookups, validation, and
  every library call whose docs or source show it raises. Read the callee to
  confirm what it raises.
- **I/O failures:** disk (missing file, permission, full disk), network
  (timeout, connection reset, DNS), DB (constraint violation, deadlock,
  lost connection), subprocess (non-zero exit), third-party APIs (4xx/5xx,
  rate limits). Each one either has a handler that does the right thing, or
  propagates to a caller that does.
- **Errors as values:** ignored Go `err` (`f, _ := os.Open(p)`), unchecked C
  return codes, a discarded Rust `Result` (`let _ = ...`), an ignored
  `ok`/`success` flag, unchecked HTTP status (`requests` doesn't raise on
  4xx/5xx unless `raise_for_status()` is called; `fetch` doesn't either).
- **Unhandled promise rejections** and errors thrown inside callbacks,
  threads, or tasks where no one is listening.
- **Expected vs. programmer errors.** Expected errors (bad input, network,
  missing file) must be handled. Programmer errors (a bug, a broken
  invariant) should crash loudly; catching them is itself a finding.

## Wrong handling

- **Swallowed exception:** an empty or log-only `except`/`catch`, after which
  execution continues in a bad state. `except Exception: pass`.
- **Errors turned into valid-looking values:** returning `[]`, `0`, `None`,
  `False`, or `""` on error, so callers can't tell failure from an empty
  result. `except Exception: return []`.
- **Overly broad catch** that also catches bugs, `KeyboardInterrupt`,
  `SystemExit`, or cancellation (`asyncio.CancelledError`, which is a
  `BaseException` from Python 3.8, but `except BaseException` or bare
  `except:` still catches it). Report only when it actually hides a failure
  or swallows something it must not.
- **Wrong exception type:** the handler never fires because the library
  raises something else (`except IOError` around `requests.get`, which raises
  `requests.RequestException`), or fires for the wrong reason (a `KeyError`
  handler that also catches a `KeyError` from a bug deeper in the `try`).
  Keep `try` bodies minimal for this reason.
- **Over-reaction:** aborting the process or cluster on a recoverable error
  (`catch (Throwable t) { System.exit(1); }`).
- **Unfinished handler:** `TODO`/`FIXME` in a `catch` or `except`.
- **Lost cause or context:** re-raising a new exception without `from e` /
  `cause`; `raise e` in a way that loses the traceback; a new exception in
  the handler hiding the original.
- **Exception created but not raised:** `ValueError("bad")` on its own line.
- **`return`/`break`/`continue` in `finally`:** silently discards an
  in-flight exception.
- **Error message lies:** the message or log names the wrong value,
  operation, or ID, so the failure is misdiagnosed.

## Cleanup and partial failure

- **Cleanup missing on the error path:** partial state left behind: temp
  files, half-written output, flags never reset, a status stuck at
  "processing". Writing a file in place and crashing halfway corrupts it;
  write to a temp file and rename.
- **Partial failure in multi-step work:** step 2 fails after step 1
  committed, with no compensation or rollback. Charge the card, then the
  order insert fails.
- **Batch semantics:** one bad item aborts the whole batch when the PR says
  skip-and-continue, or the reverse; the caller isn't told which items
  failed.

## External boundaries

For every new call across a process boundary (network, disk, DB,
subprocess, third-party API):

- **Timeout:** the call has one. A call with no timeout can hang forever
  (`requests` has no default timeout).
- **Retries:** only for retryable errors, with a limit and backoff, and only
  for idempotent operations. Retrying a timed-out `POST /payments` can charge
  twice.
- **Partial reads and writes:** `read(n)` / `recv(n)` / `write(b)` may handle
  fewer bytes than asked.
- **Response validation:** malformed JSON, schema drift, empty bodies, an
  HTML error page where JSON was expected.

**Evidence.** Name the call that fails, the error it raises or returns (and
where you confirmed that), and what happens next in the changed code.
