## per arm (all 9 tasks)
| arm | correct | median total tokens/run | median cache-read | median fresh in+cache-write+out | median turns | median cost $ | median wall s | tool-arm adoption |
|---|---|---|---|---|---|---|---|---|
| builtin | 27/27 | 42067 | 18825 | 12254 | 4.0 | 0.003 | 6 | 5.3 grep/read calls/run |
| bci | 26/27 | 24198 | 19696 | 4084 | 4.0 | 0.001 | 6 | 20/27 runs used it, 1.4 idx calls/run, 1.9 fallback calls/run |
| codegraph | 27/27 | 38170 | 23368 | 14463 | 3.0 | 0.002 | 6 | 14/27 runs used it, 0.6 idx calls/run, 3.2 fallback calls/run |
| cbm | 27/27 | 70590 | 60487 | 13452 | 5.0 | 0.004 | 9 | 19/27 runs used it, 2.2 idx calls/run, 3.6 fallback calls/run |

## per task: median total tokens (3 runs), ratio to builtin, correct runs
| task | builtin | bci | bci/builtin | codegraph | cg/builtin | cbm | cbm/builtin | correct b/bci/cg/cbm |
|---|---|---|---|---|---|---|---|---|
| django-2-refs | 13816 | 14787 | 1.07 | 18400 | 1.33 | 32084 | 2.32 | 3/3/3/3 |
| django-5-refs | 14291 | 16748 | 1.17 | 18872 | 1.32 | 33268 | 2.33 | 3/3/3/3 |
| django-6-callers | 49001 | 25103 | 0.51 | 73746 | 1.50 | 86962 | 1.77 | 3/3/3/3 |
| vscode-2-refs | 57609 | 96115 | 1.67 | 53281 | 0.92 | 118691 | 2.06 | 3/3/3/3 |
| vscode-3-callers | 68868 | 85032 | 1.23 | 119398 | 1.73 | 172539 | 2.51 | 3/2/3/3 |
| vscode-5-callers | 42067 | 16166 | 0.38 | 21479 | 0.51 | 70590 | 1.68 | 3/3/3/3 |
| vscode-5-refs | 24042 | 16886 | 0.70 | 19999 | 0.83 | 52150 | 2.17 | 3/3/3/3 |
| vscode-6-callpath | 69964 | 52282 | 0.75 | 58887 | 0.84 | 109274 | 1.56 | 3/3/3/3 |
| vscode-6-locate | 22378 | 23395 | 1.05 | 38170 | 1.71 | 48983 | 2.19 | 3/3/3/3 |

## verdict inputs vs builtin
bci: median token ratio 1.045, ahead on 4/9 tasks; median cost ratio 0.734 (ahead on 5/9); correct 26/27 vs builtin 27/27
codegraph: median token ratio 1.321, ahead on 4/9 tasks; median cost ratio 1.297 (ahead on 3/9); correct 27/27 vs builtin 27/27
cbm: median token ratio 2.169, ahead on 0/9 tasks; median cost ratio 1.281 (ahead on 2/9); correct 27/27 vs builtin 27/27

bci vs builtin on this model: NO-GO (correctness 26 < builtin 27)
