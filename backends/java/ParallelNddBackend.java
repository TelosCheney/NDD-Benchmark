import org.ants.jndd.parallel.NDDNode;
import org.ants.jndd.parallel.ParallelNDD;
import org.ants.jndd.parallel.ParallelNDDConfig;

public final class ParallelNddBackend implements JavaBackend {
    private final ParallelNDD engine;
    private final int width;
    private final boolean nativeIte;

    public ParallelNddBackend(int variables, int width, int memoryMiB) {
        this.width = width;
        nativeIte = !"scalar".equals(System.getenv("NDD_BENCH_PARALLEL_ITE"));
        int workers = Integer.parseInt(System.getenv("NDD_BENCH_WORKERS"));
        int gcInterval = Integer.parseInt(System.getenv().getOrDefault("NDD_BENCH_PARALLEL_GC_INTERVAL", "128"));
        int cacheEntries = Integer.parseInt(System.getenv().getOrDefault("NDD_BENCH_PARALLEL_CACHE_ENTRIES", "262144"));
        ParallelNDD.Backend labels = ParallelNDD.Backend.valueOf(
                System.getenv().getOrDefault("NDD_BENCH_PARALLEL_LABELS", "BDD"));
        ParallelNDD.Field[] fields = new ParallelNDD.Field[(variables + width - 1) / width];
        for (int i = 0; i < fields.length; ++i) {
            fields[i] = new ParallelNDD.Field(Math.min(width, variables - i * width), labels);
        }
        ParallelNDDConfig config = new ParallelNDDConfig(workers, (long) memoryMiB << 20,
                cacheEntries, 4, 2, 4, gcInterval, true, false, true, true);
        engine = new ParallelNDD(config, fields);
    }

    public Object constant(boolean value) { return engine.constant(value); }
    public Object variable(int index) { return engine.literal(index / width, index % width, true); }
    // Operations already return an owned root. Bridge only needs an extra reference for a copy.
    public Object retain(Object value) { return value; }
    public Object copy(Object value) { return ((NDDNode) value).retain(); }
    public void release(Object value) { ((NDDNode) value).close(); }
    public Object and(Object a, Object b) { return engine.and((NDDNode) a, (NDDNode) b); }
    public Object or(Object a, Object b) { return engine.or((NDDNode) a, (NDDNode) b); }
    public Object not(Object a) { return engine.not((NDDNode) a); }
    public Object ite(Object variable, Object high, Object low) {
        if (!nativeIte) return JavaBackend.super.ite(variable, high, low);
        return engine.ite((NDDNode) variable, (NDDNode) high, (NDDNode) low);
    }
    public Object exists(Object value, int variable) {
        if (width != 1) throw new IllegalStateException("Quantification needs single-bit fields");
        return engine.exist((NDDNode) value, variable);
    }
    public double count(Object value) { return engine.satCount((NDDNode) value); }
    public long nodes(Object value) { return engine.nodeCount((NDDNode) value); }
    public long[] counters() {
        ParallelNDD.Stats stats = engine.stats();
        System.err.printf("PNDD_TASKS %d %d %d %d%n", stats.tasks, stats.stolenTasks,
                stats.collections, stats.externalRuns);
        return new long[] {stats.nodesCreated, stats.labelsCreated, stats.nodesLive, stats.labelsLive};
    }
    public void close() { engine.close(); }
}
