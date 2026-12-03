#ifndef NDD_EDGE_BATCH_H
#define NDD_EDGE_BATCH_H

typedef struct {
    unsigned long long low, high;
    unsigned target;
#ifdef NDD_GPU_WIDE_BITS
    unsigned long long upper_low, upper_high;
#endif
} BatchEdge;

typedef struct {
    unsigned left, right, left_count, right_count, output;
} BatchRequest;

typedef struct {
    unsigned long long low, high;
    unsigned a, b;
#ifdef NDD_GPU_WIDE_BITS
    unsigned long long upper_low, upper_high;
#endif
} BatchHit;

#ifdef __CUDACC__
#define BATCH_INLINE static __host__ __device__ inline
#else
#define BATCH_INLINE static inline
#endif

/* Both executors write compact per-parent output in left-major order.
 * Disjoint labels bound the output by the number of values in the field. */
BATCH_INLINE unsigned intersect_edges(const BatchEdge *edges, BatchRequest request, BatchHit *out)
{
    unsigned count = 0;
    for (unsigned i = 0; i < request.left_count; ++i) {
        BatchEdge a = edges[request.left + i];
        for (unsigned j = 0; j < request.right_count; ++j) {
            BatchEdge b = edges[request.right + j];
            unsigned long long low = a.low & b.low, high = a.high & b.high;
#ifdef NDD_GPU_WIDE_BITS
            unsigned long long upper_low = a.upper_low & b.upper_low, upper_high = a.upper_high & b.upper_high;
            if (low | high | upper_low | upper_high) {
#else
            if (low | high) {
#endif
                BatchHit *hit = out + count++;
                hit->low = low;
                hit->high = high;
                hit->a = a.target;
                hit->b = b.target;
#ifdef NDD_GPU_WIDE_BITS
                hit->upper_low = upper_low;
                hit->upper_high = upper_high;
#endif
            }
        }
    }
    return count;
}

#ifndef __CUDACC__
#include <stddef.h>
#include <stdint.h>

typedef struct {
    size_t device_bytes, free_bytes, total_bytes;
    uint64_t init_ns, h2d_ns, kernel_ns, d2h_ns, sync_ns;
} BatchCudaStats;

int batch_cuda_init(void);
BatchCudaStats batch_cuda_stats(void);
int batch_cuda_upload(const BatchEdge *, size_t, const BatchRequest *, size_t, size_t);
int batch_cuda_launch(void);
int batch_cuda_download(BatchHit *, unsigned *);
#endif
#endif
