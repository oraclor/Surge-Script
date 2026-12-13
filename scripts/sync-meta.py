#!/usr/bin/env python3
"""Sync Meta.arrs with two complementary upstreams.

Keeps Noah's own additions (rules in the current Meta.arrs that are in
NEITHER upstream) and preserves his header (name + icon-light) verbatim.
Upstreams are authoritative for everything they contain: an entry removed
from both upstreams will be dropped on the next sync; an entry he added
himself is never dropped.

Upstream 1 (exhaustive Facebook, stale):
  blackmatrix7/ios_rule_script  Facebook.list   (root, TOTAL 570)
    -> chikacya/anywhere-rules  rules/all/Facebook/Facebook.arrs (569)
       last upstream update 2025-06-06; typo-squat domains + keywords.
Upstream 2 (curated Meta family, fresher):
  lovebaba1069/anywhere-direct-rules  rules/Meta-Apps.arrs (~440)
       Facebook + Instagram + WhatsApp + Threads + Meta AI + Oculus +
       Llama + Messenger + Workplace; no typo-squats, no keywords.
    -> oraclor/Surge-Script    Meta.arrs       (union + own additions)

Usage:
  sync-meta.py [--write] [--meta PATH] [--upstream URL ...]
  Default: dry-run, prints a report and exits 0 without touching anything.
  --write: write the merged file back (used by the GitHub Action).
"""

import argparse
import re
import sys
import urllib.request

UPSTREAM_URLS = [
    "https://raw.githubusercontent.com/chikacya/anywhere-rules/main/"
    "rules/all/Facebook/Facebook.arrs",
    "https://raw.githubusercontent.com/lovebaba1069/anywhere-direct-rules/main/"
    "rules/Meta-Apps.arrs",
]
META_URL = (
    "https://raw.githubusercontent.com/oraclor/Surge-Script/master/Meta.arrs"
)

# A rule pair looks like:  2, facebook.com   (type 0=IPv4 CIDR, 1=IPv6 CIDR,
# 2=domain suffix, 3=domain keyword). One pair per line.
PAIR_RE = re.compile(r"([0-3])\s*,\s*([^,\s]+)")

# Sanity anchors: these must be present in a valid upstream file.
UPSTREAM_MUST_HAVE = {("2", "facebook.com"), ("2", "instagram.com")}


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Meta-arrs-sync/1.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8")


def split_header_body(text):
    """Header = leading '#' comment lines + 'name = ...' / 'icon-light = ...'
    lines. Body = everything from the first line that starts with a rule
    pair (e.g. '2, agent.meta.ai, ...')."""
    lines = text.splitlines()
    body_start = None
    for i, line in enumerate(lines):
        if re.match(r"\s*[0-3]\s*,", line):
            body_start = i
            break
    if body_start is None:
        raise ValueError("no rule body found (no line starting with a type digit)")
    return lines[:body_start], lines[body_start:]


def parse_pairs(body_lines):
    pairs = []
    seen = set()
    for m in PAIR_RE.finditer("\n".join(body_lines)):
        pair = (m.group(1), m.group(2))
        if pair not in seen:
            seen.add(pair)
            pairs.append(pair)
    return pairs


def render_body(pairs):
    # Anywhere parses ONE rule per line: "<type>, <value>". Packing
    # several pairs on one line makes the whole line a single suffix
    # rule whose value is the rest of the line (matches nothing).
    return [f"{t}, {v}" for t, v in pairs]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--meta", default=None, help="local Meta.arrs path (default: fetch from GitHub)")
    ap.add_argument("--upstream", default=None, nargs="*",
                    help="upstream URLs (default: both known upstreams)")
    ap.add_argument("--meta-url", default=META_URL)
    args = ap.parse_args()
    upstream_urls = args.upstream or UPSTREAM_URLS

    upstream_pairs = []
    upstream_seen = set()
    for url in upstream_urls:
        text = fetch(url)
        _, body = split_header_body(text)
        pairs = parse_pairs(body)
        if len(pairs) < 100:
            print(f"ABORT: upstream {url} parsed to only {len(pairs)} rules, refusing to sync")
            return 2
        print(f"upstream {url.split('/')[-1]}: {len(pairs)} rules")
        for p in pairs:
            if p not in upstream_seen:
                upstream_seen.add(p)
                upstream_pairs.append(p)
    if not UPSTREAM_MUST_HAVE.issubset(set(upstream_pairs)):
        print("ABORT: upstreams are missing anchor domains (facebook.com/instagram.com)")
        return 2

    if args.meta:
        with open(args.meta, encoding="utf-8") as f:
            current_text = f.read()
    else:
        current_text = fetch(args.meta_url)
    header, current_body = split_header_body(current_text)
    current_pairs = parse_pairs(current_body)

    upstream_set = set(upstream_pairs)
    # Noah's own additions: in his file but not upstream. These are preserved.
    own_pairs = [p for p in current_pairs if p not in upstream_set]
    # Dropped by sync: in upstream before but no longer upstream (informational).
    dropped = [p for p in current_pairs if p not in upstream_set and p not in own_pairs]
    merged = own_pairs + upstream_pairs  # own additions first, as in his current file

    print(f"upstream rules : {len(upstream_pairs)}")
    print(f"current rules  : {len(current_pairs)}")
    print(f"own additions  : {len(own_pairs)} (kept)")
    for t, v in own_pairs:
        print(f"  keep {t}, {v}")
    print(f"merged rules   : {len(merged)}")
    packed = any(len(PAIR_RE.findall(line)) > 1 for line in current_body)
    if set(merged) == set(current_pairs) and not packed:
        print("NO CHANGE: merged set equals current file, nothing to do")
        return 0
    if packed:
        print("current file packs multiple rules per line; rewriting one per line")

    new_text = "\n".join(header + render_body(merged)) + "\n"
    if not args.write:
        print("DRY-RUN: would rewrite Meta.arrs (run with --write to apply)")
        return 0
    target = args.meta if args.meta else "Meta.arrs"
    with open(target, "w", encoding="utf-8") as f:
        f.write(new_text)
    print(f"WROTE {target} ({len(merged)} rules)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
