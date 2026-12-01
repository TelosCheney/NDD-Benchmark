import java.util.ArrayDeque;
import java.util.Collections;
import java.util.IdentityHashMap;
import java.util.Set;
import org.ants.jndd.diagram.NDD;

public final class OriginBackend implements JavaBackend {
    private final int width;

    public OriginBackend(int variables, int width, int memoryMiB) {
        this.width = width;
        jdd.bdd.NodeTable.mkCount = 0;
        NDD.initNDD(100_000_000, Math.max(100_000, variables * 32), 100_000);
        for (int i = 0; i < variables; i += width) NDD.declareField(Math.min(width, variables - i));
    }

    public Object constant(boolean value) { return value ? NDD.getTrue() : NDD.getFalse(); }
    public Object variable(int index) { return NDD.getVar(index / width, index % width); }
    public Object retain(Object value) { return NDD.ref((NDD) value); }
    public void release(Object value) { NDD.deref((NDD) value); }
    public Object and(Object a, Object b) { return NDD.and((NDD) a, (NDD) b); }
    public Object or(Object a, Object b) { return NDD.or((NDD) a, (NDD) b); }
    public Object not(Object a) { return NDD.not((NDD) a); }
    public Object exists(Object value, int variable) {
        if (width != 1) throw new IllegalStateException("Quantification needs single-bit fields");
        return NDD.exist((NDD) value, variable);
    }
    public double count(Object value) { return NDD.satCount((NDD) value); }
    public long nodes(Object value) {
        Set<NDD> seen = Collections.newSetFromMap(new IdentityHashMap<>());
        ArrayDeque<NDD> pending = new ArrayDeque<>();
        pending.push((NDD) value);
        while (!pending.isEmpty()) {
            NDD node = pending.pop();
            if (seen.add(node) && !node.isTerminal()) pending.addAll(node.getEdges().keySet());
        }
        return seen.size();
    }
    public long[] counters() {
        jdd.bdd.BDD labels = NDD.getBDDEngine();
        return new long[] {NDD.getTotalCreated(), jdd.bdd.NodeTable.mkCount, NDD.getNodeCount(),
                           labels.debug_table_size() - labels.debug_free_nodes_count()};
    }
}
