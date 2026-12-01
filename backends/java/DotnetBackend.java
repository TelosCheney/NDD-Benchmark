public final class DotnetBackend implements JavaBackend {
    public DotnetBackend(int variables, int width, int memoryMiB) {
        System.load(System.getenv("NDD_BENCH_DOTNET_SHIM"));
        initialize(variables, "1".equals(System.getenv("NDD_BENCH_CBDD")));
    }

    private static native void initialize(int variables, boolean complemented);
    private static native long constantHandle(boolean value);
    private static native long variableHandle(int index);
    private static native long copyHandle(long value);
    private static native void releaseHandle(long value);
    private static native boolean equalHandle(long a, long b);
    private static native long binaryHandle(int op, long a, long b);
    private static native long notHandle(long value);
    private static native long existsHandle(long value, int variable);
    private static native double countHandle(long value);
    private static native long nodeCount(long value);
    private static native long resident();
    private static native long created();

    public Object constant(boolean value) { return constantHandle(value); }
    public Object variable(int index) { return variableHandle(index); }
    public Object retain(Object value) { return value; }
    public Object copy(Object value) { return copyHandle((Long) value); }
    public void release(Object value) { releaseHandle((Long) value); }
    public boolean equal(Object a, Object b) { return equalHandle((Long) a, (Long) b); }
    public Object and(Object a, Object b) { return binaryHandle(0, (Long) a, (Long) b); }
    public Object or(Object a, Object b) { return binaryHandle(1, (Long) a, (Long) b); }
    public Object not(Object a) { return notHandle((Long) a); }
    public Object exists(Object value, int variable) { return existsHandle((Long) value, variable); }
    public double count(Object value) { return countHandle((Long) value); }
    public long nodes(Object value) { return nodeCount((Long) value); }
    public long[] counters() { return new long[] {-1, created(), -1, resident()}; }
}
