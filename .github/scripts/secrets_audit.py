#!/usr/bin/env python3
"""Audit git repos for secrets and personal data before (or after) they are public.

Stdlib only. Checks the FULL history (every blob reachable from any ref), not just the
current files, because anything ever pushed to a public repo stays readable.

    python3 secrets_audit.py                       # every git repo under projects/
    python3 secrets_audit.py projects/foo ../bar   # specific repos
    python3 secrets_audit.py --extra 'my-codename' # also flag these literal strings
    python3 secrets_audit.py --ci .                # in GitHub Actions (see below)

In CI (--ci): the sync and GitHub-alert checks are skipped (the runner checks out exactly what was
pushed, and its token can't read alerts). Private literals come from the AUDIT_PRIVATE_PATTERNS
environment variable (one per line, e.g. from a repository secret), never from the command line,
so they don't appear in logs or in the public workflow file.

Checks per repo:
  1. local main matches origin (so the scan covers what is actually published)
  2. gitleaks over all history and the working tree (skipped with a warning if not installed)
  3. key/token shapes (AWS, GitHub, GoDaddy, Slack, Stripe, Google, private keys, bearer headers)
  4. the user's personal email(s) and AWS account id, read at run time (never stored here)
  5. risky file names ever committed (.env, *.pem, credentials, settings.local.json, ...)
  6. commit author/committer emails that are not GitHub no-reply addresses
  7. GitHub secret-scanning alerts (via gh, if available)

Matched values are NEVER printed: findings show repo, path, commit and rule only.
Exit status: 0 clean, 1 findings, 2 usage/tool error.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

KEY_RULES: dict[str, re.Pattern[str]] = {
    "aws-access-key-id": re.compile(r"\b(?:AKIA|ASIA|AROA|AIDA)[0-9A-Z]{16}\b"),
    "aws-secret-assignment": re.compile(r"(?i)aws_?secret_?access_?key\s*[:=]\s*['\"]?[A-Za-z0-9/+]{40}"),
    "github-token": re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{50,})\b"),
    "godaddy-pat": re.compile(r"\bgd_pat_[A-Za-z0-9_-]{16,}"),
    "godaddy-sso-key": re.compile(r"sso-key\s+[A-Za-z0-9_]{10,}:[A-Za-z0-9_]{10,}"),
    "slack-token": re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"),
    "stripe-live-key": re.compile(r"\b(?:sk|rk)_live_[A-Za-z0-9]{16,}"),
    "google-api-key": re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"),
    "anthropic-or-openai-key": re.compile(r"\bsk-(?:ant-)?[A-Za-z0-9_-]{32,}"),
    "private-key-block": re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP |ENCRYPTED )?PRIVATE KEY"),
    "bearer-token": re.compile(r"(?i)authorization:\s*bearer\s+[A-Za-z0-9._~+/=-]{20,}"),
    "password-assignment": re.compile(r"(?i)\b(?:password|passwd|pwd)\s*[:=]\s*['\"][^'\"\s]{8,}['\"]"),
}

RISKY_PATH = re.compile(
    r"(?ix)(^|/)("
    r"\.env(\..+)?|\.envrc|\.netrc|\.npmrc|\.pypirc|\.git-credentials|"
    r"id_(rsa|dsa|ecdsa|ed25519)(\.pub)?|.*\.(pem|key|p12|pfx|jks|keystore|kdbx|ovpn|tfstate|sqlite3?|db)|"
    r"credentials(\.json|\.ya?ml)?|secrets?\.(json|ya?ml|toml|env)|"
    r"settings\.local\.json|service[-_]account.*\.json"
    r")$"
)
EXAMPLE_PATH = re.compile(r"(?i)(\.example|\.sample|\.template|\.dist)$")
NOREPLY = re.compile(r"@users\.noreply\.github\.com$|^noreply@|^actions@github\.com$|@github\.com$")
BINARY_SNIFF = 8000
MAX_BLOB = 5_000_000


@dataclass(frozen=True)
class Finding:
    repo: str
    check: str
    where: str

    def __str__(self) -> str:
        return f"  [{self.check}] {self.where}"


# Example values in docs/tests/blog code ("password123", "testpass") are not secrets.
PLACEHOLDER = re.compile(r"(?i)test|example|sample|dummy|fake|changeme|placeholder|wrong|^(password|passw0rd|secret|letmein|hunter2)\d*$|^x+$|^\*+$|<|\$\{|\{\{")
PASSWORD_VALUE = re.compile(r"(?i)\b(?:password|passwd|pwd)\s*[:=]\s*['\"]([^'\"\s]{8,})['\"]")


def key_hits(text: str) -> list[str]:
    """Names of key rules that match text (never the matched values)."""
    hits = []
    for name, rx in KEY_RULES.items():
        if name == "password-assignment":
            if any(not PLACEHOLDER.search(m.group(1)) for m in PASSWORD_VALUE.finditer(text)):
                hits.append(name)
        elif rx.search(text):
            hits.append(name)
    return hits


def literal_hits(text: str, literals: list[str]) -> list[int]:
    """Indexes of literals found in text, case-insensitively. Returns indexes so values stay unprinted."""
    low = text.lower()
    return [i for i, lit in enumerate(literals) if lit and lit.lower() in low]


def risky_path(path: str) -> bool:
    return bool(RISKY_PATH.search(path)) and not EXAMPLE_PATH.search(path)


def is_noreply(email: str) -> bool:
    return bool(NOREPLY.search(email.strip().lower()))


def mask(value: str) -> str:
    """Show just enough of a sensitive literal to tell which one it was."""
    if "@" in value:
        user, _, host = value.partition("@")
        return f"{user[:2]}***@{host}"
    return f"{value[:2]}***{value[-2:]}" if len(value) > 6 else "***"


def run(cmd: list[str], cwd: Path | None = None, check: bool = True) -> str:
    res = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if check and res.returncode != 0:
        raise RuntimeError(f"{' '.join(cmd[:3])}... failed: {res.stderr.strip()[:200]}")
    return res.stdout


def env_literals(environ=None) -> list[str]:
    """Private literals from AUDIT_PRIVATE_PATTERNS (newline-separated); blank lines ignored."""
    raw = (os.environ if environ is None else environ).get("AUDIT_PRIVATE_PATTERNS", "")
    return [line.strip() for line in raw.splitlines() if line.strip()]


def personal_literals(extra: list[str]) -> list[str]:
    """User's own identifiers, read at run time: global git email, AWS account id, --extra values,
    and AUDIT_PRIVATE_PATTERNS."""
    out = env_literals()
    email = run(["git", "config", "--global", "user.email"], check=False).strip()
    if email and not is_noreply(email):
        out.append(email)
    if shutil.which("aws"):
        acct = run(["aws", "sts", "get-caller-identity", "--query", "Account", "--output", "text"], check=False).strip()
        if re.fullmatch(r"\d{12}", acct):
            out.append(acct)
    out.extend(e for e in extra if e)
    return out


def history_blobs(repo: Path):
    """Yield (path, first_commit_seen, blob_sha) for every unique blob in all refs."""
    seen: set[str] = set()
    commits = run(["git", "rev-list", "--all"], repo).split()
    for commit in commits:
        for line in run(["git", "ls-tree", "-r", "--full-tree", commit], repo).splitlines():
            meta, path = line.split("\t", 1)
            _, kind, sha = meta.split()
            if kind == "blob" and sha not in seen:
                seen.add(sha)
                yield path, commit[:7], sha


def read_blobs(repo: Path, shas: list[str]) -> dict[str, str]:
    """Read many blobs in one git process; skip binary and huge ones."""
    if not shas:
        return {}
    proc = subprocess.run(["git", "cat-file", "--batch"], cwd=repo, input=("\n".join(shas) + "\n").encode(),
                          capture_output=True, check=True)
    data, out, pos = proc.stdout, {}, 0
    for sha in shas:
        header_end = data.index(b"\n", pos)
        _, _, size = data[pos:header_end].split()
        size = int(size)
        body = data[header_end + 1: header_end + 1 + size]
        pos = header_end + 1 + size + 1
        if size <= MAX_BLOB and b"\0" not in body[:BINARY_SNIFF]:
            out[sha] = body.decode("utf-8", "replace")
    return out


def check_sync(repo: Path, name: str) -> list[Finding]:
    if not run(["git", "remote"], repo, check=False).strip():
        return [Finding(name, "no-remote", "repo has no remote: scanned locally only")]
    run(["git", "fetch", "-q", "origin"], repo, check=False)
    branch = run(["git", "symbolic-ref", "--short", "HEAD"], repo, check=False).strip() or "main"
    local = run(["git", "rev-parse", branch], repo, check=False).strip()
    remote = run(["git", "rev-parse", f"origin/{branch}"], repo, check=False).strip()
    if local != remote:
        return [Finding(name, "out-of-sync", f"{branch} differs from origin/{branch}: push or pull, then rescan")]
    return []


def check_gitleaks(repo: Path, name: str) -> list[Finding]:
    if not shutil.which("gitleaks"):
        return [Finding(name, "gitleaks-missing", "gitleaks not installed: ask the user before installing (brew install gitleaks)")]
    findings = []
    with tempfile.TemporaryDirectory() as tmp:
        for mode, args in (("history", ["git", str(repo), "--log-opts=--all"]), ("files", ["dir", str(repo)])):
            report = Path(tmp) / f"{mode}.json"
            res = subprocess.run(["gitleaks", *args, "--redact", "--no-banner", "--exit-code", "0",
                                  "--report-format", "json", "--report-path", str(report)],
                                 capture_output=True, text=True)
            if res.returncode != 0 or not report.exists():
                findings.append(Finding(name, "gitleaks-error", f"{mode}: {res.stderr.strip()[:160]}"))
                continue
            for leak in json.loads(report.read_text() or "[]"):
                where = f"{leak.get('File')}:{leak.get('StartLine')} commit {str(leak.get('Commit', ''))[:7] or 'worktree'}"
                findings.append(Finding(name, f"gitleaks:{leak.get('RuleID')}", where))
    return findings


def check_content(repo: Path, name: str, literals: list[str]) -> list[Finding]:
    findings, entries = [], list(history_blobs(repo))
    texts = read_blobs(repo, [sha for _, _, sha in entries])
    for path, commit, sha in entries:
        if risky_path(path):
            findings.append(Finding(name, "risky-file", f"{path} (commit {commit})"))
        text = texts.get(sha)
        if text is None:
            continue
        for rule in key_hits(text):
            findings.append(Finding(name, rule, f"{path} (commit {commit})"))
        for i in literal_hits(text, literals):
            findings.append(Finding(name, "personal-data", f"{mask(literals[i])} in {path} (commit {commit})"))
    return findings


def check_authors(repo: Path, name: str, literals: list[str]) -> list[Finding]:
    emails = set(run(["git", "log", "--all", "--format=%ae%n%ce"], repo).split())
    out = []
    for e in sorted(emails):
        if not is_noreply(e):
            tag = "personal-email-in-commits" if literal_hits(e, literals) else "non-noreply-email"
            out.append(Finding(name, tag, f"commit metadata uses {mask(e)}"))
    return out


def check_github_alerts(repo: Path, name: str) -> list[Finding]:
    if not shutil.which("gh"):
        return []
    url = run(["git", "remote", "get-url", "origin"], repo, check=False).strip()
    m = re.search(r"github\.com[:/]([^/]+/[^/.]+?)(?:\.git)?$", url)
    if not m:
        return []
    res = subprocess.run(["gh", "api", f"repos/{m.group(1)}/secret-scanning/alerts?state=open", "--jq", "length"],
                         capture_output=True, text=True)
    if res.returncode != 0:
        return [Finding(name, "github-alerts-unavailable", res.stderr.strip()[:120])]
    n = int(res.stdout.strip() or 0)
    return [Finding(name, "github-secret-alerts", f"{n} open alert(s) on GitHub")] if n else []


def audit(repo: Path, literals: list[str], ci: bool = False) -> list[Finding]:
    name = repo.name
    local_only = [] if ci else check_sync(repo, name)
    remote = [] if ci else check_github_alerts(repo, name)
    return (local_only + check_gitleaks(repo, name) + check_content(repo, name, literals)
            + check_authors(repo, name, literals) + remote)


# Warnings that don't mean a leak by themselves.
SOFT = {"no-remote", "gitleaks-missing", "github-alerts-unavailable"}


def default_repos(root: Path) -> list[Path]:
    return sorted(p for p in (root / "projects").iterdir() if (p / ".git").exists())


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("repos", nargs="*", type=Path, help="repo paths (default: every repo under projects/)")
    ap.add_argument("--root", type=Path, default=Path.cwd(), help="ai-lab root (default: cwd)")
    ap.add_argument("--extra", action="append", default=[], help="extra literal to flag (repeatable)")
    ap.add_argument("--ci", action="store_true", help="CI mode: skip sync/alert checks; gitleaks is required")
    args = ap.parse_args(argv)
    repos = args.repos or default_repos(args.root)
    if not repos:
        print("no repos found", file=sys.stderr)
        return 2
    literals = personal_literals(args.extra)
    print(f"Checking {len(repos)} repo(s) for {len(KEY_RULES)} key shapes and {len(literals)} private identifier(s).")
    hard = 0
    for repo in repos:
        repo = repo.resolve()
        if not (repo / ".git").exists():
            print(f"\n{repo}: not a git repo", file=sys.stderr)
            return 2
        commits = run(["git", "rev-list", "--all", "--count"], repo).strip()
        findings = audit(repo, literals, ci=args.ci)
        soft = SOFT - {"gitleaks-missing"} if args.ci else SOFT  # CI must not silently skip gitleaks
        bad = [f for f in findings if f.check not in soft]
        hard += len(bad)
        print(f"\n{repo.name}: {commits} commits, {'CLEAN' if not bad else f'{len(bad)} FINDING(S)'}")
        for f in findings:
            print(f)
    print("\nResult:", "no secrets or personal data found" if not hard else f"{hard} finding(s): fix before/after publishing")
    return 1 if hard else 0


if __name__ == "__main__":
    sys.exit(main())
