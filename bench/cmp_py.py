#!/usr/bin/env python3
"""bci vs Python `ast` ground truth. Usage: cmp_py.py BCI REPO"""
import ast, collections, os, subprocess, sys
bci, repo = sys.argv[1:3]
G = collections.defaultdict(set); allg = set()
for root, ds, fs in os.walk(repo):
    ds[:] = [d for d in ds if not d.startswith(".") and d not in ("node_modules", "vendor", "dist", "__pycache__")]
    for f in fs:
        if not f.endswith((".py", ".pyi")): continue
        p = os.path.join(root, f); rel = os.path.normpath(os.path.relpath(p, repo))
        try: tree = ast.parse(open(p, "rb").read())
        except Exception: continue
        def add(line, name, k): t = (rel, line, name); G[k].add(t); allg.add(t)
        for n in ast.walk(tree):
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)): add(n.lineno, n.name, "func")
            elif isinstance(n, ast.ClassDef): add(n.lineno, n.name, "type")
        for n in tree.body:  # module-level assignments
            tg = n.targets if isinstance(n, ast.Assign) else [n.target] if isinstance(n, (ast.AnnAssign,)) else []
            for t in tg:
                if isinstance(t, ast.Name): add(n.lineno, t.id, "const")
B = collections.defaultdict(set); allb = set()
BK = {"function": "func", "method": "func", "class": "type", "type": "type", "module": "type", "const": "const", "variable": "const"}
for l in subprocess.run([bci, "defs", "."], cwd=repo, capture_output=True).stdout.decode().splitlines():
    p = l.split("\t"); f = os.path.normpath(p[0])
    if not f.endswith((".py", ".pyi")): continue
    t = (f, int(p[1]), p[2]); B[BK[p[3]]].add(t); allb.add(t)
# `def` on a decorated function: ast lineno is the def line in py>=3.8
print(f"| {os.path.basename(repo)} | kind | truth n | recall | bci n | precision |\n|---|---|---|---|---|---|")
for k in ("func", "type", "const"):
    g, b = G[k], B[k]
    print(f"| py (ast) | {k} | {len(g)} | {len(g & allb)/max(1,len(g)):.1%} | {len(b)} | {len(b & allg)/max(1,len(b)):.1%} |")
