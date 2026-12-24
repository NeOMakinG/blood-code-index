#!/usr/bin/env python3
"""bci vs TypeScript-compiler ground truth. Usage: cmp_ts.py BCI TS_LIB REPO SUBDIR"""
import collections, os, subprocess, sys
bci, tslib, repo, sub = sys.argv[1:5]
here = os.path.dirname(os.path.abspath(__file__))
gt = subprocess.run(["node", os.path.join(here, "ts_truth.cjs"), tslib, repo, sub], capture_output=True).stdout.decode()
G = collections.defaultdict(set); allg = set()
for l in gt.splitlines():
    f, n, name, b = l.split("\t"); t = (os.path.normpath(f), int(n), name); G[b].add(t); allg.add(t)
B = collections.defaultdict(set); allb = set()
BK = {"function": "func", "method": "func", "class": "type", "type": "type", "module": "type", "const": "const", "variable": "const"}
for l in subprocess.run([bci, "defs", sub], cwd=repo, capture_output=True).stdout.decode().splitlines():
    p = l.split("\t"); f = os.path.normpath(p[0])
    if not f.endswith((".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts")): continue
    t = (f, int(p[1]), p[2]); B[BK[p[3]]].add(t); allb.add(t)
print(f"| {os.path.basename(repo)}/{sub} | kind | truth n | recall | bci n | precision |\n|---|---|---|---|---|---|")
for k in ("func", "type", "const"):
    g, b = G[k], B[k]
    print(f"| ts/js | {k} | {len(g)} | {len(g & allb)/max(1,len(g)):.1%} | {len(b)} | {len(b & allg)/max(1,len(b)):.1%} |")
