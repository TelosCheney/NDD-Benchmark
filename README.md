# NDD Benchmark

NDD 第二篇论文的决策图 benchmark。总仓维护公共后端、实例、构建和测量协议。NQueens 保留原项目作为子仓，新增任务各有自己的子仓与运行入口。

| 子仓 | 任务 |
| --- | --- |
| [nqueensBenchmarkDDs](nqueensBenchmarkDDs) | N-Queens 以及原始实验结果 |
| [tic-tac-toe](tic-tac-toe) | 4×4×4 无获胜线终局计数 |
| [game-of-life](game-of-life) | Garden of Eden |
| [hamiltonian-cycle](hamiltonian-cycle) | 普通网格哈密顿回路 |
| [knights-tour](knights-tour) | 开放式骑士巡游 |
| [cnf](cnf) | CNF 编译到 DD |
| [picotrav](picotrav) | 电路等价验证 |
| [qbf](qbf) | QCIR 量化布尔公式 |
| [apply](apply) | 序列化 BDD 上的 AND 和 OR |
| [relprod](relprod) | 状态与转移关系的 Next 和 Prev |
| [mcnet](mcnet) | PNML 和 BNET 的可达性及死锁 |

任务来源为 [BDD Benchmark](https://github.com/SSoelvsten/bdd-benchmark/tree/3c521e1)、[OxiDD TACAS 2024](https://pure.tue.nl/ws/portalfiles/portal/349782828/978-3-031-57256-2_13.pdf)、[OxiDD Next-Gen](https://zenodo.org/records/13923989)、[Adiar TACAS 2022](https://ssoelvsten.github.io/publications/2022.TACAS.pdf)、[NFM 2023](https://ssoelvsten.github.io/publications/2025.phd_thesis.pdf)、[ATVA 2023](https://arxiv.org/abs/2307.04488)、[VMCAI 2026](https://arxiv.org/html/2408.14216#S5) 和 [Adiar 模型检查](https://arxiv.org/html/2505.11229#S4)。Apply 微基准使用 [Pastva 和 Henzinger](https://zenodo.org/records/7958052) 的数据格式。

## 构建与运行

工作区本地 bare remotes 在 `../NDD-Benchmark-repos/`。在同一台机器上重新克隆时，Git 命令只对这次克隆允许本地 submodule URL。

```sh
git -c protocol.file.allow=always clone --recurse-submodules \
    /home/cheney/NDD-Benchmark-repos/NDD-Benchmark.git
cd NDD-Benchmark
docker build -t ndd-benchmark-toolchain:local .
scripts/bootstrap_dotnet
scripts/container python3 scripts/run_benchmarks.py \
    --benchmark tic-tac-toe game-of-life hamiltonian-cycle \
    --targets NDD NDD-Origin BuDDy OxiDD-BDD
scripts/container python3 scripts/plot_results.py \
    --input results/smoke/metrics.csv --output results/smoke/figures
```

`scripts/container` 默认给套件 16 GiB 内存并关闭容器 swap。主机已有完整工具链时也可直接执行 Python 脚本。Dockerfile 固定 Rust 和 cbindgen 版本，`scripts/bootstrap_dotnet` 将 .NET 8 SDK 安装到当前 checkout 的 `.build/dotnet`，只在运行 DD-BDD 或 DD-CBDD 时需要。构建目录与数据目录可在同一个 checkout 内复用。

每个子仓均提供 `scripts/run`。例如，从总仓运行 `scripts/container tic-tac-toe/scripts/run --targets NDD BuDDy`。结果默认写到该子仓对应的 `results/smoke/` 或 `results/paper/`。从总仓运行 `--profile paper` 时，结果默认写到 `results/paper/`。追加 `--instance` 可按实例 ID 选择子集，追加 `--no-build` 可复用已构建的工作负载可执行文件。

## 实验设置

- `NDD` 使用 NQueens 子仓中的 `NDD-SoA`，标签模式为 `BOOLEAN_BDD`。`NDD-Origin` 使用其中的 `NDD` 原版。主矩阵也包含 BuDDy、CUDD、Sylvan、JDD、JavaBDD-C、JavaBDD、JSylvan、DD-BDD、DD-CBDD、OxiDD-BDD、OxiDD-BCDD、Adiar-BDD、LibBDD 和 CAL。ZDD 可通过 `--targets Adiar-ZDD CUDD-ZDD OxiDD-ZDD` 追加。当前 Game of Life 的 ZDD 存在量化路径由 Adiar 提供。CUDD 和 OxiDD 的上游 ZDD 适配器在这个任务标记为 `unsupported`。
- 所有后端走同一份 C++ 任务模板。Java 后端通过进程内 JNI 调用，DecisionDiagrams 经进程内 JNI 和 .NET host 调用。主表应披露这两条调用路径及其开销。关闭动态重排。两版 NDD 使用相同字段配置，需逐位量化的任务使用单比特字段。关系积通过合取、量化和等式关系投影完成变量映射。
- Hamiltonian 主表用 binary，ZDD 附表用 time。历史 Knight’s Tour 的 one-hot 编码在 BDD 测试中达到限时，BDD/NDD 改用每个时间步的二进制位置。ZDD 仍使用历史 one-hot 编码，耗时应按编码分别报告。
- smoke 默认为单线程、1 次、60 秒。paper 默认为单线程、5 次、500 秒和 12 GiB 的后端配置。用容器提供额外进程组内存上限。多线程测试单独指定 `--workers`；外存测试单独指定 `--memory-mib` 和输出目录。进程峰值 RSS 用 GNU time 采集，容器内存上限覆盖整个容器。
- `metrics.csv` 保留单次状态及运行时间，`logs/` 有原始输出和命令。上游计算时间的分辨率为毫秒，CSV 中的 0 秒表示低于该分辨率。Apply 和 RelProd 单列图重建。节点列分开描述结果根可达节点、驻留节点和累计创建量。原生库只输出有可用统计的列；NDD 的外层和标签节点分列。图和汇总 CSV 给出成功运行的中位数及四分位距，失败状态和缺失值保留在原始 CSV。超时的 RSS 仅在测量进程及时刷新时可用。
- 计数在 CSV 中按十进制文本保留。Java 接口及若干原生接口使用浮点计数，大域的未知结果按可能近似标注。Origin 的计数会调用底层 BDD 转换，`count_sec` 单列这一阶段。

## 正式数据

```sh
python3 scripts/fetch_data.py qbf mcnet epfl
python3 scripts/fetch_data.py oxidd --data-dir .data/oxidd --import-dir /path/to/archives
python3 scripts/fetch_data.py apply relprod --import-dir /path/to/archives
```

- QBF 归档来自固定的 Q-Sage 提交并校验 SHA-256，共 102 个 QCIR。McNet 下载 MCC 公开 PNML，选取每族三份最小模型和能匹配到的论文实例。EPFL 备选数据来自固定提交。
- OxiDD 的源码归档按 artifact 公布的 MD5 核对，并从中导入预处理 CNF 和 EPFL。对这份归档应使用独立的 `--data-dir`，以便与 EPFL 备选数据分开。runner 的 `--data-dir` 指向实际使用的输入目录。
- Pastva 数据按官方 TSV 选样，将每个二元组写成 `apply/pairs.json` 内的 `[实例 ID, 左图相对路径, 右图相对路径]`。Adiar 的外部数据先解包到导入目录的 `relprod/`，导入器在每个 `relation.bdd` 的同目录配对各个 `states*.bdd`。
- 跑分保留每个输入文件的 SHA-256。公开归档之外，本地 fixture 可以离线执行。paper profile 会提示缺少的数据集。已下载并核验 Q-Sage、MCC 和 EPFL，当前运行环境的 Zenodo 归档请求返回 HTTP 403，可用 `--import-dir` 从本地副本导入。

## 输出

每个 workload 的小实例可用于检查安装和对照结果。正式的规模扫描和多线程结果应保留独立输出目录。论文图使用本套件同一批生成的结果 CSV，历史 NQueens 图可在原子仓中查看。
