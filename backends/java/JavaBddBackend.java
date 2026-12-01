import net.sf.javabdd.BDD;
import net.sf.javabdd.BDDFactory;
import net.sf.javabdd.BuDDyFactory;
import net.sf.javabdd.JFactory;

public final class JavaBddBackend implements JavaBackend {
    private final BDDFactory factory;

    public JavaBddBackend(int variables, int fieldWidth, int memoryMiB) {
        String engine = System.getenv("NDD_BENCH_JAVABDD");
        factory = BDDFactory.init(engine == null ? "java" : engine, 100_000, 100_000);
        if ("cnf".equals(System.getenv("NDD_BENCH_WORKLOAD"))) {
            // Large clause conjunctions would otherwise grow the table in 50,000-node increments.
            factory.setMaxIncrease(1_000_000);
        }
        factory.setVarNum(variables);
    }

    public Object constant(boolean value) { return value ? factory.one() : factory.zero(); }
    public Object variable(int index) { return factory.ithVar(index); }
    // JavaBDD's operations return a fresh owned wrapper.
    public Object retain(Object value) { return value; }
    public Object copy(Object value) { return ((BDD) value).id(); }
    public void release(Object value) { ((BDD) value).free(); }
    public Object and(Object a, Object b) { return ((BDD) a).and((BDD) b); }
    public Object or(Object a, Object b) { return ((BDD) a).or((BDD) b); }
    public Object not(Object a) { return ((BDD) a).not(); }
    public Object exists(Object value, int variable) {
        BDD cube = factory.ithVar(variable);
        try {
            return ((BDD) value).exist(cube);
        } finally {
            cube.free();
        }
    }
    public double count(Object value) { return ((BDD) value).satCount(); }
    public long nodes(Object value) {
        int nodes = ((BDD) value).nodeCount();
        return nodes == 0 ? 1 : nodes + 2;
    }
    public long[] counters() {
        long created = factory instanceof BuDDyFactory ? ((BuDDyFactory) factory).getProducedNodeNum()
                                                      : ((JFactory) factory).getProducedNodeNum();
        return new long[] {-1, created, -1, factory.getNodeNum()};
    }
}
