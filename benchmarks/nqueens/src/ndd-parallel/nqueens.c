#include "pndd.h"

#include <inttypes.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

static double seconds(void)
{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec + t.tv_nsec / 1e9;
}

int main(int argc, char **argv)
{
    if (argc != 4) return 2;
    unsigned n = strtoul(argv[1], NULL, 10);
    if (n == 0 || n > 64) return 2;
    pndd_config config = pndd_default_config();
    config.workers = strtoul(argv[2], NULL, 10);
    config.memory_bytes = strtoull(argv[3], NULL, 10) * 1024 * 1024;
    config.reverse_labels = 1;

    double start = seconds();
    pndd_field fields[64];
    for (unsigned i = 0; i < n; ++i) fields[i] = (pndd_field){n, PNDD_BDD};
    pndd_engine *engine = pndd_open(&config, fields, n);
    if (!engine) {
        fprintf(stderr, "%s\n", pndd_error(NULL));
        return 1;
    }
    double initialized = seconds();
    // Use the original one-hot encoding and fixed fold order of NDDSolution.java.
    double solutions = pndd_nqueens(engine, n, 0, 0);
    double elapsed = seconds() - start;
    if (isnan(solutions)) {
        fprintf(stderr, "%s\n", pndd_error(engine));
        pndd_close(engine);
        return 1;
    }
    pndd_stats before = pndd_get_stats(engine);
    if (!pndd_collect(engine)) {
        fprintf(stderr, "%s\n", pndd_error(engine));
        pndd_close(engine);
        return 1;
    }
    pndd_stats after = pndd_get_stats(engine);
    printf("NQUEENS_METRICS n=%u solutions=%.0f seconds=%.9f init_sec=%.9f count_sec=%.9f "
           "ndd_nodes_created=%" PRIu64 " bdd_nodes_created=%" PRIu64 " "
           "ndd_nodes_alive=%" PRIu64 " bdd_nodes_alive=%" PRIu64 " "
           "nodes_created=%" PRIu64 " nodes_alive=%" PRIu64 "\n",
           n, solutions, elapsed, initialized - start, before.count_ns / 1e9,
           before.nodes_created, before.labels_created, after.nodes_live, after.labels_live,
           before.nodes_created + before.labels_created, after.nodes_live + after.labels_live);
    fprintf(stderr, "PNDD_TASKS %" PRIu64 " %" PRIu64 " %" PRIu64 " %" PRIu64 "\n",
            before.tasks, before.stolen_tasks, before.collections, before.external_runs);
    fprintf(stderr, "PNDD_QUEENS_PHASES build_s=%.9f reduce_s=%.9f count_s=%.9f\n",
            before.build_ns / 1e9, before.reduce_ns / 1e9, before.count_ns / 1e9);
    pndd_close(engine);
    return 0;
}
