# ADR 0002: Corrected competitor table and value gate

Status: accepted (2026-12-24). Supersedes the incumbent table and gap statement of ADR 0001.

## Correction
ADR 0001 claimed there was no "tiny, zero-setup, always-fresh binary" for agent code
navigation. That is wrong. Closer competitors already exist and are popular.

## Competitors (GitHub, 2026-12-24; star counts from `gh repo view`)
| Tool | Stars | Language | Notes |
|---|---|---|---|
| colbymchenry/codegraph | 81k | TypeScript + native kernel | auto-sync, call graph, MCP; release archive about 65 MB (Linux x64) |
| DeusData/codebase-memory-mcp | 50k | C | background watcher, many MCP tools; release archive about 51 MB (Linux x64) |
| zilliztech/claude-context | 12.8k | TypeScript | embeddings (needs a vector store) |
| CodeGraphContext | 4.5k | Python | graph database |
| zzet/gortex | 3.0k | Go | code graph, MCP |
| johnhuang316/code-index-mcp | 1.0k | Python | MCP index |
| bartolli/codanna | 0.8k | Rust | code intelligence |
| ripgrep, ctags, ast-grep, aider repo map, Serena | see ADR 0001 | | text, tags, structural search, ranked map, LSP |

Vendor claims (token and tool-call savings, kernel index times) are theirs. This project
measures instead of quoting them: see `BENCHMARKS.md` once published.

## What bci does and does not do
bci matches names: definitions and lexical references from a lexer, no scope or type
resolution, no call graph. codegraph and codebase-memory-mcp resolve call edges. Any
comparison must say so.

## Value gate (set by the project owner; not to be moved)
Work on the watch/server path, MCP and repo map stops until both parts are measured.
- A. Weight and speed against codegraph and codebase-memory-mcp on vscode, django and one
  Rust or Go repo: full index, update after a one-line edit, find definition, find references,
  peak and idle memory, index size, install size. Interleaved, repeated, medians and spread.
- B. Agent evaluation with the same model and prompts: built-in tools only, bci, codegraph,
  codebase-memory-mcp. Questions with checkable answers written before any run, including call-path
  questions where bci is expected to lose. Pilot of 5 tasks x 2 runs per arm, then at least
  12 tasks x 3 runs. Correctness graded without knowing the arm. Report correctness, tokens, turns,
  time and cost.
- Continue only if bci beats built-in tools on tokens or turns with no loss of correctness, AND
  is no worse than the better rival on correctness while within about 10% of its tokens, or is at
  least 5x lighter in memory and install size at equal correctness. Otherwise stop and report.
  Borderline results are reported as they are.

## Safety rules for running competitors
Release archives with checksums verified; a throwaway HOME; telemetry off; public repos only;
their installers and agent-config writers are never run; daemons started by the benchmark are
stopped by PID.
