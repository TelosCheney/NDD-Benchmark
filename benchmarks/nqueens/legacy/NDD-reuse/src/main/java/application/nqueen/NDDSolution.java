package application.nqueen;

import java.lang.reflect.Field;

import jdd.bdd.NodeTable;
import org.ants.jndd.diagram.NDD;

public class NDDSolution {
    public static final int NDD_TABLE_SIZE = 100000000;

    private static final class Result {
        final double solutions;
        final long nodesCreated;
        final long nodesAlive;
        final long nddNodesCreated;
        final long nddNodesAlive;
        final long bddNodesCreated;
        final long bddNodesAlive;
        final double seconds;

        Result(
            double solutions,
            long nodesCreated,
            long nodesAlive,
            long nddNodesCreated,
            long nddNodesAlive,
            long bddNodesCreated,
            long bddNodesAlive,
            double seconds
        ) {
            this.solutions = solutions;
            this.nodesCreated = nodesCreated;
            this.nodesAlive = nodesAlive;
            this.nddNodesCreated = nddNodesCreated;
            this.nddNodesAlive = nddNodesAlive;
            this.bddNodesCreated = bddNodesCreated;
            this.bddNodesAlive = bddNodesAlive;
            this.seconds = seconds;
        }
    }

    // declare n fields, n bits per field
    private static void declareFields(int n) {
        for (int i = 0; i < n; i++) {
            NDD.declareField(n);
        }
        NDD.generateFields();  // Generate fields with shared BDD variables
    }

    private static void build(int i, int j, int n, NDD[][] impBatch) {
        NDD a, b, c, d;
        a = b = c = d = NDD.getTrue();

        int k, l;

        /* No one in the same column */
        for (l = 0; l < n; l++) {
            if (l != j) {
                NDD mp = NDD.ref(NDD.imp(NDD.getVar(i, j), NDD.getNotVar(i, l)));
                a = NDD.andTo(a, mp);
                NDD.deref(mp);
            }
        }

        /* No one in the same row */
        for (k = 0; k < n; k++) {
            if (k != i) {
                NDD mp = NDD.ref(NDD.imp(NDD.getVar(i, j), NDD.getNotVar(k, j)));
                b = NDD.andTo(b, mp);
                NDD.deref(mp);
            }
        }

        /* No one in the same up-right diagonal */
        for (k = 0; k < n; k++) {
            int ll = k - i + j;
            if (ll >= 0 && ll < n) {
                if (k != i) {
                    NDD mp = NDD.ref(NDD.imp(NDD.getVar(i, j), NDD.getNotVar(k, ll)));
                    c = NDD.andTo(c, mp);
                    NDD.deref(mp);
                }
            }
        }

        /* No one in the same down-right diagonal */
        for (k = 0; k < n; k++) {
            int ll = i + j - k;
            if (ll >= 0 && ll < n) {
                if (k != i) {
                    NDD mp = NDD.ref(NDD.imp(NDD.getVar(i, j), NDD.getNotVar(k, ll)));
                    d = NDD.andTo(d, mp);
                    NDD.deref(mp);
                }
            }
        }

        c = NDD.andTo(c, d);
        b = NDD.andTo(b, c);
        a = NDD.andTo(a, b);
        NDD.deref(d);
        impBatch[i][j] = a;
    }

    // N is the number of queens, fieldNum is the number of fields in NDD library.
    private static Result solve(int n) {
        long startTimeNanos = System.nanoTime();
        NodeTable.mkCount = 0;

        // init NDD library
        NDD.initNDD(NDD_TABLE_SIZE, 1 + Math.max(1000, (int) (Math.pow(4.4, n - 6)) * 1000), 10000);

        // declare ndd fields
        declareFields(n);

        NDD[] orBatch = new NDD[n];
        NDD[][] impBatch = new NDD[n][n];

        for (int i = 0; i < n; i++) {
            NDD condition = NDD.getFalse();
            for (int j = 0; j < n; j++) {
                condition = NDD.orTo(condition, NDD.getVar(i, j));
            }
            orBatch[i] = condition;
        }

        for (int i = 0; i < n; i++) {
            for (int j = 0; j < n; j++) {
                build(i, j, n, impBatch);
            }
        }

        NDD queen = NDD.getTrue();

        for (int i = 0; i < n; i++) {
            queen = NDD.andTo(queen, orBatch[i]);
            NDD.deref(orBatch[i]);
        }
        for (int i = 0; i < n; i++) {
            for (int j = 0; j < n; j++) {
                queen = NDD.andTo(queen, impBatch[i][j]);
                NDD.deref(impBatch[i][j]);
            }
        }
        double solutions = NDD.satCount(queen);
        long nddNodesCreated = NDD.getTotalCreated();
        long bddNodesCreated = NodeTable.mkCount;
        NDD.deref(queen);
        double seconds = (System.nanoTime() - startTimeNanos) / 1_000_000_000.0;
        NDD.gc();
        NDD.getBDDEngine().gc();
        long nddNodesAlive = NDD.getNodeCount();
        long bddNodesAlive = getActiveBddNodeCount();
        return new Result(
            solutions,
            nddNodesCreated + bddNodesCreated,
            nddNodesAlive + bddNodesAlive,
            nddNodesCreated,
            nddNodesAlive,
            bddNodesCreated,
            bddNodesAlive,
            seconds
        );
    }

    private static long getActiveBddNodeCount() {
        try {
            long tableSize = readLongField(NDD.getBDDEngine(), "table_size");
            long freeNodes = readLongField(NDD.getBDDEngine(), "free_nodes_count");
            return tableSize - freeNodes;
        } catch (ReflectiveOperationException e) {
            throw new RuntimeException("Failed to read active BDD node count", e);
        }
    }

    private static long readLongField(Object target, String fieldName) throws ReflectiveOperationException {
        Class<?> type = target.getClass();
        while (type != null) {
            try {
                Field field = type.getDeclaredField(fieldName);
                field.setAccessible(true);
                return ((Number) field.get(target)).longValue();
            } catch (NoSuchFieldException ignored) {
                type = type.getSuperclass();
            }
        }
        throw new NoSuchFieldException(fieldName);
    }

    /**
     * Legacy helper kept for compatibility with existing experiments.
     */
    public static String Solution(int n) {
        Result result = solve(n);
        return "\t" + String.format("%.3f", result.seconds) + "\t" + result.solutions + "\t" + result.nodesAlive;
    }

    public static void main(String[] args) {
        if (args.length == 0) {
            System.out.println("\n=== NQueens with BDD Reuse ===");
            System.out.println("N=4: " + Solution(4));
            System.out.println("N=8: " + Solution(8));
            System.out.println("N=10: " + Solution(10));
            System.out.println("N=12: " + Solution(12));
            return;
        }
        for (String arg : args) {
            int n = Integer.parseInt(arg);
            Result result = solve(n);
            System.out.printf(
                "NQUEENS_METRICS n=%d solutions=%.0f nodes_created=%d nodes_alive=%d "
                    + "ndd_nodes_created=%d ndd_nodes_alive=%d "
                    + "bdd_nodes_created=%d bdd_nodes_alive=%d seconds=%.6f%n",
                n,
                result.solutions,
                result.nodesCreated,
                result.nodesAlive,
                result.nddNodesCreated,
                result.nddNodesAlive,
                result.bddNodesCreated,
                result.bddNodesAlive,
                result.seconds
            );
        }
    }
}
