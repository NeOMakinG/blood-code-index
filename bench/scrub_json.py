#!/usr/bin/env python3
"""Scrub local paths, hostnames, usernames and IPs from a benchmark receipt (JSON in, JSON out).

Usage: scrub_json.py IN.json OUT.json
Only string values are rewritten; numbers and structure are kept as measured.
"""
import json, re, sys

PATS = [
    (re.compile(r"home-[a-z0-9]+-bci-bench-work-"), "bench-work-"),          # cbm project ids carry the path
    (re.compile(r"[A-Za-z0-9._/-]*codeindex-v0/"), "<repo>/"),                 # worktree path (also truncated forms)
    (re.compile(r"/home/[A-Za-z0-9._-]+/blood-scratch/code-index/home"), "<throwaway-home>"),
    (re.compile(r"/home/[A-Za-z0-9._-]+/bci-bench/work/"), "<work>/"),
    (re.compile(r"/home/[A-Za-z0-9._-]+/bci-bench/tools/"), "<tools>/"),
    (re.compile(r"/home/[A-Za-z0-9._-]+/bci-bench/repos/"), "<repos>/"),
    (re.compile(r"/home/[A-Za-z0-9._-]+/blood-scratch/[^\s\"']*"), "<scratch>"),
    (re.compile(r"/home/[A-Za-z0-9._-]+/[^\s\"'\\]*"), "<local-path>"),
    (re.compile(r"/tmp/[^\s\"'\\]*"), "<tmp-path>"),
    (re.compile(r"100\.\d+\.\d+\.\d+"), "<ip>"),
]


def scrub(x):
    if isinstance(x, str):
        for p, r in PATS:
            x = p.sub(r, x)
        return x
    if isinstance(x, list):
        return [scrub(v) for v in x]
    if isinstance(x, dict):
        return {scrub(k): scrub(v) for k, v in x.items()}
    return x


src, dst = sys.argv[1:3]
with open(dst, "w") as f:
    json.dump(scrub(json.load(open(src))), f, indent=1)
