# Hamiltonian Cycle model counts

The visitation-time encoding has one Boolean variable per cell and step. A false branch can skip more than 1,024 levels. Forming the power of two before multiplying by zero can produce NaN. The affected backends now scale the count directly or skip scaling on a zero branch. The standalone BuDDy adapter uses this traversal when the native count is NaN.

[Validation CSV](validation.csv) · [Rerun configuration](rerun.json) · [Superseded counts](superseded.csv) · [Official measurements](../../hamiltonian-cycle/metrics.csv)

The 15 replayed configurations agree with NDD and CUDD and reproduce the final diagram sizes. The exact solution counts are 9x4 = 596, 10x4 = 1517, 11x4 = 3846.
