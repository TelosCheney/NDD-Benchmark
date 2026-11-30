# 共享 C++ 任务基础设施

`common/` 包含适配器接口、输入读取、计时和 JSON 输出。CMake 从各任务目录直接编译实现，通过 `entry.cpp.in` 为所选后端生成入口。

迁入的源码、适配器和样例来自 BDD Benchmark `3c521e16ada406d37ae5f960096a567a41df33b9`，骑士巡游保留 `b29ff3c906bf9e1a00a2f6a2db00894ff8cb6e1c` 的合法移动规则。迁入时保留当时工作负载包含的改动，如亚毫秒计时、Tic-Tac-Toe 的布局选择和 N-Queens 的逐对约束构造。 [许可证](LICENSE.md) · [上游作者](UPSTREAM-AUTHORS.md)
