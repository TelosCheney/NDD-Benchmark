/** The JNI entry points used by every Java decision diagram backend. */
public final class Bridge {
    private final JavaBackend backend;

    public Bridge(int variables, int fieldWidth, int memoryMiB) throws Exception {
        backend = (JavaBackend) Class.forName(System.getProperty("benchmark.backend"))
            .getConstructor(int.class, int.class, int.class)
            .newInstance(variables, fieldWidth, memoryMiB);
    }

    public Object constant(boolean value) { return backend.retain(backend.constant(value)); }
    public Object variable(int index) { return backend.retain(backend.variable(index)); }
    public void release(Object value) { backend.release(value); }
    public boolean equal(Object a, Object b) { return backend.equal(a, b); }
    public double count(Object value) { return backend.count(value); }
    public long nodes(Object value) { return backend.nodes(value); }
    public long[] counters() { return backend.counters(); }
    public void close() { backend.close(); }
    public Object and(Object a, Object b) { return backend.retain(backend.and(a, b)); }
    public Object or(Object a, Object b) { return backend.retain(backend.or(a, b)); }
    public Object not(Object a) { return backend.retain(backend.not(a)); }
    public Object exists(Object a, int v) { return backend.retain(backend.exists(a, v)); }

    public Object ite(Object variable, Object high, Object low) {
        if (equal(high, low)) return backend.copy(high);
        Object yes = and(variable, high);
        try {
            Object negated = not(variable);
            try {
                Object no = and(negated, low);
                try {
                    return or(yes, no);
                } finally {
                    release(no);
                }
            } finally {
                release(negated);
            }
        } finally {
            release(yes);
        }
    }
}
