import java.util.ArrayDeque;
import java.util.HashSet;
import java.util.Set;
import org.ants.jndd.diagram.NDD;

public final class SoABackend implements JavaBackend {
    private final int width;

    public SoABackend(int variables, int width, int memoryMiB) {
        this.width = width;
        int nodeLimit = Integer.parseInt(System.getenv().getOrDefault("NDD_BENCH_SERIAL_NODES", "100000000"));
        int cacheEntries = Integer.parseInt(System.getenv().getOrDefault("NDD_BENCH_SERIAL_CACHE_ENTRIES", "131072"));
        NDD.initNDD(nodeLimit, cacheEntries, Math.max(100_000, variables * 32), 100_000);
        for (int i = 0; i < variables; i += width) NDD.declareField(Math.min(width, variables - i));
        NDD.generateFields();
    }

    public Object constant(boolean value) { return value ? NDD.getTrue() : NDD.getFalse(); }
    public Object variable(int index) { return NDD.getVar(index / width, index % width); }
    public Object retain(Object value) { return NDD.ref((Integer) value); }
    public void release(Object value) { NDD.deref((Integer) value); }
    public Object and(Object a, Object b) { return NDD.and((Integer) a, (Integer) b); }
    public Object or(Object a, Object b) { return NDD.or((Integer) a, (Integer) b); }
    public Object not(Object a) { return NDD.not((Integer) a); }
    public Object exists(Object value, int variable) {
        if (width != 1) throw new IllegalStateException("Quantification needs single-bit fields");
        return NDD.exist((Integer) value, variable);
    }
    public double count(Object value) { return NDD.satCount((Integer) value); }
    public long nodes(Object value) {
        Set<Integer> seen = new HashSet<>();
        ArrayDeque<Integer> pending = new ArrayDeque<>();
        pending.push((Integer) value);
        while (!pending.isEmpty()) {
            int node = pending.pop();
            if (!seen.add(node) || NDD.isTerminal(node)) continue;
            for (int i = 0; i < NDD.getEdgeCount(node); i++) pending.push(NDD.getEdgeTarget(node, i));
        }
        return seen.size();
    }
    public long[] counters() {
        return new long[] {NDD.getTotalCreated(), NDD.getLabelTotalCreated(),
                           NDD.getNodeCount(), NDD.getLabelNodeCount()};
    }
}
