# ADR 0001: Scope and differentiation

Status: superseded by [ADR 0002](0002-competitors-and-value-gate.md) (2026-12-24). The incumbent
table and the "gap" statement below missed the closest competitors and are wrong as written.

## Problem
Coding agents burn turns and tokens locating code. Existing answers are either
plain text search (ripgrep), definition-only tag files (universal-ctags), Python
stacks (aider repo map), or per-language LSP servers (Serena).

## Incumbent snapshot (GitHub, 2026-12-24)
| Tool | Stars | Notes |
|---|---|---|
| ripgrep | 71k | text only, no symbols |
| aider | 51k | repo map = Python + tree-sitter, last push 2026-05 |
| Continue | 37k | embedding index, editor-bound |
| Serena | 33k | LSP-backed MCP, needs a language server per language |
| tree-sitter | 28k | parser runtime |
| ast-grep | 17k | structural search/rewrite, no persistent index or ranking |
| universal-ctags | 7k | fast definitions, no references, no ranking |
| zoekt | 2.2k | trigram text index, server-oriented |
| ck | 1.8k | semantic grep (Rust) |
| probe | 0.8k | agent-oriented search (Rust) |
| RepoMapper | 0.2k | standalone aider-map clone (Python) |
| stack-graphs | 0.9k | archived 2025-09 |

Demand signal: Serena and aider show agents want symbol-level navigation.
Gap: no tiny, zero-setup, always-fresh binary that combines definitions,
references, a token-budgeted ranked map, a file watcher and an MCP server.

## Decision
Build `bci` in Blood (pinned v0.0.22): a single native binary, CLI + C ABI + MCP (stdio).

## Scope (v0.1)
- Symbol extraction (definitions, references, imports) for TS/JS, Python, Rust, Go, Blood.
- Incremental index updated by `pkg/watch`; persisted on disk.
- Fuzzy and regex symbol search, "defined where / used where".
- PageRank-style repo map fitted to a token budget.
- CLI: `bci index|find|refs|map --tokens N`; C ABI; MCP server.

## Extraction strategy and known risk
Blood v0.0.22 `pkg/tree_sitter` is a runtime only: it needs pre-built `.bstb`
tables (none ship), and bundles an external scanner for JavaScript only.
Python and Rust grammars need ported scanners. Plan: start with a lexer-based
extractor (`pkg/syntax`-style, ctags-like rules) to reach a first working slice,
then add tree-sitter tables per language where they measurably improve recall.

## Non-goals
Semantic/embedding search, type-aware resolution (no LSP replacement),
refactoring, Windows support, a package-registry release.

## Benchmarks that must prove value
Repos: Blood, facebook/react, a Rust or Go repo, Linux kernel if feasible.
Metrics: full index time, 1-line-edit update latency, find/refs latency, peak RSS,
index size, definition/reference recall vs ctags/LSP ground truth.
Compared against: universal-ctags, ripgrep, ast-grep, aider repo map.
Expected wins: startup and index time vs aider (Python); incremental latency and
refs/map capability vs ctags and ripgrep; zero-setup vs LSP. Early gate: if no
axis shows a measurable win on the first slice, stop and report.
