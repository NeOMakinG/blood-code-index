#!/usr/bin/env python3
"""Check the ENCLOSING names of `bci refs --context` in Rust and Go files against tree-sitter.

Usage: ts_check.py [--n 1500] [--seed 5] [--show 25] BCI REPO...

Needs the grep_ast package (tree-sitter with grammars). Every REPO must already be indexed (use a
copy: `bci index REPO`). Random identifiers that the index knows as definitions and that have 3 to
400 references are queried, and up to 4 random hits of each are compared, for each of the two
languages the index has definitions for. tree-sitter does not parse the inside of macro calls (such
as tokio's `cfg_rt! { ... }`), so differences there are counted apart: they are not verified.

Exits 1 when a query fails, or when a repo or a language in it yields no hits to compare.
Disagreements are printed, not turned into an exit status.
"""
import argparse, collections, os, random, re, subprocess, sys

from grep_ast.tsl import get_parser

LINE = re.compile(r"^(.*?):(\d+): in (\(definition\)|\(top level\)|\?|\S+) \| ")
# nodes that enclose code under their name, when they have a body
KINDS = {"function_item", "struct_item", "enum_item", "union_item", "trait_item", "mod_item", "macro_definition",
         "function_declaration", "method_declaration", "type_spec"}
# nodes that only define their name
NAME_ONLY = {"function_signature_item", "const_item", "static_item", "type_item", "associated_type",
             "const_spec", "var_spec", "type_alias", "method_elem", "method_spec"}


def text(node):
    return node.text.decode("utf-8", "replace").removeprefix("r#")


def named(n):
    """Name of a definition that can enclose code, or None."""
    if n.type not in KINDS:
        return None
    if n.type == "type_spec":
        t = n.child_by_field_name("type")
        if t is None or t.type not in ("struct_type", "interface_type"):
            return None
    elif n.type != "macro_definition":
        body = n.child_by_field_name("body")
        if body is None or (n.type == "struct_item" and body.type != "field_declaration_list"):
            return None
    return text(n.child_by_field_name("name"))


def label(n):
    name = named(n)
    if n.type == "function_item" and n.parent.type == "declaration_list" and n.parent.parent.type == "trait_item":
        return text(n.parent.parent.child_by_field_name("name")) + "." + name
    return name


def is_def_name(n):
    p = n.parent
    return p is not None and p.type in KINDS | NAME_ONLY and any(c.id == n.id for c in p.children_by_field_name("name"))


def expected(ids):
    """The one right answer for these occurrences on a line; several mean that `?` is due.
    `(definition)` exactly when one of them is the name token of a definition."""
    if any(map(is_def_name, ids)):
        return {"(definition)"}
    want = set()
    for n in ids:
        p = n.parent
        while p is not None and named(p) is None:
            p = p.parent
        want.add(label(p) if p is not None else "(top level)")
    return want


def in_macro(n):
    while n is not None and n.type != "token_tree":
        n = n.parent
    return n is not None


def run_bci(args):
    r = subprocess.run(args, capture_output=True)
    if r.returncode != 0:
        sys.exit(f"FAIL: {' '.join(args)}: exit status {r.returncode}: {r.stderr.decode('utf-8', 'replace').strip()}")
    return r.stdout.decode("utf-8", "replace")


def identifiers(path, lang):
    """(line, name) -> identifier nodes; the tree is returned to keep the nodes alive."""
    tree = get_parser(lang).parse(open(path, "rb").read())
    at, todo = collections.defaultdict(list), [tree.root_node]
    while todo:
        n = todo.pop()
        if n.child_count == 0 and "identifier" in n.type:
            at[(n.start_point[0] + 1, text(n))].append(n)
        todo.extend(n.children)
    return tree, at


def check(a, repo, lang, ext, defs):
    names = sorted({l.split("\t")[2] for l in defs.splitlines() if l.split("\t")[0].endswith(ext)})
    rng = random.Random(a.seed)
    rng.shuffle(names)
    trees, c, notes = {}, collections.Counter(), []
    for name in names:
        if c["hits"] >= a.n:
            break
        rows = [LINE.match(l) for l in run_bci([a.bci, "refs", name, repo, "--context", "--limit", "0"]).split("\n")[:-1]]
        if not all(rows):
            sys.exit("FAIL: unparsable output line for " + name)
        if not 3 <= len(rows) <= 400:
            continue
        rows = [m for m in rows if m[1].endswith(ext)]
        for m in rng.sample(rows, min(4, len(rows))):
            path, line, got = m[1], int(m[2]), m[3]
            if path not in trees:
                trees[path] = identifiers(os.path.join(repo, path), lang)
            ids = trees[path][1].get((line, name), [])
            if not ids:
                c["not an identifier for the parser"] += 1
                continue
            want = expected(ids)
            c["hits"] += 1
            if got == "?":
                c["unknown"] += 1
                if want != {"(top level)"}:
                    notes.append(f"  unknown {path}:{line} {name}: parser={sorted(want)}")
            elif want == {got}:
                c["agree"] += 1
                c["of these (definition)"] += got == "(definition)"
            elif all(map(in_macro, ids)):
                c["differs inside a macro call"] += 1
            else:
                c["wrong"] += 1
                notes.append(f"  WRONG {path}:{line} {name}: bci={got} parser={sorted(want)}")
    print(f"{os.path.basename(repo.rstrip('/'))} {lang}: {dict(c)}")
    notes.sort(key=lambda s: "WRONG" not in s)
    print("\n".join(notes[:a.show]), end="\n" if notes else "")
    return c["hits"] > 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=1500, help="hits to compare per language")
    ap.add_argument("--seed", type=int, default=5)
    ap.add_argument("--show", type=int, default=25, help="disagreements to print")
    ap.add_argument("bci")
    ap.add_argument("repos", nargs="+")
    a = ap.parse_args()
    failed = False
    for repo in a.repos:
        defs = run_bci([a.bci, "defs", repo])
        langs = [(l, e) for l, e in (("rust", ".rs"), ("go", ".go")) if any(d.split("\t")[0].endswith(e) for d in defs.splitlines())]
        if not langs:
            print(f"FAIL: {repo}: no Rust or Go definitions in the index")
            failed = True
        for lang, ext in langs:
            if not check(a, repo, lang, ext, defs):
                print(f"FAIL: {repo}: no {lang} hits to compare")
                failed = True
    sys.exit(1 if failed else 0)


main()
