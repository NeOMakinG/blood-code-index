#!/usr/bin/env python3
"""Definition recall/precision of bci, codegraph and codebase-memory-mcp against Python `ast` ground truth.

Usage: recall_rivals.py BCI REPO_DIR CG_DB CBM_DB CBM_PROJECT
  REPO_DIR   a Python checkout that all three tools indexed (bci index lives in REPO_DIR/.bci)
  CG_DB      codegraph sqlite file (opened read-only); CBM_DB: codebase-memory-mcp sqlite file (read-only)
Counts functions/methods ("func") and classes ("type"). A definition matches when path and name agree
and the start line is within LINE_TOL of the ground-truth line (decorated definitions start at the
decorator in some tools). Rivals' indexes are read straight from their sqlite files; nothing is run.
"""
import ast, collections, os, sqlite3, subprocess, sys

bci, repo, cg_db, cbm_db, cbm_proj = sys.argv[1:6]
LINE_TOL = 8
truth = {"func": set(), "type": set()}
for root, ds, fs in os.walk(repo):
    ds[:] = [d for d in ds if not d.startswith(".") and d not in ("node_modules", "vendor", "dist", "__pycache__")]
    for f in fs:
        if not f.endswith((".py", ".pyi")):
            continue
        p = os.path.join(root, f); rel = os.path.normpath(os.path.relpath(p, repo))
        try:
            tree = ast.parse(open(p, "rb").read())
        except Exception:
            continue
        for n in ast.walk(tree):
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                truth["func"].add((rel, n.lineno, n.name))
            elif isinstance(n, ast.ClassDef):
                truth["type"].add((rel, n.lineno, n.name))

def load_bci():
    out = {"func": set(), "type": set()}
    for l in subprocess.run([bci, "defs", repo], capture_output=True).stdout.decode().splitlines():
        p = l.split("\t"); f = os.path.normpath(p[0])
        if not f.endswith((".py", ".pyi")): continue
        k = {"function": "func", "method": "func", "class": "type"}.get(p[3])
        if k: out[k].add((f, int(p[1]), p[2]))
    return out

def load_cg():
    c = sqlite3.connect(f"file:{cg_db}?mode=ro", uri=True)
    out = {"func": set(), "type": set()}
    for kind, name, fp, ln in c.execute("select kind,name,file_path,start_line from nodes where language='python' and kind in ('function','method','class')"):
        out["type" if kind == "class" else "func"].add((os.path.normpath(fp), ln, name))
    return out

def load_cbm():
    c = sqlite3.connect(f"file:{cbm_db}?mode=ro", uri=True)
    out = {"func": set(), "type": set()}
    for label, name, fp, ln in c.execute("select label,name,file_path,start_line from nodes where project=? and label in ('Function','Method','Class')", (cbm_proj,)):
        if not fp.endswith((".py", ".pyi")): continue
        out["type" if label == "Class" else "func"].add((os.path.normpath(fp), ln, name))
    return out

def match(a, b):
    """Fraction of set a that has a counterpart in set b (same file+name, line within tolerance)."""
    idx = collections.defaultdict(list)
    for f, ln, n in b: idx[(f, n)].append(ln)
    hit = sum(1 for f, ln, n in a if any(abs(ln - x) <= LINE_TOL for x in idx.get((f, n), ())))
    return hit

print("| tool | kind | truth n | recall | tool n | precision |\n|---|---|---|---|---|---|")
for name, fn in (("bci", load_bci), ("codegraph", load_cg), ("cbm", load_cbm)):
    got = fn()
    for k in ("func", "type"):
        t, g = truth[k], got[k]
        rec = match(t, g) / max(1, len(t)); prec = match(g, t) / max(1, len(g))
        print(f"| {name} | {k} | {len(t)} | {rec:.1%} | {len(g)} | {prec:.1%} |")
