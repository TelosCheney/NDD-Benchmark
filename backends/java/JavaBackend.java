/** Each result returned to C++ holds one native-library reference. */
public interface JavaBackend {
    Object constant(boolean value);
    Object variable(int index);
    Object retain(Object value);
    void release(Object value);
    default boolean equal(Object a, Object b) { return a.equals(b); }
    default Object copy(Object value) { return retain(value); }
    Object and(Object a, Object b);
    Object or(Object a, Object b);
    Object not(Object a);
    Object exists(Object value, int variable);
    default Object ite(Object variable, Object high, Object low) {
        if (equal(high, low)) return copy(high);
        Object yes = retain(and(variable, high));
        try {
            Object negated = retain(not(variable));
            try {
                Object no = retain(and(negated, low));
                try {
                    return retain(or(yes, no));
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
    double count(Object value);
    long nodes(Object value);
    long[] counters();
    default void close() {}
}
