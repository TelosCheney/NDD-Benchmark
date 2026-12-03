# Scaling the four sub-10-second workloads

The selection uses the largest scale in the previous published matrix, taking both operation series into account for Apply and RelProd. The four corresponding serial wall times were 7.802 s for QBF at 4,096 pairs, 0.264 s for Apply OR at 72 variables, 0.110 s for RelProd Next at 62 state bits, and 6.539 s for McNet at 60 switches. The preceding points remain available on the same graphs.

| Workload | Added scales | Input family |
| --- | --- | --- |
| QBF | 5,120 and 6,144 quantified pairs | Same QCIR recurrence and quantifier order |
| Apply | 80, 112, 144, 192 and 224 Boolean variables | Both AND and OR on the same crossing-cardinality inputs |
| RelProd | 80, 104 and 128 state bits | Both Next and Prev on the same modular increment and exact-population state set |
| McNet | 72 and 80 independent switches | Same PNML reachability and deadlock workload |

QBF above 4,096 pairs uses a 12-GiB serial heap. The NDD-Parallel benchmark build raises the field limit to 16,384 in both the native and Java layers while keeping the pinned library checkout intact. The CPU runs continue to use the one-bit field order of the original QBF benchmark.

The widened CPU output path prints the library's numeric model count as a decimal integer without clipping to 64 bits. Apply and RelProd CPU results above the exact-integer range of binary64 retain the existing relative tolerance of 2⁻⁴⁸ against the independent integer formula. McNet's reachability counts are powers of two and match the exact expected value. The larger GPU Apply and RelProd cases keep the compact operator arenas and count the resulting graph on the GPU with a separate 256-bit pass. The pass is included in measured wall time and its buffers are included in explicit VRAM reservations. GPU McNet multiplies the local reachability and deadlock counts in the same wider integer representation.

The first attempts found a serial heap limit and the parallel Java field-count limit in QBF, CPU operation-cache pressure in Apply, and a pending-pair capacity limit in GPU Apply at 192 variables. The selected profiles increase the CPU operation caches and size GPU arenas from the measured queue and edge usage. [Initial attempts](initial-failures.csv) · [Raw measurements](../../metrics.csv) · [Run configuration](../../run.json)

## Cold wall time at the new largest scales

| Instance | Serial NDD (s) | NDD-Parallel (s) | NDD-GPU (s) |
| --- | ---: | ---: | ---: |
| QBF 6,144 pairs | 18.514 | 23.181 | 0.162 |
| Apply AND 224 variables | 12.084 | 35.793 | 0.959 |
| Apply OR 224 variables | 13.031 | 34.258 | 1.049 |
| RelProd Next 128 bits | 0.410 | 0.659 | 0.601 |
| RelProd Prev 128 bits | 0.389 | 0.611 | 0.604 |
| McNet 80 switches | 26.153 | 40.426 | 0.155 |

Each added GPU configuration has three cold observations. CPU QBF, RelProd and Apply through 144 variables also have three. CPU Apply at 192 and 224 and CPU McNet use one observation per configuration. The table uses the median when there are three observations.
