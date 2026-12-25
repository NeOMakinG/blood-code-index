#!/usr/bin/env python3
"""Fuzz `bci refs NAME --context --limit 0`: no crashes, no hangs, and no wrong names.

Usage: fuzz_context.py --bci BIN --ts TYPESCRIPT_LIB [--hermes HERMES_LIB] [--files 200] [--rounds 3]
                       [--generated 3000] [--seed 1] [--timeout 20] [--min-hits 1000] REPO...

1. Damaged copies of real files. Up to --files random files per language are taken from the REPOs
   (which are only read). In every round each file gets new damage: truncation, tokens deleted,
   inserted or copied, line breaks added, semicolons dropped. The damaged files are indexed in a
   temporary directory (under TMPDIR) and for each file a name that occurs in it is queried.
2. --generated TypeScript files of random nested constructs, all using the name `hh`.

A query fails when it exits nonzero, is killed, exceeds the timeout or prints anything but complete
`path:line: in ENCLOSING | text` lines. For TS/JS and Python files that their parser (ctx_truth.cjs,
ast) still accepts without errors, every answer is also compared: a name other than the parser's is
wrong, `?` is not. Rust and Go names are not compared here (see ts_check.py).

Exits 1 on any failed query or wrong name, when a part has fewer than --min-hits hits (compared
hits, where names are compared), or when the parser agrees with less than 50% of the compared hits in
generated and 90% in damaged files (so that `?` everywhere is no pass). The directory of a round with failures is kept.
"""
import argparse, collections, json, os, random, re, shutil, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from ctx_check import py_truth

LANGS = {"python": (".py",), "ts/js": (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"), "rust": (".rs",), "go": (".go",)}
SKIP = {"node_modules", "target", "vendor", "dist", "build"}
LINE = re.compile(r"^([^:]+):(\d+): in (\(definition\)|\(top level\)|\?|\S+) \| ")
TOKEN = re.compile(rb"\w+|\s+|[^\w\s]")
BRACKET = re.compile(rb"[(){}\[\]<>]")
NAME = re.compile(rb"[A-Za-z_]\w{2,}")
INSERT = [b"@", b"<", b">", b"#", b'"', b"'", b"`", b"{", b"}", b"(", b")", b"[", b"]", b"/", b"@ }", b"\\", b"=>", b"++",
          b" function (", b" class {", b" class ", b" fn ", b"${", b"/*", b'"""', b'r#"', b"?", b":", b",", b";", b"\n"]
# damage that keeps the brackets balanced: anything else mostly makes the whole file unknown at once
BALANCED = [b"@", b"<", b">", b"#", b"*", b"=", b":", b".", b",", b"?", b"@a.", b"@a<", b"static ", b"get ", b" function ", b" class ",
            b" fn ", b" type ", b" const ", b" var ", b" def ", b"=>", b"++", b"()", b"{}", b"[]", b"class { @ }", b"x(@)", b"\n"]
# insertions that often leave a valid file with another structure
BENIGN = [b"\n", b";", b"\n\n", b"()", b"{}", b"!", b"++", b" as X", b"//x\n", b"/* { */", b"@dec ", b"async ", b"static ", b"function ",
          b"<T>", b"(x): (A | B) => {}, ", b"class {}, ", b"a < b, ", b"`${x}`,", b"\r\n", b"\t", b" if x else y", b"lambda: ", b"\\\n"]
KINDS = ["truncate", "delete token", "delete bracket", "insert", "balanced", "balanced at end", "benign", "benign", "benign", "copy token",
         "line break", "line break", "no semicolon", "no semicolon"]


def source_files(repos):
    found = collections.defaultdict(list)
    for repo in repos:
        for top, dirs, files in os.walk(repo):
            dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in SKIP)
            for f in sorted(files):
                for lang, exts in LANGS.items():
                    path = os.path.join(top, f)
                    if f.endswith(exts) and not os.path.islink(path) and 50 < os.path.getsize(path) < 400_000:
                        found[lang].append(path)
    return found


def damage(data, rng):
    kind = rng.choice(KINDS)
    spots = lambda rx: [m.start() for m in re.finditer(rx, data)] or [len(data)]
    put = lambda at, text: data[:at] + text + data[at:]
    if kind == "truncate":
        return kind, data[:rng.randrange(1, max(2, len(data)))]
    if kind.startswith("balanced"):
        # before a closing bracket; "at end": one of the last three, and nothing after the final one
        at = spots(rb"[)}\]]")
        if kind == "balanced at end":
            data, at = data[:at[-1] + 1], at[-3:]
        at = rng.choice(at)
        return kind, data[:at] + rng.choice(BALANCED) + data[at:]
    if kind == "line break":
        at = rng.choice(spots(rb" "))
        return kind, data[:at] + b"\n" + data[at + 1:]
    if kind == "no semicolon":
        at = rng.choice(spots(rb";\r?\n"))
        return kind, data[:at] + data[at + 1:]
    tokens = [m.span() for m in (BRACKET if kind == "delete bracket" else TOKEN).finditer(data)] or [(0, len(data))]
    s, e = rng.choice(tokens)
    if kind.startswith("delete"):
        return kind, data[:s] + data[e:]
    if kind == "copy token":
        a, b = rng.choice(tokens)
        return kind, put(s, data[a:b])
    return kind, put(s, rng.choice(INSERT if kind == "insert" else BENIGN))


class Gen:
    """Random TypeScript. Every method returns source text of nesting depth at most `d`."""

    def __init__(self, rng):
        self.r, self.n, self.semi = rng, 0, True

    def name(self, prefix):
        self.n += 1
        return prefix + str(self.n)

    def pick(self, *options):
        """One of the options, evaluated only then."""
        o = self.r.choice(options)
        return o() if callable(o) else o

    def end(self):
        return ";" if self.semi or self.r.random() < 0.3 else ""

    def expr(self, d):
        if d <= 0:
            return self.pick("hh", "hh", "q1", "10", "1.", '"s{"', "`t${hh}`", "/x{/.test(hh)", "this", "1.5", "null")
        x, t = lambda: self.expr(d - 1), lambda: self.type(d - 1)
        p, b, m, nl = lambda: self.params(d), lambda: self.block(d), lambda: self.members(d), self.pick("", "", "", "\n  ")
        return self.pick(
            lambda: f"{x()}{nl} + {x()}", lambda: f"foo({x()}, {x()})", lambda: f"hh{nl}.bar({x()})", lambda: f"({p()}) => {x()}",
            lambda: f"({p()}) => {b()}", lambda: f"a1 => {x()}", lambda: f"q1 {nl}? {x()} {nl}: {x()}", lambda: f"function ({p()}) {b()}",
            lambda: f"function {self.name('fe')}({p()}) {b()}", lambda: self.object(d), lambda: f"[{x()}, {x()}]", lambda: f"({x()})",
            lambda: f"(hh as {t()})", lambda: f"hh as {t()}", "hh!", "q1++", "q1--", lambda: f"await {x()}", lambda: f"typeof {x()}",
            lambda: f"new Foo({x()})", lambda: f"new Foo<{t()}>({x()})", lambda: f"foo<{t()}>({x()})", lambda: f"foo?.<{t()}, {t()}>({x()})",
            lambda: f"`a${{{x()}}}b{{`", lambda: f"class {{{m()}}}", lambda: f"class {self.name('Ce')} extends Foo<{t()}> {{{m()}}}",
            lambda: f"class extends {self.base(d)} {{{m()}}}", lambda: f"new (class {{{m()}}})()", lambda: f"({p()}): {t()} => {x()}",
            lambda: f"({p()}): ({t()} | {t()}) => {b()}", lambda: f"(a): a is ({t()}) => {x()}", lambda: f"async ({p()}) => {b()}",
            lambda: f"async ({p()}): Promise<{t()}> => {b()}", lambda: f"<T,>(x: T) => {x()}", lambda: f"hh < {x()}", lambda: f"hh<q1",
            lambda: f"q1 > {x()}", lambda: f"hh?.[{x()}]", lambda: f"hh?.({x()})", lambda: f"q1 = {x()}", lambda: f"{x()} ?? {x()}",
            lambda: f"{x()} && {x()}", lambda: f"hh satisfies {t()}", lambda: f"void {x()}", lambda: f"(function () {b()})()",
            lambda: f"(() => {b()})()", lambda: f"!{x()}", lambda: f"q1 / {x()}", lambda: f"q1 << {x()}", lambda: f"foo`x${{{x()}}}`",
            lambda: f"[...{x()}]", lambda: f"(hh, {x()})", lambda: f"foo<{t()}>", lambda: f"function () {b()}.bind({x()})",
            lambda: f"function () {b()}()", lambda: f"q1 ? ({x()}) : {x()}", lambda: f"++{nl}q1.hh", lambda: f"q1.new{nl}",
            lambda: f"{self.object(d)} as const", lambda: f"[{x()}] as const", '"s" as const', lambda: f"(({p()}) => {b()}){self.suffix(d)}",
            lambda: f"(function ({p()}) {b()}){self.suffix(d)}", lambda: f"<const T,>(x: T) => {b()}")

    def suffix(self, d):
        return self.pick("", "!", lambda: f" as {self.type(d - 1)}", lambda: f" satisfies {self.type(d - 1)}")

    def base(self, d):
        return self.pick("Foo", "foo(hh)", "Foo<A>", "(hh, Foo)", lambda: f"class {{{self.members(d - 1)}}}", lambda: f"mixin(function () {self.block(d - 1)})",
                         lambda: f"function () {self.block(d - 1)}", "foo.bar({})")

    def type(self, d):
        if d <= 0:
            return self.pick("A", "hh", "string", '"l{"', "1", "A[]", "A.B", "unknown", "typeof q1", "void")
        t = lambda: self.type(d - 1)
        return self.pick(
            lambda: f"{t()} | {t()}", lambda: f"({t()} | {t()})", lambda: f"Map<{t()}, {t()}>", lambda: f"{{ a: {t()}; b(x: {t()}): {t()} }}",
            lambda: f"{{\n hh?(x: {t()}): {t()}\n c?: {t()} }}", lambda: f"({{ a: {t()} }})[]", lambda: f"(x: {t()}) => {t()}", lambda: f"[{t()}, {t()}]",
            lambda: f"keyof {t()}", lambda: f"keyof ({t()} | A)", lambda: f"(A extends {t()} ? {t()} : {t()})", lambda: f"`x${{{t()}}}`",
            lambda: f"new (x: {t()}) => {t()}", lambda: f"{{ [K in keyof A]?: {t()} }}", lambda: f"\n | {t()}\n | {t()}")

    def params(self, d):
        x, t = lambda: self.expr(d - 1), lambda: self.type(d - 1)
        o = []
        for _ in range(self.r.randrange(3)):
            p = self.name("p")
            o.append(self.pick(p, lambda: f"{p} = {x()}", lambda: f"{p}: {t()}", lambda: f"{p}: {t()} = {x()}", lambda: f"{{ {p} = {x()} }}",
                               lambda: f"[{p} = {x()}]", lambda: f"{p} = new Map<{t()},\n {t()}>({x()})"))
        return self.pick(", ", ",\n ").join(o)

    def object(self, d):
        x, p, b, t = lambda: self.expr(d - 1), lambda: self.params(d - 1), lambda: self.block(d - 1), lambda: self.type(d - 1)
        o = []
        for _ in range(self.r.randrange(4)):
            n = self.name("m")
            o.append(self.pick(
                lambda: f"{n}: {x()}", lambda: f"{n}({p()}) {b()}", lambda: f"get {n}() {b()}", lambda: f"async {n}() {b()}", lambda: f'"{n}"() {b()}',
                lambda: f"[{x()}]() {b()}", "hh", lambda: f"...{x()}", lambda: f"{n}({p()}): {t()} {b()}", lambda: f"{n}<T>(){self.pick(' ', chr(10))}{b()}",
                lambda: f"{self.pick('if', 'for', 'while', 'function', 'catch', 'get', 'async', 'type', 'class', 'let')}() {b()}", lambda: f"*{n}() {b()}"))
        return "{ " + self.pick(", ", ",\n ").join(o) + " }"

    def members(self, d):
        x, p, b, t = lambda: self.expr(d - 1), lambda: self.params(d - 1), lambda: self.block(d - 1), lambda: self.type(d - 1)
        o = []
        for _ in range(self.r.randrange(4)):
            n, end = self.name("c"), self.end()
            o.append(self.pick(
                lambda: f"{n}({p()}) {b()}", lambda: f"static {n} = {x()}{end}", lambda: f"{n}: {t()} = {x()}{end}", lambda: f"get {n}(): {t()} {b()}",
                lambda: f"@dec({x()}) {n}() {b()}", lambda: f"@dec<A, {t()}>({x()})\n{n}() {b()}", lambda: f"@dec().x({x()}) {n}() {b()}",
                lambda: f"constructor({p()}) {b()}", lambda: f"static {b()}", lambda: f"#{n} = ({p()}) => {x()}{end}", lambda: f"[{x()}]({p()}) {b()}",
                lambda: f"'{n}'() {b()}", lambda: f"private async {n}<T extends {t()}>(x: T): Promise<{t()}> {b()}", lambda: f"{n}?: {t()}{end}",
                lambda: f"{n}(x: {t()}): {t()};\n{n}(x: any) {b()}", lambda: f"{n}(@dec({x()}) x: {t()}) {b()}",
                lambda: f"readonly {n} = {self.pick('hh', '{ a: hh }', '[hh]', chr(39) + 'x' + chr(39))} as const{end}",
                lambda: f"{n}<const T extends {t()}>(x: T) {b()}", lambda: f"{n} = (({p()}) => {b()}){self.suffix(d)}{end}",
                lambda: f"{n}(@dec\n ({x()}) x: {t()}) {b()}", lambda: f"{n} = (x): ({t()} | {t()}) => {b()}{end}"))
        return "\n" + "\n".join(o) + "\n"

    def block(self, d):
        return "{\n" + "\n".join(self.statement(d - 1) for _ in range(self.r.randrange(1, 4))) + "\n}"

    def statement(self, d):
        e = self.end()
        if d < 0:
            return self.pick("hh();", "hh()" + e, "return hh" + e)
        x, b, p, t, m, n = lambda: self.expr(d), lambda: self.block(d), lambda: self.params(d), lambda: self.type(d), lambda: self.members(d), self.name
        return self.pick(
            lambda: f"const {n('v')} = {x()}{e}", lambda: f"const {n('v')} = {x()}{e}", lambda: f"let {n('v')}: {t()} = {x()}{e}",
            lambda: f"function {n('f')}({p()}) {b()}", lambda: f"function {n('f')}({p()}): {t()} {b()}", lambda: f"if ({x()}) {b()}",
            lambda: f"if ({x()}) {b()} else {b()}", lambda: f"for (const {n('i')} of {x()}) {b()}", lambda: f"class {n('C')} {{{m()}}}",
            lambda: f"class {n('C')} extends {self.base(d)} {{{m()}}}", "hh()" + e, "(hh)" + e, lambda: f"[q1, q2] = {x()}{e}", "[hh][0]" + e,
            lambda: f"q1.x = {x()}{e}", b, lambda: f"return {x()}{e}", lambda: f"switch (q1) {{ case hh: {b()}\n case 2: {x()}{e}\n default: hh }}",
            lambda: f"try {b()} catch (e) {b()}", lambda: f"while (hh) {b()}", lambda: f"type {n('T')} = {t()}{e}",
            lambda: f"interface {n('I')} {{ a: {t()}; m(x: {t()}): {t()}\n b: hh }}", lambda: f"enum {n('E')} {{ A = 1, B }}",
            lambda: f"const {n('v')} = {x()}, {n('v')} = {x()}{e}", lambda: f"const {n('v')} = function {n('g')}({p()}) {b()}{e}", lambda: f"`${{{x()}}}`{e}",
            lambda: f"const {n('v')} = class {{{m()}}}{e}", lambda: f"const {n('v')} = class {{{m()}}}{self.suffix(d)}{e}",
            lambda: f"const {n('v')} = (class {{{m()}}}){self.suffix(d)}{e}",lambda: f"const {n('v')} = ({p()}) => {x()}{e}",
            lambda: f"const {n('v')} = async ({p()}): {t()} => {x()}{e}", lambda: f"q1 ? {x()} : {x()}{e}", lambda: f"hh ? ({x()}) : {x()}{e}", "++q1" + e,
            "/re{/.test(hh)" + e, lambda: f"foo(), bar(hh)\n{b()}", lambda: f"lab: {b()}",
            lambda: f"const {n('v')} = {self.object(d)} as const{e}", lambda: f"q1 = {x()} as const{e}", lambda: f"foo = () => {b()}{e}",
            lambda: f"function {n('f')}<const T extends {t()}>(x: T) {b()}", lambda: f"const {n('v')} = (({p()}) => {b()}){self.suffix(d)}{e}")

    def file(self):
        self.semi = self.r.random() < 0.5
        return "\n".join(self.statement(self.r.randrange(1, 4)) for _ in range(self.r.randrange(1, 4))) + "\n"


class Run:
    def __init__(self, a):
        self.a, self.bci, self.failed = a, os.path.abspath(a.bci), False

    def index(self, work):
        subprocess.run([self.bci, "index", work], check=True, capture_output=True, timeout=300)

    def query(self, work, name, c, answers):
        """Runs one query, records its answers; returns what is wrong with it, or ''."""
        t = time.perf_counter()
        try:
            p = subprocess.run([self.bci, "refs", name, work, "--context", "--limit", "0"], capture_output=True, timeout=self.a.timeout)
        except subprocess.TimeoutExpired:
            return "timeout"
        finally:
            c["slowest ms"] = max(c["slowest ms"], round((time.perf_counter() - t) * 1000))
            c["queries"] += 1
        if p.returncode:
            return f"exit status {p.returncode}"
        lines = p.stdout.decode("utf-8", "replace").split("\n")
        if lines.pop():
            return "last line is not terminated"
        rows = [LINE.match(l) for l in lines]
        if not all(rows):
            return "malformed line"
        for m in rows:
            answers[(os.path.join(work, m[1]), int(m[2]), name)] = m[3]
        return ""

    def compare(self, lang, answers, c):
        """Counts answers against the parser's; returns the wrong ones."""
        by_file = collections.defaultdict(list)
        for f, line, name in answers:
            by_file[f].append((line, name))
        truth = {}
        if lang == "python":
            for f, q in by_file.items():
                try:
                    truth[f] = py_truth(f, q)
                except (ValueError, SyntaxError):       # not UTF-8, null bytes, or not tokenizable
                    truth[f] = True, []
        else:
            libs = [os.path.abspath(p) for p in (self.a.ts, self.a.hermes) if p]
            r = subprocess.run(["node", os.path.join(HERE, "ctx_truth.cjs")] + libs, input=json.dumps(by_file), capture_output=True, text=True, check=True)
            truth = {f: (t["bad"], t["labels"]) for f, t in json.loads(r.stdout).items()}
        wrong = []
        for f, q in by_file.items():
            bad, labels = truth[f]
            c["files the parser rejects" if bad else "files compared"] += 1
            for (line, name), want in zip(q, [] if bad else labels):
                got = answers[(f, line, name)]
                if not want:
                    c["not an identifier for the parser"] += 1
                    continue
                c["compared"] += 1
                if got == "?":
                    c["compared ?"] += 1
                elif want == [got]:
                    c["agree"] += 1
                else:
                    c["wrong"] += 1
                    wrong.append(f"WRONG {f}:{line} {name}: bci={got} parser={want}")
        return wrong

    def report(self, title, c, compared, min_agree):
        n = c["compared"] or 1
        rate = f"compared={c['compared']} wrong={c['wrong']} ?={100 * c['compared ?'] / n:.2f}% | " if compared else "names not compared | "
        print(f"{title}: hits={c['hits']} failures={c['failures']} {rate}{dict(c)}")
        short = c["compared" if compared else "hits"] < self.a.min_hits
        if short:
            print(f"FAIL: {title}: fewer than {self.a.min_hits} hits")
        vague = compared and c["agree"] < min_agree * c["compared"]
        if vague:
            print(f"FAIL: {title}: the parser agrees with only {100 * c['agree'] / n:.2f}% of the compared hits")
        self.failed |= short or vague or c["failures"] > 0 or c["wrong"] > 0

    def finish(self, work, title, bad, wrong, c, answers):
        c["hits"] += len(answers)
        c["?"] += sum(v == "?" for v in answers.values())
        c["failures"] += len(bad)
        for line in bad + wrong[:self.a.show]:
            print(f"FAIL: {title}: {line}")
        if not bad and not wrong:
            shutil.rmtree(work)

    def damaged(self, lang, files, rng):
        c, compared = collections.Counter(), lang in ("python", "ts/js")
        for _ in range(self.a.rounds):
            work, bad, names, answers = tempfile.mkdtemp(prefix="fuzz_context."), [], [], {}
            for i, path in enumerate(files):
                data = open(path, "rb").read()
                for _ in range(rng.choice([1, 1, 2, 4])):
                    if data:
                        kind, data = damage(data, rng)
                        c[kind] += 1
                f = f"f{i:03}{os.path.splitext(path)[1]}"
                with open(os.path.join(work, f), "wb") as out:
                    out.write(data)
                words = NAME.findall(data)
                if words:
                    names.append((f, rng.choice(words).decode()))
            self.index(work)
            for f, name in names:
                why = self.query(work, name, c, answers)
                if why:
                    bad.append(f"{why}: refs {name} in {work} (from {f})")
            wrong = self.compare(lang, answers, c) if compared else []
            self.finish(work, lang, bad, wrong, c, answers)
        self.report(f"{lang} damaged ({len(files)} files x {self.a.rounds})", c, compared, 0.9)

    def generated(self, rng):
        c, gen, answers = collections.Counter(), Gen(rng), {}
        work = tempfile.mkdtemp(prefix="fuzz_context.")
        for i in range(self.a.generated):
            with open(os.path.join(work, f"g{i:05}.ts"), "w") as out:
                out.write(gen.file())
        self.index(work)
        why = self.query(work, "hh", c, answers)
        self.finish(work, "generated", [f"{why}: refs hh in {work}"] if why else [], self.compare("ts/js", answers, c), c, answers)
        self.report(f"ts generated ({self.a.generated} files)", c, True, 0.5)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bci", required=True)
    ap.add_argument("--ts", required=True, help="typescript package directory")
    ap.add_argument("--hermes", help="hermes-parser package directory, for files with Flow-only syntax")
    ap.add_argument("--files", type=int, default=200, help="files per language")
    ap.add_argument("--rounds", type=int, default=3)
    ap.add_argument("--generated", type=int, default=3000, help="generated TypeScript files")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--timeout", type=float, default=20)
    ap.add_argument("--min-hits", type=int, default=1000)
    ap.add_argument("--show", type=int, default=20, help="wrong names to print per round")
    ap.add_argument("repos", nargs="+")
    a = ap.parse_args()
    run = Run(a)
    run.generated(random.Random(a.seed))
    found = source_files(a.repos)
    for lang in LANGS:
        rng = random.Random(f"{a.seed} {lang}")
        run.damaged(lang, rng.sample(found[lang], min(a.files, len(found[lang]))), rng)
    sys.exit(1 if run.failed else 0)


if __name__ == "__main__":
    main()
