import java.io.FileInputStream;
import java.io.BufferedInputStream;
import java.io.IOException;
import java.math.BigDecimal;
import java.util.ArrayList;
import java.util.HashMap;
import org.ants.jndd.diagram.NDD;

public final class SerialRun {
    private static final class Input extends BufferedInputStream {
        Input(String path) throws IOException { super(new FileInputStream(path)); }

        int number() throws IOException {
            int c;
            do {
                c = read();
                if (c == -1) throw new IOException("Incomplete workload");
            } while (c <= ' ');
            int value = 0;
            while (c >= '0' && c <= '9') {
                value = 10 * value + c - '0';
                c = read();
            }
            return value;
        }
    }

    private static double millis(long start) { return (System.nanoTime() - start) / 1e6; }

    private static int maskLabel(int mask, int field, int[] known) {
        if (known[mask] >= 0) return known[mask];
        var values = new ArrayList<int[]>();
        for (int value = 0; value < 16; ++value) {
            if ((mask & (1 << value)) == 0) continue;
            values.add(new int[]{value >> 3, (value >> 2) & 1, (value >> 1) & 1, value & 1});
        }
        int node = NDD.encodePrefixs(values, field);
        int label = NDD.refLabel(NDD.getEdgeLabel(node, 0));
        known[mask] = label;
        return label;
    }

    public static void main(String[] args) throws IOException {
        try (var in = new Input(args[0])) {
            int fields = in.number(), countBits = in.number(), nodes = in.number();
            int inputs = in.number(), steps = in.number();
            int[] operand = new int[inputs], op = new int[steps], left = new int[steps], right = new int[steps];
            int[] graph = new int[nodes], roots = new int[inputs + steps];
            var known = new int[65536];
            java.util.Arrays.fill(known, -1);

            long start = System.nanoTime();
            NDD.initNDD(Integer.parseInt(args[1]), Integer.parseInt(args[2]), 100000, 100000, NDD.LabelMode.BITSET);
            for (int field = 0; field < fields; ++field) NDD.declareField(4);
            NDD.generateFields();
            double setup = millis(start);

            start = System.nanoTime();
            graph[0] = NDD.getFalse();
            graph[1] = NDD.getTrue();
            var edges = new HashMap<Integer, Integer>();
            for (int node = 2; node < nodes; ++node) {
                int field = in.number(), size = in.number();
                edges.clear();
                for (int i = 0; i < size; ++i) {
                    int child = graph[in.number()], mask = in.number();
                    edges.put(child, maskLabel(mask, field, known));
                }
                graph[node] = NDD.ref(NDD.addAtField(field, edges));
            }
            var uses = new int[roots.length];
            for (int i = 0; i < inputs; ++i) operand[i] = in.number();
            for (int i = 0; i < steps; ++i) {
                op[i] = in.number();
                left[i] = in.number();
                right[i] = in.number();
                ++uses[left[i]];
                if (op[i] != 3) ++uses[right[i]];
            }
            ++uses[roots.length - 1];
            for (int i = 0; i < inputs; ++i) roots[i] = NDD.ref(graph[operand[i]]);
            for (int i = 2; i < nodes; ++i) NDD.deref(graph[i]);
            for (int label : known) if (label >= 0) NDD.derefLabel(label);
            for (int i = 0; i < inputs; ++i) if (uses[i] == 0) NDD.deref(roots[i]);
            NDD.clearCaches();
            double build = millis(start);
            double apply = 0, exist = 0;
            long sampledNodes = 0;
            boolean diagnostic = args.length > 3;
            for (int i = 0; i < steps; ++i) {
                int a = roots[left[i]], b = op[i] == 3 ? right[i] : roots[right[i]];
                start = System.nanoTime();
                int result = switch (op[i]) {
                    case 0 -> NDD.and(a, b);
                    case 1 -> NDD.or(a, b);
                    case 2 -> NDD.diff(a, b);
                    case 3 -> NDD.exist(a, b);
                    default -> throw new IllegalArgumentException("Unsupported operator");
                };
                double elapsed = millis(start);
                roots[inputs + i] = NDD.ref(result);
                if (op[i] == 3) exist += elapsed;
                else apply += elapsed;
                if (--uses[left[i]] == 0) NDD.deref(a);
                if (op[i] != 3 && --uses[right[i]] == 0) NDD.deref(b);
                if (uses[inputs + i] == 0) NDD.deref(result);
                if (diagnostic) {
                    sampledNodes = Math.max(sampledNodes, NDD.getNodeCount());
                    System.err.printf("STEP %d %d %.6f %d %d%n", i, op[i], elapsed,
                            NDD.getNodeCount(), NDD.getTotalCreated());
                }
            }
            start = System.nanoTime();
            double count = Math.scalb(NDD.satCount(roots[roots.length - 1]), countBits - 4 * fields);
            double countTime = millis(start);
            System.out.printf("RESULT %s %.6f %.6f %.6f %.6f %.6f %d %d 0 0%n",
                    new BigDecimal(count).toBigIntegerExact(), setup, build, apply, exist, countTime,
                    NDD.getTotalCreated(), sampledNodes);
        }
    }
}
