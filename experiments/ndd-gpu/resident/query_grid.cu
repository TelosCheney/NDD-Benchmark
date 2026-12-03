// Compiled in the same module as and_chain.cu so the input graph stays on device.
constexpr U QueryCount = D * MaxFields, Reach = 1024, LocalTable = 2 * Reach;
// Each of the 92 base placements contributes to eight cell restrictions.
constexpr U PublishCap = 1024;

struct QueryGraph {
    U ids[Reach], position[MaxNodes], boundary[MaxFields + 1];
    U size;
};

struct BatchMeta {
    U unique, hits, duplicates, error, arena_nodes, reachable, blocks, cached;
    U publish_candidates, publish_new;
};

__device__ QueryGraph graph;
__device__ Node local_nodes[QueryCount][Reach];
__device__ U local_result[QueryCount][Reach], public_id[QueryCount][Reach];
__device__ U roots[QueryCount], published[QueryCount], ready[QueryCount], public_ready[QueryCount];
__device__ U requests[QueryCount];
__device__ BatchMeta metrics;
__device__ U publish_count[MaxFields], publish_work[MaxFields][PublishCap], start_nodes;
__device__ Node publish_keys[PublishCap];
__device__ U publish_alias[PublishCap], publish_created[PublishCap];

extern "C" __global__ void prepare_query_graph(U fields)
{
    // IDs increase in topological order. Only the final base root is traversed.
    if (error_code) return;
    graph.position[base_root] = 1;
    for (U id = node_count; id-- > 2;) {
        if (!graph.position[id]) continue;
        const Node& n = nodes[id];
        ++graph.boundary[n.field + 1];
        for (U i = 0; i < n.degree; ++i) graph.position[n.target[i]] = 1;
    }
    graph.boundary[0] = 2;
    for (U i = 1; i <= fields; ++i) graph.boundary[i] += graph.boundary[i - 1];
    graph.size = graph.boundary[fields];
    if (graph.size > Reach) { error_code = 3; return; }
    U end[MaxFields];
    for (U field = 0; field < fields; ++field) end[field] = graph.boundary[field];
    graph.ids[1] = 1;
    for (U id = 2; id < node_count; ++id) {
        if (!graph.position[id]) continue;
        U position = end[nodes[id].field]++;
        graph.ids[position] = id;
        graph.position[id] = position;
    }
    graph.position[0] = 0;
    graph.position[1] = 1;
}

extern "C" __global__ void plan_queries(const U* input, U count)
{
    metrics = {};
    start_nodes = node_count;
    for (U f = 0; f < MaxFields; ++f) publish_count[f] = 0;
    if (error_code) return;
    Key seen = 0;
    for (U i = 0; i < count; ++i) {
        U key = input[i];
        if (key >= QueryCount) { error_code = 4; return; }
        Key bit = 1ULL << key;
        if (seen & bit) ++metrics.duplicates;
        else if (ready[key]) ++metrics.hits;
        else requests[metrics.unique++] = key;
        seen |= bit;
    }
}

__device__ const Node& query_node(U key, U id)
{
    return id & Ref ? local_nodes[key][id ^ Ref] : nodes[id];
}

__device__ bool same_node(const Node& a, const Node& b)
{
    if (a.field != b.field || a.degree != b.degree) return false;
    for (U i = 0; i < a.degree; ++i)
        if (a.target[i] != b.target[i] || a.mask[i] != b.mask[i]) return false;
    return true;
}

__device__ U node_hash(const Node& node)
{
    Key hash = node.field + 1;
    for (U v = 0; v < D; ++v) {
        U target = 0;
        for (U i = 0; i < node.degree; ++i)
            if (node.mask[i] & (1u << v)) { target = node.target[i]; break; }
        hash = (hash ^ target) * 1099511628211ULL;
    }
    return hash_key(hash);
}

__device__ U batch_slot(U hash, U capacity)
{
#ifdef NDD_RESIDENT_COLLISIONS
    // Verification build: force unrelated queries' keys to the same initial buckets.
    return (hash % capacity) & 3;
#else
    return hash % capacity;
#endif
}

__device__ U canonical_candidate(U key, U position, U* unique)
{
    const Node& candidate = local_nodes[key][position];
    U hash = node_hash(candidate);
    bool global = true;
    for (U i = 0; i < candidate.degree; ++i) global &= !(candidate.target[i] & Ref);
    if (global) {
        U slot = hash % Table;
        for (U id; (id = unique_nodes[slot]); slot = (slot + 1) % Table)
            if (same_node(candidate, nodes[id])) return id;
    }
    U slot = batch_slot(hash, LocalTable);
    for (;;) {
        U old = atomicCAS(unique + slot, 0u, position);
        // All candidate keys for the current field are immutable across this pass.
        if (!old || same_node(candidate, local_nodes[key][old])) return Ref | (old ? old : position);
        slot = (slot + 1) % LocalTable;
    }
}

__device__ U make_query_candidate(U key, U position, U field, U value)
{
    U source = graph.ids[position];
    const Node& old = nodes[source];
    Node candidate = {};
    candidate.field = field;
    if (field == key / D) {
        U target = branch(source, field, value); // A skipped field keeps source.
        if (!target) return 0;
        candidate.degree = 1;
        candidate.target[0] = target;
        candidate.mask[0] = 1u << value;
    } else {
        // Merge label masks of edges with the same resulting child.
        for (U i = 0; i < old.degree; ++i) {
            U target = local_result[key][graph.position[old.target[i]]];
            if (!target) continue;
            U j = 0;
            while (j < candidate.degree && candidate.target[j] != target) ++j;
            if (j == candidate.degree) candidate.target[candidate.degree++] = target;
            candidate.mask[j] |= old.mask[i];
        }
        if (!candidate.degree) return 0;
        if (candidate.degree == 1 && candidate.mask[0] == 255) return candidate.target[0];
        if (same_node(candidate, old)) return source;
    }
    for (U i = 0; i < candidate.degree; ++i) {
        const Node& child = query_node(key, candidate.target[i]);
        candidate.suffix_count += (child.suffix_count * __popc(candidate.mask[i]))
                                  << (3 * (child.field - field - 1));
    }
    local_nodes[key][position] = candidate;
    return Ref | position;
}

extern "C" __global__ void apply_queries()
{
    if (error_code) return;
    __shared__ U unique[LocalTable];
    const U lane = threadIdx.x;
    for (U request = blockIdx.x; request < metrics.unique; request += gridDim.x) {
        U key = requests[request], field = key / D, value = key % D;
        for (U slot = lane; slot < LocalTable; slot += blockDim.x) unique[slot] = 0;
        if (!lane) {
            local_result[key][0] = 0;
            local_result[key][1] = make_query_candidate(key, 1, field, value);
        }
        for (U i = graph.boundary[field] + lane; i < graph.size; i += blockDim.x)
            local_result[key][i] = make_query_candidate(key, i, field, value);
        __syncthreads();
        if (!lane && local_result[key][1] == (Ref | 1u))
            local_result[key][1] = canonical_candidate(key, 1, unique);
        for (U i = graph.boundary[field] + lane; i < graph.size; i += blockDim.x)
            if (local_result[key][i] == (Ref | i)) local_result[key][i] = canonical_candidate(key, i, unique);
        __syncthreads();

        for (U f = field; f-- > 0;) {
            for (U i = graph.boundary[f] + lane; i < graph.boundary[f + 1]; i += blockDim.x)
                local_result[key][i] = make_query_candidate(key, i, f, value);
            __syncthreads();
            for (U i = graph.boundary[f] + lane; i < graph.boundary[f + 1]; i += blockDim.x)
                if (local_result[key][i] == (Ref | i))
                    local_result[key][i] = canonical_candidate(key, i, unique);
            __syncthreads();
        }
        if (!lane) {
            roots[key] = local_result[key][graph.position[base_root]];
            ready[key] = 1;
        }
        __syncthreads();
    }
}

__device__ U public_ref(U key, U id)
{
    return id & Ref ? public_id[key][id ^ Ref] : id;
}

// Each query contributes only the local nodes reachable from its result root.
extern "C" __global__ void mark_publication(const U* input, U count)
{
    if (error_code) return;
    if (blockIdx.x >= count) return;
    Key seen = 0;
    for (U i = 0; i < blockIdx.x; ++i) seen |= 1ULL << input[i];
    U key = input[blockIdx.x];
    if (public_ready[key] || (seen & (1ULL << key)) || !(roots[key] & Ref)) return;
    __shared__ U stack[Reach];
    __shared__ Key visited[Reach / 64];
    U length = 0;
    for (U i = 0; i < Reach / 64; ++i) visited[i] = 0;
    U first = roots[key] ^ Ref;
    visited[first / 64] |= 1ULL << (first % 64);
    stack[length++] = first;
    while (length) {
        U pos = stack[--length];
        const Node& node = local_nodes[key][pos];
        U offset = atomicAdd(publish_count + node.field, 1u);
        if (offset >= PublishCap) { atomicExch(&error_code, 6u); return; }
        publish_work[node.field][offset] = key * Reach + pos;
        for (U i = 0; i < node.degree; ++i) {
            U id = node.target[i];
            if (!(id & Ref)) continue;
            U child = id ^ Ref;
            Key bit = 1ULL << (child % 64);
            if (visited[child / 64] & bit) continue;
            visited[child / 64] |= bit;
            stack[length++] = child;
        }
    }
}

__device__ void translate(U item, U* targets)
{
    U key = item / Reach, position = item % Reach;
    const Node& node = local_nodes[key][position];
    for (U edge = 0; edge < node.degree; ++edge) {
        U mask = node.mask[edge];
        U target = public_ref(key, node.target[edge]);
        while (mask) {
            U v = __ffs(mask) - 1;
            targets[v] = target;
            mask &= mask - 1;
        }
    }
}

__device__ void finish_publication(const U* input, U count)
{
    for (U i = threadIdx.x; i < count; i += blockDim.x) {
        U key = input[i];
        // Even repeated occurrences within this batch are finalized by one lane.
        bool first = true;
        for (U j = 0; j < i; ++j) first &= input[j] != key;
        if (first && !public_ready[key]) {
            published[key] = public_ref(key, roots[key]);
            public_ready[key] = 1;
        }
    }
}

extern "C" __global__ void publish_queries(const U* input, U count, U fields)
{
    if (error_code) return;
    for (U field = fields; field-- > 0;) {
        for (U i = 0; i < publish_count[field]; ++i) {
            U item = publish_work[field][i];
            U targets[D] = {};
            translate(item, targets);
            public_id[item / Reach][item % Reach] = intern(field, targets);
            if (error_code) return;
        }
    }
    finish_publication(input, count);
}

__device__ U prepare_public_key(U field, U index, U item)
{
    U targets[D] = {};
    translate(item, targets);
    Node candidate = {};
    candidate.field = field;
    for (U v = 0; v < D; ++v) {
        U target = targets[v];
        if (!target) continue;
        U edge = 0;
        while (edge < candidate.degree && candidate.target[edge] != target) ++edge;
        if (edge == candidate.degree) candidate.target[candidate.degree++] = target;
        candidate.mask[edge] |= 1u << v;
        candidate.suffix_count += nodes[target].suffix_count << (3 * (nodes[target].field - field - 1));
    }
    if (!candidate.degree) return 0;
    if (candidate.degree == 1 && candidate.mask[0] == 255) return candidate.target[0];
    U slot = node_hash(candidate) % Table;
    for (U id; (id = unique_nodes[slot]); slot = (slot + 1) % Table)
        if (same_node(candidate, nodes[id])) return id;
    publish_keys[index] = candidate;
    return Ref | index;
}

extern "C" __global__ void publish_parallel(const U* input, U count, U fields)
{
    __shared__ U unique[2 * PublishCap];
    U lane = threadIdx.x;
    if (error_code) return;
    for (U field = fields; field-- > 0;) {
        U live = publish_count[field];
        if (!live) continue;
        for (U i = lane; i < 2 * PublishCap; i += blockDim.x) unique[i] = 0;
        for (U i = lane; i < live; i += blockDim.x)
            publish_alias[i] = prepare_public_key(field, i, publish_work[field][i]);
        __syncthreads();
        // All candidate sequences are immutable before comparing keys across queries.
        for (U i = lane; i < live; i += blockDim.x) {
            if (!(publish_alias[i] & Ref)) continue;
            const Node& node = publish_keys[i];
            U slot = batch_slot(node_hash(node), 2 * PublishCap);
            for (;;) {
                U old = atomicCAS(unique + slot, 0u, i + 1);
                if (!old || same_node(node, publish_keys[old - 1])) {
                    publish_alias[i] = Ref | (old ? old - 1 : i);
                    break;
                }
                slot = (slot + 1) % (2 * PublishCap);
            }
        }
        __syncthreads();
        for (U i = lane; i < live; i += blockDim.x) {
            if (publish_alias[i] != (Ref | i)) continue;
            U id = atomicAdd(&node_count, 1u);
            if (id >= MaxNodes) { atomicExch(&error_code, 1u); continue; }
            nodes[id] = publish_keys[i];
            publish_created[i] = id;
            U slot = node_hash(publish_keys[i]) % Table;
            while (atomicCAS(unique_nodes + slot, 0u, id)) slot = (slot + 1) % Table;
        }
        __syncthreads();
        if (error_code) return;
        for (U i = lane; i < live; i += blockDim.x) {
            U item = publish_work[field][i], alias = publish_alias[i];
            public_id[item / Reach][item % Reach] = alias & Ref ? publish_created[alias ^ Ref] : alias;
        }
        __syncthreads();
    }
    finish_publication(input, count);
}

extern "C" __global__ void collect_queries(const U* input, U count, U blocks, U publish,
                                            Key* counts, BatchMeta* output)
{
    U lane = threadIdx.x;
    if (!lane) {
        metrics.error = error_code;
        metrics.arena_nodes = node_count;
        metrics.reachable = graph.size - 2;
        metrics.blocks = min(blocks, metrics.unique);
        metrics.publish_new = node_count - start_nodes;
        for (U f = 0; f < MaxFields; ++f) metrics.publish_candidates += publish_count[f];
        for (U key = 0; key < QueryCount; ++key) metrics.cached += ready[key];
        *output = metrics;
    }
    if (lane >= count || error_code) return;
    U key = input[lane];
    const Node& node = query_node(key, publish ? published[key] : roots[key]);
    counts[lane] = node.suffix_count << (3 * node.field);
}

__device__ bool accepts(U key, U id, U assignment)
{
    while (id > 1) {
        const Node& node = query_node(key, id);
        U value = (assignment >> (3 * node.field)) & 7;
        U child = 0;
        for (U i = 0; i < node.degree; ++i)
            if (node.mask[i] & (1u << value)) { child = node.target[i]; break; }
        id = child;
    }
    return id == 1;
}

extern "C" __global__ void verify_queries(const U* placements, U length, U publish, U* failures)
{
    U key = blockIdx.x;
    if (!ready[key]) return;
    U root = publish ? published[key] : roots[key];
    for (U i = threadIdx.x; i < length; i += blockDim.x) {
        U assignment = placements[i];
        bool expected = ((assignment >> (3 * (key / D))) & 7) == key % D;
        if (accepts(key, root, assignment) != expected) atomicAdd(failures, 1u);
    }
}

// Subsequent Apply uses the published node as an ordinary session root.
extern "C" __global__ void select_published(U key)
{
    if (!public_ready[key]) error_code = 5;
    else base_root = published[key];
}
