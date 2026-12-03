#include "edge_batch.h"

#include <inttypes.h>
#include <omp.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#ifdef NDD_GPU_WIDE_BITS
enum { MASK_WORDS = 4 };
#else
enum { MASK_WORDS = 2 };
#endif

static uint64_t now_ns(void)
{
    struct timespec time;
    clock_gettime(CLOCK_MONOTONIC, &time);
    return (uint64_t)time.tv_sec * 1000000000 + time.tv_nsec;
}

static void expand_cpu(const BatchEdge *edges, const BatchRequest *requests, size_t count,
                       BatchHit *out, unsigned *lengths, int workers)
{
    if (workers == 1) {
        for (size_t i = 0; i < count; ++i)
            lengths[i] = intersect_edges(edges, requests[i], out + requests[i].output);
    } else {
#pragma omp parallel for num_threads(workers) schedule(static)
        for (size_t i = 0; i < count; ++i)
            lengths[i] = intersect_edges(edges, requests[i], out + requests[i].output);
    }
}

static size_t compare(size_t count, const BatchRequest *requests, const BatchHit *expected,
                      const unsigned *sizes, const BatchHit *out, const unsigned *lengths)
{
    size_t total = 0;
    for (size_t i = 0; i < count; ++i) {
        if (lengths[i] != sizes[i]) return SIZE_MAX;
        if (memcmp(expected + requests[i].output, out + requests[i].output,
                   sizes[i] * sizeof(*out))) return SIZE_MAX;
        total += sizes[i];
    }
    return total;
}

static void print(const char *mode, unsigned repeat, const uint64_t *dims, size_t nonempty,
                  unsigned keep, uint64_t host, uint64_t pack, uint64_t consume, BatchCudaStats gpu)
{
    printf("%s,%u,%" PRIu64 ",%" PRIu64 ",%" PRIu64 ",%zu,%u,%" PRIu64 ",%" PRIu64
           ",%" PRIu64 ",%" PRIu64 ",%" PRIu64 ",%" PRIu64 ",%" PRIu64 ",%zu\n",
           mode, repeat, dims[1], dims[3], dims[2], nonempty, keep, host, pack, consume,
           gpu.h2d_ns, gpu.kernel_ns, gpu.d2h_ns, gpu.sync_ns, gpu.device_bytes);
}

static int replay(FILE *file, unsigned repeats, unsigned keep)
{
    uint64_t dims[4];
    if (fread(dims, sizeof(dims), 1, file) != 1) return 0;
    size_t edge_count = dims[0], count = dims[1], slots = dims[2];
    if (!count || !slots || !edge_count || (edge_count | count | slots) > UINT32_MAX) return 0;
    BatchEdge *edges = calloc(edge_count, sizeof(*edges)), *packed = calloc(edge_count, sizeof(*packed));
    BatchRequest *requests = calloc(count, sizeof(*requests)), *packed_requests = calloc(count, sizeof(*requests));
    BatchHit *expected = calloc(slots, sizeof(*expected)), *out = calloc(slots, sizeof(*out));
    unsigned *sizes = calloc(count, sizeof(*sizes)), *lengths = calloc(count, sizeof(*lengths));
    int ok = edges && packed && requests && packed_requests && expected && out && sizes && lengths;
    if (ok) ok = fread(edges, sizeof(*edges), edge_count, file) == edge_count &&
                 fread(requests, sizeof(*requests), count, file) == count && fgetc(file) == EOF;
    for (size_t i = 0; ok && i < count; ++i) {
        BatchRequest r = requests[i];
        size_t end = i + 1 < count ? requests[i + 1].output : slots;
        ok = (size_t)r.left + r.left_count <= edge_count && (size_t)r.right + r.right_count <= edge_count &&
             r.output < end && end <= slots &&
             r.left_count <= 64 * MASK_WORDS && r.right_count <= 64 * MASK_WORDS;
        if (!ok) break;
        unsigned long long masks[2][MASK_WORDS] = {0};
        unsigned starts[] = {r.left, r.right}, counts[] = {r.left_count, r.right_count};
        for (unsigned side = 0; side < 2; ++side) {
            for (unsigned j = 0; j < counts[side]; ++j) {
                BatchEdge edge = edges[starts[side] + j];
                unsigned long long words[] = {edge.low, edge.high,
#ifdef NDD_GPU_WIDE_BITS
                                              edge.upper_low, edge.upper_high,
#endif
                };
                for (size_t k = 0; k < MASK_WORDS; ++k) {
                    if (words[k] & masks[side][k]) ok = 0;
                    masks[side][k] |= words[k];
                }
            }
        }
        size_t maximum = 0;
        for (size_t k = 0; k < MASK_WORDS; ++k)
            maximum += __builtin_popcountll(masks[0][k] & masks[1][k]);
        if (maximum > (size_t)r.left_count * r.right_count) maximum = (size_t)r.left_count * r.right_count;
        if (maximum > end - r.output) ok = 0;
        for (unsigned j = 0; j < r.right_count; ++j) {
            uint32_t pick = (uint32_t)(r.right + j) * UINT32_C(2654435761);
            if (pick % 100 >= keep) {
                BatchEdge *edge = &edges[r.right + j];
                *edge = (BatchEdge){.target = edge->target};
            }
        }
    }
    if (!ok) goto cleanup;
    expand_cpu(edges, requests, count, expected, sizes, 1);
    expand_cpu(edges, requests, count, out, lengths, 6);
    ok = batch_cuda_init() && batch_cuda_upload(edges, edge_count, requests, count, slots) &&
         batch_cuda_launch() && batch_cuda_download(out, lengths) &&
         compare(count, requests, expected, sizes, out, lengths) != SIZE_MAX;
    if (!ok) goto cleanup;

    puts("mode,repeat,parents,candidates,output_slots,nonempty,retention_pct,host_ns,pack_ns,consume_ns,"
         "h2d_ns,kernel_ns,d2h_ns,sync_ns,device_bytes");
    for (unsigned repeat = 1; ok && repeat <= repeats; ++repeat) {
        for (unsigned step = 0; ok && step < 4; ++step) {
            unsigned mode = repeat % 2 ? step : 3 - step;
            const char *names[] = {"cpu1", "cpu6", "resident", "transfer"};
            uint64_t pack = 0, start = now_ns();
            if (mode == 3) {
                memcpy(packed, edges, edge_count * sizeof(*edges));
                memcpy(packed_requests, requests, count * sizeof(*requests));
                pack = now_ns() - start;
            }
            BatchCudaStats before = batch_cuda_stats();
            if (mode < 2) expand_cpu(edges, requests, count, out, lengths, mode ? 6 : 1);
            else {
                if (mode == 3) ok = batch_cuda_upload(packed, edge_count, packed_requests, count, slots);
                if (ok) ok = batch_cuda_launch();
                if (ok && mode == 3) ok = batch_cuda_download(out, lengths);
            }
            uint64_t end = now_ns(), host = end - start;
            BatchCudaStats after = batch_cuda_stats();
            if (ok && mode == 2) ok = batch_cuda_download(out, lengths);
            if (!ok) break;
            uint64_t consume_start = now_ns();
            size_t nonempty = compare(count, requests, expected, sizes, out, lengths);
            uint64_t consume = now_ns() - consume_start;
            if (nonempty == SIZE_MAX) { ok = 0; break; }
            BatchCudaStats measured = {
                .h2d_ns = mode == 3 ? after.h2d_ns - before.h2d_ns : 0,
                .kernel_ns = after.kernel_ns - before.kernel_ns,
                .d2h_ns = mode == 3 ? after.d2h_ns - before.d2h_ns : 0,
                .sync_ns = after.sync_ns - before.sync_ns,
                .device_bytes = mode >= 2 ? after.device_bytes : 0
            };
            print(names[mode], repeat, dims, nonempty, keep, host, pack, consume, measured);
        }
    }
cleanup:
    free(edges);
    free(packed);
    free(requests);
    free(packed_requests);
    free(expected);
    free(out);
    free(sizes);
    free(lengths);
    return ok;
}

int main(int argc, char **argv)
{
    if (argc != 4) {
        fprintf(stderr, "Usage: %s trace.bin repetitions retention_pct\n", argv[0]);
        return 2;
    }
    unsigned repeats = (unsigned)strtoul(argv[2], NULL, 10);
    unsigned keep = (unsigned)strtoul(argv[3], NULL, 10);
    if (!repeats || keep > 100) return 2;
    FILE *file = fopen(argv[1], "rb");
    if (!file) { perror(argv[1]); return 2; }
    int ok = replay(file, repeats, keep);
    fclose(file);
    if (!ok) fprintf(stderr, "Replay or validation failed: %s\n", argv[1]);
    return ok ? 0 : 1;
}
