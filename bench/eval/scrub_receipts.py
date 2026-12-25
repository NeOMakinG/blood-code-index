#!/usr/bin/env python3
"""Join the blind-graded runs with the arm map and write a scrubbed, publishable receipts file.

Usage: scrub_receipts.py OUT_DIR MODEL OUT.jsonl
Absolute local paths in the free text are replaced by <work>/ or <home>/; stderr is dropped
(it only holds harness warnings). Token, turn, cost and adoption fields are kept as measured.
"""
import json, re, sys

out, model, dst = sys.argv[1:4]
amap = json.load(open(f"{out}/arm_map.json"))
graded = {json.loads(l)["rid"]: json.loads(l) for l in open(f"{out}/graded.jsonl")}
PATS = [(re.compile(r"/home/[^/\s\"']+/[^\s\"']*?/(?=(?:django|vscode|flask|zod|tokio|cli)-(?:builtin|bci|codegraph|cbm))"), "<work>/"),
        (re.compile(r"/home/[^\s\"']*"), "<local-path>"),
        (re.compile(r"/tmp/[^\s\"']*"), "<tmp-path>"),
        (re.compile(r"home-[a-z0-9]+-bci-bench-work-"), "bench-work-"),   # cbm project ids carry the path
        (re.compile(r"100\.\d+\.\d+\.\d+"), "<ip>")]


def scrub(s):
    if isinstance(s, str):
        for p, r in PATS:
            s = p.sub(r, s)
        return s
    if isinstance(s, list):
        return [scrub(x) for x in s]
    if isinstance(s, dict):
        return {k: scrub(v) for k, v in s.items()}
    return s


with open(dst, "w") as f:
    for l in open(f"{out}/runs.jsonl"):
        r = json.loads(l)
        r.pop("stderr", None)
        r = scrub(r)
        r["model_requested"] = model
        r["arm"] = amap[r["rid"]]["arm"]
        r["correct"] = bool(graded[r["rid"]]["correct"])
        r["f1"] = graded[r["rid"]].get("f1")
        f.write(json.dumps(r) + "\n")
