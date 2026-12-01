import jdd.bdd.BDD;
import jdd.bdd.NodeTable;

public final class JddBackend implements JavaBackend {
    private final BDD bdd = new BDD(100_000, 100_000);
    private final int[] vars;

    public JddBackend(int variables, int fieldWidth, int memoryMiB) {
        NodeTable.mkCount = 0;
        vars = bdd.createVars(variables);
    }

    public Object constant(boolean value) { return value ? 1 : 0; }
    public Object variable(int index) { return vars[index]; }
    public Object retain(Object value) { return bdd.ref((Integer) value); }
    public void release(Object value) { bdd.deref((Integer) value); }
    public Object and(Object a, Object b) { return bdd.and((Integer) a, (Integer) b); }
    public Object or(Object a, Object b) { return bdd.or((Integer) a, (Integer) b); }
    public Object not(Object a) { return bdd.not((Integer) a); }
    public Object exists(Object value, int variable) { return bdd.exists((Integer) value, vars[variable]); }
    public double count(Object value) { return bdd.satCount((Integer) value); }
    public long nodes(Object value) {
        int nodes = bdd.nodeCount((Integer) value);
        return nodes == 0 ? 1 : nodes + 2;
    }
    public long[] counters() {
        return new long[] {-1, NodeTable.mkCount, -1, bdd.debug_table_size() - bdd.debug_free_nodes_count()};
    }
}
