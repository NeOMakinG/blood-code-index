## per arm (all 9 tasks)
| arm | correct | median total tokens/run | median cache-read | median fresh in+cache-write+out | median turns | median cost $ | median wall s | tool-arm adoption |
|---|---|---|---|---|---|---|---|---|
| builtin | 27/27 | 18498 | 12649 | 7465 | 2.0 | 0.024 | 7 | 3.3 grep/read calls/run |
| bci | 27/27 | 17083 | 12668 | 4167 | 3.0 | 0.017 | 6 | 24/27 runs used it, 1.6 idx calls/run, 1.0 fallback calls/run |
| codegraph | 26/27 | 32203 | 18434 | 8570 | 3.0 | 0.031 | 7 | 8/27 runs used it, 0.3 idx calls/run, 2.5 fallback calls/run |
| cbm | 27/27 | 49808 | 43838 | 5972 | 4.0 | 0.027 | 8 | 21/27 runs used it, 1.1 idx calls/run, 2.3 fallback calls/run |

## per task: median total tokens (3 runs), ratio to builtin, correct runs
| task | builtin | bci | bci/builtin | codegraph | cg/builtin | cbm | cbm/builtin | correct b/bci/cg/cbm |
|---|---|---|---|---|---|---|---|---|
| django-2-refs | 12797 | 15847 | 1.24 | 17311 | 1.35 | 31063 | 2.43 | 3/3/3/3 |
| django-5-refs | 13271 | 15549 | 1.17 | 17851 | 1.35 | 31587 | 2.38 | 3/3/3/3 |
| django-6-callers | 35296 | 25818 | 0.73 | 33496 | 0.95 | 89688 | 2.54 | 3/3/3/3 |
| vscode-2-refs | 36208 | 60163 | 1.66 | 42683 | 1.18 | 60547 | 1.67 | 3/3/3/3 |
| vscode-3-callers | 63761 | 48617 | 0.76 | 79742 | 1.25 | 108681 | 1.70 | 3/3/2/3 |
| vscode-5-callers | 58880 | 14915 | 0.25 | 84820 | 1.44 | 49808 | 0.85 | 3/3/3/3 |
| vscode-5-refs | 14265 | 17083 | 1.20 | 18824 | 1.32 | 32900 | 2.31 | 3/3/3/3 |
| vscode-6-callpath | 18498 | 35337 | 1.91 | 50079 | 2.71 | 50300 | 2.72 | 3/3/3/3 |
| vscode-6-locate | 13996 | 14892 | 1.06 | 17176 | 1.23 | 31566 | 2.26 | 3/3/3/3 |

## verdict inputs vs builtin
bci: median token ratio 1.172, ahead on 3/9 tasks; median cost ratio 1.150 (ahead on 3/9); correct 27/27 vs builtin 27/27
codegraph: median token ratio 1.320, ahead on 1/9 tasks; median cost ratio 1.401 (ahead on 1/9); correct 26/27 vs builtin 27/27
cbm: median token ratio 2.306, ahead on 1/9 tasks; median cost ratio 1.126 (ahead on 1/9); correct 27/27 vs builtin 27/27

bci vs builtin on this model: NO-GO
