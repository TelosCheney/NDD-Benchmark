/* Use the pinned native engine and its normal canonical constructor for operand import. */
#include "pndd.c"
#include <time.h>
#include <inttypes.h>

static void check(int success, const char *message) {
    if (!success) {
        fprintf(stderr, "%s\n", message);
        exit(2);
    }
}

static unsigned number(FILE *input) {
    unsigned result;
    check(fscanf(input, "%u", &result) == 1, "Incomplete workload");
    return result;
}

static double milliseconds(void) {
    struct timespec now;
    clock_gettime(CLOCK_MONOTONIC, &now);
    return now.tv_sec * 1000.0 + now.tv_nsec / 1e6;
}

typedef struct {
    unsigned field, size;
    Edge edges[16];
} InputNode;

VOID_TASK_DECL_3(import_graph, const InputNode *, unsigned, pndd_handle *);
VOID_TASK_IMPL_3(import_graph, const InputNode *, source, unsigned, count, pndd_handle *, graph) {
    for (unsigned node_index = 2; node_index < count; ++node_index) {
        InputNode input = source[node_index];
        for (unsigned i = 0; i < input.size; ++i) {
            Edge *edge = &input.edges[i];
            edge->label = plain_make(LABEL_BITS, edge->label, 0);
            edge->target = resolve(graph[edge->target]);
        }
        graph[node_index] = own(make_node(input.field, input.edges, input.size));
        if (graph[node_index] == PNDD_INVALID) return;
    }
}

typedef struct { unsigned op, left, right; } Command;

int main(int argc, char **argv) {
    check(argc >= 5, "Usage: native_run INPUT WORKERS MEMORY_MIB CACHE_ENTRIES [diagnostic]");
    FILE *input = fopen(argv[1], "r");
    check(input != NULL, "Could not open workload");
    unsigned fields = number(input), count_bits = number(input), nodes = number(input);
    unsigned inputs = number(input), steps = number(input), roots_count = inputs + steps;
    pndd_field *spec = calloc(fields, sizeof(*spec));
    pndd_handle *graph = calloc(nodes, sizeof(*graph)), *roots = calloc(roots_count, sizeof(*roots));
    unsigned *uses = calloc(roots_count, sizeof(*uses));
    Command *commands = calloc(steps, sizeof(*commands));
    check(spec && graph && roots && uses && commands, "Host allocation failed");
    for (unsigned field = 0; field < fields; ++field) spec[field] = (pndd_field){4, PNDD_BITSET};
    pndd_config cfg = pndd_default_config();
    cfg.workers = strtoul(argv[2], NULL, 10);
    cfg.memory_bytes = strtoull(argv[3], NULL, 10) << 20;
    cfg.cache_entries = strtoull(argv[4], NULL, 10);
    double start = milliseconds();
    pndd_engine *engine = pndd_open(&cfg, spec, fields);
    check(engine != NULL, pndd_error(engine));
    double setup = milliseconds() - start;

    start = milliseconds();
    graph[0] = pndd_constant(engine, 0);
    graph[1] = pndd_constant(engine, 1);
    InputNode *source = calloc(nodes, sizeof(*source));
    check(source != NULL, "Host allocation failed");
    for (unsigned i = 2; i < nodes; ++i) {
        source[i].field = number(input);
        source[i].size = number(input);
        check(source[i].size > 0 && source[i].size <= 16, "Invalid operand node degree");
        for (unsigned j = 0; j < source[i].size; ++j) {
            unsigned child = number(input), mask = number(input);
            source[i].edges[j] = (Edge){mask, child};
        }
    }
    pthread_mutex_lock(&admission);
    check(begin(engine), pndd_error(engine));
    RUN(import_graph, source, nodes, graph);
    check(!atomic_load(&G->failure), pndd_error(engine));
    pthread_mutex_unlock(&admission);
    free(source);
    for (unsigned i = 0; i < inputs; ++i) roots[i] = pndd_retain(engine, graph[number(input)]);
    for (unsigned i = 0; i < nodes; ++i) pndd_release(engine, graph[i]);
    for (unsigned i = 0; i < steps; ++i) {
        unsigned op = number(input), a = number(input), b = number(input);
        commands[i] = (Command){op, a, b};
        ++uses[a];
        if (op != 3) ++uses[b];
    }
    ++uses[roots_count - 1];
    fclose(input);
    for (unsigned i = 0; i < inputs; ++i) if (!uses[i]) pndd_release(engine, roots[i]);
    double build = milliseconds() - start, apply = 0, exist = 0;
    uint64_t sampled_nodes = 0;

    for (unsigned i = 0; i < steps; ++i) {
        Command command = commands[i];
        pndd_handle a = roots[command.left];
        start = milliseconds();
        pndd_handle result = command.op == 3 ? pndd_exist(engine, a, command.right)
            : pndd_apply(engine, command.op, a, roots[command.right]);
        double elapsed = milliseconds() - start;
        check(result != PNDD_INVALID, pndd_error(engine));
        roots[inputs + i] = result;
        if (command.op == 3) exist += elapsed;
        else apply += elapsed;
        if (!--uses[command.left]) pndd_release(engine, a);
        if (command.op != 3 && !--uses[command.right]) pndd_release(engine, roots[command.right]);
        if (!uses[inputs + i]) pndd_release(engine, result);
        if (argc > 5) {
            pndd_stats stats = pndd_get_stats(engine);
            if (stats.nodes_live > sampled_nodes) sampled_nodes = stats.nodes_live;
            fprintf(stderr, "STEP %u %u %.6f %" PRIu64 " %" PRIu64 "\n", i, command.op, elapsed,
                    stats.nodes_live, stats.nodes_created);
        }
    }
    start = milliseconds();
    double count = ldexp(pndd_satcount(engine, roots[roots_count - 1]), (int)count_bits - (int)(4 * fields));
    double count_time = milliseconds() - start;
    check(isfinite(count), pndd_error(engine));
    pndd_stats stats = pndd_get_stats(engine);
    printf("RESULT %.0f %.6f %.6f %.6f %.6f %.6f %" PRIu64 " %" PRIu64 " %" PRIu64 " %" PRIu64 "\n",
           count, setup, build, apply, exist, count_time, stats.nodes_created, sampled_nodes,
           stats.tasks, stats.collections);
    pndd_close(engine);
    free(spec); free(graph); free(roots); free(uses); free(commands);
    return 0;
}
