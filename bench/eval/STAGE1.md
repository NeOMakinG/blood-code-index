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

Limit of this task set: all 9 tasks give the agent the symbol's name, so they say nothing about finding code from a
description.
