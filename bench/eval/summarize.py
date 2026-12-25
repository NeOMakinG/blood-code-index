#!/usr/bin/env python3
"""Aggregate graded runs per arm (and per kind). Usage: summarize.py OUT_DIR TASKS_JSON

Reads runs.jsonl, graded.jsonl (produced blind by grade.py) and arm_map.json (joined only here).
Token figures: `in` = fresh input, `cache_read`, `cache_create`, `out`; `total_in` = in + cache_read +
cache_create (everything sent to the model, MCP tool descriptions included). The 10% rule in
ADR 0002 uses total_in + out.
"""
import json, statistics as st, sys, collections

out, tasks_path = sys.argv[1:3]
d = json.load(open(tasks_path)); tasks = {t["id"]: t for t in (d["tasks"] if isinstance(d, dict) else d)}
runs = {}
for l in open(f"{out}/runs.jsonl"):
    r = json.loads(l); runs[r["rid"]] = r
graded = {}
for l in open(f"{out}/graded.jsonl"):
    g = json.loads(l); graded[g["rid"]] = g
amap = json.load(open(f"{out}/arm_map.json"))

def med(v): return st.median(v) if v else 0
rows = collections.defaultdict(list)
for rid, r in runs.items():
    arm = amap[rid]["arm"]; g = graded[rid]
    rows[arm].append((r, g, tasks[r["task"]]["kind"]))

def line(arm, items):
    n = len(items)
    ok = sum(1 for _, g, _ in items if g["correct"])
    tin = [r.get("in", 0) + r.get("cache_read", 0) + r.get("cache_create", 0) for r, _, _ in items]
    tout = [r.get("out", 0) for r, _, _ in items]
    tot = [a + b for a, b in zip(tin, tout)]
    turns = [r.get("turns") or 0 for r, _, _ in items]
    wall = [r.get("wall_s", 0) for r, _, _ in items]
    cost = [r.get("cost_usd") or 0 for r, _, _ in items]
    idx = [r.get("index_calls", 0) for r, _, _ in items]
    fb = [r.get("fallback_calls", 0) for r, _, _ in items]
    used = sum(1 for x in idx if x > 0)
    return (f"{arm:10s} n={n:3d} correct={ok:3d} ({100*ok/n:4.0f}%) | total_in med {med(tin):8.0f} out {med(tout):6.0f} "
            f"in+out {med(tot):8.0f} (sum {sum(tot)/1000:7.0f}k) | turns {med(turns):4.1f} | wall {med(wall):5.1f}s | cost ${sum(cost):6.2f} "
            f"| index calls/run {st.mean(idx):4.1f} used-in {used}/{n} | other tools/run {st.mean(fb):4.1f}")

print("== all tasks"); [print(line(a, rows[a])) for a in ("notools", "builtin", "bci", "codegraph", "cbm") if a in rows]
kinds = sorted({k for a in rows for _, _, k in rows[a]})
for k in kinds:
    print(f"== kind {k}")
    for a in ("notools", "builtin", "bci", "codegraph", "cbm"):
        if a in rows:
            it = [x for x in rows[a] if x[2] == k]
            if it: print(line(a, it))
print("== per task correct/runs by arm")
bytask = collections.defaultdict(lambda: collections.defaultdict(list))
for a in rows:
    for r, g, _ in rows[a]: bytask[r["task"]][a].append(g["correct"])
for t in sorted(bytask):
    print(f"{t:18s} " + "  ".join(f"{a}:{sum(v)}/{len(v)}" for a, v in sorted(bytask[t].items())))
