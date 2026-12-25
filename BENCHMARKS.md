# Benchmarks

Everything here was measured on one machine. Receipts and harnesses are in `bench/`. Part A reports medians with the
spread (min-max) over repeated rounds; the frozen bci rows were measured in a later bci-only session, separate from the
rival rows. Nothing is quoted from a vendor.

## Setup

- **Machine:** Linux x86-64 (7.0 kernel), AMD Ryzen AI Max+ 395, 32 threads, 125 GB RAM, shared with other jobs.
- **Isolation:** heavy index and update commands ran in their own `systemd-run --user --scope -p MemoryMax=12G`; the
  harness took a shared lock per tool-round and waited for a health gate first (at least 15 GB available, memory pressure
  about 0, little swap traffic). A tool-round was dropped from the tables if a full-index or update command in it moved
  more than 2,000 swap pages, logged an OOM event, or failed. Query timings and the idle-server and MCP measurements ran
  outside that scope. Tool order rotated every round in the rival runs.
- **Tools:** bci `41b0ad6` (Blood 0.0.22), codegraph 1.6.7, codebase-memory-mcp ("cbm") 0.13.0, from release archives, run with
  a throwaway `HOME`, telemetry off, `auto_watch` and the UI off. Archive checksums were checked at download; that check
  is not kept as a receipt.
- **Repos:** django (2,987 files indexed by bci, mostly Python), vscode (mostly TS/JS), caddy (Go). Edit = append one comment
  line to one file.
- **Harness:** `bench/rivals.py` (speed, memory, size, idle server), `bench/combine_rivals.py` (tables),
  `bench/recall_rivals.py` (definition recall), `bench/scrub_json.py`, `bench/eval/` (agent evaluation).
- **Receipts:**
  - `bench/receipts-rivals.json`: the FIRST part A run, marked INVALID. It overlapped a machine-wide out-of-memory
    period, so its failures say nothing about any tool. Kept only to show what was discarded.
  - `bench/receipts-partA/`: the healthy-machine runs, scrubbed of local paths. `rivals-rerun.json` (5 rounds, all three
    tools; memory is the sampled sum over the process tree) and `rivals-repeat.json` (a partial repeat of rounds that had
    swap traffic) feed the rival rows; `bci-frozen.json` is the later bci-only run with the frozen build, where memory is the
    larger of the sampled tree and the kernel's `ru_maxrss`. `mcp-caddy-test.json` is a one-round, caddy-only run with the
    same harness (earlier bci build) that holds the rival per-call MCP timings. Run `python3 bench/combine_rivals.py FILE...`
    separately on `bci-frozen.json` (bci rows) and on `rivals-rerun.json rivals-repeat.json` (rival rows); mixing them pools
    two bci builds.
  - `bench/eval/receipts-stage1/`: all 216 agent runs (scrubbed) and the scoring output.
  - Not committed: the pilot runs, the no-tools screening runs, and the output of the recall comparison.

## Part A: weight and speed

What the tools do differently matters for reading these numbers. **codegraph and cbm resolve call edges** (callers,
callees, paths) across many languages. **bci matches names only**: `refs` is a lexical identifier match with an
enclosing-definition label, no type or scope resolution. cbm also indexes docs and other non-code files. The `refs` and
`callers` counts are therefore not comparable.

Memory is measured differently for bci (kernel peak, frozen run) and the rivals (sampled sum over the process tree), so
cross-tool memory figures are approximate. "MB" and "GB" in this file mean MiB and GiB (1,048,576-based), as the harness
reports them.

| | tool | full index | CPU s | peak RSS | index size | update after a 1-line edit | find (one-off command) |
|---|---|---|---|---|---|---|---|
| django | bci | 0.22 s (0.21-0.47) | 0.20 | 17 MB | 6.5 MB | 0.04 s walk / 0.03 s told-path | 1.1 ms |
| django | codegraph | 11.1 s (10.2-15.5) | 45.9 | 2.3 GB | 177 MB | 3.9 s (`sync`) | 78 ms |
| django | cbm | 6.2 s (4.5-7.3) | 44.2 | 1.1 GB | 288 MB | 4.7 s (re-index) | 1.7 s |
| vscode | bci | 2.6 s (2.55-2.96) | 2.6 | 216 MB | 80 MB | 0.10 s walk / 0.05 s told-path | 2.4 ms |
| vscode | codegraph | 188 s (186-193) | 745 | 9.5 GB | 2.6 GB | 43 s | 142 ms |
| vscode | cbm | 72 s (66-77) | 628 | 5.5 GB | 2.1 GB | 184 s | 1.7 s |
| caddy | bci | 0.07 s | 0.05 | 5.5 MB | 1.4 MB | 0.03 s | 1.5 ms |
| caddy | codegraph | 2.2 s | 6.8 | 582 MB | 37 MB | 0.9 s | 69 ms |
| caddy | cbm | 1.5 s | 8.3 | 552 MB | 45 MB | 1.5 s | 1.7 s |

- In the interleaved rival run, with the earlier bci build, bci's vscode index took 4.0 s (2.15-6.65), against 2.6 s for
  the frozen bci-only run. Treat the gap between those two as run-to-run and build difference, not as a tool property.
- codegraph and cbm both indexed vscode in every retained round (5 each; each rival had 7 recorded rounds across the two
  files and 2 were dropped for swap traffic). The failures in the invalid first run were not evidence about the tools.
- Resident server memory when idle (after one query): codegraph about 73 MB, cbm about 18 MB, bci about 13 MB, about 102 MB peak during a vscode call (the eval's
  Python MCP wrapper, which starts one `bci` process per call; bci has no server of its own).
- Per call through a running MCP server: the bci wrapper took about 3 ms on caddy, 19 ms on django and 79 ms on vscode (it
  runs with `--fresh`). Rivals were timed on caddy only, in one round: codegraph 21 ms and cbm 13 ms. Those calls return
  different amounts of information (codegraph_explore returns source and call paths; bci's returns a definition line).
  The "find" column compares one-off commands; cbm's CLI starts a daemon for each call.
- Install size: bci binary 0.55 MiB (577,016 bytes, the frozen release build); codegraph 296 MiB unpacked; cbm 337 MiB unpacked.
- Definition recall against Python's `ast` on django (functions and classes): `bench/recall_rivals.py` matches name and file
  within 8 lines. A run I did reported bci 100/100 recall and precision, codegraph 100/100 and cbm 99.8/99.6, but the output was not
  kept, so treat those as unverified. Only Python was compared for the rivals. bci-only recall against compilers and ctags
  is in `bench/recall-early.md` (about 90-100% recall for most languages and kinds; about 20% for functions in django's plain
  JS; precision for some constants is lower, down to 55% for Go).

Not measured: Rust and Go recall for the rivals, the Linux kernel, macOS timings.

## Part B: agent evaluation, stage 1

**Result: no-go for bci under the rule fixed beforehand. It did not beat built-in tools on either model.** Stage 2 (more
runs, bug-fix tasks) was skipped by that rule (`bench/eval/STAGE1.md`).

Setup: 9 navigation tasks on django and vscode with checkable answers (refs, callers, call path, locate), written before the
stage-1 runs and kept only if the model could not answer them with no tools (six of the nine are replacements written after
that screen; the screening runs are not committed). All arms got the same questions and base tools; the index arms also got
their MCP tools and their own recommended system instruction (the bci one was written by this project). Headless Claude Code with a separate
config directory, setting sources disabled and tools restricted; the same plugins were still loaded in every arm (checked in the one third of runs whose plugin list was recorded). 3 runs per task and
arm, Haiku 5.5 and Sonnet 5.6, answers graded blind. Total tokens = fresh input + cache write + cache read + output, over the
whole run; the agent could always fall back to built-in tools.

| model | arm | correct | median total tokens/run | of which cache reads | median turns |
|---|---|---|---|---|---|
| Haiku 5.5 | built-in | 27/27 | 42.1k | 18.8k | 4 |
| Haiku 5.5 | bci | 26/27 | 24.2k | 19.7k | 4 |
| Haiku 5.5 | codegraph | 27/27 | 38.2k | 23.4k | 3 |
| Haiku 5.5 | cbm | 27/27 | 70.6k | 60.5k | 5 |
| Sonnet 5.6 | built-in | 27/27 | 18.5k | 12.6k | 2 |
| Sonnet 5.6 | bci | 27/27 | 17.1k | 12.7k | 3 |
| Sonnet 5.6 | codegraph | 26/27 | 32.2k | 18.4k | 3 |
| Sonnet 5.6 | cbm | 27/27 | 49.8k | 43.8k | 4 |

The rule used, per model, the median over the 9 tasks of the per-task token ratio against the built-in arm (each per-task value is the
median of 3 runs). bci needed 0.90 or lower, a lead on at least 6 of 9 tasks, and at least as many correct runs.

| model | bci / built-in (median of 9 task ratios) | tasks where bci is lower | correct | verdict |
|---|---|---|---|---|
| Haiku 5.5 | 1.045 | 4 of 9 | 26/27 vs 27/27 | no-go |
| Sonnet 5.6 | 1.172 | 3 of 9 | 27/27 vs 27/27 | no-go |

Index use by agents (runs that called at least one index tool, Haiku / Sonnet): bci 20/27 and 24/27, codegraph 14/27 and
8/27, cbm 19/27 and 21/27. The ratios measure offering a tool, not forcing its use.

Reading it fairly, in both directions:

- bci did not meet the pre-registered per-task criterion. Summed over all runs it used 6% (Haiku) and 12% (Sonnet) fewer
  tokens than built-in tools. The verdict rule used the per-task median, so the sum does not change it.
- The lowest ratios came from two caller tasks (on Sonnet `vscode-3-callers` saved more tokens in total), `vscode-5-callers` (ratio 0.38 on Haiku, 0.25 on Sonnet) and
  `django-6-callers` (0.51, 0.73), partly offset by losses elsewhere (mainly `vscode-2-refs`, 1.67 and 1.66). On the third
  caller task, `vscode-3-callers`, the ratios were 1.23 and 0.76. There `--context` labels each hit with its enclosing
  function, which can save follow-up reads; it prints `?` where it is unsure.
- On refs and locate questions bci used more tokens in 9 of 10 task-model pairs (1.05 to 1.67) and fewer in one
  (`vscode-5-refs` on Haiku, 0.70). On the call-path question it was better on Haiku (0.75) and worse on Sonnet (1.91).
  Some named-symbol tasks were answerable with one grep, others took several built-in calls.
- Neither rival beat built-in tools on the median ratio (codegraph 1.32 on both models, cbm 2.17 and 2.31) on these tasks.
- Eight of the 9 tasks name a starting symbol; one (`vscode-6-locate`) describes the function by behaviour. That is too
  little to judge finding code from a description. With 3 runs per task, two models and one repo pair, this does not show
  that indexes are useless. It shows that on these questions bci did not meet the pre-registered per-task token criterion against Grep and Read, although
its total token use was lower.
- bci's one wrong run (`vscode-3-callers` on Haiku, F1 0.857) listed 3 of the 4 true callers and missed
  `notebookCellListView.ts::indexAt`. In its answer the bci run attributed `notebookCellListView` to the other class
  (`PrefixSumComputer`). codegraph's one wrong run (Sonnet) missed the same caller; it used only Grep and said
  `viewModelLines.ts` was the class's only non-test user.
- Cost in the receipts is the CLI's `total_cost_usd`, not recomputed from price lists. bci's median cost ratio was 0.73 on
  Haiku and 1.15 on Sonnet; this does not change the verdict.
- The requested model name is stored per run, but the responding model (`modelUsage`) is not, which departs from
  `STAGE1.md`. A live call before the run returned `claude-haiku-5-5` and `claude-sonnet-5-6` as themselves.
- bci's output change (`--context`, commit `41b0ad6`) was made after the tasks were written and was motivated by the
  pilot's caller tasks. It was checked once on the pilot and then frozen (see `bench/eval/STAGE1.md`).
- Pilot (earlier, 40 runs, Haiku, 5 other tasks; receipts not committed): all arms 100% correct; median total tokens per run
  built-in 27.9k, bci 34.7k, codegraph 20.4k, cbm 41.0k. In the pilot codegraph used the fewest tokens and bci more than
  built-in. The pilot informed the run counts and motivated `--context`.

## Reproduce

```
bash tests/crash.sh BCI_BINARY                  # crash-safety tests
python3 bench/rivals.py --help                  # speed, memory, size, idle server
python3 bench/eval/run_eval.py --help           # agent evaluation (setup / run)
python3 bench/eval/stage1_score.py OUT TASKS    # apply the STAGE1.md rule to an evaluation output directory
                                                # (runs.jsonl, graded.jsonl, arm_map.json); the published JSONL files hold the
                                                # merged records of those, and score-*.md the printed result
```
