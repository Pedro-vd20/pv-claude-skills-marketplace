#!/usr/bin/env bash
# security-scan.sh: deterministic pre-pass for the security-reviewer agent.
#
# Runs a FIXED set of security scanners against the files a change touches,
# and prints a markdown summary with file:line locations. Raw JSON reports go
# to an output directory for the agent to read.
#
#   - Dependency audit: osv-scanner on every lockfile in a directory whose
#     manifest or lockfile changed (one tool for every ecosystem, so results
#     don't depend on which package managers happen to be installed).
#   - Secrets: gitleaks on each changed file, with secret values redacted.
#   - Static analysis: semgrep on the changed files.
#
# Every required tool must be installed. If one is missing, the script scans
# nothing, prints install instructions, and exits 3, so a review never runs
# with silently reduced coverage. The script never installs anything and
# never modifies the repository. Everything it reports is a candidate: the
# agent still filters each hit to lines the diff changed and verifies it.
#
# Usage: security-scan.sh [--check-tools] [--base <ref>] [--out <dir>] [--ignore <dir>]
#   --check-tools  only check the required tools, then exit (0 or 3)
#   --base         diff base (default: merge-base of HEAD with the default branch)
#   --out          directory for raw reports (default: a new temp directory)
#   --ignore       directory whose files are not part of the change, such as the
#                  pipeline's artifact directory (--out is always ignored)
# Env:  SEMGREP_CONFIG  semgrep ruleset (default: p/default). Pin it to a local
#                       rules file for fully reproducible results.
#
# Exit codes: 0 scan complete · 3 required tools missing (nothing scanned)
#             4 a scanner failed (results incomplete) · 64/65 usage/repo error
#
# Compatible with macOS's bash 3.2.

set -u

REQUIRED_TOOLS="git jq python3 osv-scanner gitleaks semgrep"

base=""
out=""
ignore=""
check_only=0
while [ $# -gt 0 ]; do
  case "$1" in
    --check-tools) check_only=1; shift ;;
    --base) base="${2:-}"; shift 2 ;;
    --out) out="${2:-}"; shift 2 ;;
    --ignore) ignore="${2:-}"; shift 2 ;;
    -h|--help) sed -n '2,32p' "$0"; exit 0 ;;
    *) echo "unknown argument: $1" >&2; exit 64 ;;
  esac
done

have() { command -v "$1" >/dev/null 2>&1; }

install_hint() {
  case "$1" in
    git)         echo "brew install git · apt-get install git" ;;
    jq)          echo "brew install jq · apt-get install jq" ;;
    python3)     echo "brew install python · apt-get install python3" ;;
    osv-scanner) echo "brew install osv-scanner · go install github.com/google/osv-scanner/v2/cmd/osv-scanner@latest" ;;
    gitleaks)    echo "brew install gitleaks · https://github.com/gitleaks/gitleaks/releases" ;;
    semgrep)     echo "brew install semgrep · pipx install semgrep" ;;
  esac
}

tool_version() {
  case "$1" in
    osv-scanner) osv-scanner --version 2>/dev/null | head -n 1 ;;
    gitleaks)    gitleaks version 2>/dev/null | head -n 1 ;;
    semgrep)     semgrep --version 2>/dev/null | head -n 1 ;;
    *)           "$1" --version 2>/dev/null | head -n 1 ;;
  esac
}

# --- Required tools (always first) -------------------------------------------
missing=""
for t in $REQUIRED_TOOLS; do
  have "$t" || missing="$missing $t"
done

if [ -n "$missing" ]; then
  echo "# Security scan pre-pass: REQUIRED TOOLS MISSING"
  echo
  echo "**Status: TOOLS_MISSING.** Nothing was scanned. The security review must"
  echo "fail rather than run with reduced coverage. Install the missing tools and"
  echo "run it again:"
  echo
  for t in $missing; do
    echo "- \`$t\`: $(install_hint "$t")"
  done
  exit 3
fi

if [ "$check_only" -eq 1 ]; then
  echo "# Required tools: all present"
  echo
  for t in $REQUIRED_TOOLS; do echo "- $t: $(tool_version "$t")"; done
  exit 0
fi

repo_root="$(git rev-parse --show-toplevel 2>/dev/null)" || {
  echo "security-scan: not inside a git repository" >&2; exit 65; }
cd "$repo_root" || exit 65

# --- Resolve diff base -------------------------------------------------------
if [ -z "$base" ]; then
  default_branch="$(git symbolic-ref --quiet --short refs/remotes/origin/HEAD 2>/dev/null)"
  if [ -z "$default_branch" ]; then
    for candidate in main master origin/main origin/master; do
      if git rev-parse --verify --quiet "$candidate" >/dev/null; then
        default_branch="$candidate"; break
      fi
    done
  fi
  if [ -z "$default_branch" ]; then
    echo "security-scan: cannot find a default branch; pass --base" >&2; exit 65
  fi
  base="$(git merge-base HEAD "$default_branch")" || {
    echo "security-scan: no merge-base with $default_branch; pass --base" >&2; exit 65; }
fi
git rev-parse --verify --quiet "$base^{commit}" >/dev/null || {
  echo "security-scan: base '$base' is not a commit" >&2; exit 65; }

if [ -z "$out" ]; then
  out="$(mktemp -d "${TMPDIR:-/tmp}/security-scan.XXXXXX")"
fi
mkdir -p "$out" || exit 65

# Turn a repo path into a safe report filename.
slug() { printf '%s' "$1" | tr '/ ' '__'; }
# Scanner failures are recorded here; any entry makes the script exit 4.
errors="$out/scanner-errors.txt"
: > "$errors"

# --- Changed files (committed since base + uncommitted + untracked) ----------
changed="$out/changed-files.txt"
# Leave out the files of artifact directories that sit inside the repo.
root_abs="$(pwd -P)"
repo_relative_dir() {
  # Print "<dir>/" relative to the repo root, or nothing if outside it.
  [ -n "$1" ] && [ -d "$1" ] || return 0
  dir_abs="$(cd "$1" && pwd -P)"
  case "$dir_abs/" in
    "$root_abs"/*) printf '%s/' "${dir_abs#"$root_abs"/}" ;;
  esac
}
skip_out="$(repo_relative_dir "$out")"
skip_ignore="$(repo_relative_dir "$ignore")"
{
  git diff --name-only --diff-filter=ACMR "$base"
  git ls-files --others --exclude-standard
} | sort -u | while IFS= read -r f; do
  case "$f" in
    "$skip_out"*) [ -n "$skip_out" ] && continue ;;
  esac
  case "$f" in
    "$skip_ignore"*) [ -n "$skip_ignore" ] && continue ;;
  esac
  printf '%s\n' "$f"
done > "$changed"
changed_count="$(grep -c . "$changed" || true)"

echo "# Security scan pre-pass"
echo
echo "- Base: \`$(git rev-parse --short "$base")\`, head: \`$(git rev-parse --short HEAD)\` (+ uncommitted changes)"
echo "- Changed files: $changed_count (list: \`$changed\`)"
echo "- Raw reports: \`$out\`"
echo "- All results are **candidates**. Locations may include pre-existing code in changed files. Keep only issues on lines this diff adds or changes, and verify each one."
echo

# --- 1. Dependency audit (osv-scanner) ---------------------------------------
echo "## Dependency audit (osv-scanner)"
echo
dep_pattern='(^|/)(package\.json|package-lock\.json|npm-shrinkwrap\.json|yarn\.lock|pnpm-lock\.yaml|requirements[^/]*\.txt|pyproject\.toml|poetry\.lock|Pipfile|Pipfile\.lock|uv\.lock|go\.mod|go\.sum|Cargo\.toml|Cargo\.lock|Gemfile|Gemfile\.lock|composer\.json|composer\.lock|pom\.xml|build\.gradle(\.kts)?|gradle\.lockfile)$'
dep_dirs="$(grep -E "$dep_pattern" "$changed" | while IFS= read -r f; do dirname "$f"; done | sort -u)"

lockfiles_in() {
  # Print the lockfiles (or pinned requirement files) present in a directory.
  for name in package-lock.json npm-shrinkwrap.json yarn.lock pnpm-lock.yaml \
              poetry.lock Pipfile.lock uv.lock Cargo.lock Gemfile.lock \
              composer.lock gradle.lockfile go.mod pom.xml; do
    [ -f "$1/$name" ] && printf '%s\n' "$1/$name"
  done
  for req in "$1"/requirements*.txt; do
    [ -f "$req" ] && printf '%s\n' "$req"
  done
}

if [ -z "$dep_dirs" ]; then
  echo "No manifest or lockfile changed."
else
  echo "$dep_dirs" | while IFS= read -r d; do
    locks="$(lockfiles_in "$d")"
    if [ -z "$locks" ]; then
      echo "- \`$d/\`: manifest changed but no lockfile found, so versions are unresolved. Treat its changed dependencies as unverified."
      continue
    fi
    echo "$locks" | while IFS= read -r lock; do
      report="$out/deps-$(slug "$lock").osv.json"
      osv-scanner --format json -L "$lock" > "$report" 2>"$report.err"
      status=$?
      case $status in
        0) echo "- \`$lock\`: no known vulnerabilities" ;;
        1) echo "- \`$lock\`: **vulnerabilities found** → \`$report\`"
           jq -r '.results[]?.packages[]? | "  - \(.package.name)@\(.package.version): \([.vulnerabilities[]? | .id + (if (.aliases // []) | length > 0 then " (" + ((.aliases // []) | join(", ")) + ")" else "" end)] | join("; "))"' "$report" 2>/dev/null ;;
        *) echo "- \`$lock\`: **osv-scanner failed** (exit $status), see \`$report.err\`"
           echo "osv-scanner failed on $lock (exit $status)" >> "$errors" ;;
      esac
    done
  done
fi
echo

# --- 2. Secrets (gitleaks) ---------------------------------------------------
echo "## Secrets (gitleaks, values redacted)"
echo
if [ "$changed_count" -eq 0 ]; then
  echo "No changed files."
else
  secrets_report="$out/gitleaks.jsonl"
  : > "$secrets_report"
  hits=0
  while IFS= read -r f; do
    [ -f "$f" ] || continue
    tmp="$out/gitleaks-$(slug "$f").json"
    # v8.19+ uses `dir`; older releases use `detect --no-git --source`.
    # Exit 1 means leaks were found; anything else with no report is an error.
    gitleaks dir "$f" --redact --no-banner --report-format json --report-path "$tmp" >/dev/null 2>&1
    status=$?
    if [ "$status" -gt 1 ] || [ ! -f "$tmp" ]; then
      gitleaks detect --no-git --source "$f" --redact --no-banner \
        --report-format json --report-path "$tmp" >/dev/null 2>&1
      status=$?
    fi
    if [ "$status" -gt 1 ] || [ ! -f "$tmp" ]; then
      echo "gitleaks failed on $f (exit $status)" >> "$errors"
      echo "- \`$f\`: **gitleaks failed** (exit $status)"
      continue
    fi
    n="$(jq 'length' "$tmp" 2>/dev/null || echo 0)"
    if [ "${n:-0}" -gt 0 ]; then
      hits=$((hits + n))
      jq -r --arg f "$f" '.[] | "- `\($f):\(.StartLine)`: \(.RuleID) (\(.Description))"' "$tmp"
      jq -c '.[]' "$tmp" >> "$secrets_report"
    fi
    rm -f "$tmp"
  done < "$changed"
  if [ "$hits" -eq 0 ]; then
    echo "No secrets detected in changed files."
  else
    echo
    echo "Raw (redacted): \`$secrets_report\`"
  fi
fi
echo

# --- 3. Static analysis (semgrep) --------------------------------------------
echo "## Static analysis (semgrep, config: ${SEMGREP_CONFIG:-p/default})"
echo
existing="$out/semgrep-targets.txt"
while IFS= read -r f; do [ -f "$f" ] && printf '%s\n' "$f"; done < "$changed" > "$existing"
if [ ! -s "$existing" ]; then
  echo "No existing changed files to scan."
else
  semgrep_report="$out/semgrep.json"
  # Read the targets into positional args: xargs could split one run into
  # several reports.
  set --
  while IFS= read -r f; do set -- "$@" "$f"; done < "$existing"
  semgrep scan --config "${SEMGREP_CONFIG:-p/default}" --metrics=off --quiet \
    --json --output "$semgrep_report" "$@" >/dev/null 2>"$out/semgrep.err"
  status=$?
  if [ "$status" -ge 2 ] || [ ! -s "$semgrep_report" ]; then
    echo "**semgrep failed** (exit $status), see \`$out/semgrep.err\`"
    echo "semgrep failed (exit $status)" >> "$errors"
  else
    results="$(jq -r '.results[]? | "- `\(.path):\(.start.line)`: \(.check_id) [\(.extra.severity)]"' "$semgrep_report")"
    if [ -n "$results" ]; then printf '%s\n' "$results"; else echo "No semgrep findings in changed files."; fi
    echo
    echo "Raw: \`$semgrep_report\`"
  fi
fi
echo

# --- Tool versions (for reproducibility) -------------------------------------
echo "## Tools"
echo
for t in $REQUIRED_TOOLS; do echo "- $t: $(tool_version "$t")"; done
echo

if [ -s "$errors" ]; then
  echo "**Status: SCAN_INCOMPLETE.** A scanner failed, so results are incomplete:"
  sed 's/^/- /' "$errors"
  exit 4
fi
echo "**Status: COMPLETE.**"
exit 0
