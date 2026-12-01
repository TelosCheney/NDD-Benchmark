package net.sf.javabdd;

public final class JavaBDDNQueens {
    private static int size;
    private static BDDFactory factory;
    private static BDD[][] variables;
    private static BDD queens;

    private JavaBDDNQueens() {}

    public static void main(String[] args) {
        if (args.length != 2) {
            throw new IllegalArgumentException("Usage: JavaBDDNQueens <java|buddy> <size>");
        }

        String backend = args[0];
        size = Integer.parseInt(args[1]);
        int nodeTableSize = Math.max(1000, (int) (Math.pow(4.42, size - 6) * 1000));
        factory = backend.equals("buddy")
            ? BuDDyFactory.init(nodeTableSize, 10000)
            : JFactory.init(nodeTableSize, 10000);

        long started = System.nanoTime();
        double solutions = solve();
        double seconds = (System.nanoTime() - started) / 1_000_000_000.0;
        long nodesCreated = backend.equals("buddy")
            ? ((BuDDyFactory) factory).getProducedNodeNum()
            : ((JFactory) factory).getProducedNodeNum();
        int nodesAlive = queens.nodeCount();

        System.out.printf(
            "NQUEENS_METRICS n=%d solutions=%.0f nodes_created=%d nodes_alive=%d seconds=%.6f%n",
            size, solutions, nodesCreated, nodesAlive, seconds);
        if ("1".equals(System.getenv("NDD_BENCH_NODE_STATS"))) {
            System.err.println("NDD_BDD_NODES_ALIVE " + factory.getNodeNum());
        }

        freeAll();
        factory.done();
    }

    private static double solve() {
        factory.setVarNum(size * size);
        variables = new BDD[size][size];
        for (int row = 0; row < size; row++) {
            for (int column = 0; column < size; column++) {
                variables[row][column] = factory.ithVar(row * size + column);
            }
        }

        queens = factory.one();
        for (int row = 0; row < size; row++) {
            BDD someQueen = factory.zero();
            for (int column = 0; column < size; column++) {
                someQueen.orWith(variables[row][column].id());
            }
            queens.andWith(someQueen);
        }

        for (int row = 0; row < size; row++) {
            for (int column = 0; column < size; column++) {
                addConstraints(row, column);
            }
        }
        return queens.satCount();
    }

    private static void addConstraints(int row, int column) {
        BDD sameRow = factory.one();
        BDD sameColumn = factory.one();
        BDD upRightDiagonal = factory.one();
        BDD downRightDiagonal = factory.one();
        BDD queen = variables[row][column];

        for (int otherColumn = 0; otherColumn < size; otherColumn++) {
            if (otherColumn != column) {
                sameRow.andWith(queen.apply(variables[row][otherColumn], BDDFactory.nand));
            }
        }
        for (int otherRow = 0; otherRow < size; otherRow++) {
            if (otherRow != row) {
                sameColumn.andWith(queen.apply(variables[otherRow][column], BDDFactory.nand));
            }

            int upDiagonal = otherRow - row + column;
            if (otherRow != row && upDiagonal >= 0 && upDiagonal < size) {
                upRightDiagonal.andWith(queen.apply(variables[otherRow][upDiagonal], BDDFactory.nand));
            }

            int downDiagonal = row + column - otherRow;
            if (otherRow != row && downDiagonal >= 0 && downDiagonal < size) {
                downRightDiagonal.andWith(queen.apply(variables[otherRow][downDiagonal], BDDFactory.nand));
            }
        }
        upRightDiagonal.andWith(downRightDiagonal);
        sameColumn.andWith(upRightDiagonal);
        sameRow.andWith(sameColumn);
        queens.andWith(sameRow);
    }

    private static void freeAll() {
        for (BDD[] row : variables) {
            for (BDD variable : row) {
                variable.free();
            }
        }
        queens.free();
    }
}
