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
