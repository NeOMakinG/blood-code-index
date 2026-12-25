#!/usr/bin/env python3
"""Check the ENCLOSING names of `bci refs --context` against real parsers.

Usage: ctx_check.py --bci BIN [--ts TYPESCRIPT_LIB [--hermes HERMES_LIB]] [--n 300] [--seed 1] [--exclude TASKS.json]... REPO...

Every REPO must already be indexed (use a copy: `bci index REPO`). For each one, random identifiers
that the index knows as definitions and that have 3 to 400 references are queried, and up to 3
random hits of each are compared: Python files with the `ast` module, TS/JS files with the
TypeScript compiler API (ctx_truth.cjs; needs node and --ts). Files the parser reports syntax errors
in are counted apart, since its tree is then itself a guess. Names in an --exclude file (any
string inside the JSON) are never sampled.

Exits 1 when a query fails or a language yields no hits to compare. By default the languages checked
are those the index has definitions for (at least one per repo); --lang fixes them. Disagreements are
printed, not turned into an exit status.
"""
import argparse, ast, collections, io, json, os, random, re, subprocess, sys, tokenize, warnings

HERE = os.path.dirname(os.path.abspath(__file__))
LINE = re.compile(r"^(.*?):(\d+): in (\(definition\)|\(top level\)|\?|\S+) \| ")


def words_in(obj, acc):
    if isinstance(obj, str):
        acc.update(re.findall(r"[A-Za-z_$][\w$]*", obj))
    elif isinstance(obj, dict):
        for v in obj.values():
            words_in(v, acc)
    elif isinstance(obj, list):
        for v in obj:
            words_in(v, acc)


def py_truth(path, queries):
    """Labels per (line, name): the innermost def/class whose *body* holds the identifier. Decorators,
    defaults, annotations and base classes are evaluated outside the body."""
    text = open(path, encoding="utf-8", newline="").read()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            tree = ast.parse(text)
        except SyntaxError:
            return True, [[] for _ in queries]
    spans, defnames = [], set()

    def visit(node, owner):
        for c in ast.iter_child_nodes(node):
            if isinstance(c, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                b = c.body[0]
                first = min([(b.lineno, b.col_offset)] + [(d.lineno, d.col_offset) for d in getattr(b, "decorator_list", [])])
                method = isinstance(owner, ast.ClassDef) and not isinstance(c, ast.ClassDef)
                spans.append((first, (c.end_lineno, c.end_col_offset), owner.name + "." + c.name if method else c.name))
                visit(c, c)
            else:
                visit(c, owner)

    visit(tree, None)
    for s in tree.body:       # module variables are definitions in the index
        targets = s.targets if isinstance(s, ast.Assign) else [s.target] if isinstance(s, ast.AnnAssign) else []
        for t in targets[:1]:
            if isinstance(t, ast.Name) and t.col_offset == 0:
                defnames.add((s.lineno, t.id))
    at, prev, literal, lines = collections.defaultdict(list), "", 0, text.split("\n")
    for t in tokenize.generate_tokens(io.StringIO(text, newline="").readline):
        kind = tokenize.tok_name[t.type]
        literal += kind in ("FSTRING_START", "TSTRING_START")
        literal -= kind in ("FSTRING_END", "TSTRING_END")
        if t.type == tokenize.NAME and not literal:       # the index ignores names inside strings
            line, col = t.start
            at[(line, t.string)].append((line, len(lines[line - 1][:col].encode())))      # ast counts bytes
            if prev in ("def", "class"):
                defnames.add((line, t.string))
        prev = t.string
    out = []
    for q in queries:
        if q in defnames:
            out.append(["(definition)"])
            continue
        labels = set()
        for pos in at[q]:
            # spans nest and are in source order, so the last one that holds `pos` is the innermost
            inside = [s for s in spans if s[0] <= pos < s[1]]
            labels.add(inside[-1][2] if inside else "(top level)")
        out.append(sorted(labels))
    return False, out


def run_bci(args):
    r = subprocess.run(args, capture_output=True)
    if r.returncode != 0:
        sys.exit(f"FAIL: {' '.join(args)}: exit status {r.returncode}: {r.stderr.decode('utf-8', 'replace').strip()}")
    return r.stdout.decode("utf-8", "replace")


def sample(bci, repo, n, rng, banned, exts, defs):
    names = sorted({l.split("\t")[2] for l in defs.splitlines() if l.split("\t")[0].endswith(exts)} - banned)
    rng.shuffle(names)
    hits = []
    for name in names:
        if len(hits) >= n:
            break
        if len(name) < 3:
            continue
        text = run_bci([bci, "refs", name, repo, "--context", "--limit", "0"])
        rows = [LINE.match(l) for l in text.split("\n")[:-1]]
        if not all(rows):
            sys.exit("FAIL: unparsable output line for " + name)
        if not 3 <= len(rows) <= 400:
            continue
        rows = [m for m in rows if m[1].endswith(exts)]
        for m in rng.sample(rows, min(3, len(rows))):
            hits.append((m[1], int(m[2]), name, m[3]))
    return hits[:n]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bci", required=True)
    ap.add_argument("--ts", help="typescript package directory")
    ap.add_argument("--hermes", help="hermes-parser package directory, for files with Flow-only syntax")
    ap.add_argument("--lang", action="append", choices=["python", "ts/js"], help="check this language (repeatable)")
    ap.add_argument("--n", type=int, default=300)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--exclude", action="append", default=[])
    ap.add_argument("--show", type=int, default=20, help="disagreements to print")
    ap.add_argument("repos", nargs="+")
    a = ap.parse_args()
    banned = set()
    for f in a.exclude:
        words_in(json.load(open(f)), banned)
    js = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts", ".cts")
    if "ts/js" in (a.lang or []) and not a.ts:
        sys.exit("FAIL: --lang ts/js needs --ts")
    failed = False
    for repo in a.repos:
        defs = run_bci([a.bci, "defs", repo])
        checked = 0
        for lang, exts in (("python", (".py",)), ("ts/js", js)):
            present = any(l.split("\t")[0].endswith(exts) for l in defs.splitlines())
            if lang not in a.lang if a.lang else not present:
                continue
            if lang == "ts/js" and not a.ts:
                print(f"{repo}: ts/js not checked (no --ts)")
                continue
            hits = sample(a.bci, repo, a.n, random.Random(a.seed), banned, exts, defs)
            if not hits:
                print(f"FAIL: {repo}: no {lang} hits to compare")
                failed = True
                continue
            checked += 1
            by_file = collections.defaultdict(list)
            for path, line, name, _ in hits:
                by_file[os.path.join(repo, path)].append((line, name))
            if lang == "python":
                truth = {f: py_truth(f, q) for f, q in by_file.items()}
            else:
                libs = [os.path.abspath(p) for p in (a.ts, a.hermes) if p]
                r = subprocess.run(["node", os.path.join(HERE, "ctx_truth.cjs")] + libs,
                                   input=json.dumps(by_file), capture_output=True, text=True, check=True)
                truth = {f: (t["bad"], t["labels"]) for f, t in json.loads(r.stdout).items()}
            for part in (False, True):
                c, wrong = collections.Counter(), []
                for path, line, name, got in hits:
                    f = os.path.join(repo, path)
                    bad, labels = truth[f]
                    if bad != part:
                        continue
                    want = labels[by_file[f].index((line, name))]
                    c["n"] += 1
                    if not want:
                        c["noident"] += 1       # e.g. a word of JSX text
                    elif got == "?":
                        c["unknown"] += 1
                        if want != ["(top level)"]:
                            wrong.append(f"  unknown {path}:{line} {name}: parser={want}")
                    elif want == [got]:         # several labels on one line must give `?`
                        c["agree"] += 1
                    else:
                        c["wrong"] += 1
                        wrong.append(f"  WRONG {path}:{line} {name}: bci={got} parser={want}")
                    if want == ["(top level)"]:
                        c["top"] += 1
                        c["top_ok"] += got == "(top level)"
                        c["top_unknown"] += got == "?"
                if not c["n"]:
                    continue
                m = (c["n"] - c["noident"]) or 1
                print(f"{os.path.basename(repo.rstrip('/'))} {lang}{' (files with parser errors)' if part else ''}: "
                      f"hits={m} agree={100 * c['agree'] / m:.2f}% wrong={100 * c['wrong'] / m:.2f}% ({c['wrong']}) "
                      f"unknown={100 * c['unknown'] / m:.2f}% | parser says top level: {c['top']}, "
                      f"bci agrees {c['top_ok']}, says ? {c['top_unknown']} | not an identifier for the parser: {c['noident']}")
                print("\n".join(wrong[:a.show]), end="\n" if wrong else "")
        if not checked:
            print(f"FAIL: {repo}: nothing was checked")
            failed = True
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
