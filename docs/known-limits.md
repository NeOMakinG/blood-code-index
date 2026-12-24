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
