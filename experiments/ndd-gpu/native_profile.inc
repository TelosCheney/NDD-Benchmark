/* Opt-in worker-time diagnostics for the existing AND, with no trace writes on
 * worker threads. Totals are read after the last admitted operation. */
#include <inttypes.h>
#include <stdio.h>

typedef struct {
    uint64_t pairs, hits, candidates, nonempty, candidate_ns;
} NativeFieldStats;

static NativeFieldStats *native_fields;
static _Atomic uint64_t native_live_nodes, native_live_edges;
static uint64_t native_peak_nodes, native_peak_edges;

static void native_profile_start(void)
{
    if (!getenv("NDD_GPU_PROFILE")) return;
    native_fields = calloc(G->field_count * G->config.workers, sizeof(*native_fields));
    if (!native_fields) {
        fputs("Unable to allocate NDD native profiling counters\n", stderr);
        fail(1);
    }
    native_peak_nodes = native_peak_edges = 0;
    atomic_store(&native_live_nodes, 0);
    atomic_store(&native_live_edges, 0);
}

static inline NativeFieldStats *native_field_stats(uint32_t field, unsigned worker)
{
    return native_fields + (size_t)worker * G->field_count + field;
}

static inline void native_profile_pair(uint32_t a, uint32_t b, unsigned worker, int hit)
{
    uint32_t af = node_field(a), bf = node_field(b);
    NativeFieldStats *stats = native_field_stats(af < bf ? af : bf, worker);
    ++stats->pairs;
    stats->hits += hit;
}

static void native_profile_snapshot(void)
{
    uint64_t live_nodes = atomic_load(&native_live_nodes), live_edges = atomic_load(&native_live_edges);
    if (native_peak_nodes < live_nodes) native_peak_nodes = live_nodes;
    if (native_peak_edges < live_edges) native_peak_edges = live_edges;
}

static void native_profile_stop(void)
{
    if (!native_fields) return;
    native_profile_snapshot();
    NativeFieldStats totals = {0};
    uint64_t merge_ns = atomic_load(&G->merge_ns);
    for (unsigned worker = 0; worker < G->config.workers; ++worker) {
        merge_ns += G->worker_stats[worker].merge_ns;
    }
    for (size_t field = 0; field < G->field_count; ++field) {
        NativeFieldStats sum = {0};
        for (unsigned worker = 0; worker < G->config.workers; ++worker) {
            NativeFieldStats w = *native_field_stats((uint32_t)field, worker);
            sum.pairs += w.pairs;
            sum.hits += w.hits;
            sum.candidates += w.candidates;
            sum.nonempty += w.nonempty;
            sum.candidate_ns += w.candidate_ns;
        }
        fprintf(stderr, "NDD_NATIVE_FIELD field=%zu pairs=%" PRIu64 " cache_hits=%" PRIu64
                " candidates=%" PRIu64 " nonempty=%" PRIu64 " candidate_worker_ns=%" PRIu64 "\n",
                field, sum.pairs, sum.hits, sum.candidates, sum.nonempty, sum.candidate_ns);
        totals.pairs += sum.pairs;
        totals.hits += sum.hits;
        totals.candidates += sum.candidates;
        totals.nonempty += sum.nonempty;
        totals.candidate_ns += sum.candidate_ns;
    }
    fprintf(stderr, "NDD_NATIVE native_pairs=%" PRIu64 " native_cache_hits=%" PRIu64
            " native_candidates=%" PRIu64 " native_nonempty=%" PRIu64 " native_candidate_worker_ns=%" PRIu64
            " native_peak_nodes=%" PRIu64 " native_peak_edges=%" PRIu64 " native_merge_worker_ns=%" PRIu64 "\n",
            totals.pairs, totals.hits, totals.candidates, totals.nonempty, totals.candidate_ns,
            native_peak_nodes, native_peak_edges, merge_ns);
    free(native_fields);
    native_fields = NULL;
}
