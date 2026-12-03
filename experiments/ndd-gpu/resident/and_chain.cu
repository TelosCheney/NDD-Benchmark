// Bounded, single-CTA reference implementation. A fresh CUDA module owns one arena.
using U = unsigned;
using Key = unsigned long long;
constexpr U D = 8, MaxFields = 8, Block = 128;
constexpr U Table = 1u << 17, MaxNodes = Table / 2, Ref = 1u << 31;

struct Node {
    U field, degree;
    U target[D], mask[D];
    Key suffix_count;
};

__device__ Node nodes[MaxNodes];
__device__ U unique_nodes[Table], node_count, error_code;
__device__ Key pair_keys[Table];
__device__ U result[Table], children[Table][D];
__device__ U work[MaxFields][Table], used[MaxFields], constraints[MaxFields * D], base_root;

#ifdef NDD_RESIDENT_PROFILE
struct ChainProfile {
    Key busy_rounds, unresolved_pairs, peak_unresolved, expand_cycles, pair_dedup_cycles;
    Key label_merge_cycles, count_cycles, unique_cycles, intern_calls;
};
__device__ ChainProfile chain_profile[2][MaxFields];
__device__ U profile_phase, profile_intern;

__device__ U finish_intern(U field, U id, Key start)
{
    if (profile_intern) chain_profile[profile_phase][field].unique_cycles += clock64() - start;
    return id;
}
#define INTERN_RESULT(value) finish_intern(field, value, unique_start)
#else
#define INTERN_RESULT(value) (value)
#endif


__device__ U hash_key(Key x)
{
    x ^= x >> 33;
    x *= 0xff51afd7ed558ccdULL;
    return U(x ^ (x >> 33));
}

// One writer owns the unique table. Canonical edge order follows the first set bit.
__device__ U intern(U field, const U* targets)
{
    Node node = {};
    node.field = field;
    Key hash = field + 1;
#ifdef NDD_RESIDENT_PROFILE
    Key label_start = clock64();
#endif
    for (U v = 0; v < D; ++v) {
        U target = targets[v];
        hash = (hash ^ target) * 1099511628211ULL;
        if (!target) continue;
        U i = 0;
        while (i < node.degree && node.target[i] != target) ++i;
        if (i == node.degree) node.target[node.degree++] = target;
        node.mask[i] |= 1u << v;
#ifndef NDD_RESIDENT_PROFILE
        node.suffix_count += nodes[target].suffix_count << (3 * (nodes[target].field - field - 1));
#endif
    }
#ifdef NDD_RESIDENT_PROFILE
    Key count_start = clock64();
    for (U i = 0; i < node.degree; ++i) {
        const Node& child = nodes[node.target[i]];
        node.suffix_count += (child.suffix_count * __popc(node.mask[i])) << (3 * (child.field - field - 1));
    }
    Key unique_start = clock64();
    if (profile_intern) {
        ChainProfile& profile = chain_profile[profile_phase][field];
        profile.label_merge_cycles += count_start - label_start;
        profile.count_cycles += unique_start - count_start;
        ++profile.intern_calls;
    }
#endif
    if (!node.degree) return INTERN_RESULT(0);
    if (node.degree == 1 && node.mask[0] == 255) return INTERN_RESULT(node.target[0]);
    U slot = hash_key(hash) % Table;
    for (;;) {
        U id = unique_nodes[slot];
        if (!id) {
            if (node_count == MaxNodes) { atomicExch(&error_code, 1u); return INTERN_RESULT(0); }
            nodes[node_count] = node;
            unique_nodes[slot] = node_count;
            return INTERN_RESULT(node_count++);
        }
        const Node& old = nodes[id];
        bool equal = old.field == field && old.degree == node.degree;
        for (U i = 0; equal && i < node.degree; ++i)
            equal = old.target[i] == node.target[i] && old.mask[i] == node.mask[i];
        if (equal) return INTERN_RESULT(id);
        slot = (slot + 1) % Table;
    }
}

#undef INTERN_RESULT

__device__ U branch(U id, U field, U value)
{
    const Node& node = nodes[id];
    if (node.field != field) return id;
    for (U i = 0; i < node.degree; ++i)
        if (node.mask[i] & (1u << value)) return node.target[i];
    return 0;
}

__device__ U pair_ref(U a, U b)
{
    if (a > b) { U swap = a; a = b; b = swap; }
    if (!a) return 0;
    if (a == 1 || a == b) return b;
    Key key = (Key(a) << 32) | b;
    U slot = hash_key(key) % Table;
    for (U probes = 0; probes < Table; ++probes) {
        Key old = atomicCAS(pair_keys + slot, 0ULL, key);
        if (!old) {
            U field = min(nodes[a].field, nodes[b].field);
            U index = atomicAdd(used + field, 1u);
            work[field][index] = slot;
        }
        if (!old || old == key) return Ref | slot;
        slot = (slot + 1) % Table;
    }
    atomicExch(&error_code, 2u);
    return 0;
}

__device__ U resolve(U ref) { return ref & Ref ? result[ref ^ Ref] : ref; }

// The host's instruction (i,i) denotes the row domain, (i,j) a nonattack constraint.
// Values outside the board remain legal in the pair constraint, as in native compact.
__device__ U input_root(U n, U first, U second)
{
    U top[D], lower[D];
    for (U a = 0; a < D; ++a) {
        if (first == second) { top[a] = a < n; continue; }
        for (U b = 0; b < D; ++b) {
            U distance = a > b ? a - b : b - a;
            lower[b] = a >= n || b >= n || (a != b && distance != second - first);
        }
        top[a] = intern(second, lower);
    }
    return intern(first, top);
}

extern "C" __global__ void and_chain(U fields, U steps, const U* commands, Key* report, U queries)
{
    __shared__ U root, root_pair, batch_targets[Block][D];
    const U lane = threadIdx.x;
    if (!lane) {
#ifdef NDD_RESIDENT_PROFILE
        profile_phase = queries != 0;
        profile_intern = 0;
#endif
        if (!queries) {
            nodes[0].field = nodes[1].field = fields;
            nodes[1].suffix_count = 1;
            node_count = 2;
        }
        root = 1;
        for (U i = 0; i < steps; ++i) {
            U field = commands[2*i], value = commands[2*i+1];
            if (queries) {
                U targets[D] = {};
                targets[value] = 1;
                constraints[i] = intern(field, targets);
            } else {
                constraints[i] = input_root(fields, field, value);
            }
        }
#ifdef NDD_RESIDENT_PROFILE
        profile_intern = 1;
#endif
    }
    __syncthreads();
    for (U step = 0; step < steps; ++step) {
        if (lane < fields) used[lane] = 0;
        __syncthreads();
        if (!lane) root_pair = pair_ref(queries ? base_root : root, constraints[step]);
        __syncthreads();
        for (U field = 0; field < fields; ++field) {
#ifdef NDD_RESIDENT_PROFILE
            ChainProfile& profile = chain_profile[profile_phase][field];
            if (!lane && used[field]) {
                ++profile.busy_rounds;
                profile.unresolved_pairs += used[field];
                profile.peak_unresolved = max(profile.peak_unresolved, Key(used[field]));
            }
            Key expand = 0, dedup = 0;
#endif
            for (U i = lane; i < used[field]; i += Block) {
                U slot = work[field][i];
                Key key = pair_keys[slot];
#ifdef NDD_RESIDENT_PROFILE
                Key start = clock64();
                U left[D], right[D];
                for (U v = 0; v < D; ++v) {
                    left[v] = branch(U(key >> 32), field, v);
                    right[v] = branch(U(key), field, v);
                }
                Key branches = clock64();
                for (U v = 0; v < D; ++v) children[slot][v] = pair_ref(left[v], right[v]);
                expand += branches - start;
                dedup += clock64() - branches;
#else
                for (U v = 0; v < D; ++v)
                    children[slot][v] = pair_ref(branch(U(key >> 32), field, v),
                                                 branch(U(key), field, v));
#endif
            }
#ifdef NDD_RESIDENT_PROFILE
            if (expand) atomicAdd(&profile.expand_cycles, expand);
            if (dedup) atomicAdd(&profile.pair_dedup_cycles, dedup);
#endif
            __syncthreads();  // Child requests always belong to a later field.
        }
        for (U field = fields; field-- > 0;) {
            for (U offset = 0; offset < used[field]; offset += Block) {
                U batch = min(Block, used[field] - offset);
                if (lane < batch) {
                    U slot = work[field][offset + lane];
                    for (U v = 0; v < D; ++v) batch_targets[lane][v] = resolve(children[slot][v]);
                }
                __syncthreads();
                if (!lane) {
                    for (U i = 0; i < batch; ++i)
                        result[work[field][offset+i]] = intern(field, batch_targets[i]);
                }
                __syncthreads();
            }
        }
        if (!lane) {
            root = resolve(root_pair);
            if (!queries && step+1 == steps) base_root = root;
            report[step] = nodes[root].suffix_count << (3 * nodes[root].field);
            report[steps] = error_code;
            report[steps+1] = node_count;
        }
        __syncthreads();
        if (error_code) return;
    }
}
