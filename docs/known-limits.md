# Known limits of the lexer extractor (v0.1)

`bci` finds definitions with a per-language lexer, not a full parser. It is
fast and needs no grammar tables, but it is heuristic. Accepted limits:

- Regex literals that follow `)` and do not start with `[`, `^` or `\` (for
  example `if (ok) /foo/.test(x)`) are read as division.
- JSX text containing a lone backtick, an apostrophe next to a template
  literal, or `/*` can desynchronise the rest of the file. `bci selfcheck`
  measures how often the scanner loses its place (about 0.06% of TS/JS files in
  vscode, all in `.tsx` prompt files).
- A `var (` / `const (` group nested inside a function literal inside a
  top-level Go group ends the outer group early.
- Blood string interpolation holes are skipped, but unusual nesting may still
  desynchronise (0 misses over the 5,994 Blood files in the benchmark corpus).
- Plain-JS object-literal methods and `x.y = function` assignments are not
  indexed as definitions (about 20% recall on Django's JS). TS/JS lambdas
  assigned to object-literal properties are also not indexed.
- Function-local type aliases (TS) and function-local `const`/`var` (JS, Go)
  are not indexed. Rust `const`/`static` inside function bodies are indexed.
- References are lexical identifier matches outside comments and strings.
  There is no scope or type resolution, so `refs` over-approximates for common
  names. One-character identifiers are not recorded as references.
- Identifiers inside `${...}` of JS templates are lexed as code, but identifiers
  inside strings are ignored.
- Source files that are not valid UTF-8 are skipped for names that contain
  invalid bytes; CR-only line endings are not supported.
- Symlinked files and directories are not followed.

## Enclosing names (`refs --context`)

The enclosing name comes from a lexical extent scan of the file at query time (bracket matching on
the scanner's tokens; indentation for Python), not from a parser, and is not stored in the index.
It is the innermost *named* definition whose extent holds the hit. What the extent covers:

- Python: the body only. Decorators, default values, annotations and base classes are evaluated in
  the enclosing scope and get its name.
- Other languages: the signature (parameter and return types, type parameters, base classes) and the
  body. TS/JS decorators and default values of parameters are outside, as in Python; Rust
  attributes are outside too.

The answers:

- `?` means unknown. It is printed when:
  - the file's brackets do not balance, or a string, comment, template or JSX element never ends
    (every hit in that file). Type arguments on a JSX tag (`<Foo<T> />`) also count as this;
  - TS/JS: it is not certain whether a `/` starts a regex (every hit in that file). After `)` it is a
    regex exactly when the parentheses are the head of an `if`, `while`, `for` or `with`. When
    another `/` follows on the same line, a `/` is uncertain after `}`, after a `>` that is not part
    of `=>`, after `of`, `yield` and `await`, and after `x!`. Thus `/x/` at the start of a line
    after a block makes the file unknown, and so does the division in `x = {} / a / b`. A `</` that
    is not part of a recognised JSX element has the same effect. This applies to enclosing names only; the index uses the simpler rule at the top of this page;
  - a definition header or the end of an arrow function's expression body is not recognised (hits
    from there to the end of the surrounding block);
  - TS/JS arrow functions or types are nested more than 200 deep without brackets (`a => b => ...`);
  - a function expression in an initializer is followed by something other than `.bind(...)`, a call
    or a type assertion (`const f = function () {}.foo`; hits in that function);
  - TS/JS: `name(...)` is followed by `{` on the next line, or `name` is `if`, `for`, `while`,
    `switch`, `with` or `function`, inside braces that may be a block or an object literal (such as
    `key: { ... }`; hits in that possible method);
  - Flow: a `match (x) { ... }` expression at the start of braces, such as a JSX `{ ... }` (hits in it);
  - Flow: a type `interface extends A { ... }` without a name (hits in it);
  - TS: `return (a): T => class { ... }` at the start of a block, or a method named `return`, `throw`,
    `yield`, `new`, `delete` and the like in braces that are not certainly an object literal (hits in it);
  - TS/JS: a `<` after a name may be a comparison or start type arguments, and the end of the
    expression depends on it (`(i) => i<n` with a matching `>` in a later statement);
  - TS: an arrow function's return type ends in parentheses, as in `(x): (A | B) => ...` or
    `(x): keyof (A | B) => ...`, which also reads as a function type (hits in that declaration or
    field);
  - TS/JS: `a ? (b) : c => d`, where `(b) : c =>` may be an arrow function with a return type;
  - TS/JS: `name ? (x) : y` or `name?(x): y` at the start of a line in braces that are not certainly
    an object type (that `name`);
  - TS: a decorator is more than `@a.b<T>(...)` on one line, such as `@a().b(c)` or `@a` with its
    arguments on the next line (hits in the rest of the parameter list or class);
  - the hit is in the fields of a Rust tuple struct, or in a Go type definition other than a struct
    or interface (`type F func(...)`, `type M map[string]struct{...}`);
  - the hit is a method name of a Go interface without a name (`x.(interface{ Unwrap() T })`);
  - a definition header runs into the next definition (malformed source);
  - the hit is on the line of a definition without a body, outside any function: type aliases,
    `const X = 1`, overloads, abstract, trait and interface methods, Rust tuple structs (Python
    module variables are the exception: other names on their line are `(top level)`);
  - the hit is in a Rust item whose name a macro makes up (`fn $name`, `fn [<get_ x>]`);
  - occurrences of the name on one line have different enclosing definitions;
  - the file can no longer be read.
  A TS/JS declaration that is not understood is unknown up to the next `;`, the end of the brackets
  around it, or a line that certainly starts something else.
- `(definition)` means that the hit is itself the name being defined there. This includes function-local
  Go `var` and `const`, which `bci find` does not list; for JS `const`/`let`/`var` it is the name of a
  function or class, or of an unindented, exported or module-level variable.
- Anonymous functions have no name of their own: a hit in a callback, a Rust closure, a Go func
  literal, `x.y = function () {}`, `{ key: () => {} }` or `const f = wrap(() => {})` gets the
  enclosing named function, or `(top level)` when there is none. The same holds for methods with
  computed or quoted names, which get the class. `const f = function () {}.bind(this)` is `f`, but a
  function called on the spot (`const total = function () {}()`) is anonymous.
- Methods of a class without a name (`new (class { m() {} })`, `static User = class { m() {} }`) are
  printed as `m`; other code in such a class gets the definition around it. A class assigned to a
  variable has the variable's name, also in `const C = class {} as T`; in parentheses
  (`const C = (class {})`) it gives `?`.
- `declare global { ... }` is not a definition: code directly in it is `(top level)`.
- Rust raw identifiers are printed without `r#`.
- The source line is cut to 160 characters around the hit; `…` marks where text was left out.
- Files are read after the index lock is released, as they are at that moment.
- A Rust `impl` block is not a definition: its methods are printed without the type name, and code in
  it outside a method is `(top level)`. Go methods are printed without the receiver type, and Blood
  `Type.method` as `method`.
- Blood `test` blocks have no name; hits in them are `(top level)`.

## Index file guarantees and limits

- Damage detection uses 32-bit word-wise FNV checksums over the header, directory,
  paths, every segment and every name-table block. They catch torn writes and
  accidental corruption (every single-byte change is detected, tested), not a
  deliberate attacker. A damaged index is refused (exit 1) or rebuilt, never
  answered from.
- Index files are written atomically (temp file + rename) but are not fsynced.
  After a power loss a half-written file fails its checksum and is rebuilt.
- Readers take a shared lock while they map the base and read the deltas, and
  writers hold the exclusive lock, so a query sees one consistent snapshot. Queries
  therefore need a writable `.bci/` (the lock file lives there).
- Query-time freshness checks only files that the index says contain the name. A file
  edited to *introduce* a name is not found until `bci index` (or the watcher) runs.
  A file edited without changing size or mtime is not noticed. Deleting the newest
  delta file from `.bci/` by hand is not detected (the index looks like an older,
  consistent snapshot).
- `bci defs` dumps the indexed snapshot and does not stat-verify files.
- A single source file with more than 16,777,215 distinct names is not supported
  (the segment format stores a 24-bit name number).
- `bci index DIR FILE...` accepts only regular files below DIR; absolute paths,
  `..`, symlinks and files under skipped directories (`node_modules`, dot
  directories, ...) are ignored.
- Queries verify the header, directory, paths, the name-table blocks they read and the
  segments they return, not the whole file. Damage elsewhere in the base is found by
  `bci defs` or by `bci index --rebuild` (which discards the index and rebuilds it);
  a plain `bci index` does not re-verify an unchanged base, to keep updates fast.
- If a directory cannot be listed during a full walk, no file is treated as deleted in
  that run (nothing is tombstoned); deletions are picked up by the next complete walk.
- Build ids (epochs) are 32-bit; a stale delta from an older build attaches to a rebuilt
  base only if it survives deletion and the ids collide (about 1 in 4 billion).
- Files and directories whose names are not valid UTF-8 are invisible to the walker
  (the standard library's directory listing omits them without an error), so they are
  never indexed and "index matches the tree" does not cover them.
- Races against a hostile local writer are out of scope: a file swapped for another of the
  same length and restored inside the few microseconds between reading it and re-checking
  its metadata, or `.bci` replaced by a symlink after it was validated, can still fool
  `bci index`. Ordinary concurrent edits are handled (tested). Do not run `bci` as a
  privileged user on a directory that untrusted users can write to.
