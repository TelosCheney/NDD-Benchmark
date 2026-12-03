#include "edge_batch.h"

extern "C" __global__ void expand_edges(const BatchEdge *edges, const BatchRequest *requests,
                                        unsigned count, BatchHit *hits, unsigned *lengths)
{
    unsigned i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i < count) {
        BatchRequest request = requests[i];
        lengths[i] = intersect_edges(edges, request, hits + request.output);
    }
}
