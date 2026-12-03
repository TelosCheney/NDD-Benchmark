#pragma once

using Id = unsigned;
using Word = unsigned long long;
using Mask = unsigned short;
constexpr Id MaxFields = 256;
constexpr Id Ref = 1u << 31, Missing = ~0u;
constexpr Id QueueChunk = 4096;

enum InputKind : Id { Row, Pair, Truth, RowMask, QueenStar };
enum Failure : Id { NoError, NodesFull, UniqueFull, CacheFull, QueueFull, EdgesFull, BatchFull, CountOverflow, BadHandle,
                    LabelsFull, ValuesFull, QueueStorageFull };

struct Input { Id kind, first, second; };
enum Operation : Id { And, Or, Diff, Exist, Fused };
constexpr Id OperandMask = (1u << 29) - 1;
struct Instruction {
    Id left, right;
    Operation operation = And;
    Id first = 0, last = 0; // last is exclusive; zero denotes the full field range.
    Id parameter = 0;
};

#ifdef __CUDACC__
#define COUNT_FN __host__ __device__ inline
#else
#define COUNT_FN inline
#endif
struct Exact {
    Word low{}, high{};
    COUNT_FN Exact plus(Exact rhs) const {
        return {low + rhs.low, high + rhs.high + (low + rhs.low < low)};
    }
    COUNT_FN Exact shift(Id amount) const {
        if (!amount) return *this;
        if (amount >= 128) return {};
        if (amount >= 64) return {0, low << (amount-64)};
        return {low << amount, (high << amount) | (low >> (64-amount))};
    }
    COUNT_FN Exact down(Id amount) const {
        if (!amount) return *this;
        if (amount >= 128) return {};
        if (amount >= 64) return {high >> (amount-64), 0};
        return {(low >> amount) | (high << (64-amount)), high >> amount};
    }
};
#undef COUNT_FN

struct BinaryNode {
    Exact count;
    Id targets[2];
    Mask masks[2];
    unsigned short field;
    unsigned char degree;
};

struct BinaryCompactNode {
    Id targets[2];
    Mask masks[2];
    unsigned short field;
    unsigned char degree;
};

struct Report {
    Word solutions;
    Id error, completed, fail_step, fail_field, nodes, cached_pairs, peak_queue, peak_pending;
};

struct Layer {
    Word candidates, nonempty, requests, duplicates, unique_hits, batch_hits;
    Word cache_probes, published;
    Id pairs, blocks, narrow;
};

struct StepRecord { Id nodes, edges, scratch_edges; };
struct State {
    Id fields, inputs, steps, node_cap, unique_cap, cache_cap, queue_cap, pending_cap, batch_cap;
    Id cutoff, diagnostic, count_shift, exact_result, recycle_cache;
    Id nodes, cached_pairs, error, fail_step, fail_field, completed, root_ref;
    Id used[MaxFields], offsets[MaxFields], peak_queue, peak_pending;
    const Input* input;
    const Instruction* instructions;
    const unsigned char* truth;
    Id* roots;
    const Id* retained;
    Id* remap;
    StepRecord* trace;
    Id root_count, imported_nodes;
    Id collections, live_peak, recovered_nodes;
    void* node_data;
    Id* unique;
    Word* cache;
    Id* results;
    Id* queues;
    Id* queue_chunks;
    Id queue_chunk_stride, queue_chunk_capacity, queue_chunk_used;
    void* pending;
    void* keys;
    Word* batch;
    Layer* layers;
    Report* report;
};

struct WideMask { Word words[4]; };
struct WideEdge { WideMask mask; Id target; };
struct PackedMask16 { Mask words[1]; };
struct PackedEdge16 { PackedMask16 mask; Id target; };
struct PooledEdge { Id label, target; };
struct SparseLabel { Id offset, size; };
struct WideNode { Word count; Id offset; unsigned short degree; unsigned char field; };
struct WidePending { Id offset, degree; };
struct WideKey { WideNode node; Id hash; };

struct WideState {
    State base;
    void* edges;
    void* scratch;
    const Id* input_roots;
    Id input_nodes, input_edges, edge_capacity, scratch_capacity, edge_used, scratch_used, scratch_peak;
    Id* label_status;
    void* labels;
    unsigned char* label_values;
    Id label_capacity, value_capacity, label_used, value_used;
    Word* captured;
    Id capture_step, capture_field;
};

struct WideReport { Report base; Id allocated_edges, peak_edges, labels, value_bytes; };
struct OperandRange { Id node, offset; };
struct PackedGc { Id before_nodes, before_edges, live_nodes, live_edges, error; };

struct GcRecord { Id step, before, after, live_edges, roots_kept, roots_released, recovered_error; };
