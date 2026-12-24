#!/usr/bin/env python3
"""Per-language, per-kind def recall/precision of bci vs universal-ctags. Usage: recall.py CTAGS BCI REPO..."""
import collections, os, re, subprocess, sys
ctags, bci, *repos = sys.argv[1:]
LANG = {".js": "js", ".jsx": "js", ".mjs": "js", ".cjs": "js", ".ts": "ts", ".tsx": "ts", ".mts": "ts", ".py": "py", ".rs": "rs", ".go": "go", ".blood": "blood"}
CLASS = {  # ctags kind -> bucket
 "function": "func", "generator": "func", "method": "func", "methodSpec": "func", "func": "func",
 "class": "type", "interface": "type", "struct": "type", "enum": "type", "trait": "type", "alias": "type", "typedef": "type", "type": "type", "union": "type", "talias": "type", "namespace": "type", "module": "type", "macro": "func",
 "constant": "const", "const": "const", "variable": "const", "var": "const",
}
_c = {}
def toplevel(repo, f, n):
    # rust consts in impls count too; elsewhere require column 0 (or export)
    if f.endswith((".rs", ".go")): return True
    k = (repo, f)
    if k not in _c:
        try: _c[k] = open(os.path.join(repo, f), errors="replace").read().split("\n")
        except OSError: _c[k] = []
    L = _c[k]
    return n - 1 < len(L) and not L[n - 1][:1].isspace()
def lang(p): return LANG.get(os.path.splitext(p)[1])
def norm(p): return os.path.normpath(p)
gt = collections.defaultdict(set)
for repo in repos:
    r = subprocess.run([ctags, "-R", "-f", "-", "--languages=JavaScript,TypeScript,Python,Rust,Go", "--exclude=node_modules", "--exclude=vendor", "--exclude=dist", "--exclude=target", "--exclude=__pycache__", "--fields=+KsS", "--excmd=number", "."], cwd=repo, capture_output=True)
    for l in r.stdout.decode(errors="replace").splitlines():
        if l.startswith("!"): continue
        p = l.split("\t")
        if len(p) < 4: continue
        name, f, line = p[0], norm(p[1]), re.match(r"\d+", p[2])
        if not line: continue
        kind = [x for x in p[3:] if "\t" not in x and ":" not in x]
        kind = kind[0] if kind else ""
        scoped = any(x.startswith(("function:", "method:", "class:", "namespace:")) for x in p[3:]) 
        b = CLASS.get(kind) or ("func" if (kind == "member" and f.endswith(".py")) else None)
        if any(c.startswith(".") and c != "." for c in f.split(os.sep)): continue
        if not b or not lang(f): continue
        if b == "const" and (scoped or toplevel(repo, f, int(line.group(0))) is False): continue  # locals are out of scope
        if b != "type" and kind in ("module",): continue
        gt[(repo, lang(f), b)].add((f, int(line.group(0)), name))
    bd = collections.defaultdict(set)
    r = subprocess.run([bci, "defs", "."], cwd=repo, capture_output=True)
    allb = set()
    for l in r.stdout.decode(errors="replace").splitlines():
        p = l.split("\t")
        if len(p) < 4 or not lang(p[0]): continue
        k = {"function": "func", "method": "func", "class": "type", "type": "type", "module": "type", "const": "const", "variable": "const"}[p[3]]
        t = (norm(p[0]), int(p[1]), p[2])
        bd[(repo, lang(p[0]), k)].add(t); allb.add(t)
    allg = set().union(*[v for (rp, _, _), v in gt.items() if rp == repo])
    print(f"\n## {os.path.basename(repo)}\n| lang | kind | ctags n | recall | bci n | precision |\n|---|---|---|---|---|---|")
    for (rp, lg, k) in sorted(set(gt) | set(bd)):
        if rp != repo: continue
        g, b = gt[(rp, lg, k)], bd[(rp, lg, k)]
        if not g and not b: continue
        rec = len(g & allb) / len(g) if g else float("nan")
        prec = len(b & allg) / len(b) if b else float("nan")
        print(f"| {lg} | {k} | {len(g)} | {rec:.0%} | {len(b)} | {prec:.0%} |")
