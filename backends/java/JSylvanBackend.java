import java.io.IOException;
import jsylvan.JSylvan;

public final class JSylvanBackend implements JavaBackend {
    private final int variables;
    private final long variableSet;

    public JSylvanBackend(int variables, int fieldWidth, int memoryMiB) throws IOException {
        this.variables = variables;
        String workers = System.getenv("NDD_BENCH_WORKERS");
        JSylvan.init(workers == null ? 1 : Integer.parseInt(workers), memoryMiB * 1024L * 1024, 1, 5, 1);
        int[] indices = new int[variables];
        for (int i = 0; i < variables; i++) indices[i] = i;
        variableSet = JSylvan.ref(JSylvan.makeSet(indices));
    }

    public Object constant(boolean value) { return value ? JSylvan.getTrue() : JSylvan.getFalse(); }
    public Object variable(int index) { return JSylvan.makeVar(index); }
    public Object retain(Object value) { return JSylvan.ref((Long) value); }
    public void release(Object value) { JSylvan.deref((Long) value); }
    public Object and(Object a, Object b) { return JSylvan.makeAnd((Long) a, (Long) b); }
    public Object or(Object a, Object b) { return JSylvan.makeOr((Long) a, (Long) b); }
    public Object not(Object a) { return JSylvan.makeNot((Long) a); }
    public Object exists(Object value, int variable) {
        long cube = JSylvan.ref(JSylvan.makeVar(variable));
        try {
            return JSylvan.makeExists((Long) value, cube);
        } finally {
            JSylvan.deref(cube);
        }
    }
    public double count(Object value) { return JSylvan.satcount((Long) value, variableSet); }
    public long nodes(Object value) { return JSylvan.nodecount((Long) value); }
    public long[] counters() { return new long[] {-1, JSylvan.getNodesCreated(), -1, JSylvan.getTableUsed()}; }
}
