# DD-BDD counting after a node pool change

McNet counts its initial state before constructing the reachability set. If the node pool grows during construction, the old count cache can be indexed with the new, wider mask. Collection can also move nodes between slots. The vendored manager now drops its count cache when it resets the other caches. The regression test runs an initial count, grows a small pool and counts a higher-index variable.

[Original 40-switch error](original-mcnet-40.err) · [Original 52-switch error](original-mcnet-52.err) · [Validation CSV](validation.csv) · [Rerun configuration](rerun.json) · [Game of Life rerun configuration](game-of-life-rerun.json)

| Switches | Reachable states / deadlocks | Runtime (s) | Wall time (s) | Peak RSS (KiB) |
| --- | ---: | ---: | ---: | ---: |
| 20 | 1048576/1 | 0.03054 | 0.1144 | 79784 |
| 40 | 1099511627776/1 | 0.5214 | 0.6284 | 136072 |
| 52 | 4503599627370496/1 | 1.28 | 1.4 | 246616 |

The 6×4 Game of Life run had already reached the 500 s limit during predecessor construction. Its timeout record was carried forward.
