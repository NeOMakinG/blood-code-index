#!/usr/bin/env python3
"""Score stage 1 exactly as STAGE1.md defines it.

Usage: stage1_score.py OUT_DIR TASKS_JSON   (OUT_DIR has runs.jsonl, graded.jsonl, arm_map.json)

total tokens = input + cache_write + cache_read + output, over the whole run (failed runs keep theirs).
Per task: median over the runs of each arm; ratio = arm / builtin; the verdict uses the median of the
per-task ratios, the number of tasks where the arm is lower, and correct runs per arm.
"""
import collections, json, statistics as st, sys

out, tasks_path = sys.argv[1:3]
d = json.load(open(tasks_path)); tasks = {t["id"]: t for t in (d["tasks"] if isinstance(d, dict) else d)}
runs = {json.loads(l)["rid"]: json.loads(l) for l in open(f"{out}/runs.jsonl")}
graded = {json.loads(l)["rid"]: json.loads(l) for l in open(f"{out}/graded.jsonl")}
amap = json.load(open(f"{out}/arm_map.json"))

ARMS = ["builtin", "bci", "codegraph", "cbm"]
by = collections.defaultdict(lambda: collections.defaultdict(list))   # arm -> task -> [run]
for rid, r in runs.items():
    arm = amap[rid]["arm"]
    r = dict(r)
    r["total"] = (r.get("in") or 0) + (r.get("cache_read") or 0) + (r.get("cache_create") or 0) + (r.get("out") or 0)
    r["correct"] = bool(graded[rid]["correct"])
    by[arm][r["task"]].append(r)

ids = sorted(tasks)


def tmed(arm, t, key):
    xs = [r[key] for r in by[arm][t] if r.get(key) is not None]
    return st.median(xs) if xs else None


def correct(arm, only=None):
    rs = [r for t in ids if only is None or t.startswith(only) for r in by[arm][t]]
    return sum(r["correct"] for r in rs), len(rs)


print("## per arm (all 9 tasks)")
print("| arm | correct | median total tokens/run | median cache-read | median fresh in+cache-write+out | median turns | median cost $ | median wall s | tool-arm adoption |")
print("|---|---|---|---|---|---|---|---|---|")
for arm in ARMS:
    rs = [r for t in ids for r in by[arm][t]]
    c, n = correct(arm)
    ad = ""
    if arm != "builtin":
        used = sum(1 for r in rs if (r.get("index_calls") or 0) > 0)
        ad = "%d/%d runs used it, %.1f idx calls/run, %.1f fallback calls/run" % (
            used, n, st.mean((r.get("index_calls") or 0) for r in rs), st.mean((r.get("fallback_calls") or 0) for r in rs))
    else:
        ad = "%.1f grep/read calls/run" % st.mean((r.get("fallback_calls") or 0) for r in rs)
    print("| %s | %d/%d | %.0f | %.0f | %.0f | %.1f | %.3f | %.0f | %s |" % (
        arm, c, n, st.median(r["total"] for r in rs), st.median((r.get("cache_read") or 0) for r in rs),
        st.median(r["total"] - (r.get("cache_read") or 0) for r in rs),
        st.median(r.get("turns") or 0 for r in rs), st.median((r.get("cost_usd") or 0) for r in rs),
        st.median(r.get("wall_s") or 0 for r in rs), ad))

print("\n## per task: median total tokens (3 runs), ratio to builtin, correct runs")
print("| task | builtin | bci | bci/builtin | codegraph | cg/builtin | cbm | cbm/builtin | correct b/bci/cg/cbm |")
print("|---|---|---|---|---|---|---|---|---|")
ratios = {a: [] for a in ARMS[1:]}
cost_ratios = {a: [] for a in ARMS[1:]}
for t in ids:
    b = tmed("builtin", t, "total")
    row = [t, "%.0f" % b]
    for a in ARMS[1:]:
        x = tmed(a, t, "total")
        ratios[a].append(x / b)
        cb, ca = tmed("builtin", t, "cost_usd"), tmed(a, t, "cost_usd")
        cost_ratios[a].append((ca / cb) if cb else float("nan"))
        row += ["%.0f" % x, "%.2f" % (x / b)]
    row.append("/".join(str(sum(r["correct"] for r in by[a][t])) for a in ARMS))
    print("| " + " | ".join(row) + " |")

print("\n## verdict inputs vs builtin")
for a in ARMS[1:]:
    ahead = sum(1 for x in ratios[a] if x < 1.0)
    m = st.median(ratios[a])
    mc = st.median(cost_ratios[a])
    cb, nb = correct("builtin")
    ca, na = correct(a)
    ahead_cost = sum(1 for x in cost_ratios[a] if x < 1.0)
    print("%s: median token ratio %.3f, ahead on %d/9 tasks; median cost ratio %.3f (ahead on %d/9); correct %d/%d vs builtin %d/%d" % (
        a, m, ahead, mc, ahead_cost, ca, na, cb, nb))

m = st.median(ratios["bci"]); ahead = sum(1 for x in ratios["bci"] if x < 1.0)
mc = st.median(cost_ratios["bci"])
cb, _ = correct("builtin"); ca, _ = correct("bci")
tok_win = m <= 0.90 and ahead >= 6
cost_win = mc <= 0.90 and sum(1 for x in cost_ratios["bci"] if x < 1.0) >= 6
corr_ok = ca >= cb
if tok_win and cost_win and corr_ok:
    v = "WIN"
elif tok_win != cost_win:
    v = "NO CLEAR WIN (tokens and cost disagree)"
elif 0.90 < m < 1.0:
    v = "TIE (no-go)"
elif not corr_ok:
    v = "NO-GO (correctness %d < builtin %d)" % (ca, cb)
else:
    v = "NO-GO"
print("\nbci vs builtin on this model: %s" % v)
