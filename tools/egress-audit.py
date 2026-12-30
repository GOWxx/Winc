#!/usr/bin/env python3
"""Audit an upstream diff for new outbound-network surface (egress gate).

This fork carries a small set of local changes (see FORK.md). Before merging an
upstream update, the sync job runs this script over the diff of the incoming
upstream commits. Any added line that looks like a new way for Winc to talk to
something outside the machine is reported and the merge is held for a human
look.

Exit code: 0 = clean, 2 = findings need review, 1 = usage error.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import subprocess
import sys

URL_RE = re.compile(r"""https?://([A-Za-z0-9](?:[A-Za-z0-9.\-]*[A-Za-z0-9])?(?::\d+)?)""")

# High-signal: a new word that only makes sense for data collection / uploads.
KEYWORD_RE = re.compile(
    r"""telemetry|analytics|sentry|crash[_-]?report|\bDO_NOT_TRACK\b|\bWINC_TELEMETRY\b"""
    r"""|上报|统计|隐私|采集""",
    re.IGNORECASE,
)

# A new POST/PUT/PATCH/DELETE or a body-bearing curl flag on an added line.
METHOD_RE = re.compile(r"""(?:\b(?:POST|PUT|PATCH)\b|--data(?:-binary|-raw|-urlencode)?\b|\s-F\s|\s-T\s|--upload-file\b|-X\s+(?:POST|PUT|PATCH))""")

# Direct network APIs or spawning a network program.
NET_API_RE = re.compile(
    r"""web::(?:curl|wget|fetch|fetch_with|fetch_with_progress|fetch_https|fetch_compressed|ai_curl)\b"""
    r"""|(?:TcpStream|UdpSocket)::(?:connect|connect_timeout|bind)""",
)
CMD_RE = re.compile(r"""Command::new\s*\(\s*"([^"]+)"\s*\)""")

# New network-capable crates in Cargo.toml / Cargo.lock.
NET_CRATES = {
    "reqwest", "hyper", "hyper-util", "ureq", "isahc", "attohttpc", "surf", "curl", "curl-sys",
    "native-tls", "rustls", "openssl", "openssl-sys", "h2", "h3", "quinn", "tungstenite",
    "tokio-tungstenite", "websocket", "ureq-proto", "http", "libcurl",
}
CRATE_LINE_RE = re.compile(r"""^\s*(?:name\s*=\s*"([A-Za-z0-9_\-]+)"|([A-Za-z0-9_\-]+)\s*=)""")

# Workflow env additions that bake an endpoint into the build.
WORKFLOW_ENDPOINT_RE = re.compile(r"""\bWINC_[A-Z0-9_]*ENDPOINT\b|\bWINC_[A-Z0-9_]*(?:URL|HOST)\b""")

# Files whose changes are worth scanning. Docs and release notes are ignored.
SCAN_GLOBS = [
    "*.rs", "Cargo.toml", "Cargo.lock", "*.mjs", "*.js", "*.ts", "*.json",
    "*.yml", "*.yaml", "*.sh", "*.ps1", "*.ftl",
]
SKIP_PREFIXES = ["docs/", "release/"]

URL_ALLOW_EXTRA = {
    "www.andymatuschak.org",  # Sparkle XML namespace in appcast parsing
    "www.w3.org", "schemas.openxmlformats.org",  # XML/SVG namespaces
    "img.shields.io",  # README badges
    "discord.gg", "t.me", "x.com", "linux.do", "afdian.com", "www.rust-lang.org",
    "deeix.com", "signpath.io", "signpath.org", "gitlab.com", "bitbucket.org", "codeberg.org",
    "winc.dev",
}
URL_ALLOW_SUFFIX = (".example", ".example.com", ".example.org", ".example.net", ".localhost", "localhost", "example.com", "example.org", "example.net")


def load_baseline(path: str) -> dict:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except OSError:
        return {}


def host_allowed(host: str, allowed: set[str]) -> bool:
    h = host.lower().split(":")[0]
    if h in allowed:
        return True
    if h.endswith(URL_ALLOW_SUFFIX):
        return True
    return False


def parse_added(diff_text: str):
    """Yield (path, line_no_in_new, line_text) for added lines."""
    path = None
    new_line = 0
    for raw in diff_text.splitlines():
        if raw.startswith("+++ b/"):
            path = raw[6:]
            continue
        if raw.startswith("+++ "):
            path = None
            continue
        if raw.startswith("@@"):
            m = re.search(r"\+(\d+)", raw)
            new_line = int(m.group(1)) if m else 0
            continue
        if path is None:
            continue
        if raw.startswith("+"):
            yield path, new_line, raw[1:]
            new_line += 1
        elif raw.startswith(" "):
            new_line += 1


def skipped(path: str) -> bool:
    if not any(fnmatch.fnmatch(path, g) or fnmatch.fnmatch(os.path.basename(path), g) for g in SCAN_GLOBS):
        return True
    return any(path.startswith(p) for p in SKIP_PREFIXES)


def audit(repo: str, base: str, head: str, baseline_path: str):
    allowed = set(URL_ALLOW_EXTRA) | {h.lower() for h in load_baseline(baseline_path).get("allowed_hosts", [])}
    diff = subprocess.run(
        ["git", "-C", repo, "diff", "-U0", f"{base}..{head}", "--"],
        capture_output=True, text=True, check=True,
    ).stdout
    findings = []
    notes = []
    seen = set()

    def add(path, line, kind, snippet, snippet_line):
        key = (path, line, kind)
        if key in seen:
            return
        seen.add(key)
        findings.append({"file": path, "line": line, "kind": kind, "text": snippet.strip()[:240], "in": snippet_line.strip()[:240]})

    for path, line, text in parse_added(diff):
        if skipped(path):
            continue
        stripped = text.strip()
        if not stripped:
            continue
        is_comment = stripped.startswith("//") or stripped.startswith("#") or stripped.startswith("///")

        for m in URL_RE.finditer(text):
            host = m.group(1)
            if not host_allowed(host, allowed):
                add(path, line, "new-host", text, stripped)

        if not is_comment:
            if KEYWORD_RE.search(text) and not path.endswith(".ftl"):
                # Informational only: telemetry-flavoured wording on its own is not a
                # new egress path. It is shown in the report so a human can glance at it.
                notes.append({"file": path, "line": line, "text": stripped[:240]})
            if METHOD_RE.search(text) and re.search(r"""curl|wget|fetch|request|Command|args|http""", text, re.IGNORECASE):
                add(path, line, "method", text, stripped)
            if NET_API_RE.search(text):
                add(path, line, "net-api", text, stripped)
            for m in CMD_RE.finditer(text):
                prog = os.path.basename(m.group(1)).lower()
                if prog in {"curl", "wget", "ssh", "scp", "sftp", "nc", "ncat", "python", "python3", "powershell", "pwsh"}:
                    add(path, line, "spawn-net", text, stripped)

        if path.endswith(("Cargo.toml", "Cargo.lock")):
            for m in CRATE_LINE_RE.finditer(text):
                name = (m.group(1) or m.group(2) or "").lower()
                if name in NET_CRATES:
                    add(path, line, "new-crate", text, stripped)

        if path.startswith(".github/workflows/") and WORKFLOW_ENDPOINT_RE.search(text):
            add(path, line, "workflow-endpoint", text, stripped)

    return findings, notes


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--repo", required=True)
    ap.add_argument("--base", required=True)
    ap.add_argument("--head", default="HEAD")
    ap.add_argument("--baseline", default=None)
    ap.add_argument("--json", default=None, help="write findings as JSON to this path")
    ap.add_argument("--verbose", action="store_true", help="also print informational notes")
    args = ap.parse_args()
    baseline = args.baseline or os.path.join(os.path.dirname(os.path.abspath(__file__)), "egress-baseline.json")

    try:
        findings, notes = audit(args.repo, args.base, args.head, baseline)
    except subprocess.CalledProcessError as err:
        sys.stderr.write(f"git diff failed: {err}\n")
        return 1

    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump({"base": args.base, "head": args.head, "findings": findings, "notes": notes}, fh, ensure_ascii=False, indent=1)

    if args.verbose:
        for n in notes:
            print(f"  note: {n['file']}:{n['line']}: {n['text']}")

    if not findings:
        print(f"egress audit: clean ({args.base}..{args.head}; {len(notes)} note(s))")
        return 0
    print(f"egress audit: {len(findings)} finding(s) need review ({args.base}..{args.head}; {len(notes)} note(s))")
    for f in findings:
        print(f"  [{f['kind']}] {f['file']}:{f['line']}: {f['text']}")
    return 2


if __name__ == "__main__":
    sys.exit(main())
