# Check 12. Time and dates

- **Naive vs. aware datetimes:** mixing them raises in Python
  (`TypeError: can't compare offset-naive and offset-aware`) or silently
  assumes local time elsewhere. `datetime.utcnow()` returns a *naive*
  datetime (and is deprecated since 3.12); use `datetime.now(timezone.utc)`.
- **Server-local time:** `datetime.now()`, `new Date()`, `LocalDateTime.now()`
  depend on the server's timezone, which differs between dev, CI, and prod.
- **DST and timezone arithmetic:** adding 24 hours is not always "tomorrow";
  a local day can be 23 or 25 hours; some local times don't exist (spring
  forward) or happen twice (fall back). Do calendar arithmetic in the
  user's zone with a zone-aware library; do durations in UTC.
- **Wall clock for durations or timeouts:** `time.time()` and
  `System.currentTimeMillis()` jump when the clock is adjusted. Use a
  monotonic clock (`time.monotonic()`, `System.nanoTime()`,
  `performance.now()`).
- **Month and year edges:** `date.replace(month=m + 1)` fails on the 31st and
  in December; "one month later" from January 31; leap years (February 29,
  `year % 4` alone is wrong for 1900/2100); end-of-month billing.
- **Format and parse tokens:** Java/`DateTimeFormatter` `YYYY` is the
  week-based year (wrong in the last days of December) vs. `yyyy`; `MM`
  (month) vs. `mm` (minutes); `hh` (12-hour) without `a`; JS `getMonth()` is
  0-based, `getDay()` is the weekday, `getYear()` is deprecated.
- **Epoch units:** seconds vs. milliseconds (JS `Date`, Java `Instant`
  accept both in different calls); microseconds in some DBs.
- **Parsing ambiguity:** `01/02/2026` is January 2 or February 1 depending on
  locale; ISO strings without an offset parsed as local time (JS
  `new Date("2026-01-02")` is UTC, but `"2026-01-02T00:00"` is local).
- **Inclusive vs. exclusive date ranges:** "orders on 2026-12-20" with
  `created_at <= '2026-12-20'` misses everything after midnight (also check
  3).
- **Expiry and comparison:** `expires_at < now` vs. `<=`; comparing dates to
  datetimes; truncating to a date in the wrong timezone.
- **Timeouts and scheduling:** a timeout computed once and reused across
  retries; a cron expression in UTC when the PR means local time.
