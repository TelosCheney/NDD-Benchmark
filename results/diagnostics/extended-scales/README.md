# Extended NDD benchmark workloads

The CPU backends run the repository's existing workloads. NDD-Parallel is configured with six workers. All measurements use fresh processes, and the end-to-end wall time includes parsing or reconstruction, initialization, solving and cleanup. The scale cases regenerate the same synthetic input families used on main. The CSV records hashes of those file inputs.

| Workload | Largest scale on main | Extension | GPU computation |
| --- | ---: | ---: | --- |
| Hamiltonian Cycle | 11×4 | 13×4 | An ordered edge-choice decision diagram. Frontier states pair open path endpoints. Device layers enforce degree two and close the single cycle at the last vertex. |
| Knight's Tour | 9×3 | 10×3 | One position field per step. GPU frontier tables merge prefixes with the same visited set and endpoint. Each legal destination is a value of the next field. Prefix multiplicities give the count of directed tours. |
| CNF Compilation | 960 variables | 1,600 variables | A binary frontier decision diagram compiled from the DIMACS clauses. The device retains an inline branch mask per layer and frontier assignment. Clauses are checked when their highest variable is assigned. |
| Picotrav | 2,560 adder bits | 4,096 adder bits | Read both BLIF netlists and compare the sum and carry functions of each slice on the GPU. Each slice uses a three-bit field for its two input bits and incoming carry. Equivalence for every incoming carry composes from the common carry input. |
| QBF | 2,048 pairs | 4,096 pairs | Read the QCIR gate cones. In this family each conjunct has one existential variable that is private to the conjunct. The GPU evaluates the cone and projects that variable from its three-bit label, then checks every assignment to the two universal inputs. |
| Apply | 64 variables | 72 variables | Import both input BDDs into the resident eight-bit CUDA NDD. Run AND and OR separately and count the result. Padding in the last field is removed from the count. |
| RelProd | 56 state bits | 62 state bits | Import the relation and states into the resident one-bit CUDA NDD, then execute the staged AND, EXISTS and variable renaming on device. Next and Prev use the same input relation and state set as the CPU entries. |
| McNet | 52 switches | 60 switches | Parse and validate the independent PNML transitions. Each device field computes the reachable and disabled values of its switch. Their products give the reachable-state and deadlock-state counts. |

The table describes the first eleven-workload release. Four workloads were extended again in the [upper-scale campaign](../upper-scales/README.md). The specialized GPU paths use properties of these benchmark families. Hamiltonian Cycle and Knight's Tour have different representations from their CPU entries. CNF bounds the live variable window, Picotrav uses a carry cut, QBF uses disjoint existential supports, and McNet uses independent transition components. The resulting times compare complete configurations and include those algorithmic choices.

Exact integer expectations come from independent counts or the generators' combinatorial formulas. CPU counts above the exact-integer range of binary64 are flagged and accepted only within relative tolerance 2⁻⁴⁸ of the exact formula. The CSV keeps the actual reported value. GPU Apply and RelProd use exact integer counts. The feasibility and Boolean cases are checked directly.

GPU VRAM is the sum of explicit device allocations used by the workload. It can be particularly small for the decomposed three-bit or independent-switch computations. Host RSS is the maximum resident set of the whole process. The memory charts share units between the two series. [Raw measurements](../../metrics.csv) · [Run configuration](../../run.json)

## Recovered CPU failures

- Hamiltonian Cycle 13×4 reached the 4 GiB JVM heap limit while growing the edge arrays. The serial profile uses an 8 GiB heap at this size. The retry validated 24,794 cycles.
- QBF at 4,096 pairs exited with SIGSEGV on both CPU backends before initialization. A debugger backtrace identified recursive matching of the long QCIR argument list in the standard-library regex executor. The parser now finds the argument-list boundary by delimiter and retains token parsing for the individual literal names. All CPU QBF points use the rebuilt parser. [Initial attempts](initial-failures.csv) · [QCIR parser](../../../benchmarks/qbf/src/qbf.cpp)

## GPU configuration checks

For 72-variable Apply OR, the first wide arena reserved 3,542.0 MiB and the median cold wall time was 0.284 s. The adjusted arena reserves 41.4 MiB and the median is 0.186 s. Both configurations produced 2,826,837,545,292,801,144 models in each run. The final arena keeps room above the observed peaks for pairs, edges and scratch space.

The 62-bit RelProd pilots compared cooperative launch sizes. Most active fields were narrow. A single CUDA block with up to 128 commands per launch gave the shortest combined cold time on the tested Next and Prev pair. The final campaign uses that schedule at 60 and 62 bits. At 50 and 56 bits it keeps 32 blocks with up to 32 commands per launch, which had the lower measured cold times for those sizes. [Launch geometry comparison](relprod-geometry.csv)

## Cold wall time at the largest scales in the first release

| Instance | Serial NDD (s) | NDD-Parallel (s) | NDD-GPU (s) |
| --- | ---: | ---: | ---: |
| Hamiltonian Cycle 13×4 | 37.065 | 46.148 | 0.153 |
| Knight's Tour 10×3 | 136.951 | 50.784 | 0.211 |
| CNF 1,600 | 23.715 | 31.670 | 0.156 |
| Picotrav 4,096 | 26.702 | 79.576 | 0.179 |
| QBF 4,096 | 7.802 | 10.713 | 0.154 |
| Apply AND 72 | 0.245 | 0.266 | 0.170 |
| Apply OR 72 | 0.264 | 0.255 | 0.186 |
| RelProd Next 62 | 0.110 | 0.118 | 0.262 |
| RelProd Prev 62 | 0.109 | 0.143 | 0.249 |
| McNet 60 | 6.539 | 9.713 | 0.151 |

The GPU and the CPU QBF, Apply and RelProd entries use medians of three cold runs. The remaining new CPU entries have one sample apiece. Six GPU workload families use the decompositions or frontier representations above. In the resident RelProd benchmark the cold GPU process takes longer than both CPU configurations at all tested widths.
