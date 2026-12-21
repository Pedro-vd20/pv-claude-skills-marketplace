# Check 13. Strings, encoding, and parsing

- **Default encoding assumed:** Python `open(p)` without `encoding=` uses the
  platform's locale encoding unless UTF-8 mode is on (often not UTF-8
  on Windows); `bytes.decode()` with the wrong codec; reading binary files in
  text mode.
- **Bytes vs. strings:** mixing them (`b"x" + "y"` raises in Python 3);
  `str(b"abc")` gives `"b'abc'"`; hashing or signing a string whose encoding
  differs between producer and consumer.
- **Length and indexing in the wrong unit:** bytes vs. code points vs.
  grapheme clusters. JS `str.length` counts UTF-16 units (an emoji is 2);
  Rust and Go strings index bytes; truncating to `n` bytes can cut a
  multibyte character in half; a DB column limit in bytes vs. characters.
- **Case handling:** comparing with `lower()` instead of `casefold()` for
  user text (German ß); Java `toLowerCase()` without `Locale.ROOT` breaks on
  a Turkish locale (`"TITLE".toLowerCase()` gives a dotless ı).
- **Naive parsing of structured text:**
  - `line.split(",")` on CSV with quoted fields;
  - splitting `key=value` on the first `=` vs. every `=` (values containing
    `=`, like base64);
  - parsing URLs, emails, or query strings by hand instead of with the
    library;
  - joining paths with string concatenation or `/` (use `os.path.join`,
    `pathlib`, `path.join`);
  - `split()` vs. `split(" ")` differ on repeated spaces.
- **Regex mistakes:**
  - unanchored where a full match was meant (`re.match` anchors only at the
    start; `re.search` not at all; use `fullmatch` or `^…$`, and `\Z`
    rather than `$`, which also matches before a trailing newline);
  - greedy `.*` overmatching;
  - unescaped special characters in interpolated input (`re.escape`);
  - `.` not matching newlines; `\d` matching non-ASCII digits in Python 3;
  - catastrophic backtracking on realistic input (report only when it
    causes a hang).
- **String building:** building SQL, shell commands, HTML, JSON, or CSV by
  concatenation breaks on inputs containing quotes, newlines, or separators
  (and is a security issue the security reviewer owns; report here only the
  correctness failure on legitimate input, like a name with an apostrophe).
- **Number and boolean parsing:** `int("1,000")` raises; locale decimal
  separators; `float("nan")` accepted where it shouldn't be; leading zeros
  (`parseInt("08")` in old JS); `bool("false") is True` (Python).
- **Whitespace and normalization:** comparing user input without stripping
  or Unicode normalization (NFC vs. NFD) where the PR expects them equal.
- **Formatting:** `%` vs. `.format` vs. f-string mix-ups; a format string
  with the wrong number of placeholders; `str.format` with braces in the
  literal text.
