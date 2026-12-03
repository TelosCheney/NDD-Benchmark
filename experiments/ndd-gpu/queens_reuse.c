#include "pndd.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

static double now(void)
{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec + t.tv_nsec / 1e9;
}

int main(int argc, char **argv)
{
    if (argc != 6) return 2;
    unsigned n = (unsigned)atoi(argv[1]), workers = (unsigned)atoi(argv[3]);
    unsigned repeats = (unsigned)atoi(argv[5]);
    if (n < 8 || n > 13 || !repeats || (strcmp(argv[2], "BDD") && strcmp(argv[2], "BITSET"))) return 2;
    pndd_config config = pndd_default_config();
    config.workers = workers;
    config.memory_bytes = strtoull(argv[4], NULL, 10) << 20;
    pndd_backend mode = !strcmp(argv[2], "BDD") ? PNDD_BDD : PNDD_BITSET;
    pndd_field fields[13];
    for (unsigned i = 0; i < n; ++i) fields[i] = (pndd_field){n == 8 ? 3u : 4u, mode};
    double start = now();
    pndd_engine *engine = pndd_open(&config, fields, n);
    double init = now() - start;
    if (!engine) { fprintf(stderr, "%s\n", pndd_error(NULL)); return 1; }

    const unsigned expected[] = {92, 352, 724, 2680, 14200, 73712};
    for (unsigned repeat = 1; repeat <= repeats; ++repeat) {
        start = now();
        double count = pndd_nqueens(engine, n, 1, 0);
        double elapsed = now() - start;
        if (count != expected[n - 8]) {
            fprintf(stderr, "Unexpected count %.0f: %s\n", count, pndd_error(engine));
            pndd_close(engine);
            return 1;
        }
        pndd_stats stats = pndd_get_stats(engine);
        double build = stats.build_ns / 1e6, apply = stats.reduce_ns / 1e6, sat = stats.count_ns / 1e6;
        if (repeat == 1) {
            printf("{\"solutions\":%.0f,\"init_s\":%.9f,\"build_s\":%.9f,\"reduce_s\":%.9f,"
                   "\"count_s\":%.9f,\"cleanup_s\":null,\"nodes_created\":%llu,\"peak_native_bytes\":%llu}\n",
                   count, init, build / 1000, apply / 1000, sat / 1000,
                   (unsigned long long)stats.nodes_created, (unsigned long long)stats.peak_native_bytes);
        } else {
            fprintf(stderr, "NDD_QUEENS_REPEAT %u %.0f %.6f %.6f %.6f %.6f\n",
                    repeat, count, build, apply, sat, elapsed * 1000);
        }
    }
    pndd_close(engine);
    return 0;
}
