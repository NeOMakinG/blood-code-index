# Stage 1 (fixed before any run)

Tasks: `tasks_stage1.json` (9 navigation tasks on django and vscode; ground truth inside). Source files:
`tasks_large.json` (kept 3 of 8) and `tasks_large_repl.json` (6 replacements).
Memorisation check (no tools, 3 runs, Haiku 5.5 and Sonnet 5.6): the five dropped tasks
(django-1-locate, django-3-callers, django-4-callpath, vscode-1-locate, vscode-4-callpath) were answered
correctly with no repo access (3/3 runs on Sonnet 5.6; Haiku 3/3 only on vscode-1-locate). All 9 final tasks scored 0/3 on both models.

Arms: built-in tools, bci, codegraph, cbm. Models: claude-haiku-5-5 and claude-sonnet-5-6. 3 runs per task and arm.
Grading: blind, `grade.py` (sets: F1 = 1.0 when truth has <= 6 entries, F1 >= 0.9 otherwise).
Reporting: input, cache-read, cache-write and output tokens separately; turns; wall time; cost; adoption counts.

## Stop rule (decided now, not moved later)

Definitions:
- **Total tokens** = input + cache-write + cache-read + output, summed over the whole run including any subagent.
  Cache reads are also reported separately. **Cost** in dollars at list prices is reported next to it.
- **Run counts even when it fails**: failed, timed-out and wrong runs keep their tokens in the count.
- **Comparison**: per task, the median over the 3 runs of each arm; the bci / built-in ratio per task; then the median of
  those 9 ratios, per model.
- **Correctness**: bci's number of correct runs (out of 27 per model) is >= the built-in arm's, per model.
- **Model identity**: the `modelUsage` key of the actual response is recorded for every run. Checked on 2026-12-24 with
  a live call: `claude-haiku-5-5` answered as `claude-haiku-5-5`, `claude-sonnet-5-6` as `claude-sonnet-5-6` (no remapping).

bci beats built-in tools on a model only if ALL hold: median ratio <= 0.90, bci ahead (lower total tokens) on at least 6 of
9 tasks, and correctness as above. A median ratio between 0.90 and 1.00 is a tie, which is a no-go.

**Go for stage 2 requires bci to beat built-in tools on BOTH models.** A win on one model only is a no-go. If total tokens
and dollar cost disagree on who wins, the result is "no clear win", which is a no-go. In a no-go, report it and skip stage 2
(more runs and the bug-fix tasks in `tasks_bugfix.json`, reported separately). No tuning of bci output after stage 1 starts.

Rivals: the ADR 0002 rule stays (bci no worse than the better rival on correctness while within about 10% of its tokens, or
at least 5x lighter in memory and install size at equal correctness). Beating built-in tools alone is not a go for the
product. If codegraph cannot index vscode on the healthy rerun, it is compared on the django tasks only and this is stated;
it is not scored as wrong on vscode.

Also reported next to the result: index build time and memory per tool (not part of the token count).

## bci build used (frozen)

Commit `41b0ad6` (`refs --context`, `--limit`). The bci arm uses `bench/eval/bci_mcp.py` at that commit: `find_references`
runs `bci refs NAME DIR --fresh --context` (200 hits by default, with an explicit "N more" line) and `find_definition` runs
`bci find`. No change to bci or its output after this commit until the stage-1 result is reported.

Disclosure: this output change was made AFTER the stage-1 tasks were written and pushed (b19ec06). It was motivated by two
pilot tasks (flask-3-callers and tokio-3-callers), where the agent had to read each hit to find the calling function.
Four task kinds (locate, refs, callers, callpath) are shared between the pilot and stage 1, so the change is not
independent of the stage-1 question type. It was checked once on the pilot tasks (the output names the truth callers
directly) and not tuned against any stage-1 symbol; stage-1 names were excluded from the validation samples.

Limit of this task set: 8 of the 9 tasks give the agent a symbol name; `vscode-6-locate` describes the function by its
behaviour. (An earlier version of this sentence said all 9 name the symbol, which was wrong.) The set says little about
finding code from a description.

Deviation recorded after the run: the harness stored the requested model name for every run but not the responding model
(`modelUsage`), which the rule above said it would record. A live call before the run showed both names answering as themselves.
