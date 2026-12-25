#!/usr/bin/env python3
"""Combine rivals.py receipts, dropping rounds whose commands saw swap traffic or OOM events.

Usage: combine_rivals.py RECEIPT.json [RECEIPT.json ...]
Prints a markdown table of medians (min-max, n) per repo and tool.
"""
import json, statistics, sys


def clean(rec):
    """A round is usable if it has no error and no command in it had swap traffic or an OOM event."""
    if rec.get("error"):
        return False
    blocks = [rec.get("full", {})] + list(rec.get("update", {}).values()) if isinstance(rec.get("update"), dict) else [rec.get("full", {})]
    for b in blocks:
        h = b.get("health", {}) if isinstance(b, dict) else {}
        if h.get("swap_active") or h.get("oom_events") or b.get("needs_more_than_limit"):
            return False
        if isinstance(b, dict) and b.get("rc", 0) not in (0, None):
            return False
    return True


def stat(xs):
    xs = [x for x in xs if x is not None]
    if not xs:
        return "-"
    return "%s (%s-%s, n=%d)" % (fmt(statistics.median(xs)), fmt(min(xs)), fmt(max(xs)), len(xs))


def fmt(x):
    return ("%.0f" % x) if x >= 100 else ("%.2f" % x if x < 10 else "%.1f" % x)


def get(rec, *path):
    for p in path:
        if not isinstance(rec, dict) or p not in rec:
            return None
        rec = rec[p]
    return rec


def main():
    rounds = {}   # (repo, tool) -> [rec]
    dropped = {}
    idle = {}
    for fn in sys.argv[1:]:
        d = json.load(open(fn))
        for repo, v in d["repos"].items():
            for tool, rs in v["rounds"].items():
                for r in rs:
                    k = (repo, tool)
                    if clean(r):
                        rounds.setdefault(k, []).append(r)
                    else:
                        dropped[k] = dropped.get(k, 0) + 1
        for repo, v in d.get("idle", {}).items():
            for tool, rs in v.items():
                idle.setdefault((repo, tool), []).extend(r for r in rs if not r.get("error"))
    for repo in sorted({k[0] for k in rounds}):
        print("\n### %s\n" % repo)
        print("| tool | full wall s | full CPU s | full peak RSS MB | index MB | update s (walk/sync/reindex) | told-path update s | find ms | refs/callers ms | idle RSS MB | dropped rounds |")
        print("|---|---|---|---|---|---|---|---|---|---|---|")
        for tool in ("bci", "cg", "cbm"):
            rs = rounds.get((repo, tool), [])
            if not rs:
                continue
            upd_key = {"bci": "walk", "cg": "sync", "cbm": "reindex_default"}[tool]
            row = [tool,
                   stat([get(r, "full", "wall_s") for r in rs]),
                   stat([get(r, "full", "cpu_s") for r in rs]),
                   stat([get(r, "full", "peak_rss_mb") for r in rs]),
                   stat([get(r, "full", "index_mb") for r in rs]),
                   stat([get(r, "update", upd_key, "wall_s") for r in rs]),
                   stat([get(r, "update", "told_path", "wall_s") for r in rs]) if tool == "bci" else "n/a",
                   stat([get(r, "queries", "find", "ms_median") for r in rs]),
                   stat([get(r, "queries", "refs", "ms_median") for r in rs]),
                   stat([x.get("idle_10s", {}).get("rss_mb") if isinstance(x.get("idle_10s"), dict) else x.get("peak_rss_mb")
                         for x in idle.get((repo, tool), [])]),
                   str(dropped.get((repo, tool), 0))]
            print("| " + " | ".join(row) + " |")


main()
