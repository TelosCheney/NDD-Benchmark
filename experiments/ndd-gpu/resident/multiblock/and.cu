#include "layout.h"
#include "model_count.h"
#ifdef PROJECTION_GRID
#include <cuda_device_runtime_api.h>
#include <cooperative_groups.h>
#endif

#ifndef DOMAIN
#define DOMAIN 16
#endif
constexpr Id Full = ~Id{0} >> (32 - DOMAIN);
#if DOMAIN == 32
using Label = Id;
#else
using Label = Mask;
#endif

#if DOMAIN == 2
#ifdef COMPACT_BINARY_NODES
using Node = BinaryCompactNode;
#else
using Node = BinaryNode;
#endif
constexpr Id Width = 1;
#else
constexpr Id Width = DOMAIN == 8 ? 3 : DOMAIN == 16 ? 4 : 5;
struct Node {
    Word count;
    Id targets[DOMAIN];
    Label masks[DOMAIN];
    unsigned char field, degree;
};
#endif
struct Pending {
    Id refs[DOMAIN];
#ifndef COMPACT_BINARY_NODES
    Label masks[DOMAIN];
    unsigned char degree;
#endif
};
struct Candidate {
    Node node;
    Id hash;
};

extern "C" {
__device__ Id sizes[] = {sizeof(Node), sizeof(Pending), sizeof(Candidate), DOMAIN};
}

__device__ Node* nodes(State* s) { return static_cast<Node*>(s->node_data); }
__device__ Pending* pending(State* s) { return static_cast<Pending*>(s->pending); }
__device__ Candidate* keys(State* s) { return static_cast<Candidate*>(s->keys); }
__device__ Id* queue(State* s, Id field) { return s->queues + size_t(field) * s->queue_cap; }

__device__ Id hash(Word key)
{
    key ^= key >> 33;
    key *= 0xff51afd7ed558ccdULL;
    key ^= key >> 33;
    return Id(key);
}

__device__ Id start_slot(Id key, Id capacity)
{
#ifdef FORCE_COLLISIONS
    return (key & (capacity - 1)) & 3;
#else
    return key & (capacity - 1);
#endif
}

__device__ void fail(State* s, Id error, Id field)
{
    if (!atomicCAS(&s->error, 0u, error)) {
        s->fail_step = s->completed;
        s->fail_field = field;
    }
}

__device__ Id& queue_item(State* s, Id field, Id index)
{
#ifdef COMPACT_BINARY_NODES
    if (s->queue_chunks) {
        Id chunk=s->queue_chunks[size_t(field)*s->queue_chunk_stride+index/QueueChunk];
        return s->queues[size_t(chunk-1)*QueueChunk+index%QueueChunk];
    }
#endif
    return queue(s,field)[index];
}

__device__ bool enqueue(State* s, Id field, Id index, Id slot)
{
#ifdef COMPACT_BINARY_NODES
    if (s->queue_chunks) {
        Id* entry=s->queue_chunks+size_t(field)*s->queue_chunk_stride+index/QueueChunk;
        Id chunk=atomicAdd(entry,0u);
        if (!chunk) {
            chunk=atomicCAS(entry,0u,Missing);
            if (!chunk) {
                chunk=atomicAdd(&s->queue_chunk_used,1u)+1;
                atomicExch(entry,chunk);
            }
        }
        while (chunk==Missing) chunk=atomicAdd(entry,0u);
        if (chunk>s->queue_chunk_capacity) {
            fail(s,QueueStorageFull,field);
            return false;
        }
        s->queues[size_t(chunk-1)*QueueChunk+index%QueueChunk]=slot;
        return true;
    }
#endif
    queue(s,field)[index]=slot;
    return true;
}

__device__ bool equal(const Node& a, const Node& b)
{
    if (a.field != b.field || a.degree != b.degree) return false;
    for (Id e = 0; e < a.degree; ++e)
        if (a.targets[e] != b.targets[e] || a.masks[e] != b.masks[e]) return false;
    return true;
}

// Sort by the first domain value on each edge, independent of the order of emission.
__device__ Id normalize(State* s, Node& out)
{
    for (Id i = 1; i < out.degree; ++i) {
        Id child = out.targets[i], j = i;
        Label mask = out.masks[i];
        while (j && __ffs(out.masks[j - 1]) > __ffs(mask)) {
            out.targets[j] = out.targets[j - 1];
            out.masks[j] = out.masks[j - 1];
            --j;
        }
        out.targets[j] = child;
        out.masks[j] = mask;
    }
    Word key = out.field + 1;
    for (Id e = 0; e < out.degree; ++e) {
#if defined(COMPACT_BINARY_NODES)
        // The Life limit runner only counts the final projected result.
#elif DOMAIN == 2
        const Node& child = nodes(s)[out.targets[e]];
        out.count = out.count.plus(child.count.shift(child.field-out.field-1));
#else
        const Node& child = nodes(s)[out.targets[e]];
        Id gap = Width * (child.field-out.field-1);
        if (gap < 64) out.count += (child.count * __popc(out.masks[e])) << gap;
#endif
        key = (key ^ ((Word(out.targets[e]) << (8*sizeof(Label))) | out.masks[e])) * 1099511628211ULL;
    }
    return hash(key);
}

__device__ void add_edge(Node& node, Id child, Id mask)
{
    if (!child || !mask) return;
    Id position = 0;
    while (position < node.degree && node.targets[position] != child) ++position;
    if (position == node.degree) {
        node.targets[position] = child;
        node.masks[position] = 0;
        ++node.degree;
    }
    node.masks[position] |= mask;
}

__device__ Id reduced(const Node& node)
{
    if (!node.degree) return 0;
    if (node.degree == 1 && node.masks[0] == Full) return node.targets[0];
    return Missing;
}

__device__ Id lookup(State* s, const Node& node, Id key)
{
    Id slot = start_slot(key, s->unique_cap);
    for (Id tries = 0; tries < s->unique_cap; ++tries, slot = (slot + 1) & (s->unique_cap - 1)) {
        Id previous = s->unique[slot];
        if (!previous) return Missing;
        if (equal(node, nodes(s)[previous])) return previous;
    }
    fail(s, UniqueFull, node.field);
    return Missing;
}

// This has one writer per full key. Across layers the stream orders readers.
__device__ Id insert(State* s, const Node& node, Id key)
{
    Id id = atomicAdd(&s->nodes, 1u);
    if (id >= s->node_cap) { fail(s, NodesFull, node.field); return Missing; }
    nodes(s)[id] = node;
    __threadfence();
    Id slot = start_slot(key, s->unique_cap);
    for (Id tries = 0; tries < s->unique_cap; ++tries, slot = (slot + 1) & (s->unique_cap - 1))
        if (!atomicCAS(s->unique + slot, 0u, id)) return id;
    fail(s, UniqueFull, node.field);
    return Missing;
}

__device__ Id intern_input(State* s, Node& node)
{
    Id id = reduced(node);
    if (id != Missing) return id;
    Id key = normalize(s, node);
    id = lookup(s, node, key);
    if (s->error) return Missing;
    return id != Missing ? id : insert(s, node, key);
}

__device__ Id truth_root(State* s, Id field, const unsigned char* truth, Id stride)
{
    if (field == s->fields) return *truth;
    Node node{};
    node.field = field;
    for (Id i = 0; i < DOMAIN && !s->error; ++i)
        add_edge(node, truth_root(s, field + 1, truth + i * stride, stride * DOMAIN), 1u << i);
    return s->error ? Missing : intern_input(s, node);
}

#if DOMAIN != 2
// A pivot column fixes the forbidden columns in every later row. The
// resulting suffix is a chain of row masks, shared by the NDD unique table.
__device__ void queen_star(State* s, Node& pivot)
{
    Id board=~Id{0} >> (32-s->fields);
    bool fixed_prefix=s->input[0].kind==RowMask;
    Id columns=fixed_prefix?s->input[pivot.field].second:board;
    for (Id choices=columns; choices && !s->error; choices &= choices-1) {
        Id bit=choices&-choices;
        Id child=1;
        for (Id row=s->fields; row-- >Id(pivot.field)+1 && child && !s->error;) {
            Id offset=row-pivot.field;
            Id available=fixed_prefix?s->input[row].second:board;
            available &= ~(bit | (bit<<offset) | (bit>>offset));
            Node node{};
            node.field=row;
            add_edge(node,child,available);
            child=intern_input(s,node);
        }
        add_edge(pivot,child,bit);
    }
}
#endif

extern "C" __global__ void build_inputs(State* s)
{
    s->nodes = 2;
#if DOMAIN == 2
    if (s->imported_nodes) {
        s->nodes = s->imported_nodes;
        for (Id id=0; id<s->nodes; ++id) s->roots[id]=id;
        for (Id id=2; id<s->nodes; ++id) {
            Node node = nodes(s)[id];
#ifndef COMPACT_BINARY_NODES
            node.count = {};
#endif
            Id key = normalize(s,node);
            Id slot = start_slot(key,s->unique_cap);
            while (s->unique[slot]) slot=(slot+1)&(s->unique_cap-1);
            s->unique[slot]=id;
        }
        return;
    }
#endif
    nodes(s)[0] = nodes(s)[1] = {};
    nodes(s)[0].field = nodes(s)[1].field = s->fields;
#if defined(COMPACT_BINARY_NODES)
#elif DOMAIN == 2
    nodes(s)[1].count = {1,0};
#else
    nodes(s)[1].count = 1;
#endif
    s->roots[0] = 0;
    s->roots[1] = 1;
    for (Id i = 0; i < s->inputs && !s->error; ++i) {
        Input input = s->input[i];
        Node node{};
        node.field = input.first;
        if (input.kind == RowMask) {
            add_edge(node, 1, input.second);
        } else if (input.kind == Row) {
            Id mask = input.second ? 1u << (input.second - 1) : ~Id{0} >> (32 - s->fields);
            add_edge(node, 1, mask);
        } else if (input.kind == Pair) {
            for (Id a = 0; a < DOMAIN && !s->error; ++a) {
                Node lower{};
                lower.field = input.second;
                for (Id b = 0; b < DOMAIN; ++b) {
                    Id distance = a > b ? a - b : b - a;
                    if (a >= s->fields || b >= s->fields || (a != b && distance != input.second - input.first))
                        add_edge(lower, 1, 1u << b);
                }
                add_edge(node, intern_input(s, lower), 1u << a);
            }
#if DOMAIN != 2
        } else if (input.kind == QueenStar) {
            queen_star(s,node);
#endif
        } else {
            s->roots[2 + i] = truth_root(s, 0, s->truth + input.first, 1);
            continue;
        }
        if (!s->error) s->roots[2 + i] = intern_input(s, node);
    }
}

struct WorkStats { unsigned candidates, nonempty, requests, duplicates, probes; };

__device__ Id pair_ref(State* s, Operation op, Id a, Id b, WorkStats& stats)
{
    if ((op == And || op == Or) && a > b) { Id t=a; a=b; b=t; }
    switch (op) {
    case And:
        if (!a) return 0;
        if (a==1 || a==b) return b;
        break;
    case Or:
        if (!a || a==b) return b;
        if (a==1) return 1;
        break;
    case Diff:
        if (!a || b==1 || a==b) return 0;
        if (!b) return a;
        break;
    case Exist:
        if (nodes(s)[a].field > b/8) return a;
        break;
    default:
        return 0;
    }
    ++stats.requests;
    Word key=(Word(op)<<61)|(Word(a)<<32)|b;
    Id slot=start_slot(hash(key),s->cache_cap);
    for (Id tries=0; tries<s->cache_cap; ++tries, slot=(slot+1)&(s->cache_cap-1)) {
        Word present=atomicCAS(s->cache+slot,0ull,key);
        if (!present) {
            if (s->diagnostic) stats.probes+=tries+1;
            Id field=op==Exist?nodes(s)[a].field:min(nodes(s)[a].field,nodes(s)[b].field);
            Id offset=atomicAdd(s->used+field,1u);
            if (offset>=s->queue_cap) { fail(s,QueueFull,field); return 0; }
            if (!enqueue(s,field,offset,slot)) return 0;
            s->results[slot]=Missing;
            return Ref|slot;
        }
        if (present==key) {
            ++stats.duplicates;
            if (s->diagnostic) stats.probes+=tries+1;
            return Ref|slot;
        }
    }
    fail(s,CacheFull,nodes(s)[a].field);
    return 0;
}

__device__ Id at(State* s, Id id, Id f, Id value)
{
    const Node& node=nodes(s)[id];
    if (node.field!=f) return id;
    for (Id i=0; i<node.degree; ++i)
        if (node.masks[i]&(1u<<value)) return node.targets[i];
    return 0;
}

__device__ void emit(Pending& out, Id& degree, Id mask, Id ref)
{
    if (mask && ref) {
#ifdef COMPACT_BINARY_NODES
        out.refs[degree++]=ref | (mask<<29);
#else
        out.masks[degree]=mask;
        out.refs[degree++]=ref;
#endif
    }
}

__device__ void begin_apply(State* s, Id step)
{
    if (s->error) return;
    for (Id f = 0; f < s->fields; ++f) s->used[f] = s->offsets[f] = 0;
    Instruction instruction = s->instructions[step];
    WorkStats stats{};
    Id a=s->roots[instruction.left];
    Id b=instruction.operation==Exist?instruction.right:s->roots[instruction.right];
    if (a==Missing || b==Missing) { fail(s,BadHandle,0); return; }
    s->root_ref=pair_ref(s,instruction.operation,a,b,stats);
}

__device__ Id actual_stride(State* s, Id length)
{
    return (length <= s->cutoff ? 1 : gridDim.x) * blockDim.x;
}

__device__ void expand_layer(State* s, Id step, Id field)
{
    if (s->error) return;
    Id length = s->used[field];
    if (!length) return;
    Id offset = 0;
    if (threadIdx.x == 0 && blockIdx.x == 0) {
        s->peak_queue = max(s->peak_queue, length);
        s->cached_pairs += length;
    }
    for (Id f = 0; f < field; ++f) offset += s->used[f];
    if (offset + length > s->pending_cap) {
        if (threadIdx.x == 0 && blockIdx.x == 0) fail(s, EdgesFull, field);
        return;
    }
    if (threadIdx.x == 0 && blockIdx.x == 0) {
        s->offsets[field] = offset;
        s->peak_pending = max(s->peak_pending, offset + length);
    }

    Id stride = actual_stride(s, length);
    Id index = blockIdx.x * blockDim.x + threadIdx.x;
    if (index >= stride) return;
    WorkStats stats{};
    for (; index < length; index += stride) {
        Id slot = queue_item(s,field,index);
        Word key = s->cache[slot];
        auto op=Operation(key>>61);
        Id a=Id(key>>32)&OperandMask, b=Id(key);
        const Node& left=nodes(s)[a];
        Pending& work=pending(s)[offset+index];
        Id count=0;
        if (op==Exist) {
            if (field<b/8) {
                stats.candidates+=left.degree;
                for (Id i=0; i<left.degree; ++i)
                    emit(work,count,left.masks[i],pair_ref(s,Exist,left.targets[i],b,stats));
            } else {
                Id bit=1u<<(b%8);
                for (Id value=0; value<DOMAIN; ++value) if (!(value&bit)) {
                    ++stats.candidates;
                    emit(work,count,(1u<<value)|(1u<<(value|bit)),
                         pair_ref(s,Or,at(s,a,field,value),at(s,a,field,value|bit),stats));
                }
            }
        } else {
            const Node& right=nodes(s)[b];
#if DOMAIN == 2
            stats.candidates+=2;
            for (Id value=0; value<2; ++value)
                emit(work,count,1u<<value,pair_ref(s,op,at(s,a,field,value),at(s,b,field,value),stats));
#else
            if (left.field==right.field) {
                stats.candidates+=left.degree*right.degree;
                Id covered=0;
                for (Id i=0; i<left.degree; ++i) {
                    Id residual=left.masks[i];
                    covered|=residual;
                    for (Id j=0; j<right.degree; ++j) {
                        Id mask=left.masks[i]&right.masks[j];
                        if (!mask) continue;
                        residual &= ~mask;
                        emit(work,count,mask,pair_ref(s,op,left.targets[i],right.targets[j],stats));
                    }
                    if (op!=And) emit(work,count,residual,left.targets[i]);
                }
                if (op==Or) for (Id j=0; j<right.degree; ++j)
                    emit(work,count,right.masks[j]&~covered,right.targets[j]);
            } else {
                bool earlier_left=left.field==field;
                const Node& early=earlier_left?left:right;
                stats.candidates+=early.degree;
                Id covered=0;
                for (Id i=0; i<early.degree; ++i) {
                    covered|=early.masks[i];
                    emit(work,count,early.masks[i],
                         pair_ref(s,op,earlier_left?early.targets[i]:a,earlier_left?b:early.targets[i],stats));
                }
                if (op==Or || (op==Diff && !earlier_left))
                    emit(work,count,Full&~covered,earlier_left?b:a);
            }
#endif
        }
#ifdef COMPACT_BINARY_NODES
        for (Id e=count;e<DOMAIN;++e) work.refs[e]=0;
#else
        work.degree = count;
#endif
        stats.nonempty += count;
    }
    if (s->diagnostic) {
        Layer& layer = s->layers[step * s->fields + field];
        if (blockIdx.x == 0 && threadIdx.x == 0) {
            layer.pairs = length;
            layer.blocks = min((length + blockDim.x - 1) / blockDim.x, stride / blockDim.x);
            layer.narrow = length <= s->cutoff;
        }
        if (stats.candidates) atomicAdd(&layer.candidates, Word(stats.candidates));
        if (stats.nonempty) atomicAdd(&layer.nonempty, Word(stats.nonempty));
        if (stats.requests) atomicAdd(&layer.requests, Word(stats.requests));
        if (stats.duplicates) atomicAdd(&layer.duplicates, Word(stats.duplicates));
        if (stats.probes) atomicAdd(&layer.cache_probes,Word(stats.probes));
    }
}

__device__ Id result_of(State* s, Id ref)
{
    if (!(ref & Ref)) return ref;
    Id result = s->results[ref ^ Ref];
    // An alias names the same-layer batch leader, whose result is published.
    return result & Ref ? s->results[result ^ Ref] : result;
}

__device__ void prepare_layer(State* s, Id step, Id field)
{
    if (s->error) return;
    Id length = s->used[field], stride = actual_stride(s, length);
    Id index = blockIdx.x * blockDim.x + threadIdx.x, hits = 0;
    if (index >= stride) return;
    for (; index < length; index += stride) {
        Id slot = queue_item(s,field,index);
        const Pending& work = pending(s)[s->offsets[field] + index];
        Candidate& candidate = keys(s)[index];
        Node node{};
        node.field = field;
#ifdef COMPACT_BINARY_NODES
        for (Id e=0; e<DOMAIN && work.refs[e]; ++e) {
            Id word=work.refs[e];
            Id mask=(word>>29)&3;
            add_edge(node,result_of(s,word&(Ref|OperandMask)),mask);
        }
#else
        for (Id e = 0; e < work.degree; ++e) add_edge(node, result_of(s, work.refs[e]), work.masks[e]);
#endif
        Id id = reduced(node);
        if (id == Missing) {
            candidate.hash = normalize(s, node);
            id = lookup(s, node, candidate.hash);
            if (id == Missing) candidate.node = node;
            else ++hits;
        }
        s->results[slot] = id;
    }
    if (s->diagnostic && hits) atomicAdd(&s->layers[step * s->fields + field].unique_hits, Word(hits));
}

__device__ void deduplicate_layer(State* s, Id step, Id field)
{
    if (s->error) return;
    Id length = s->used[field], stride = actual_stride(s, length);
    Id index = blockIdx.x * blockDim.x + threadIdx.x, hits = 0;
    if (index >= stride) return;
    Word epoch = Word(1 + step * s->fields + field) << 32;
    for (; index < length; index += stride) {
        Id pair = queue_item(s,field,index);
        if (s->results[pair] != Missing) continue;
        const Candidate& key = keys(s)[index];
        Id slot = start_slot(key.hash, s->batch_cap);
        bool matched = false;
        for (Id tries = 0; tries < s->batch_cap; ++tries, slot = (slot + 1) & (s->batch_cap - 1)) {
            Word old = atomicCAS(s->batch + slot, 0ull, 0ull);
            if ((old & 0xffffffff00000000ull) != epoch) {
                Word claimed = atomicCAS(s->batch + slot, old, epoch | index);
                if (claimed == old) { matched = true; break; }
                old = claimed;
            }
            Id other = Id(old);
            const Candidate& candidate = keys(s)[other];
            if (candidate.hash == key.hash && equal(candidate.node, key.node)) {
                s->results[pair] = Ref | queue_item(s,field,other);
                ++hits;
                matched = true;
                break;
            }
        }
        if (!matched) fail(s, BatchFull, field);
    }
    if (s->diagnostic && hits) atomicAdd(&s->layers[step * s->fields + field].batch_hits, Word(hits));
}

__device__ void publish_layer(State* s, Id field)
{
    if (s->error) return;
    Id length = s->used[field], stride = actual_stride(s, length);
    Id index = blockIdx.x * blockDim.x + threadIdx.x;
    Id published=0;
    if (index >= stride) return;
    for (; index < length; index += stride) {
        Id pair = queue_item(s,field,index);
        if (s->results[pair] != Missing) continue;
        const Candidate& candidate = keys(s)[index];
        Id result=insert(s,candidate.node,candidate.hash);
        s->results[pair]=result;
        published+=result!=Missing;
    }
    if (s->diagnostic && published) atomicAdd(&s->layers[s->completed*s->fields+field].published,Word(published));
}

__device__ void end_apply(State* s, Id step)
{
    if (s->error) return;
    s->roots[2 + s->inputs + step] = result_of(s, s->root_ref);
    if (s->trace) s->trace[step]={s->nodes,0,0};
    ++s->completed;
}

#include "schedule.cuh"

#ifdef PROJECTION_GRID
__device__ ModelCount count_suffix(State* s, Id id, const ModelCount* counts)
{
    auto node=nodes(s)[id];
    ModelCount count{};
    for (Id edge=0;edge<node.degree;++edge) {
        Id child=node.targets[edge];
        count=count.plus(counts[child].times(__popc(node.masks[edge]))
                         .shift(Width*(nodes(s)[child].field-node.field-1)));
    }
    return count;
}
#include "count_result.cuh"
#endif

extern "C" __global__ void finish(State* s)
{
    Id last = s->completed ? s->roots[1 + s->inputs + s->completed] : 1;
#if defined(COMPACT_BINARY_NODES)
    Word solutions=0;
#elif DOMAIN == 2
    const Node& root=nodes(s)[last];
    Exact count=root.count.shift(root.field).down(s->count_shift);
    if (count.high && !s->error && !s->exact_result) fail(s,CountOverflow,root.field);
    Word solutions=count.low;
#else
    const Node& root=nodes(s)[last];
    Id shift = Width * root.field;
    Word solutions = shift < 64 ? root.count << shift : 0;
#endif
    *s->report = {solutions, s->error, s->completed,
                  s->fail_step, s->fail_field, min(s->nodes, s->node_cap), s->cached_pairs,
                  s->peak_queue, s->peak_pending};
}

__device__ bool evaluate(State* s, Id root, Word assignment)
{
    while (root > 1) {
        const Node& node = nodes(s)[root];
        Id mask = 1u << ((assignment >> (Width*node.field)) & (DOMAIN - 1));
        root = 0;
        for (Id e = 0; e < node.degree; ++e)
            if (node.masks[e] & mask) { root = node.targets[e]; break; }
    }
    return root == 1;
}

extern "C" __global__ void evaluate_roots(State* s, const Word* values, Id count,
                                           const Id* indices, Id roots, unsigned char* output)
{
    Id index = blockIdx.x * blockDim.x + threadIdx.x;
    if (index < count * roots)
        output[index] = evaluate(s, s->roots[indices[index / count]], values[index % count]);
}

#ifndef COMPACT_BINARY_NODES
// Validate every truth value in N=8. The host oracle gives the accepted prefix length.
extern "C" __global__ void verify_prefixes(State* s, const unsigned char* accepted,
                                             Id assignments, Id* errors, Word* counts)
{
    Id index = blockIdx.x * blockDim.x + threadIdx.x;
    if (index >= assignments) return;
    Id until = accepted[index];
    for (Id i = 0; i < s->completed; ++i) {
        Id root = s->roots[2 + s->inputs + i];
        bool actual = evaluate(s, root, index);
        if (actual != (i < until)) { atomicAdd(errors, 1u); return; }
    }
    if (index < s->completed) {
        const Node& node = nodes(s)[s->roots[2 + s->inputs + index]];
#if DOMAIN == 2
        counts[index] = node.count.shift(node.field).low;
#else
        counts[index] = node.count << (Width*node.field);
#endif
    }
}

extern "C" __global__ void prefix_counts(State* s, Word* counts)
{
    Id i = threadIdx.x;
    if (i >= s->completed) return;
    const Node& node = nodes(s)[s->roots[2 + s->inputs + i]];
#if DOMAIN == 2
    counts[i] = node.count.shift(node.field).low;
#else
    counts[i] = node.count << (Width*node.field);
#endif
}


#if DOMAIN == 2
extern "C" __global__ void exact_prefixes(State* s, Exact* counts)
{
    Id step=blockIdx.x*blockDim.x+threadIdx.x;
    if (step<s->completed) {
        Id root=s->roots[2+s->inputs+step];
        if (root==Missing) counts[step]={~0ull,~0ull};
        else {
            Node node=nodes(s)[root];
            counts[step]=node.count.shift(node.field);
        }
    }
}

extern "C" __global__ void evaluate_binary(State* s, const Exact* samples, Id length, Id roots, unsigned char* output)
{
    Id i=blockIdx.x*blockDim.x+threadIdx.x;
    if (i>=length*roots) return;
    Id id=s->roots[i/length];
    if (id==Missing) { output[i]=2; return; }
    Exact sample=samples[i%length];
    while (id>1) {
        Id f=nodes(s)[id].field;
        Id value=f<64 ? ((sample.low>>f)&1) : ((sample.high>>(f-64))&1);
        id=at(s,id,f,value);
    }
    output[i]=id;
}
#endif
#endif

#if DOMAIN == 2
// Reference fused next/prev: eliminate matching levels before publishing a
// conjunction node, using the same cache/unique table as the staged executor.
__device__ __noinline__ Id product(State* s, Id a, Id b, Id kind)
{
    if (s->error) return 0;
    if (a>b) { Id t=a; a=b; b=t; }
    if (kind==Or) {
        if (!a || a==b) return b;
        if (a==1) return 1;
    } else {
        if (!a) return 0;
        if (a==1 && b==1) return 1;
    }
    Word key=(Word(kind)<<61)|(Word(a)<<32)|b;
    Id slot=hash(key)&(s->cache_cap-1);
    for (Id attempts=0; s->cache[slot]; ++attempts) {
        if (s->cache[slot]==key) return result_of(s,Ref|slot);
        if (attempts>=s->cache_cap-1) { fail(s,CacheFull,0); return 0; }
        slot=(slot+1)&(s->cache_cap-1);
    }
    s->cache[slot]=key;
    ++s->cached_pairs;
    Id field=min(nodes(s)[a].field,nodes(s)[b].field);
    Id low=product(s,at(s,a,field,0),at(s,b,field,0),kind);
    Id high=product(s,at(s,a,field,1),at(s,b,field,1),kind);
    Id result=0;
    if (!s->error) {
        if (kind!=Or && field%2==kind-Fused) result=product(s,low,high,Or);
        else {
            Node node{};
            node.field=field;
            add_edge(node,low,1);
            add_edge(node,high,2);
            result=intern_input(s,node);
        }
    }
    return s->results[slot]=result;
}

extern "C" __global__ void fused_product(State* s, Id step)
{
    if (s->error) return;
    Instruction command=s->instructions[step];
    Id a=s->roots[command.left], b=s->roots[command.right];
    if (a==Missing || b==Missing) { fail(s,BadHandle,0); return; }
    s->root_ref=product(s,a,b,Fused+command.parameter);
}
#endif

extern "C" __global__ void set_pending_cap(State* s,Id cap) { s->pending_cap=cap; }

extern "C" __global__ void collect_live(State* s,Id recover,GcRecord* records,Id index)
{
    if (s->error && (!recover || s->error!=EdgesFull)) return;
    GcRecord record{};
    record.step=s->completed;
    record.recovered_error=s->error;
    record.before=min(s->nodes,s->node_cap);
    Id published=2+s->inputs+s->completed;
    Id* map=s->remap;
    for (Id i=0;i<published;++i) {
        Id root=s->roots[i];
        if (root==Missing) continue;
        if (i<2 || i+1==published || s->retained[i]>=s->completed) {
            map[root]=1;
            ++record.roots_kept;
        } else {
            s->roots[i]=Missing;
            ++record.roots_released;
        }
    }
    for (Id id=record.before;id-- >2;) if (map[id]) {
        const auto& node=nodes(s)[id];
        for (Id e=0;e<node.degree;++e) map[node.targets[e]]=1;
    }
    map[0]=0;
    map[1]=1;
    Id used=2;
    for (Id id=2;id<record.before;++id) if (map[id]) {
        Node node=nodes(s)[id];
        for (Id e=0;e<node.degree;++e) node.targets[e]=map[node.targets[e]];
        map[id]=used;
        nodes(s)[used]=node;
        Node key_node=node;
#ifndef COMPACT_BINARY_NODES
        key_node.count={};
#endif
        Id k=normalize(s,key_node);
        Id slot=start_slot(k,s->unique_cap);
        while (s->unique[slot]) slot=(slot+1)&(s->unique_cap-1);
        s->unique[slot]=used++;
        record.live_edges+=node.degree;
    }
    for (Id i=0;i<published;++i) if (s->roots[i]!=Missing) s->roots[i]=map[s->roots[i]];
    s->nodes=used;
    record.after=used;
    ++s->collections;
    s->live_peak=max(s->live_peak,used);
    s->recovered_nodes+=record.before-used;
    if (recover) s->error=0;
    records[index]=record;
}
