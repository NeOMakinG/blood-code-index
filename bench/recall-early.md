# Definition recall/precision (generated)

## vs TypeScript compiler API (ts/js)
| vscode/src | kind | truth n | recall | bci n | precision |
|---|---|---|---|---|---|
| ts/js | func | 182817 | 97.9% | 179027 | 99.9% |
| ts/js | type | 39387 | 97.9% | 38562 | 100.0% |
| ts/js | const | 19002 | 93.8% | 17869 | 100.0% |

| react/packages | kind | truth n | recall | bci n | precision |
|---|---|---|---|---|---|
| ts/js | func | 17648 | 98.4% | 17812 | 97.5% |
| ts/js | type | 2805 | 94.0% | 2664 | 98.9% |
| ts/js | const | 6924 | 96.4% | 6722 | 99.4% |

## vs universal-ctags 2026.12.23 (rust/go/python, buckets func/type/const; method merged into func; locals excluded from truth)

## cargo
| lang | kind | ctags n | recall | bci n | precision |
|---|---|---|---|---|---|
| rs | const | 326 | 90% | 421 | 70% |
| rs | func | 10340 | 90% | 9660 | 96% |
| rs | type | 2106 | 99% | 2109 | 99% |

## caddy
| lang | kind | ctags n | recall | bci n | precision |
|---|---|---|---|---|---|
| go | const | 198 | 98% | 352 | 55% |
| go | func | 4073 | 98% | 3992 | 100% |
| go | type | 673 | 97% | 691 | 94% |

## django
| lang | kind | ctags n | recall | bci n | precision |
|---|---|---|---|---|---|
| js | func | 343 | 20% | 71 | 100% |
| py | const | 2870 | 100% | 3429 | 84% |
| py | func | 33141 | 100% | 33141 | 100% |
| py | type | 11171 | 100% | 11160 | 100% |
