# 决策图库本体

| 参测名称 | 实现目录 |
| --- | --- |
| NDD（NDD-SoA） | [ndd](ndd/src/main/java/org/ants/jndd/) |
| NDD-Parallel | [ndd-parallel](ndd-parallel/native/) 的 C 核心和 [JNI 绑定](ndd-parallel/src/main/java/org/ants/jndd/parallel/) |
| NDD-GPU | [WarpDD](warpdd/) 的 `ndd` 分支，[架构设计](warpdd/DESIGN_NOTES.md) |
| WarpDD（GPU ROBDD） | [warpdd-bdd](warpdd-bdd/) 固定到 WarpDD `main` 的独立 CUDA ROBDD 实现 |
| NDD-Origin | [ndd-origin](ndd-origin/src/main/java/org/ants/jndd/) |
| JDD | [jdd](jdd/src/jdd/) |
| JavaBDD、JavaBDD-C | [javabdd](javabdd/net/sf/javabdd/)，C 模式用该树内的 BuDDy JNI |
| JSylvan | [jsylvan](jsylvan/src/main/)；构建 JNI 时将匹配的 Sylvan v1.4.1 放入 `.build/jsylvan-native/` |
| DD-BDD | [decisiondiagrams](decisiondiagrams/DecisionDiagrams/) |
| BuDDy | [buddy](buddy/) |
| CUDD | [cudd](cudd/) |
| Sylvan | [sylvan](sylvan/) |
| OxiDD-BDD | [oxidd](oxidd/) |
| Adiar-BDD | [adiar](adiar/) |

原生库以子模块固定版本。`blifparse` 和 `pugixml` 是 Picotrav 和 McNet 的解析依赖。Java 和 .NET 源码快照来自原 N-Queens 仓。基准的 NDD 子模块锁定到上游 `main` 的测量提交。原版 NDD 单独保留。 [XJTU-NetVerify/NDD](https://github.com/XJTU-NetVerify/NDD)。

任务适配器与实现目录分别维护。 [适配器](../backends/README.md)
