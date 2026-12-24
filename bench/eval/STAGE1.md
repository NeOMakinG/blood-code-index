# Stage 1 (fixed before any run)

Tasks: `tasks_stage1.json` (9 navigation tasks on django and vscode; ground truth inside). Source files:
`tasks_large.json` (kept 3 of 8) and `tasks_large_repl.json` (6 replacements).
Memorisation check (no tools, 3 runs, Haiku 5.5 and Sonnet 5.6): the five dropped tasks
(django-1-locate, django-3-callers, django-4-callpath, vscode-1-locate, vscode-4-callpath) were answered
correctly with no repo access (3/3 runs on Sonnet 5.6; Haiku 3/3 only on vscode-1-locate). All 9 final tasks scored 0/3 on both models.

Arms: built-in tools, bci, codegraph, cbm. Models: claude-haiku-5-5 and claude-sonnet-5-6. 3 runs per task and arm.
Grading: blind, `grade.py` (sets: F1 = 1.0 when truth has <= 6 entries, F1 >= 0.9 otherwise).
Reporting: input, cache-read, cache-write and output tokens separately; turns; wall time; cost; adoption counts.

Stop rule (decided now, not moved later): if bci does not use fewer total tokens than the built-in arm, at equal or better
correctness, on EITHER model, stage 1 is a no-go: report it and skip stage 2 (more runs and the bug-fix tasks in
`tasks_bugfix.json`, reported separately). No tuning of bci output after stage 1 starts.
