# Game of Life quantification

Both engines use the same workload executable, fixed variable order, one Boolean variable per field, one worker and a 2 GiB JVM heap cap. The adapter uses the same descending iteration over selected variables for both. NDD-Origin recursively follows each incoming path to a shared node. NDD caches each projected node during one field elimination. The diagnostic adds an identity map to that one Origin operation and loads the patched class ahead of the unchanged Origin classpath.

[Diagnostic patch](origin-exists-memo.patch) · [Diagnostic CSV](metrics.csv) · [First-run references](first-campaign-reference.csv) · [Class and executable hashes](diagnostic.json) · [Native rerun CSV](stock-ndd.csv) · [Native rerun configuration](rerun.json) · [Memoized rerun configuration](memoized-rerun.json) · [Main workload CSV](../../game-of-life/metrics.csv)

| Implementation | Grid | Status | Count | Runtime (s) | Quantification (s) | Wall time (s) | Peak RSS (KiB) | Outer nodes created | Log |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| NDD, first run | 4x4 | ok | 0 | 1.326 | 1.127 | 1.434 | 358752 | 1618095 | [stdout](first-campaign-logs/NDD/4ac106d869ee-1.out) |
| NDD-Origin, first run | 4x4 | ok | 0 | 454.1 | 439.1 | 454.2 | 931348 | 1618095 | [stdout](first-campaign-logs/NDD-Origin/4ac106d869ee-1.out) |
| NDD-Origin + memo, diagnostic | 4x4 | ok | 0 | 21.69 | 6.507 | 21.78 | 885988 | 1618095 | [stdout](Origin-memo/logs/game-of-life/NDD-Origin/4ac106d869ee-1.out) |
| NDD-Origin, diagnostic control | 4x3 | ok | 0 | 5.736 | 5.259 | 5.826 | 201640 | 143210 | [stdout](Origin-stock/logs/game-of-life/NDD-Origin/4d6a3e031a2b-1.out) |
| NDD-Origin + memo, diagnostic | 4x3 | ok | 0 | 0.7921 | 0.2759 | 0.8646 | 205100 | 143210 | [stdout](Origin-memo/logs/game-of-life/NDD-Origin/4d6a3e031a2b-1.out) |
| NDD, native rerun | 4x4 | ok | 0 | 1.457 | 1.246 | 1.508 | 358732 | 1618095 | [stdout](stock/logs/game-of-life/NDD/4ac106d869ee-1.out) |
| NDD-Origin, native rerun | 4x4 | ok | 0 | 457.7 | 442.3 | 457.7 | 924976 | 1618095 | [stdout](stock/logs/game-of-life/NDD-Origin/4ac106d869ee-1.out) |
| NDD, main comparison | 4x4 | ok | 0 | 1.35 | 1.158 | 1.407 | 359264 | 1618095 | [stdout](../../logs/game-of-life/NDD/4ac106d869ee-1.out) |
| NDD-Origin with memoization, main comparison | 4x4 | ok | 0 | 20.86 | 6.743 | 20.93 | 867368 | 1618095 | [stdout](../../logs/game-of-life/NDD-Origin/4ac106d869ee-1.out) |
| NDD-Origin, first run | 5x4 | timeout | — | — | — | 500 | — | — | [stdout](first-campaign-logs/NDD-Origin/911a6408bc0b-1.out) |
| NDD-Origin, native rerun | 5x4 | timeout | — | — | — | 500 | — | — | [stdout](stock/logs/game-of-life/NDD-Origin/911a6408bc0b-1.out) |

At 4×4, the unmodified Origin build spent 67.5 times as long on quantification as the memoized build. The original and diagnostic runs returned the same count. The main matrix uses per-call memoization for both NDD engines and identifies the Origin build in the figure legend.

A separate stock Origin run on the 5×4 grid enabled JVM GC and safepoint logging with a 45 s cap. The log recorded 1 completed full GC pauses totaling 0.243 s. [GC log](Origin-stock-gc-probe/logs/game-of-life/NDD-Origin/911a6408bc0b-1.err)
