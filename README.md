# blood-code-index (`bci`)

A small, fast code index written in Blood: where is a symbol defined, and where is it used, for TS/JS, Python, Rust, Go
and Blood. One 0.55 MiB binary, no daemon, no grammar files.

## Status: development stopped after the agent evaluation

**bci is fast and light, but it did not meet the pre-registered threshold for saving a coding agent tokens against plain
Grep and Read.** We measured it against two similar tools (codegraph, codebase-memory-mcp) and against built-in tools on 9
questions in django and vscode, with Haiku 5.5 and Sonnet 5.6. The rule fixed beforehand required a clear lead on both
models: bci's median per-task token ratio against built-in tools was 1.05 (Haiku) and 1.17 (Sonnet), and one Haiku run was
wrong, so it is a no-go and we stopped. Summed over all runs bci did use 6% (Haiku) and 12% (Sonnet) fewer tokens than
built-in tools. No native server, MCP interface, C ABI, repo map or watch mode was built; the evaluation used a thin Python MCP
wrapper around the CLI. Details and caveats: [BENCHMARKS.md](BENCHMARKS.md).

What the numbers say, without stretching them: on two of the three caller questions bci used 25% to 73% of the tokens
of built-in tools, and on the third 1.23x (Haiku) and 0.76x (Sonnet); on lookup and reference questions it used more
in 9 of 10 task-model pairs. Eight of the nine tasks named the symbol and each ran 3 times, so this is not a verdict on code
indexes in general.

## What works (developed and tested on Linux x86-64; CI also targets macOS arm64)

| command | does |
|---|---|
| `bci index [DIR] [FILE...] [--rebuild]` | build or update the index in `DIR/.bci` (a base plus small delta files) |
| `bci find NAME [DIR] [--fresh]` | where NAME is defined (`path:line: kind name`) |
| `bci refs NAME [DIR] [--fresh]` | lexical identifier matches of NAME outside comments and strings (one-character names are not recorded) |
| `bci refs NAME [DIR] --context [--limit N]` | the same with the enclosing definition and the source line; 200 hits by default, then an explicit "N more" line; `?` where the enclosing name cannot be determined reliably |
| `bci defs [DIR]` | dump every definition as TSV (verifies the whole index) |
| `bci selfcheck DIR` | report files where the scanner lost its place |

`--fresh` walk-updates the index before answering. Without it, queries re-check only the files they return, and an empty
answer says whether the index looks stale.

Measured medians (BENCHMARKS.md): django indexes in about 0.2 s with 17 MB of memory; vscode in 2.6 s with 216 MB and an
80 MB index; a one-line edit updates in about 25 ms to 100 ms; `find` without `--fresh` takes 1 to 3 ms. The index is
segment-and-delta based and uses checksums to detect truncation and accidental damage (`tests/crash.sh`); see
`docs/known-limits.md` for what it does not cover.

## Quick start

You need [Blood](https://github.com/anomalyco/blood) 0.0.22 and a C compiler (clang).

```
export PATH=$HOME/.blood/bin:$PATH BLOOD_CC=/usr/bin/clang   # adjust to your install
blood build --release -o bci
./bci index path/to/repo
./bci find Foo path/to/repo
./bci refs Foo path/to/repo --context
```

## Tests

```
blood test                  # 115 unit tests
bash tests/crash.sh ./bci   # truncation, zero-filled tails, damaged segments, concurrent writers
bash tests/context.sh ./bci # end-to-end --context and --limit
```

CI (GitHub Actions) is configured to run these on Linux x86-64 and macOS arm64. The Linux job is green. The macOS job
failed on two commits in `tests/context.sh` (a bash 3.2 parsing problem in the test script, not in bci); the fix is pushed
and its macOS run was still queued when this was written, so macOS CI is NOT shown green. The three commands above passed
on a separate macOS arm64 machine, but no log of that is committed. The repository also holds parser-comparison and fuzzing
harnesses for the `--context` scanner (`bench/ctx_check.py`, `bench/ts_check.py`, `bench/fuzz_context.py`). Known limits are
in [docs/known-limits.md](docs/known-limits.md).

## Limits to know before using it

- Names only: no types, scopes or call graph. `refs` over-approximates for common names. Use codegraph or
  codebase-memory-mcp if you need resolved callers.
- A lexer, not a parser: early definition recall was about 90% to 100% for most languages and kinds, but about 20% for functions
  in django's plain JS (`bench/recall-early.md`; Blood was not measured there), and some syntax makes the scanner lose its place
  (`docs/known-limits.md`).
- No fsync, no file watching, no non-UTF-8 filenames; hostile local writers are out of scope.

## More

[BENCHMARKS.md](BENCHMARKS.md) (methodology, hardware, results), [docs/adr/](docs/adr/) (scope and the value gate),
`bench/eval/` (task set, ground truth, grader, receipts).
