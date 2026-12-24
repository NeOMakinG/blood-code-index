# Memorisation check (no tools at all)

Model: claude-haiku-5-5, headless, empty config dir, `--tools ""`, 2 runs per task (3 for replacements).
A task the model answers correctly without seeing the repository is useless for comparing tools and was dropped.

v1 tasks answered correctly with no tools: zod-1-locate (2/2), flask-1-locate (2/2), flask-4-callpath (2/2),
tokio-4-callpath (2/2), cli-4-callpath (1/2). Replacements written by a separate agent: flask-6-callpath (3/3) and
zod-5-locate (3/3) were still guessable and dropped; flask-5-locate, tokio-5-callpath, cli-5-callpath (0/3) kept.
Final set: tasks_v2.json (14 tasks). All other tasks scored 0/2 with no tools.
