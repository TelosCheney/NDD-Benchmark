# JavaBDD-C variable capacity

The compact BuDDy node layout stores 10 bits of variable level and accepts up to 1,023 variables. Hamiltonian Cycle 8×4 has 1,024 variables in its visitation-time encoding. The original run failed inside `setVarNum` while creating the manager. The standard layout supports the full matrix. All official JavaBDD-C rows were measured with that layout.

[Validation CSV](validation.csv) · [Rerun configuration](rerun.json) · [Game of Life rerun configuration](../game-of-life/rerun.json)

| Grid | Variables | Solutions | Runtime (s) | Wall time (s) | Peak RSS (KiB) |
| --- | ---: | ---: | ---: | ---: | ---: |
| 6x4 | 576 | 37 | 0.0442 | 0.1143 | 56436 |
| 8x4 | 1,024 | 236 | 0.1785 | 0.2179 | 61816 |
