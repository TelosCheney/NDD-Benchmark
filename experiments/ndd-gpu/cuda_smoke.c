#include "edge_batch.h"
#include <stdio.h>

int main(void)
{
    BatchEdge edges[] = {{.low = 0xa, .high = 0x20, .target = 17},
                         {.low = 0xc, .high = 0x30, .target = 42}, {.low = 1, .target = 23}};
#ifdef NDD_GPU_WIDE_BITS
    edges[0].upper_low = edges[1].upper_low = 1;
    edges[0].upper_high = edges[1].upper_high = 1ull << 63;
#endif
    BatchRequest requests[] = {{0, 1, 1, 2, 0}, {0, 2, 1, 1, 2}};
    BatchHit out[3];
    unsigned counts[2];
    if (!batch_cuda_init() ||
        !batch_cuda_upload(edges, 3, requests, 2, 3) ||
        !batch_cuda_launch() || !batch_cuda_download(out, counts)) return 1;
    if (counts[0] != 1 || counts[1] || out[0].low != 8 || out[0].high != 0x20 ||
        out[0].a != 17 || out[0].b != 42) return 2;
#ifdef NDD_GPU_WIDE_BITS
    if (out[0].upper_low != 1 || out[0].upper_high != (1ull << 63)) return 2;
#endif
    puts("CUDA smoke checked 2 parents, including a high-word hit and an empty result");
    return 0;
}
