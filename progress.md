# 固定域宽 NDD 的 GPU 可行性实验进度

更新日期为 2026-12-02。原始计划见 [Plan.md](Plan.md)。

- CUDA 已通过 RTX 4070 上的 NVRTC 编译、启动、同步回读和已知输出校验。驱动 API 报告 13.3，实际编译使用 NVRTC 12.4，计算能力为 8.9。
- 本机先导测试核对了两组发布版基线和紧凑路径。分层 AND 原型支持同一批次的六线程 CPU 和 CUDA 执行。四种执行与归约组合均通过 16,384 个赋值的中间根检查。
- 真实批次回放已完成。GPU 仅在足够大的驻留批次中超过六线程 CPU。包含打包、传输和同步的样本中，尚未观察到盈亏交点。
- 四位井字棋的先导最大逐线根约为发布版八位的 2.2 倍，已触发八位、四掩码字备选实验。
- 五次独立冷进程全尺度矩阵已完成，固定阈值为 500,000 个候选边对。正式矩阵 420 次、八位补测 20 次均得到预期解数。

## 路线决策

**结束在 RTX 4070 上为这两个单实例基准开发逐层求交卸载。** 全部 12 个尺度上，分层 CUDA 的五次冷进程墙钟中位数均高于同算法 CPU。N-Queens 13 的最快 CPU、分层 CPU、分层 CUDA 分别为 6.427、11.145、11.353 秒；井字棋 64 的三个时间分别为 5.935、12.305、12.962 秒（分层采用四位分组）。对于这两个最大实例，采用现有六 worker 原生 BDD。八位井字棋的实测范围到 62 格。[正式矩阵](.build/ndd-gpu/formal/runs.csv) · [八位补测](.build/ndd-gpu/wide-62/runs.csv)

**下一笔性能投入放在最快 CPU 路径上。** 先在发布版 N-Queens 13 和井字棋 64 上分别定位耗时最大的 Apply 阶段，再选择 CPU 优化点。分层原型里的子节点对处理和归约耗时只描述该原型。八位井字棋 62 的 CUDA 即使免去实测约 0.225 秒的全部设备往返，离最快 CPU 的 2.569 秒仍有一秒以上的差距。继续调整阈值或单独压缩回读无法填平这个差距。[八位阶段计时](.build/ndd-gpu/wide-62/runs.csv)

**GPU 的研究机会留给另一种负载形态。** 若有真实调用能在同一驻留图上连续提交大量独立 Apply，可先收集调用轨迹，小规模验证设备上连续完成子节点对去重、归约并复用中间节点。以相同输入、相同 CPU 线程预算对比最快原生 CPU，计入首次上传、最终回读和显存，测整批墙钟及每秒完成的 Apply 数。只有真实批次上稳定达到既定 1.20× 目标，再扩大实现。当前数据支持驻留大批次的局部求交优势；通用 GPU NDD 或多请求吞吐收益仍待这种实验验证。[真实批次回放](.build/ndd-gpu/replay.csv)

## 中断时的记录

- 正式矩阵已写入 192 / 420 条冷进程记录，其中 192 条解数正确。后台进程的 [实时日志](.build/ndd-gpu/formal.log) 和 [逐次 CSV](.build/ndd-gpu/formal/runs.csv) 会继续更新。两项 1.20× 验收均待完整数据。
- 试验构建的上游原生测试通过 5 项。CPU 和 CUDA 均通过两种归约模式的 16,384 赋值穷举，并检查规范节点 ID、出边掩码互斥和 GC 后的 Apply。详见 [测试日志](.build/ndd-gpu/ctest.log) 和 [强制 CUDA 测试](.build/ndd-gpu/test-cuda-merge.log)。
- 回放记录有 2,484 条计时。保留原掩码时，驻留模式在 N-Queens 的约 50 万候选边对和井字棋的约 34 万候选边对处首次超过六线程 CPU。样本最大分别为 114 万和 116 万候选边对。按批次和掩码保留率的中位数比较，含打包、传输及同步的往返模式均未超过六线程 CPU。详见 [回放 CSV](.build/ndd-gpu/replay.csv)。
- 八位 BITSET 的 CPU 和 CUDA 源码已接入实验构建，待编译验证和性能比较。复用设备上下文的结果、留出实例的采样验证和完整可行性汇总仍待完成。

## 下一步决策（2026-12-02）

**优先验证八位 BITSET 的井字棋。** 正式矩阵继续按既定阈值串行运行。下一项实验安排在矩阵结束后，先用 62 个自由格判断恢复发布版字段分组后，GPU 批处理能否追上最快 CPU；64 保留作独立验证。当前逐层打包、求交、回传的实现冻结阈值。

| 已有证据 | 对决策的影响 |
|---|---|
| N-Queens 13 前四轮配对冷进程均得到 73,712。墙钟中位数为发布版原生 CPU 6.40 s、紧凑原生 BITSET 六线程 7.36 s、分层 CPU 11.11 s、分层 CUDA 11.35 s。分层 CPU 中子节点对处理和归约各约 2.71 s，已计时的边展开约 0.093 s。四轮都在 90 次分层调用中回退 11 次。 | 单独优化边求交的空间不足。N-Queens 后续若重开原型，先单独计量回退前已做的工作与递归重算耗时，再评估分块去重及归约。[逐次记录](.build/ndd-gpu/formal/runs.csv) · [分层计时与回退实现](libraries/warpdd/ndd-gpu/frontier.inc) |
| 四位井字棋 62 的 merge 先导有两轮。分层 CPU 墙钟中位数 4.07 s，CUDA 4.26 s。CPU 的子节点对处理约 2.14 s，归约约 1.24 s，边展开约 0.054 s。 | 先测八位分组能省下多少中间节点及 CPU 处理时间。若仍需 GPU，再选择能覆盖子节点对去重和归约的更大任务。[配对记录](.build/ndd-gpu/reduce-merge/runs.csv) |

1. **验证八位入口。** 单独构建四字掩码版本，配套实验 Java 类放行八位字段。现有 Java 构造器会拒绝超过七位的 BITSET。对 CPU 与强制 CUDA 分别穷举 32,768 个小域赋值，覆盖高两字、跳层和 GC 后 Apply，并核实 CUDA 层计数大于零。[Java 字段检查](libraries/ndd-parallel/src/main/java/org/ants/jndd/parallel/ParallelNDD.java) · [穷举测试](libraries/warpdd/ndd-gpu/test_frontier.c)
2. **只做一个有判别力的成对实验。** 井字棋 62 固定 localized 顺序、排序宽度 8、六 worker 和相同 GC 参数。交错跑发布版 BDD、八位原生 BITSET、八位分层 CPU、八位分层 CUDA，各五个冷进程；四位结果取既有矩阵。要求解数 56,321，记录峰值节点、墙钟、实际 CUDA 层数、回退和各阶段耗时。
3. **据结果选路线。** 若八位原生 BITSET 最快，将该项收益记为 CPU 表示优化。若八位 CUDA 快于同算法 CPU，且相对最快 CPU 有接近或达到 1.20× 的端到端收益，再在 64 格做五次配对验收。若仍落后，用 CPU 分阶段时间估算覆盖“子节点对处理＋归约”所需的最低节省量：目标墙钟为最快 CPU 中位数除以 1.20。只有可覆盖时间足够且能给搬运与剩余 CPU 工作留出余量，才投入跨层驻留原型；否则保留最快 CPU 路径，记录本机的适用边界。

## 八位井字棋验证结果（2026-12-02）

**结论。** 62 格保留发布版六线程 BDD。八位分层 CUDA 相对同算法 CPU 的端到端速度比为 **0.936×**，相对最快 CPU 为 **0.663×**。五组配对均慢于分层 CPU。根据 1.20× 门槛，64 格继续保留作八位独立验证，跨层驻留原型暂缓。 [八位逐次 CSV](.build/ndd-gpu/wide-62/runs.csv)

### 正确性与测量

- 独立构建了四字掩码 JNI 库与放行八位字段的实验 Java 类。CPU 与强制 CUDA 各对每个测试中间根穷举了 32,768 个赋值，覆盖高两字交集、跳层、出边互斥和 GC 后 Apply。强制 CUDA 实际执行 123 层，回退 0 次。 [构建脚本](libraries/warpdd/ndd-gpu/prepare-wide.sh) · [CPU 测试](.build/ndd-gpu/wide-test-cpu.log) · [CUDA 测试](.build/ndd-gpu/wide-test-cuda.log)
- 62 格使用相同的 localized 胜线序列、8 位排序参数、6 worker 和 1,024 次入口操作的 GC 间隔。四种配置各跑五个交错冷进程，20 次解数均为 **56,321**。阈值保持 500,000 个候选边对。峰值活节点来自每次 GC 回收前和管理器关闭时的计数。发布版 BDD 对照沿用固定版本的算法和配置，并使用同一峰值计数方式。 [运行参数](.build/ndd-gpu/wide-62/run.json) · [逐次日志](.build/ndd-gpu/wide-62/logs/tic-tac-toe/62)

| 62 格八位配置 | 进程墙钟中位数 / IQR（秒） | 逐线合取中位数（秒） | 管理器峰值活节点 | 进程峰值 RSS 中位数（MiB） | 每次 CUDA 层数 | 分层回退中位数（范围） |
|---|---:|---:|---:|---:|---:|---:|
| 发布版 BDD | 2.569 / 0.057 | 2.393 | 1,714,845 | 536 | 0 | — |
| 原生 BITSET | 2.720 / 0.206 | 2.556 | 1,714,845 | 536 | 0 | — |
| 分层 CPU | 3.626 / 0.292 | 3.489 | 1,714,845 | 720 | 0 | 6（4–7） |
| 分层 CUDA | 3.875 / 0.049 | 3.540 | 1,714,845 | 874 | 19 | 5（5–6） |

### 分组收益与卸载边界

- 八位相对四位将累计创建的外层节点从 4,658,873 降至 2,157,771，下降 53.7%。原生 BITSET 墙钟由 3.585 秒降至 2.720 秒，缩短 24.1%。分层 CPU 的子节点对处理和归约合计中位数由 3.357 秒降至 1.884 秒。八位 BDD 仍为本机最快配置。 [既有四位矩阵](.build/ndd-gpu/formal/runs.csv) · [八位逐次 CSV](.build/ndd-gpu/wide-62/runs.csv)
- CUDA 每进程处理约 1,892 万个候选边对。设备 kernel 中位数为 6.53 毫秒，含同步的上传、执行等待与回读合计中位数为 225 毫秒，其中回读约 162 毫秒。GPU 侧显式缓冲峰值为 220 MiB。 [CUDA 分阶段原始值](.build/ndd-gpu/wide-62/runs.csv)
- 1.20× 的目标墙钟是 **2.141 秒**。从分层 CPU 出发需节省 **1.485 秒**。达到阈值的层中，已计时的子节点对处理与归约合计中位数为 **0.625 秒**。即使这些层的两项耗时全部归零，每次相减后的墙钟中位数仍为 **3.001 秒**。假设所有层的两项耗时归零，才有 **0.357 秒**可用于新增设备工作和搬运。当前实测覆盖不足以支持跨层驻留投入。 [逐次阶段计时](.build/ndd-gpu/wide-62/runs.csv)

### 既有正式矩阵收尾

既有矩阵 420 / 420 次解数正确。N-Queens 13 的同算法 CPU / CUDA 为 0.982×，最快 CPU / CUDA 为 0.566×。四位井字棋 64 分别为 0.949× 和 0.458×。两个留出实例的既有实现均低于 1.20×。 [完整矩阵](.build/ndd-gpu/formal/runs.csv)

### 复现 62 格

构建脚本接受 `JAVA_HOME`、`NDD_CUDA_INCLUDE` 和 `NDD_NVRTC_INCLUDE`。运行时可通过 `NDD_GPU_NVRTC` 指定 NVRTC 动态库。 [本机参数和工具链](.build/ndd-gpu/wide-62/run.json)

```sh
bash libraries/warpdd/ndd-gpu/prepare-wide.sh .build/ndd-gpu
python3 libraries/warpdd/ndd-gpu/run.py --java "$JAVA_HOME/bin/java" \
  --output .build/ndd-gpu/wide-62-repro --workloads tic-tac-toe --instances 62 \
  --ttt-field-width 8 --node-peak --variants published bitset6 batch-cpu batch-cuda \
  --repeats 5 --threshold 500000 --reduction merge
```

## 驻留式 NDD 同根多请求（2026-12-02）

**阶段结论。** 已建好的 N=8 图上，64 条不同请求的多块 CUDA 查询加并行归并耗时 **0.557 ms**，当轮最快原生 CPU 为 **0.946 ms**，中位数速度比 **1.70×**。五组配对均快于 CPU，其中四组达到 1.20×。含初始化、建图和清理的整场会话为 **531.0 ms**，最快 CPU 为 **10.95 ms**。现有真实批调用轨迹也缺少同一非终端根承接整批独立请求的形态。按整场验收门槛，本轮收在 N=8，保留原生 CPU 作为实际基准后端。 [逐次 CSV](results/diagnostics/ndd-gpu-resident/query-grid.csv) · [原生批调用轨迹](results/diagnostics/ndd-gpu-resident/native-batch-trace.csv)

### 独立查询与全局归并

RTX 4070 上顺序执行 215 个独立进程，每配置五次，奇偶轮反转配置顺序。共记录 365 个批次。N=8 基础根均为 92 解。GPU 和 CPU 逐项对照独立枚举的精确计数及 92 种合法棋局的成员关系。归并后的根还作为原有通用 AND 的输入进行第二次限制和检查。CPU 比较包含原生紧凑 BDD、BITSET 的 1/6 worker。GPU 查询墙钟包含主机提交、上传请求和同步回读。 [运行参数](results/diagnostics/ndd-gpu-resident/query-grid.json) · [GPU 实现](libraries/warpdd/ndd-gpu/resident/query_grid.cu) · [CPU 对照](libraries/warpdd/ndd-gpu/resident/cpu_control.cpp)

| 独立请求数 | 最快 CPU（ms） | GPU 单块局部（ms） | GPU 多块局部（ms） | GPU 多块＋串行归并（ms） | GPU 多块＋并行归并（ms） |
|---:|---:|---:|---:|---:|---:|
| 1 | 0.008 | 0.425 | 0.396 | 0.391 | 0.455 |
| 8 | 0.109 | 0.540 | 0.403 | 0.528 | 0.471 |
| 32 | 0.359 | 1.149 | 0.398 | 0.855 | 0.470 |
| 64 | 0.946 | 1.819 | 0.389 | 1.414 | 0.557 |

- 表中为墙钟中位数。64 请求时，最快 CPU、多块局部和并行归并的 IQR 分别为 0.014、0.036 和 0.028 ms。多块局部的设备 Apply 从单块的 1.380 ms 降至 0.058 ms。含归并时的不同请求吞吐约为 **11.5 万条/秒**，CPU 约 **6.8 万条/秒**。 [逐次 CSV](results/diagnostics/ndd-gpu-resident/query-grid.csv)
- 287 个可达基础节点跨请求只读共享。局部根以查询私有引用表示。发布前沿结果根裁掉不可达节点，逐字段用完整目标与掩码序列去重，再分配全局 ID。64 条请求产生 930 个待发布的局部节点，新增 494 个会话节点。归并设备时间由 0.902 ms 降至 0.111 ms，裁剪阶段单独约 0.015 ms。强制哈希碰撞时，64 条查询的计数、成员关系和再次 AND 仍通过。 [归并实现](libraries/warpdd/ndd-gpu/resident/query_grid.cu) · [强制碰撞验证](.build/ndd-gpu/resident/collision-64.log)
- 对照把同一张设备生成的基础节点已分配区重传 735,840 B，多块局部路径墙钟从 0.389 ms 升至 0.504 ms。该对照保留设备侧索引。静态区和显式缓冲合计约 20.88 MiB，局部缓存使用预分配内存。 [逐次 CSV](results/diagnostics/ndd-gpu-resident/query-grid.csv)
- 给原先导的通用 AND 单独开启了分字段诊断。依赖链累计 12,954 个未解对，单次最大宽层有 498 对，位于字段索引 5。诊断分别记录展开、节点对去重、同目标掩码归并、唯一表和计数的设备时钟周期。展开与去重栏是各线程的累计周期，适合定位工作量。 [单块分字段诊断](results/diagnostics/ndd-gpu-resident/chain-profile.csv)

### 重复请求、冷启动与真实调用

| 同图连续 32 条请求 | 新请求 / 跨批命中 / 批内重复 | 最快 CPU（ms） | 并行归并 CUDA（ms） |
|---|---:|---:|---:|
| 首批 | 32 / 0 / 0 | 0.347 | 0.454 |
| 部分复用 | 16 / 16 / 0 | 0.375 | 0.207 |
| 完全重复 | 0 / 32 / 0 | 0.00026 | 0.123 |
| 已缓存且批内重复 | 0 / 16 / 16 | 0.00021 | 0.128 |

第二批后缓存 48 个根，并行归并的会话节点数达到 9,598。后续两个全命中批次的根和计数可直接复用，节点数保持在该高水位。完全复用下，CPU 同样缓存根和计数，GPU 没有正的稳态节省。假设未来每批都有 64 条新请求，并能持续保有本轮观测的查询差额，则按最快查询 CPU 路径和实测初始化差额估算，约 1,335 批才摊平，约 2,244 批才达到 1.20×。N=8 的单格谓词总数为 64，这个计算只用于说明所需的复用规模。 [逐次 CSV](results/diagnostics/ndd-gpu-resident/query-grid.csv)

64 条请求的冷进程墙钟含独立校验，CPU 为 22.0 ms，GPU 并行发布为 538.0 ms。剔除独立校验后，整场仍为 10.95 ms 对 531.0 ms。GPU 的初始化、建图和清理阶段中位数分别为 496.1、13.0 和 19.8 ms。 [冷进程原始值](results/diagnostics/ndd-gpu-resident/query-grid.csv)

追踪现有 JNI 一热 N-Queens 的 N=8/10/12，三次求解分别核对 92、724、14,200。93 个批次共 20,408 条请求，峰值批量为 572。11,624 条请求使用了曾由先前批次返回的非终端句柄。三个规模中，整批共享同一个非终端左根或右根的次数均为 0。通过源码也可核对发布的原生 N-Queens 入口走依赖链，井字棋逐线合取连续改写根。局部吞吐结果支持继续观察真实同根多请求的使用场景，CPU 图导入、代际句柄和 GC，以及更大的两个工作负载仍在扩展门槛之后。 [追踪脚本](libraries/warpdd/ndd-gpu/resident/trace_native_batches.py) · [追踪结果](results/diagnostics/ndd-gpu-resident/native-batch-trace.csv)

### 复现

```sh
bash libraries/warpdd/ndd-gpu/resident/run.sh --build-queries
bash libraries/warpdd/ndd-gpu/resident/cpu.sh --build-queries
python3 libraries/warpdd/ndd-gpu/resident/measure_queries.py \
  --output .build/ndd-gpu/resident/query-grid-repro.csv
python3 libraries/warpdd/ndd-gpu/resident/trace_native_batches.py \
  --output .build/ndd-gpu/resident/native-batch-trace-repro.csv 8 10 12
NDD_RESIDENT_PROFILE=1 bash libraries/warpdd/ndd-gpu/resident/run.sh 8 \
  2> .build/ndd-gpu/resident/chain-profile-repro.csv
```

## 单次通用 AND 的多线程块实验（2026-12-02）

**结论。** N-Queens 12 的五轮多块冷进程均得到 **14,200** 解。墙钟中位数为 **281.4 ms**，当轮最快 CPU 为 **906.4 ms**，达到 **3.22×**，最慢配对也有 **3.04×**。通过 1.20× 门槛后，沿用 N=10 选出的调度验证了 N=13，以及八位井字棋 54/62 和独立验收的 64 格。井字棋 54 保留 CPU 优势，62 和 64 分别获得 **3.39×** 和 **4.72×** 冷进程加速。 [N=12 冷进程 CSV](results/diagnostics/ndd-gpu-resident/multiblock/cold12.csv) · [调度选择](results/diagnostics/ndd-gpu-resident/multiblock/selection.json)

### 实现与正确性

- 单块和多块使用相同的节点布局、驻留节点对缓存和通用 AND。字段队列在先后相接的 kernel 间保持驻留。展开记录非空掩码与子问题引用；归约合并同目标掩码，按字段及完整边键去重，写完节点后发布全局 ID。主机预提交整条链，算完后一次回读结果。失败的 Apply 停在最后成功的前缀根，原型使用固定容量追加，回退次数为 0。 [通用算子](libraries/warpdd/ndd-gpu/resident/multiblock/and.cu) · [提交和计时](libraries/warpdd/ndd-gpu/resident/multiblock/bench.cpp)
- 两侧非平凡图通过了 512 个赋值的原生 BITSET 差分，覆盖恒真、恒假、交换、跳层、再次 AND 和强制碰撞。构造的跨块用例在 8 个活跃块间命中 7 次重复子问题和 7 次批内规范键去重。压低临时容量后，第二次 Apply 报容量错误，首个已发布根仍通过全赋值检查。 [小域日志](results/diagnostics/ndd-gpu-resident/multiblock/validation-small.csv) · [跨块层记录](results/diagnostics/ndd-gpu-resident/multiblock/truth-layers.csv)
- N=8 的单块和多块均对 36 个前缀检查了全部 16,777,216 个赋值与精确计数。N=10/12/13 用原生 BITSET 检查每个输入根和中间根上的固定种子赋值，并核对每个前缀的计数。N=10 编码排除 10–15，N=12 排除 12–15。 [验证实现](libraries/warpdd/ndd-gpu/resident/multiblock/verify.h) · [N=12 差分](results/diagnostics/ndd-gpu-resident/multiblock/validation12.csv) · [N=13 差分](results/diagnostics/ndd-gpu-resident/multiblock/validation13.csv)
- 八位井字棋以四个 64 位字保存标签，节点和临时边使用变长连续存储。主机按发布版的固定 O 和 21 个 X 构造初始基数 NDD 与 76 个胜线谓词，按拓扑序一次上传。生成的 localized 次序逐条与发布版日志对齐。54/62/64 每个规模的 77 个前缀均通过 768 个赋值的直接棋盘规则差分，其中包含 GPU 生成并由 CPU 核实的合法见证。 [四字掩码算子](libraries/warpdd/ndd-gpu/resident/multiblock/and_wide.cu) · [输入构造](libraries/warpdd/ndd-gpu/resident/multiblock/board.h) · [54 校验](results/diagnostics/ndd-gpu-resident/multiblock/cube-validation54.csv) · [62 校验](results/diagnostics/ndd-gpu-resident/multiblock/cube-validation62.csv) · [64 校验](results/diagnostics/ndd-gpu-resident/multiblock/cube-validation64.csv)

### 冷进程与热上下文

每个配置五次独立进程，交错排列。GPU 使用 NVRTC 12.4 预编译的 sm_89 CUBIN。冷进程包含上下文、模块、分配、全部输入构造或导入、求解、精确计数、最终回读及清理。独立正确性差分在另一次运行中执行。下表取阻塞式等待进程退出的重测数据，单位为毫秒，括号内为 IQR。显存为程序显式保留容量。 [编译参数](results/diagnostics/ndd-gpu-resident/multiblock/selection.json) · [井字棋运行配置](results/diagnostics/ndd-gpu-resident/multiblock/cube.json)

| 实例 | 精确解数 | 当轮最快六线程 CPU | 多块 GPU | CPU / GPU | GPU 显存 |
|---|---:|---:|---:|---:|---:|
| N-Queens 12 | 14,200 | 906.4（65.2） | 281.4（1.9） | **3.22×** | 1.60 GiB |
| N-Queens 13 留出 | 73,712 | 6,222.8（84.1） | 692.5（33.6） | **8.99×** | 6.40 GiB |
| 井字棋 54 | 529 | 154.8（6.0） | 233.0（5.3） | 0.66× | 0.24 GiB |
| 井字棋 62 | 56,321 | 2,512.5（247.5） | 742.0（40.1） | **3.39×** | 3.46 GiB |
| 井字棋 64 留出 | 136,288 | 5,920.0（204.8） | 1,253.5（27.1） | **4.72×** | 6.24 GiB |

最快 CPU 均为发布版 BDD。N=12 的紧凑 BDD、紧凑 BITSET 和同布局单块 GPU 分别为 1,032.7、1,001.0 和 1,077.4 ms。五个实例的冷进程共 80 次，全部得到预期解数。 [N=12](results/diagnostics/ndd-gpu-resident/multiblock/cold12.csv) · [N=13](results/diagnostics/ndd-gpu-resident/multiblock/cold13.csv) · [井字棋 54](results/diagnostics/ndd-gpu-resident/multiblock/cube54.csv) · [井字棋 62](results/diagnostics/ndd-gpu-resident/multiblock/cube62.csv) · [井字棋 64](results/diagnostics/ndd-gpu-resident/multiblock/cube64.csv)

### 调度、阶段耗时与容量边界

- N=10 比较 32/64/128/256 块及窄层阈值 0/128/512。32 块、每块 128 线程、阈值 0 的准备后执行墙钟中位数最低，为 **19.52 ms**，同布局单块为 **42.55 ms**。从 N=12 到 N=13 和八位井字棋沿用同一调度。 [N=10 调参原始值](results/diagnostics/ndd-gpu-resident/multiblock/tuning10.csv)
- N=12 单块和多块的正式 AND 链设备时间为 830.7 和 69.3 ms。最宽层有 **156,252** 对，独立诊断的四个阶段合计由 **13.62 ms** 降至 **0.79 ms**。全链 202 个宽层包含 98.8% 的未解对。空层及最多 128 对的层在多块诊断中占 **24.9 ms**，约占诊断 AND 链的 **30%**，其中包含调度间隔。 [单块逐层](results/diagnostics/ndd-gpu-resident/multiblock/layers12-one.csv) · [多块逐层](results/diagnostics/ndd-gpu-resident/multiblock/layers12-multi.csv)
- N=12 的单层队列峰值为 156,252 条，单次 Apply 保留的各层条目合计峰值为 430,195。非空临时边峰值为 542,836，固定临时记录的使用高水位约 41.0 MiB。全局唯一表中发布了 3,913,107 个非终端节点，分配 1,677 万槽。N=13 的队列峰值升至 768,162。井字棋 62 用上发布顺序后实测最宽层为 118,111 对，单次 Apply 临时边峰值为 3,320,120，独立验收 64 升至 7,100,262 条。 [N=12 容量数据](results/diagnostics/ndd-gpu-resident/multiblock/cold12.csv) · [N=13 容量数据](results/diagnostics/ndd-gpu-resident/multiblock/cold13.csv) · [八位井字棋逐层](results/diagnostics/ndd-gpu-resident/multiblock/cube-layers62.csv)
- N=12 运行段上传 1,856 B，最后回读 40 B，模块准备时另有一次 16 B 布局描述回读。井字棋 64 一次导入 93,212 B，最后回读 48 B。N=12 的两次预初始化上下文各重复六次，排除首轮后执行墙钟中位数为 **74.9 ms**。每次仍清空表并完整构造和求解。井字棋 54 的 GPU 执行段约 70.3 ms，冷启动约 132.3 ms，已超过较小实例的冷进程预算。 [热上下文](results/diagnostics/ndd-gpu-resident/multiblock/warm12.csv) · [井字棋 54 阶段计时](results/diagnostics/ndd-gpu-resident/multiblock/cube54.csv)

### 复现

已安装本机 CUDA 驱动、NVRTC 及原生 CPU/Java 对照时，可从仓库根目录执行。较大规模的显存预算按实例预分配，执行中保持此前成功的根。

```sh
src=libraries/warpdd/ndd-gpu/resident/multiblock
out=.build/ndd-gpu/multiblock/repro
bash "$src/build.sh"
python3 "$src/experiment.py" --output "$out"
python3 "$src/experiment.py" --output "$out" --stage holdout
python3 "$src/experiment.py" --output "$out" --stage cube
python3 "$src/experiment.py" --output "$out" --stage cube-verify
```

## GPU 驻留混合 NDD 运算（2026-12-02）

执行 `Plan.md` 第七节。在同一 CUDA 上下文中按依赖提交 AND、OR、DIFF 和 EXIST，缓存区分算子、保留 DIFF 方向。定长掩码沿用原字段顺序和规范节点唯一表。NOT、XOR、IMP、EQUIV、NAND、NOR 和 ITE 可分解为驻留命令，选择字段严格位于两条静态分支之前时直接构造 ITE 节点。多位字段内的单比特 EXIST 合并两个余因子，整字段投影依次消去该字段的各位。 [命令生成](libraries/warpdd/ndd-gpu/resident/multiblock/mixed.h) · [窄域内核](libraries/warpdd/ndd-gpu/resident/multiblock/and.cu) · [八位内核](libraries/warpdd/ndd-gpu/resident/multiblock/and_wide.cu)

### 正确性

- 一、四、八位字段分别穷举 8、4,096 和 65,536 个赋值。逐中间根对照 CPU BITSET 与独立真值表，组合算子另对照原生接口。八位试验使用仓库已有的宽 BITSET 实验 CPU 构建，覆盖四个掩码字及跨字单比特投影。四位另强制哈希碰撞。GPU 校验包含 DIFF 两种顺序、跳层、缺失字段、不同请求产生同一规范根及后续 Apply。 [一位](results/diagnostics/ndd-gpu-resident/mixed/validation-mixed2.csv) · [四位](results/diagnostics/ndd-gpu-resident/mixed/validation-mixed16.csv) · [八位](results/diagnostics/ndd-gpu-resident/mixed/validation-mixed256.csv) · [强制碰撞](results/diagnostics/ndd-gpu-resident/mixed/validation-collisions.csv)
- Life 沿用仓库的 `symmetry::none`、字段顺序和降序量化。4×4 的 248 条命令和 6×4 的 348 条命令逐条对照原生 CPU BITSET，并对输入根和中间根比较 384 个固定样本，含 128 个独立生成的合法生命演化见证。6×4 在首个量化命令之前的根有 295,147,905,179,352,825,856 个全域赋值，量化结束的可达根覆盖 (2^{72}) 个全域赋值，按 24 个输出格计为 16,777,216。最终不可达图案为 **0**。GPU 中间计数保留 128 位。CPU 计数接口返回双精度，超过 (2^{53}) 的值按相对容差 (2^{-50}) 对照。 [4×4 逐根计数](results/diagnostics/ndd-gpu-resident/mixed/prefix-life4x4.csv) · [6×4 逐根计数](results/diagnostics/ndd-gpu-resident/mixed/prefix-life6x4.csv)
- Apply OR 64 从两份发布版 BDD 文件导入八位字段，解数为 **7,447,876,800,896,896**，另对 4,096 个固定样本检验两输入函数的并集。RelProd 选取 44 位实例的 Next 和 Prev。两条路径共用原始关系、状态集、量化集合及相邻变量重命名，输出各 **2,104,098,963,720**。各自的 GPU 输出图导回 CPU BITSET，与原生参考求 XOR 后计数均为 0。 [Apply OR](results/diagnostics/ndd-gpu-resident/mixed/validation-apply64.csv) · [Next](results/diagnostics/ndd-gpu-resident/mixed/validation-relprod-next.csv) · [Prev](results/diagnostics/ndd-gpu-resident/mixed/validation-relprod-prev.csv)

### Game of Life 性能验收

| 网格 | GPU 冷进程 | CPU BDD，6 worker | CPU BITSET，6 worker | 串行 NDD | 相对最快 CPU NDD |
|---|---:|---:|---:|---:|---:|
| 4×4 | 0.347 s | 1.147 s | 1.270 s | 1.327 s | 3.31× |
| 6×4 | **0.660 s** | 11.474 s | 13.001 s | **9.874 s** | **14.96×** |

所有项均为五次交错独立冷进程的墙钟中位数。6×4 的五次 GPU 墙钟为 0.597–0.710 s，与当轮最快的串行 NDD 逐轮比为 13.91–16.45×，五轮均达到 1.20× 门槛。两种网格的全部 40 次冷进程均得到预期解数 0。 [4×4 逐次数据](results/diagnostics/ndd-gpu-resident/mixed/cold-life4x4.csv) · [6×4 逐次数据](results/diagnostics/ndd-gpu-resident/mixed/cold-life6x4.csv)

- 6×4 的 GPU 准备中位数为 160.2 ms，执行墙钟为 445.8 ms。OR 命令为 47.7 ms，EXIST 命令为 226.3 ms，整个 Apply 及投影命令窗口为 371.8 ms。EXIST 包含设备内发起的分支 OR，阶段计时含提交间隔。两次预初始化上下文分别执行六轮，排除各自第一轮后，执行墙钟中位数为 356.2 ms。每一轮均重新上传输入和求解。 [冷进程阶段](results/diagnostics/ndd-gpu-resident/mixed/cold-life6x4.csv) · [预初始化上下文](results/diagnostics/ndd-gpu-resident/mixed/warm-life6x4.csv)
- 6×4 预留 3.67 GiB，发布 9,761,360 个节点（含两个终端），累计展开 21,933,697 个未缓存的子问题。单字段队列峰值为 71,708，单命令跨字段待归约记录峰值为 717,907。执行段经 3 次上传传送 37,336 B，完成后 1 次同步回读 40 B，准备阶段另回读 16 B 模块布局。 [显存与传输数据](results/diagnostics/ndd-gpu-resident/mixed/cold-life6x4.csv)
- 下一轮优先优化 **投影**。6×4 的 EXIST 约占设备命令窗口的 61%，同时整场预留 3.67 GiB。下一项对照应在相同输入和量化次序上测量投影批次可重用的缓存与节点空间。44 位关系乘积的融合减少了节点，但单线程递归的栈开销和冷启动使 CPU 仍更快。组合 ITE 的现有小域数据支持先保留分解实现。 [Life 计时](results/diagnostics/ndd-gpu-resident/mixed/cold-life6x4.csv) · [融合与分阶段对照](results/diagnostics/ndd-gpu-resident/mixed/cold-relprod-next.csv) · [ITE 逐命令数据](results/diagnostics/ndd-gpu-resident/mixed/operators256.csv)

### Apply、关系乘积和 AND 回归

每种性能配置运行五次独立冷进程，在相邻轮次反转配置顺序。墙钟含进程启动、输入构造或重建、求解、计数和退出。GPU 使用 32 块、每块 128 线程，窄层阈值为 0，这组参数沿用既有 AND 设置并先通过 4×4 验证。阶段时间单列 CUDA 事件口径。 [调度、构建和输入摘要](results/diagnostics/ndd-gpu-resident/mixed/metadata-other.json)

| 负载 | GPU 冷进程中位数 | 对照冷进程中位数 | 设备阶段中位数 |
|---|---:|---:|---:|
| Apply OR 64 | 176.15 ms | CPU BDD 181.73 ms，CPU BITSET 156.91 ms | GPU OR 6.72 ms，CPU BDD OR 13.50 ms，CPU BITSET OR 11.72 ms |
| RelProd 44 Next | 分阶段 354.70 ms，融合 279.33 ms | CPU BITSET 80.93 ms | 分阶段执行 209.33 ms，融合执行 103.47 ms |
| RelProd 44 Prev | 分阶段 346.34 ms，融合 282.00 ms | CPU BITSET 86.50 ms | 分阶段执行 189.68 ms，融合执行 110.15 ms |
| N-Queens 12 | 262.54 ms | 既有 GPU 281.39 ms | AND 72.00 ms |
| 八位井字棋 62 | 760.27 ms | 既有 GPU 742.01 ms | AND 478.64 ms |

- Apply OR 64 的驻留 OR 比 CPU BITSET 快 1.75×。GPU 设立上下文、构造主机输入及分配共 134.68 ms，冷进程比同轮 CPU BITSET 多 19.24 ms。GPU 上传 729,680 B，回读 48 B，预留 242.5 MiB。单次 OR 的稀疏边展开满足该实例的设备时间目标，保留四字实现。 [Apply 逐次数据](results/diagnostics/ndd-gpu-resident/mixed/cold-apply64.csv)
- Next 的分阶段和融合路径发布 67,167 与 35,935 个节点，Prev 发布 68,575 与 35,662 个节点，融合分别少 46.5% 和 48.0%。Next 的待归约队列峰值均为 1,581 项。Prev 从 1,581 降到 1,538。融合核心本身为 5.30 和 3.24 ms，剩余的大头是含重命名的 EXIST 链。融合原型单线程递归，设置 16 KiB 的 CUDA 线程栈限制，分配 NDD 显存前报告的可用显存少约 1.01 GiB。两路 NDD 显式缓冲约 48.2 MiB。 [Next 逐次数据](results/diagnostics/ndd-gpu-resident/mixed/cold-relprod-next.csv) · [Prev 逐次数据](results/diagnostics/ndd-gpu-resident/mixed/cold-relprod-prev.csv)
- N-Queens 12 的五次解数均为 14,200，墙钟中位数较既有记录低 18.85 ms。井字棋 62 的五次解数均为 56,321，墙钟中位数较既有记录高 18.26 ms，落在既有 GPU 四分位距 40.1 ms 内，本轮未观察到超过既有波动的退化。 [N-Queens 12](results/diagnostics/ndd-gpu-resident/mixed/cold-queens12.csv) · [八位井字棋 62](results/diagnostics/ndd-gpu-resident/mixed/cold-ttt62.csv)
- 八位真值表中，已共享 NOT 根后的组合 ITE 三条命令合计 1.88 ms，新增 263 个规范节点、522 条边，临时边峰值为 768。四位组合 ITE 新增 151 个节点，合计 0.27 ms。 [八位逐命令数据](results/diagnostics/ndd-gpu-resident/mixed/operators256.csv) · [四位逐命令数据](results/diagnostics/ndd-gpu-resident/mixed/operators16.csv)

### 长会话、释放与容量失败

128 个内容不同的混合批次共 1,667 条命令。每次 GC 从保留根标记，原地压紧节点与内联边，刷新唯一表和引用旧 ID 的缓存。根注册槽位单调递增，已经释放的槽位置为失效值。收集验证期间，仍有效的根和最终计数均与 CPU BITSET 一致。 [回收内核](libraries/warpdd/ndd-gpu/resident/multiblock/and.cu) · [固定预算结果](results/diagnostics/ndd-gpu-resident/mixed/session-256.csv)

| 节点上限 | 回收间隔 | 显式预留 | 最大收集后节点 / 边 | 回收总时长 |
|---|---:|---:|---:|---:|
| 1,024 | 16 条命令 | 281.2 KiB | 116 / 193 | 16.59 ms |
| 512 | 16 条命令 | 211.2 KiB | 116 / 193 | 15.88 ms |
| 256 | 4 条命令 | 176.2 KiB | 116 / 193 | 62.20 ms |

- 三组均在第 2 条命令注入待归约容量耗尽，保留第 1 条已提交结果，回收后重提并完成全部命令，最终解数为 1,024。256 节点组最大回收前节点数为 205，单次 Apply 临时记录峰值为 62，累计释放 1,684 个根槽位并回收 11,666 个节点槽位。 [1,024 节点](results/diagnostics/ndd-gpu-resident/mixed/gc-1024.csv) · [512 节点](results/diagnostics/ndd-gpu-resident/mixed/gc-512.csv) · [256 节点](results/diagnostics/ndd-gpu-resident/mixed/gc-256.csv)
- 256 节点组在完全关闭回收时完成 50 条命令后报节点耗尽，回收间隔为 16 时完成 285 条命令后报节点耗尽。两组都成功读取最后已发布根。显存预留在会话结束时释放，回收期间腾出的节点、边槽位由后续 Apply 复用。 [关闭回收](results/diagnostics/ndd-gpu-resident/mixed/session-no-gc.csv) · [回收频率不足](results/diagnostics/ndd-gpu-resident/mixed/session-insufficient-gc.csv)

### 复现

从仓库根目录运行。沿用前一节的原生 NDD、串行 NDD Java 类与宽域 CPU 构建。若三个 Java 基准入口尚未构建，先在 `suite/native` 中启用 `NDD_JAVA`，将 `NDD_WORKLOADS` 设为 `game-of-life;apply;relprod`，输出到 `.build/native-benchmarks-java`。八位 CPU 对照可用 [宽域构建脚本](libraries/warpdd/ndd-gpu/prepare-wide.sh) 生成。

```sh
src=libraries/warpdd/ndd-gpu/resident/multiblock
out=.build/ndd-gpu/multiblock/mixed-repro
bash "$src/build.sh"
python3 "$src/mixed_experiment.py" --java-home "$JAVA_HOME" --output "$out" --stage all
```

CSV 保存独立进程墙钟、逐算子和执行区间计时、显存、传输及失败状态。元数据记录设备、驱动、NVRTC、输入文件和可执行文件 SHA-256。传输列统计性能运行段。冷性能计时关闭抽样验证和逐命令诊断。 [执行器](libraries/warpdd/ndd-gpu/resident/multiblock/mixed_experiment.py) · [验证元数据](results/diagnostics/ndd-gpu-resident/mixed/metadata-validate.json)

## 一位字段投影调度与显存优化（2026-12-02）

沿用上轮 Life 的输入、字段顺序、命令依赖和逐字段量化顺序。此次验收要求 6×4 的冷进程墙钟中位数相对同批分阶段 GPU 至少加速 1.20×、显式显存预留至少减少 50%，并保持相对最快 CPU NDD 的 1.20× 门槛。参数在 4×4 选定。 [本轮参数与门槛](results/diagnostics/ndd-gpu-resident/projection/metadata-all.json)

- 6×4 的 84 条 EXIST 提交了 5,280 个字段层，其中 3,227 层为空。EXIST 展开的 20,642,009 个未缓存子问题占全链的 94.1%。另外，193 条单独的 OR 和 DIFF 的所有非空层都在 128 个请求以内。 [汇总](results/diagnostics/ndd-gpu-resident/projection/baseline-layer-summary6x4.csv) · [分层原始数据](results/diagnostics/ndd-gpu-resident/projection/baseline-layers6x4.csv.gz)
- 一位字段的协作内核把一次命令的展开与归约留在同一个网格内。活跃宽层用网格屏障保序，窄层由一个线程块完成三个归约阶段，空层在设备上跳过。显存配置单独缩小节点、缓存和逐字段临时缓冲区，保留命令级复用。用分阶段紧凑配置、仅 EXIST 用协作网格、全命令用协作网格和更小缓存分离各项影响。仅 EXIST 用协作网格时，命令启动数从 47,860 减至 26,656。全命令协作需要 348 次启动。 [设备内核](libraries/warpdd/ndd-gpu/resident/multiblock/and.cu) · [执行与显存配置](libraries/warpdd/ndd-gpu/resident/multiblock/bench.cpp)
- 4×4 每个组合五次交错冷进程，以执行墙钟中位数选窄层阈值。两种协作范围均选中 128。32 块、每块 128 线程的分阶段、仅 EXIST 协作和全命令协作分别为 200.0、141.3、67.2 ms。6×4 主配置锁定 2²⁶ 个缓存槽，另测 2²⁵ 个缓存槽。 [4×4 原始数据](results/diagnostics/ndd-gpu-resident/projection/projection-tuning4x4.csv) · [锁定参数](results/diagnostics/ndd-gpu-resident/projection/selection.json)

### 正确性与容量边界

- 4×4 的四组配置和 6×4 的五组配置都通过原生 CPU BITSET 差分。248 和 348 个 GPU 中间根的精确计数分别和上轮逐条相同，每个输入根和中间根用 384 个固定赋值检查成员关系，包含独立生成的合法演化样本。两个网格的最终不可达数均为 0。一位域混合真值表也通过协作调度。 [4×4 验证](results/diagnostics/ndd-gpu-resident/projection/projection-verified4x4.csv) · [6×4 验证](results/diagnostics/ndd-gpu-resident/projection/projection-verified6x4.csv) · [6×4 主配置逐根计数](results/diagnostics/ndd-gpu-resident/projection/prefix-6x4-gpu-all-grid.csv) · [小域验证](results/diagnostics/ndd-gpu-resident/projection/projection-mixed2-grid.csv)
- 将 4×4 的节点上限降至 2²⁰，两种调度都在完成 224 条命令后，于字段 17 报节点耗尽。最后一个已提交根均可计数，得到 2,037。 [容量对照](results/diagnostics/ndd-gpu-resident/projection/projection-capacity.csv)
- 强制哈希碰撞的一位混合真值表通过全命令协作校验。旧 CUDA 镜像通过分阶段运行。显式请求协作时，缺少内核的镜像及超过驻留容量的配置均在提交前返回对应错误。 [兼容性记录](results/diagnostics/ndd-gpu-resident/projection/compatibility.log)

### 6×4 性能验收

每种配置五次独立冷进程，相邻轮次反转配置顺序。各时间和显存为逐次数据的中位数。

| 配置 | 进程墙钟 | GPU 执行墙钟 | GPU EXIST 命令 | 显式显存 |
|---|---:|---:|---:|---:|
| GPU 分阶段 | 598.99 ms | 428.89 ms | 220.57 ms | 3.67 GiB |
| GPU 分阶段，紧凑显存 | 563.53 ms | 394.04 ms | 227.87 ms | 1.43 GiB |
| GPU 仅 EXIST 协作，紧凑显存 | 487.28 ms | 317.72 ms | 152.56 ms | 1.43 GiB |
| **GPU 全命令协作，紧凑显存** | **370.17 ms** | **206.76 ms** | **151.82 ms** | **1.43 GiB** |
| GPU 全命令协作，较小缓存 | 403.22 ms | 230.17 ms | 180.11 ms | 1.06 GiB |
| CPU 一位 BDD，6 worker | 12,365.48 ms | | | |
| CPU 一位 BITSET，6 worker | 13,620.17 ms | | | |
| 串行 NDD | 11,233.61 ms | | | |

- **主配置通过验收。** 相对本轮分阶段 GPU 的墙钟中位数达到 **1.62×**，五轮配对为 1.58–1.67×。显式显存预留减少 **61.0%**，相对最快 CPU NDD 达到 **30.35×**。40 次冷进程均得到 0。较小缓存将显存预留降至 1.06 GiB，冷墙钟比主配置增加 33.05 ms，可用于显存更紧的运行。 [冷进程逐次数据](results/diagnostics/ndd-gpu-resident/projection/projection-cold6x4.csv) · [验收计算](results/diagnostics/ndd-gpu-resident/projection/acceptance.json)
- 主配置的 EXIST 命令窗口缩短 31.2%，独立 OR 从 45.02 降至 6.09 ms。主机从开始上传到提交最后一个事件的窗口由 427.06 降至 25.01 ms。预初始化上下文各运行两组六轮，排除每组首轮后，执行墙钟由 364.97 降至 182.12 ms。GPU 各配置发布 9,761,360 个节点、峰值待归约记录为 717,907。运行段共三次上传，合计 37,336 B，最终同步回读 40 B 一次。 [冷进程阶段](results/diagnostics/ndd-gpu-resident/projection/projection-cold6x4.csv) · [预初始化上下文](results/diagnostics/ndd-gpu-resident/projection/projection-warm6x4.csv)
- N-Queens 12 和八位井字棋 62 按原分阶段路径各复测五次，全部得到 14,200 和 56,321。墙钟中位数分别为 262.61 和 703.90 ms。上轮对应值为 262.54 和 760.27 ms。 [N-Queens 12](results/diagnostics/ndd-gpu-resident/projection/projection-queens12.csv) · [八位井字棋 62](results/diagnostics/ndd-gpu-resident/projection/projection-ttt62.csv)

### 复现

沿用前一轮的原生 CPU 与 Java 对照构建。构建协作内核需要含 `crt` 和 `cooperative_groups.h` 的 CUDA 设备头文件，运行时检查设备的协作启动能力及线程块驻留上限。直接运行 `bench` 时，Life 可用 `32 128 --compact-life --all-grid` 启用本轮优化，附加 `--cache-log2 25` 选择低显存配置。

```sh
src=libraries/warpdd/ndd-gpu/resident/multiblock
out=.build/ndd-gpu/multiblock/projection-repro
NDD_CUDA_DEVICE_INCLUDE=/path/to/cuda/include bash "$src/build.sh"
python3 "$src/projection_experiment.py" --java-home "$JAVA_HOME" --output "$out"
```

## 整条命令链、字段重分组与 GPU BDD 判空

RTX 4070 上的 cooperative kernel 可直接读取显存指令并依次发布结果根。Life 6×4 从 348 次启动减到一次，七轮冷进程中位数从 391.24 到 386.17 ms，主机命令提交从 0.988 到 0.046 ms，暖执行从 192.79 到 200.01 ms。构图、最后计数和回读独立计时。4×4 和 6×4 逐根计数与旧路径相同。N 皇后 12 和井字棋 62 也通过分批及整链验证。 [各配置中位数](results/diagnostics/ndd-gpu-resident/chain/medians.json) · [实验脚本](libraries/warpdd/ndd-gpu/resident/multiblock/chain_experiment.py)

保持 48 位布尔顺序，重建 N 皇后 12 的 14,200 个解。字段从四位增至八位，最终可达外层节点从 33,549 降到 16,649，边从 47,418 降到 30,494。逐边内联掩码从 94,836 增到 975,808 字节。此处只统计最终根。 [结构计数](results/diagnostics/ndd-gpu-resident/chain/queens12-fields.csv)

GPU 对原生四位 N 皇后 Apply 批次的 47,866 对标签做交集判空，中位数 bitset 4.10 µs、共享 BDD 5.62 µs。对最终图的真实十二位标签，按边出现次数独立抽取 131,072 对，warp bitset、BDD 和有序稀疏值表分别为 74.75、14.34、6.14 µs。全部结果逐项对照 CPU 掩码。每种内核预热一次、轮换测十二次；计时仅含判空，宽字段样本的配对分布来自抽样。 [原始记录](results/diagnostics/ndd-gpu-resident/chain/label-probe.csv) · [设备实现](libraries/warpdd/ndd-gpu/resident/multiblock/label_probe.cpp)

## 字段划分、真实宽层与驻留标签后端（2026-12-03）

执行 `Plan.md` 第八节。三种调度沿用逐命令、16 条一批和整链。字段实验把 N 皇后 12 的每行一字段四位布局与相邻两行一字段八位布局放在同一变长边存储和协作调度下比较。行约束、行对约束和非法列语义一致。井字棋 62 固定 `localized` 的八位胜线排序及两个固定格，分别把相同布尔变量分组为四位和八位。 [字段构造](libraries/warpdd/ndd-gpu/resident/multiblock/board.h) · [实验脚本](libraries/warpdd/ndd-gpu/resident/multiblock/field_experiment.py)

八位标签用相同外层布局比较三种存储。内联边直接保存四字掩码。共享掩码和有序稀疏值表把持久边缩为标签 ID 与子节点 ID，归约的临时边承载交集和合并后的掩码，发布时检查完整标签等价性。回收保留原输入根与最后发布根，压紧可达节点和边，重新构造规范表及标签池，再对保留根执行一次完整 AND。 [标签池](libraries/warpdd/ndd-gpu/resident/multiblock/label_pool.cuh) · [设备 Apply 和回收](libraries/warpdd/ndd-gpu/resident/multiblock/and_wide.cu)

### 字段对照

各配置五次交错独立冷进程。暖执行统计两组各六轮，排除各自首轮。可达边峰值在每个已发布前缀上独立统计，显存列为设备显式预留。

| 负载 | 字段宽度 | 冷墙钟 | 暖执行 | 中间可达边峰值 | 最终可达节点 / 边 | 显存预留 |
|---|---:|---:|---:|---:|---:|---:|
| N 皇后 12 | 4 | 280.19 ms | 62.76 ms | 490,055 | 33,549 / 47,418 | 1.80 GiB |
| N 皇后 12 | 8 | 360.60 ms | 78.12 ms | 317,874 | 16,649 / 30,494 | 4.41 GiB |
| 井字棋 62 | 4 | 393.43 ms | 146.54 ms | 3,433,261 | 52,913 / 85,568 | 2.52 GiB |
| 井字棋 62 | 8 | 796.70 ms | 504.03 ms | 4,451,514 | 25,496 / 55,837 | 5.08 GiB |

两种分组的 78 个皇后前缀逐条和原生四位 BITSET 一致，最终为 14,200。77 个井字棋前缀在两种分组间精确一致，固定样本逐根按胜线语义验证，最终为 56,321。井字棋八位布局的最终边更少，中间可达边峰值仍比四位高 29.7%。两组完整链均以四位更快，保留四位作为两例的性能配置。 [字段中位数及高水位](results/diagnostics/ndd-gpu-resident/fields/groups-medians.json) · [皇后冷数据](results/diagnostics/ndd-gpu-resident/fields/queens12-groups-cold.csv) · [井字棋冷数据](results/diagnostics/ndd-gpu-resident/fields/ttt62-groups-cold.csv)

### 标签生成与完整 Apply

选取八位布局候选边对最多的真实 GPU 层。皇后命令 69 的字段 3 产生 1,563,302 对，井字棋命令 58 的字段 4 产生 5,052,006 对。每层以固定种子无放回采样 131,072 对，预热并轮换计时十二次。每个判空结果及每个生成掩码均逐项对照 CPU。 [操作数清单](results/diagnostics/ndd-gpu-resident/fields/operand-manifest.json) · [原始时间](results/diagnostics/ndd-gpu-resident/fields/actual-label-probe.csv)

| 真实层 | 四字 bitset 判空 / 生成 | 共享 BDD 判空 / 生成 | 稀疏值判空 / 生成 |
|---|---:|---:|---:|
| N 皇后 12 | 8.19 / 44.03 µs | 10.24 / 112.62 µs | 9.22 / 25.60 µs |
| 井字棋 62 | 7.28 / 43.01 µs | 6.14 / 172.03 µs | 39.94 / 77.82 µs |

| 八位完整链 | 内联冷 / 暖 | 共享掩码冷 / 暖 | 稀疏值表冷 / 暖 | 显存预留（内联 / 共享 / 稀疏） |
|---|---:|---:|---:|---:|
| N 皇后 12 | 355.58 / 76.59 ms | 315.17 / 91.52 ms | 384.66 / 172.61 ms | 4.41 / 2.44 / 2.45 GiB |
| 井字棋 62 | 800.05 / 478.68 ms | 780.69 / 504.35 ms | 1,747.15 / 1,545.85 ms | 5.08 / 3.11 / 3.12 GiB |

共享掩码将八位显存预留分别减少 44.6% 和 38.7%，适合必须采用八位字段的显存约束场景。两例的暖执行均由内联布局领先。稀疏值表在皇后单层生成中领先，放进整链后成本增加。井字棋的 BDD 判空领先，输出完整交集掩码约为四字 bitset 的四倍耗时。共享 BDD 保留为标签探针，完整驻留后端的计时覆盖内联、共享掩码和稀疏值表。 [完整链对照](results/diagnostics/ndd-gpu-resident/fields/labels-medians.json)

回收实验中，井字棋八位从 24,707,614 条已分配边压紧至 57,092 条，包含保留输入根可达的边。共享标签从 27,482 个降到 1,249 个。六组保留已知样本和精确计数，回收后重提最后一个约束都复用了同一规范根。此原型在独立诊断的末尾执行回收，完成压紧和缓存重建后可复用设备槽位。 [内联回收](results/diagnostics/ndd-gpu-resident/fields/ttt62-inline-gc.csv) · [共享回收](results/diagnostics/ndd-gpu-resident/fields/ttt62-shared-gc.csv) · [稀疏回收](results/diagnostics/ndd-gpu-resident/fields/ttt62-sparse-gc.csv)

三种八位后端均通过混合算子穷举和 Apply OR 64 回归，包含跨字投影及精确的 7,447,876,800,896,896 个 OR 解。 [混合算子](results/diagnostics/ndd-gpu-resident/fields/mixed256-backend-regression.csv) · [Apply OR 64](results/diagnostics/ndd-gpu-resident/fields/apply64-backend-regression.csv)

### Life EXIST 宽层

6×4 的 1,481 个宽层产生 31,855,150 个查重请求和 39,578,604 次缓存槽探测，约为每请求 1.24 次。11,239,975 个请求命中缓存或已排入同一队列。规范表命中 10,220,450 次，另有 384,571 次批内归并，共发布 8,632,680 个节点。分阶段诊断的展开、准备、规范候选去重和发布窗口分别合计 103.57、39.54、22.88 和 31.02 ms。窗口包含诊断调度开销。 [宽层计数](results/diagnostics/ndd-gpu-resident/fields/life6-wide-exist.csv) · [完整分层原始数据](results/diagnostics/ndd-gpu-resident/fields/life6-layers.csv.gz)

同一最终构建复测三种协作调度。6×4 七次冷进程的中位数分别为 402.53、393.54、393.71 ms，暖执行分别为 188.94、185.79、190.49 ms。整链把主机直接提交由 1.114 ms 降到 0.046 ms，暖执行未见进一步收益。4×4 和 6×4 的逐前缀计数与投影轮相同，并复测 N 皇后 12、井字棋 62。保留三种调度作为对照。 [调度中位数](results/diagnostics/ndd-gpu-resident/fields/chain/medians.json) · [Life 冷数据](results/diagnostics/ndd-gpu-resident/fields/chain/life6-cold.csv)

### 复现

从仓库根目录运行。设备头文件和 CPU 参考构建沿用投影轮。宽层原始操作数生成到 `.build/ndd-gpu/multiblock`，采样种子、命令编号、字段编号和文件摘要记录在操作数清单中。命令和字段编号从零起始。

```sh
src=libraries/warpdd/ndd-gpu/resident/multiblock
out=.build/ndd-gpu/multiblock/fields-repro
NDD_CUDA_DEVICE_INCLUDE=/path/to/cuda/include bash "$src/build.sh"
python3 "$src/chain_experiment.py" "$out/chain"
python3 "$src/field_experiment.py" "$out" --stage groups
python3 "$src/field_experiment.py" "$out" --stage labels
python3 "$src/field_experiment.py" "$out" --stage profile
```

## NDD 扩展性对比分支（2026-12-03）

在 `ndd-performance` 比较串行 NDD、6 worker 原生 CPU 并行 NDD 和 GPU NDD。首轮覆盖 17 档、51 次独立冷进程，49 次通过解数校验。N-Queens 14 的 GPU、CPU 并行和串行墙钟分别为 2.703、44.322、145.203 s，三种实现均得到 365,596 解。井字棋 64 个自由格分别为 0.552、6.413、11.091 s，均得到 136,288 解。

GPU 配置按前期数据为每个工作负载选择。N-Queens 使用紧凑二进制列及协作调度，N=14 分为 14 个首行分区。井字棋使用四位内联标签和固定的八位局部性胜线次序。Life 使用一位字段及紧凑协作调度。7×4 先导耗尽原临时队列，正式配置扩大队列后以 0.629 s 求得 0。两种 CPU 实现均达到 300 s 限时。

首轮采用每任务一份测量 CSV 与静态图目录，离线浏览器包含墙钟、峰值主机 RSS、显存预留和相对串行加速比。早期跨图库发布文件可从 `main` 查阅。 [分支说明](README.zh-CN.md)

独立构建树复测 N-Queens 8、Tic-Tac-Toe 54 和 Life 4×4，三种后端共九项均得到预期解数。冒烟构建复用了已下载的 Lace、Sylvan 和 Java 依赖。本机缺少 Ninja 时使用 Make。

### Life CPU 缓存、井字棋扩档与图表验收（2026-12-03）

- Life 7×4 原配置两种 CPU 实现均超时 300 s，仅将预算由 2 GiB 提至 8 GiB 的两项对照均超时 125 s。串行线程转储定位到递归 AND 与节点唯一表查找。保留 2 GiB 预算与原回收设置，串行算子缓存从 2¹⁷ 增至 2²¹ 项，原生共享算子缓存从 2¹⁸ 增至 2²² 项，试跑分别为 22.487 s 和 22.419 s。配置应用于全部 Life 尺寸，每项复测三次。6×4 的串行、CPU 并行、GPU 中位数分别为 8.119、10.099、0.393 s，7×4 为 18.654、18.483、0.617 s，均得到 0。串行和六 worker 配置分别增长 2.30× 和 1.83×。Life 的单比特 Apply 与 EXISTS 走原生调用线程快路径。 [缓存对照和 JVM 栈](results/diagnostics/life-cpu-cache/README.md) · [Life 实测](results/game-of-life/metrics.csv)
- 井字棋新增 64 个自由格、恰有 22 个 X 的一档，沿用原棋盘与胜线次序。串行 102.539 s，六 worker 36.600 s，GPU 1.823 s，均得到 9,734,400。串行使用 16 GiB JVM 上限和 1,000 万节点的初始回收阈值。GPU 沿用四位内联标签并按实测峰值扩大节点、缓存及临时空间，最终预留 7.64 GiB。GPU 通过 77 步及固定样本校验。 [井字棋实测](results/tic-tac-toe/metrics.csv) · [验证输出](results/logs/tic-tac-toe/64-X22/NDD-GPU-verify.out)
- 静态图与离线浏览器复用 `main` 发布渲染器。各任务绘制线性和对数运行时间、线性和对数峰值 RSS、累计创建节点、驻留节点。两张 RSS 图均以虚线叠加 GPU 显存预留。用 `main` 的井字棋输入比较共享渲染器，六张输出逐像素一致。发布矩阵共 78 条冷进程记录，全部通过解数校验。N-Queens 和原有 21-X 档沿用首轮记录。 [图表](results/README.md) · [逐次 CSV](results/metrics.csv) · [运行配置](results/run.json)

### 扩展到 11 项基准（2026-12-03）

扩展矩阵按原规模系列延伸，选入 Hamiltonian Cycle、Knight's Tour、CNF、Picotrav、QBF、Apply、RelProd 和 McNet。CPU 保留原工作负载入口及 6 worker 配置，选择可核对解数的输入。GPU 在 Apply 上复用驻留式八位标签和输入重建，在 RelProd 上复用分阶段的合取、量化和变量重命名。其余六项按输入结构实现专用设备路径，具体求解语义与可比口径见结果说明。 [扩展矩阵](suite/ndd_extended.py)

- 发布 11 项、58 个实例、358 条冷进程记录，全部通过各自的校验。八项新增基准的最大档均超过 main。新 GPU 档及 CPU QBF、Apply、RelProd 每点测三次，其余新增 CPU 档每点测一次。主要结果去掉节点计数与节点图，每项保留运行时间及峰值 RSS 的线性和对数图。 [图表](results/README.md) · [原始结果](results/metrics.csv)
- Hamiltonian Cycle 13×4 首跑在边数组扩容时触及 4 GiB Java 堆，8 GiB 复跑得 24,794 解。QBF 4,096 对变量的两种 CPU 入口在 QCIR 参数长列表匹配时触发正则栈溢出，改用按括号截取列表后复跑整个系列，全部通过。 [首次失败记录](results/diagnostics/extended-scales/initial-failures.csv)
- Apply 72 位 OR 依据实际工作集调整驻留缓冲，将显存预留从 3,542.0 MiB 降到 41.4 MiB，冷墙钟中位数从 0.284 s 降到 0.186 s。RelProd 对照不同协作块数后，60、62 位使用单块长链，50、56 位保留 32 块短链。该工作负载的冷进程 CPU 时间更短。 [GPU 实现、调参与最大档结果](results/diagnostics/extended-scales/README.md)
- 在独立构建树重新构建八项 CPU 入口，16 次冒烟测试通过。原有三个工作负载各复测一个 CUDA 点，并复查 QBF 的真、假示例及 GPU 的不可满足 CNF 和不等价 BLIF 输入。 [运行配置](results/run.json)

### 串行最大档低于 10 秒的工作负载扩档（2026-12-03）

按上一版串行冷墙钟和各操作系列的最大规模筛选出 QBF、Apply、RelProd、McNet。QBF 扩到 6,144 对变量，Apply 扩到 224 个变量并保留 AND、OR，RelProd 扩到 128 位状态并保留 Next、Prev，McNet 扩到 80 个独立开关。各档沿用同一输入生成系列，旧档沿用上一版测量。 [扩档口径](results/diagnostics/upper-scales/README.md)

- QBF 串行 4 GiB 堆在新增档耗尽，调整为 12 GiB 后通过。六 worker 版把固定上限同步提高至 16,384 个单比特字段，JNI 和 Java 适配器使用同一配置值。
- Apply 144 串行原配置达到 150 秒时限。扩大算子缓存后，AND 和 OR 的串行先导都在 2 秒内完成。224 位 OR 初始的六 worker 配置超时 90 秒，扩大算子缓存后通过。GPU 192 位 OR 首测达到 pending-pair 容量，按测得的队列和边峰值调整缓冲后通过 192、224 两档。
- 新增大模型计数覆盖原 64 位输出上限。CPU 保留原数值计数并完整输出十进制，Apply 和 RelProd 用约定误差核对。GPU Apply 和 RelProd 在已构造图上执行 256 位精确计数，McNet 也使用宽整数计算可达与死锁计数。 [首次失败与参数](results/diagnostics/upper-scales/initial-failures.csv)
- 新增 20 个实例、156 条通过校验的冷进程记录，发布矩阵现为 78 个实例、514 条记录。最大档串行墙钟分别为 QBF 18.514 s、Apply 224 位 OR 13.031 s、RelProd 128 位 Next 0.410 s、McNet 26.153 s。RelProd 最大档仍是串行冷进程最快。18 条原有档位回归均通过。 [最大档结果](results/diagnostics/upper-scales/README.md) · [全部图表](results/README.md)
## GPU NDD 单后端极限测试（2026-12-03）

独立测试在 RTX 4070 上运行，从 N-Queens 8 和 Life 4×4 开始。N-Queens 每档增大棋盘边长，Life 固定四列并逐档加一行，保留一圈自由前态边界。每档计冷进程墙钟，首轮的 500 秒限时覆盖该档所有分区。显存为 CUDA 显式预留，主机峰值 RSS 由 Linux 进程资源统计取得。 [独立图集](results/README.md#gpu-ndd-scaling-limits)

- N-Queens 从 17 起使用五位列编码。先枚举合法前缀，通过镜像权重覆盖所有首行列号，再用驻留 Bitset NDD 计数。将每个支点行与后续行的关系编成一个 NDD 约束后，15 和 16 分别降至 2.349 秒与 13.856 秒。17 用时 147.931 秒，精确得到 95,815,104 解。18 的三行前缀配置先触及固定节点区，四行前缀配置实测达到 500 秒。
- Life 先通过扩充节点区完成 8×4。紧凑节点在最终投影后计数，队列按字段实际需求从共享分块池取空间，紧凑待处理记录从 16 字节缩到 8 字节。10×4 从定期回收方案的 133.915 秒降至 9.916 秒，最终减少队列查询后复跑为 8.116 秒，各轮均得到 0 个无前驱状态。
- Life 11×4 的共享队列在预留 11,018.4 MiB 的配置下耗尽。回收、正向投影和逐行投影重试均触及容量。进一步扩容所需的 12,397.6 MiB 超过 RTX 4070 的 12,282 MiB 总显存，分配前终止。N-Queens 18 超时前最后一次进度上报为 9,024 / 18,132 个前缀。
- 两项均发布时间和内存的线性与对数图。内存图用虚线叠加 GPU 显存预留，CSV 保留各次失败、资源预算和日志。 [图表与测量口径](results/README.md#gpu-ndd-scaling-limits) · [逐次数据](results/gpu-limits/metrics.csv)
- N-Queens 18 以同一构建和四行前缀配置无时限复测。18,132 个前缀在 1,085.151 秒内全部完成，得到 666,090,624 解，显存预留 3,744.0 MiB，主机峰值 RSS 127.8 MiB。图中使用完整实测点，原 500 秒超时留在 CSV。 [完整运行日志](results/gpu-limits/logs/nqueens/18/stars-4-uncapped.err)

## GPU 决策图库研发迁移至 WarpDD

驻留式 NDD、早期 CUDA 卸载和查询实验已移入 WarpDD 的 `ndd` 分支。本仓库以 `libraries/warpdd` 固定参测版本 `c9ac8a3`，继续管理任务输入、CPU 适配器、测量和图表。WarpDD 支持独立 CUDA 构建，也可通过 `NDD_BENCHMARK_ROOT` 接入完整任务集和 CPU 参照。 [WarpDD](https://github.com/TelosCheney/WarpDD) · [架构设计](libraries/warpdd/DESIGN_NOTES.md)

独立构建通过 N=8 穷举、真值表、强制碰撞和会话回收校验。四位真值表递归导入显式设置 CUDA 栈后通过校验。基准库使用子模块构建后，11 项 GPU 任务各通过一个实例，N-Queens 8 的串行 CPU、六 worker CPU 和 GPU 均得到 92 解。早期四字掩码 CUDA 卸载的冒烟测试和 32,768 赋值校验也通过。
