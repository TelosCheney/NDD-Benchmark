/* Included by the experimental build of the pinned engine after apply_rec. */
#include "edge_batch.h"
#include <inttypes.h>
#include <stdio.h>

enum { BATCH_DISABLED, BATCH_CPU, BATCH_CUDA };
#define BATCH_REF UINT32_C(0x80000000)
#define BATCH_GRAIN 512
#ifdef NDD_GPU_WIDE_BITS
#define BATCH_VALUES 256
#else
#define BATCH_VALUES 128
#endif

typedef struct {
    uint32_t a, b, next, first, count, result;
} FrontierPair;

typedef struct {
    uint64_t low, high;
    uint32_t child;
#ifdef NDD_GPU_WIDE_BITS
    uint64_t upper_low, upper_high;
#endif
} FrontierEdge;

typedef struct {
    uint32_t head, tail;
    size_t count, candidates;
} FrontierLayer;

typedef struct {
    size_t bytes, limit, pair_count, edge_count, slots, packed_count, request_count;
    FrontierPair *pairs;
    FrontierEdge *edges;
    uint32_t *table, *parents;
    BatchRequest *requests;
    BatchEdge *packed;
    BatchHit *hits;
    unsigned *lengths;
    size_t pairs_cap, edges_cap, table_cap, parents_cap, requests_cap;
    size_t packed_cap, hits_cap, lengths_cap;
    FrontierLayer *layers;
    uint64_t attempted, cache_hits, duplicates;
} Frontier;

typedef struct {
    int mode, trace, merge_masks, verify;
    unsigned long threshold;
    uint64_t calls, fallback, layers_cpu, layers_cuda, candidates_cpu, candidates_cuda;
    uint64_t pack_ns, expand_ns, child_ns, reduce_ns, total_ns;
    uint64_t eligible_child_ns, eligible_reduce_ns;
    uint64_t verified_parents, verified_samples;
    size_t host_bytes, max_layer_candidates;
    char *trace_dir;
    uint64_t saved_buckets;
} FrontierStats;

static FrontierStats frontier_stats;

static void frontier_start(void)
{
    frontier_stats = (FrontierStats){0};
    const char *mode = getenv("NDD_GPU_MODE");
    if (!mode || !strcmp(mode, "native")) return;
    if (!strcmp(mode, "cpu")) frontier_stats.mode = BATCH_CPU;
    else if (!strcmp(mode, "cuda")) frontier_stats.mode = BATCH_CUDA;
    else { fprintf(stderr, "Invalid NDD_GPU_MODE: %s\n", mode); fail(3); return; }

    for (size_t i = 0; i < G->field_count; ++i) {
        if (G->fields[i].spec.backend != PNDD_BITSET) {
            fprintf(stderr, "Batched AND requires BITSET on all fields\n");
            fail(3);
            return;
        }
    }
    const char *threshold = getenv("NDD_GPU_THRESHOLD");
    char *end = NULL;
    frontier_stats.threshold = threshold ? strtoul(threshold, &end, 10) : 500000;
    if (threshold && (!*threshold || *end || *threshold == '-')) { fail(3); return; }
    const char *reduction = getenv("NDD_GPU_REDUCE");
    if (reduction && strcmp(reduction, "original") && strcmp(reduction, "merge")) { fail(3); return; }
    frontier_stats.merge_masks = reduction && !strcmp(reduction, "merge");
    frontier_stats.trace_dir = getenv("NDD_GPU_TRACE");
    frontier_stats.trace = frontier_stats.trace_dir != NULL;
    frontier_stats.verify = getenv("NDD_GPU_VERIFY") != NULL;
    if (frontier_stats.mode == BATCH_CUDA && !batch_cuda_init()) fail(3);
}

static void frontier_stop(void)
{
    FrontierStats *s = &frontier_stats;
    if (!s->mode) return;
    BatchCudaStats gpu = batch_cuda_stats();
    fprintf(stderr, "NDD_BATCH calls=%" PRIu64 " fallback=%" PRIu64 " layers_cpu=%" PRIu64
            " layers_cuda=%" PRIu64 " candidates_cpu=%" PRIu64 " candidates_cuda=%" PRIu64
            " pack_ns=%" PRIu64 " expand_ns=%" PRIu64 " child_ns=%" PRIu64
            " reduce_ns=%" PRIu64 " total_ns=%" PRIu64 " host_bytes=%zu device_bytes=%zu"
            " max_layer_candidates=%zu eligible_child_ns=%" PRIu64 " eligible_reduce_ns=%" PRIu64
            " h2d_ns=%" PRIu64 " kernel_ns=%" PRIu64 " d2h_ns=%" PRIu64 " sync_ns=%" PRIu64
            " verified_parents=%" PRIu64 " verified_samples=%" PRIu64 "\n",
            s->calls, s->fallback, s->layers_cpu, s->layers_cuda, s->candidates_cpu, s->candidates_cuda,
            s->pack_ns, s->expand_ns, s->child_ns, s->reduce_ns, s->total_ns, s->host_bytes,
            gpu.device_bytes, s->max_layer_candidates, s->eligible_child_ns, s->eligible_reduce_ns,
            gpu.h2d_ns, gpu.kernel_ns, gpu.d2h_ns, gpu.sync_ns,
            s->verified_parents, s->verified_samples);
}

static void *frontier_reserve(Frontier *f, void *data, size_t *capacity, size_t needed, size_t item)
{
    if (*capacity >= needed) return data;
    size_t next = *capacity ? *capacity * 2 : 16;
    if (next < needed) next = needed;
    if (next - *capacity > (f->limit - f->bytes) / item) return NULL;
    void *grown = realloc(data, next * item);
    if (!grown) return NULL;
    f->bytes += (next - *capacity) * item;
    if (f->bytes > frontier_stats.host_bytes) frontier_stats.host_bytes = f->bytes;
    *capacity = next;
    return grown;
}

#define FRONTIER_GROW(array, capacity, needed) do { \
    void *grown = frontier_reserve(f, f->array, &f->capacity, (needed), sizeof(*f->array)); \
    if (!grown) return 0; \
    f->array = grown; \
} while (0)

static size_t frontier_slot(const Frontier *f, uint32_t a, uint32_t b)
{
    size_t mask = f->table_cap - 1;
    size_t slot = mix(((uint64_t)a << 32) | b) & mask;
    for (; f->table[slot]; slot = (slot + 1) & mask) {
        FrontierPair *pair = f->pairs + f->table[slot];
        if (a == pair->a && b == pair->b) break;
    }
    return slot;
}

static int frontier_lookup(Frontier *f, uint32_t a, uint32_t b, uint32_t *ref)
{
    *ref = apply_terminal(PNDD_AND, a, b);
    if (*ref != INVALID_ID) return 1;
    order_apply_pair(PNDD_AND, &a, &b);
    ++f->attempted;
    size_t slot = frontier_slot(f, a, b);
    if (f->table[slot]) {
        ++f->duplicates;
        *ref = BATCH_REF | f->table[slot];
        return 1;
    }
    uint64_t cached;
    if (pndd_cache_get(PNDD_AND + 1, a, b, &cached)) {
        ++f->cache_hits;
        *ref = (uint32_t)cached;
        return 1;
    }

    if (f->pair_count * 2 >= f->table_cap) {
        FRONTIER_GROW(table, table_cap, f->table_cap * 2);
        memset(f->table, 0, f->table_cap * sizeof(*f->table));
        for (uint32_t i = 1; i < f->pair_count; ++i) {
            FrontierPair *pair = &f->pairs[i];
            f->table[frontier_slot(f, pair->a, pair->b)] = i;
        }
        slot = frontier_slot(f, a, b);
    }
    FRONTIER_GROW(pairs, pairs_cap, f->pair_count + 1);
    uint32_t id = (uint32_t)f->pair_count++;
    f->pairs[id] = (FrontierPair){.a = a, .b = b};
    f->table[slot] = id;
    uint32_t af = node_field(a), bf = node_field(b);
    FrontierLayer *layer = &f->layers[af < bf ? af : bf];
    if (layer->tail) f->pairs[layer->tail].next = id;
    else layer->head = id;
    layer->tail = id;
    ++layer->count;
    *ref = BATCH_REF | id;
    return 1;
}

static int frontier_append(Frontier *f, BatchHit hit)
{
    uint32_t ref;
    if (!frontier_lookup(f, hit.a, hit.b, &ref)) return 0;
    if (!ref) return 1;
    FRONTIER_GROW(edges, edges_cap, f->edge_count + 1);
    f->edges[f->edge_count++] = (FrontierEdge){hit.low, hit.high, ref,
#ifdef NDD_GPU_WIDE_BITS
                                               hit.upper_low, hit.upper_high,
#endif
    };
    return 1;
}

static int frontier_pack(Frontier *f, const Node *left, const Node *right, unsigned domain)
{
    FRONTIER_GROW(requests, requests_cap, f->request_count + 1);
    FRONTIER_GROW(packed, packed_cap, f->packed_count + left->count + right->count);
    BatchRequest *r = &f->requests[f->request_count++];
    *r = (BatchRequest){(unsigned)f->packed_count, (unsigned)f->packed_count + left->count,
                        left->count, right->count, (unsigned)f->slots};
    size_t block = (size_t)left->count * right->count;
    f->slots += block < domain ? block : domain;
    const Node *nodes[] = {left, right};
    for (unsigned i = 0; i < 2; ++i) {
        for (uint32_t j = 0; j < nodes[i]->count; ++j) {
            Edge e = nodes[i]->edges[j];
            const Label *mask = label(e.label);
            f->packed[f->packed_count++] = (BatchEdge){mask->low, mask->high, e.target,
#ifdef NDD_GPU_WIDE_BITS
                                                       mask->upper_low, mask->upper_high,
#endif
            };
        }
    }
    return 1;
}

VOID_TASK_DECL_3(frontier_cpu, Frontier *, size_t, size_t);
VOID_TASK_IMPL_3(frontier_cpu, Frontier *, f, size_t, start, size_t, count)
{
    if (G->config.workers > 1 && count > BATCH_GRAIN) {
        size_t half = count / 2;
        SPAWN(frontier_cpu, f, start, half);
        CALL(frontier_cpu, f, start + half, count - half);
        SYNC(frontier_cpu);
    } else {
        for (size_t i = start; i < start + count; ++i) {
            BatchRequest r = f->requests[i];
            f->lengths[i] = intersect_edges(f->packed, r, f->hits + r.output);
        }
    }
}

static int frontier_record(const Frontier *f, size_t candidates)
{
    unsigned bucket = 63 - __builtin_clzll(candidates);
    uint64_t flag = UINT64_C(1) << bucket;
    if (frontier_stats.saved_buckets & flag) return 1;
    char path[4096];
    int length = snprintf(path, sizeof(path), "%s/batch-%02u.bin", frontier_stats.trace_dir, bucket);
    if (length < 0 || (size_t)length >= sizeof(path)) return 0;
    FILE *out = fopen(path, "wb");
    if (!out) return 0;
    uint64_t header[] = {f->packed_count, f->request_count, f->slots, candidates};
    int ok = fwrite(header, sizeof(header), 1, out) == 1 &&
             fwrite(f->packed, sizeof(*f->packed), f->packed_count, out) == f->packed_count &&
             fwrite(f->requests, sizeof(*f->requests), f->request_count, out) == f->request_count;
    if (fclose(out)) ok = 0;
    if (ok) frontier_stats.saved_buckets |= flag;
    return ok;
}

static int frontier_expand(Frontier *f, uint32_t field, WorkerP *__lace_worker, Task *__lace_dq_head)
{
    FrontierStats *s = &frontier_stats;
    FrontierLayer *layer = &f->layers[field];
    uint64_t start = now_ns();
    size_t candidates = 0, nonempty = 0;
    f->slots = f->packed_count = f->request_count = 0;
    for (uint32_t id = layer->head; id; id = f->pairs[id].next) {
        const FrontierPair *pair = &f->pairs[id];
        Node *a = node(pair->a), *b = node(pair->b);
        if (a->field != b->field) continue;
        candidates += (size_t)a->count * b->count;
        if (!frontier_pack(f, a, b, 1u << G->fields[field].spec.width)) return 0;
    }
    s->pack_ns += now_ns() - start;
    layer->candidates = candidates;
    if (candidates > s->max_layer_candidates) s->max_layer_candidates = candidates;
    if (f->request_count) {
        FRONTIER_GROW(hits, hits_cap, f->slots);
        FRONTIER_GROW(lengths, lengths_cap, f->request_count);
        if (s->trace && !frontier_record(f, candidates)) {
            perror("writing NDD batch trace");
            fail(3);
            return 0;
        }
        start = now_ns();
        if (s->mode == BATCH_CUDA && candidates >= s->threshold) {
            if (!batch_cuda_upload(f->packed, f->packed_count, f->requests, f->request_count, f->slots) ||
                !batch_cuda_launch() || !batch_cuda_download(f->hits, f->lengths)) {
                fprintf(stderr, "CUDA edge batch failed (%zu candidate pairs)\n", candidates);
                fail(3);
                return 0;
            }
            ++s->layers_cuda;
            s->candidates_cuda += candidates;
        } else {
            CALL(frontier_cpu, f, 0, f->request_count);
            ++s->layers_cpu;
            s->candidates_cpu += candidates;
        }
        s->expand_ns += now_ns() - start;
    }
    start = now_ns();
    uint64_t attempts = f->attempted, hits = f->cache_hits, duplicates = f->duplicates;
    size_t request = 0;
    for (uint32_t id = layer->head; id; id = f->pairs[id].next) {
        uint32_t a = f->pairs[id].a, b = f->pairs[id].b;
        Node *left = node(a), *right = node(b);
        size_t first = f->edge_count;
        if (left->field == right->field) {
            size_t count = f->lengths[request];
            BatchHit *output = f->hits + f->requests[request++].output;
            nonempty += count;
            for (size_t i = 0; i < count; ++i) if (!frontier_append(f, output[i])) return 0;
        } else {
            int left_early = left->field == field;
            Node *early = left_early ? left : right;
            for (size_t i = 0; i < early->count; ++i) {
                Edge e = early->edges[i];
                const Label *mask = label(e.label);
                BatchHit hit = {mask->low, mask->high, left_early ? e.target : a, left_early ? b : e.target,
#ifdef NDD_GPU_WIDE_BITS
                                mask->upper_low, mask->upper_high,
#endif
                };
                if (!frontier_append(f, hit)) return 0;
            }
        }
        f->pairs[id].first = (uint32_t)first;
        f->pairs[id].count = (uint32_t)(f->edge_count - first);
    }
    uint64_t elapsed = now_ns() - start;
    s->child_ns += elapsed;
    if (candidates && candidates >= s->threshold) s->eligible_child_ns += elapsed;
    if (s->trace)
        fprintf(stderr, "NDD_LAYER apply=%" PRIu64 " field=%u unresolved=%zu parents=%zu candidates=%zu"
                " nonempty=%zu child_pairs=%" PRIu64 " cache_hits=%" PRIu64 " duplicate_pairs=%" PRIu64 "\n",
                s->calls, field, layer->count, f->request_count, candidates, nonempty,
                f->attempted - attempts, f->cache_hits - hits, f->duplicates - duplicates);
    return 1;
}

static int compare_masks(const void *left, const void *right)
{
    uint32_t a = ((const FrontierEdge *)left)->child, b = ((const FrontierEdge *)right)->child;
    return a < b ? -1 : a > b;
}

static uint64_t intern_mask(FrontierEdge mask)
{
#ifdef NDD_GPU_WIDE_BITS
    return plain_make_full(LABEL_BITS, mask.low, mask.high, mask.upper_low, mask.upper_high);
#else
    return plain_make(LABEL_BITS, mask.low, mask.high);
#endif
}

static uint32_t reduce_masks(uint32_t field, FrontierEdge *masks, size_t count)
{
    if (!count) return 0;
    if (count <= 16) {
        for (size_t i = 1; i < count; ++i) {
            FrontierEdge edge = masks[i];
            size_t j = i;
            while (j && masks[j - 1].child > edge.child) { masks[j] = masks[j - 1]; --j; }
            masks[j] = edge;
        }
    } else qsort(masks, count, sizeof(*masks), compare_masks);

    Edge edges[BATCH_VALUES];
    size_t used = 0;
    for (size_t i = 0; i < count;) {
        FrontierEdge merged = masks[i++];
        while (i < count && masks[i].child == merged.child) {
            merged.low |= masks[i].low;
            merged.high |= masks[i].high;
#ifdef NDD_GPU_WIDE_BITS
            merged.upper_low |= masks[i].upper_low;
            merged.upper_high |= masks[i].upper_high;
#endif
            ++i;
        }
        uint64_t label = intern_mask(merged);
        if (label == PNDD_INVALID) return INVALID_ID;
        edges[used++] = (Edge){label, merged.child};
    }
    if (used == 1 && edges[0].label == G->fields[field].universe) return edges[0].target;
    return intern_node(field, edges, used);
}

VOID_TASK_DECL_4(frontier_reduce, Frontier *, uint32_t, size_t, size_t);
VOID_TASK_IMPL_4(frontier_reduce, Frontier *, f, uint32_t, field, size_t, start, size_t, count)
{
    if (G->config.workers > 1 && count > BATCH_GRAIN) {
        size_t half = count / 2;
        SPAWN(frontier_reduce, f, field, start, half);
        CALL(frontier_reduce, f, field, start + half, count - half);
        SYNC(frontier_reduce);
    } else {
        for (size_t i = start; i < start + count; ++i) {
            if (atomic_load(&G->failure)) return;
            FrontierPair *pair = &f->pairs[f->parents[i]];
            Edge edges[BATCH_VALUES];
            FrontierEdge masks[BATCH_VALUES];
            size_t kept = 0;
            for (size_t j = 0; j < pair->count; ++j) {
                FrontierEdge e = f->edges[pair->first + j];
                uint32_t target = e.child & BATCH_REF ? f->pairs[e.child ^ BATCH_REF].result : e.child;
                if (target) {
                    if (frontier_stats.merge_masks) {
                        e.child = target;
                        masks[kept++] = e;
                    } else edges[kept++] = (Edge){intern_mask(e), target};
                }
            }
            pair->result = frontier_stats.merge_masks ? reduce_masks(field, masks, kept)
                                                      : make_node(field, edges, kept);
            pndd_cache_put(PNDD_AND + 1, pair->a, pair->b, pair->result);
        }
    }
}

static int frontier_run(Frontier *f, uint32_t a, uint32_t b, uint32_t *result,
                        WorkerP *__lace_worker, Task *__lace_dq_head)
{
    f->pair_count = 1;
    if (G->field_count > f->limit / sizeof(*f->layers)) return 0;
    f->layers = calloc(G->field_count, sizeof(*f->layers));
    if (!f->layers) return 0;
    f->bytes = G->field_count * sizeof(*f->layers);
    FRONTIER_GROW(table, table_cap, 16);
    memset(f->table, 0, f->table_cap * sizeof(*f->table));
    uint32_t root;
    if (!frontier_lookup(f, a, b, &root)) return 0;
    if (!(root & BATCH_REF)) { *result = root; return 1; }

    size_t largest = 0;
    for (uint32_t field = 0; field < G->field_count; ++field) {
        size_t count = f->layers[field].count;
        if (!count) continue;
        if (count > largest) largest = count;
        if (!frontier_expand(f, field, __lace_worker, __lace_dq_head)) return 0;
    }
    FRONTIER_GROW(parents, parents_cap, largest);
    uint64_t start = now_ns();
    for (uint32_t field = (uint32_t)G->field_count; field-- > 0;) {
        if (!f->layers[field].count) continue;
        size_t candidates = f->layers[field].candidates;
        int eligible = candidates && candidates >= frontier_stats.threshold;
        uint64_t layer_start = eligible ? now_ns() : 0;
        size_t count = 0;
        for (uint32_t id = f->layers[field].head; id; id = f->pairs[id].next) f->parents[count++] = id;
        CALL(frontier_reduce, f, field, 0, count);
        if (eligible) frontier_stats.eligible_reduce_ns += now_ns() - layer_start;
        if (atomic_load(&G->failure)) return 0;
    }
    frontier_stats.reduce_ns += now_ns() - start;
    *result = f->pairs[root ^ BATCH_REF].result;
    return 1;
}

static int label_matches(uint32_t field, uint64_t value, uint64_t assignment);

static int frontier_disjoint(uint32_t id)
{
    if (id < 2) return 1;
    Node *root = node(id);
    uint64_t low = 0, high = 0;
#ifdef NDD_GPU_WIDE_BITS
    uint64_t upper_low = 0, upper_high = 0;
#endif
    for (size_t i = 0; i < root->count; ++i) {
        Label *l = label(root->edges[i].label);
        if ((low & l->low) | (high & l->high)) return 0;
        low |= l->low;
        high |= l->high;
#ifdef NDD_GPU_WIDE_BITS
        if ((upper_low & l->upper_low) | (upper_high & l->upper_high)) return 0;
        upper_low |= l->upper_low;
        upper_high |= l->upper_high;
#endif
    }
    return 1;
}

static int frontier_evaluate(uint32_t id, const uint64_t *assignment)
{
    while (id > 1) {
        Node *root = node(id);
        id = 0;
        for (size_t i = 0; i < root->count; ++i) {
            Edge edge = root->edges[i];
            if (label_matches(root->field, edge.label, assignment[root->field])) {
                id = edge.target;
                break;
            }
        }
    }
    return id;
}

static int frontier_choose(uint32_t id, uint64_t *assignment, uint64_t *random)
{
    while (id > 1) {
        Node *root = node(id);
        *random = mix(*random + UINT64_C(0x9e3779b97f4a7c15));
        Edge edge = root->edges[*random % root->count];
        unsigned domain = 1u << G->fields[root->field].spec.width;
        unsigned value = (*random >> 32) & (domain - 1);
        unsigned tries = 0;
        while (tries < domain && !label_matches(root->field, edge.label, value)) {
            value = (value + 1) & (domain - 1);
            ++tries;
        }
        if (tries == domain) return 0;
        assignment[root->field] = value;
        id = edge.target;
    }
    return 1;
}

static int frontier_verify(const Frontier *f, uint32_t a, uint32_t b, uint32_t result)
{
    for (size_t i = 1; i < f->pair_count; ++i)
        if (!frontier_disjoint(f->pairs[i].result)) return 0;
    frontier_stats.verified_parents += f->pair_count - 1;
    if (f->pair_count < 512) return 1;

    uint64_t *assignment = malloc(G->field_count * sizeof(*assignment));
    if (!assignment) return 0;
    uint64_t random = UINT64_C(0x6ec8bb0fad721935);
    uint32_t roots[] = {0, a, b, result};
    int ok = 1;
    for (unsigned sample = 0; ok && sample < 32; ++sample) {
        for (size_t field = 0; field < G->field_count; ++field) {
            random = mix(random + UINT64_C(0x9e3779b97f4a7c15));
            assignment[field] = random & ((1u << G->fields[field].spec.width) - 1);
        }
        if (!frontier_choose(roots[sample % 4], assignment, &random)) { ok = 0; break; }
        int expected = frontier_evaluate(a, assignment) && frontier_evaluate(b, assignment);
        ok = frontier_evaluate(result, assignment) == expected;
        ++frontier_stats.verified_samples;
    }
    free(assignment);
    return ok;
}

TASK_DECL_3(uint32_t, apply_experiment, uint32_t, uint32_t, uint32_t);
TASK_IMPL_3(uint32_t, apply_experiment, uint32_t, op, uint32_t, a, uint32_t, b)
{
    if (op != PNDD_AND || !frontier_stats.mode || atomic_load(&G->failure))
        return CALL(apply_rec, op, a, b, 0);
    uint32_t terminal = apply_terminal(op, a, b);
    if (terminal != INVALID_ID) return terminal;
    order_apply_pair(op, &a, &b);
    uint64_t cached;
    if (pndd_cache_get(op + 1, a, b, &cached)) return (uint32_t)cached;

    /* The admission lock and all-BITSET engine prevent collection until this
     * call returns, so pending child IDs remain valid across a device round trip. */
    uint64_t start = now_ns();
    ++frontier_stats.calls;
    size_t limit = G->config.memory_bytes / 8;
    if (limit > (256u << 20)) limit = 256u << 20;
    Frontier f = {.limit = limit};
    uint32_t result = INVALID_ID;
    int completed = frontier_run(&f, a, b, &result, __lace_worker, __lace_dq_head);
    if (completed && frontier_stats.verify && !frontier_verify(&f, a, b, result)) {
        fprintf(stderr, "Experimental AND failed its mask or assignment check\n");
        fail(3);
        result = INVALID_ID;
    }
    free(f.pairs);
    free(f.edges);
    free(f.table);
    free(f.parents);
    free(f.requests);
    free(f.packed);
    free(f.hits);
    free(f.lengths);
    free(f.layers);
    frontier_stats.total_ns += now_ns() - start;
    if (completed || atomic_load(&G->failure)) return result;
    ++frontier_stats.fallback;
    return CALL(apply_rec, op, a, b, 0);
}
