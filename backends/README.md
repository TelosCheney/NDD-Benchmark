# Benchmark 后端适配器

- `native/` 将 BuDDy、CUDD、Sylvan、OxiDD、Adiar 及进程内 JNI 接到同一 C++ 任务接口。
- `java/` 将测试调用转发给 NDD、NDD-Origin、NDD-Parallel、JDD、JavaBDD、JSylvan 和 .NET bridge。
- `native/ndd-parallel/` 构建并行 NDD 的 JNI 库和 N-Queens 原生入口。
- `dotnet/` 用 .NET host 启动 DecisionDiagrams。

[各库实现本体](../libraries/README.md) · [共享 C++ 任务接口](../suite/native/common/adapter.h)
