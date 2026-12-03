#include "layout.h"
#include "model_count.h"
#ifndef LABEL_MODE
#define LABEL_MODE 0
#endif
#ifdef PROJECTION_GRID
#include <cuda_device_runtime_api.h>
#include <cooperative_groups.h>
#endif

// Sparse edge arrays share the schedule across four- and eight-bit fields.
#if DOMAIN == 16
using Edge = PackedEdge16;
using EdgeMask = PackedMask16;
constexpr Id Width = 4, MaskWords = 1;
constexpr Mask All = ~Mask(0);
#else
using Edge = WideEdge;
using EdgeMask = WideMask;
constexpr Id Width = 8, MaskWords = 4;
constexpr Word All = ~Word(0);
#endif
extern "C" { __device__ Id sizes[] = {sizeof(WideNode), sizeof(WidePending), sizeof(WideKey), DOMAIN, sizeof(Edge),
                                      LABEL_MODE ? sizeof(PooledEdge) : sizeof(Edge), LABEL_MODE}; }

__device__ WideNode* nodes(State* s) { return static_cast<WideNode*>(s->node_data); }
__device__ WideState* wide(State* s) { return reinterpret_cast<WideState*>(s); }
__device__ Edge* scratch(State* s) { return static_cast<Edge*>(wide(s)->scratch); }
__device__ WidePending* pending(State* s) { return static_cast<WidePending*>(s->pending); }
__device__ WideKey* keys(State* s) { return static_cast<WideKey*>(s->keys); }
__device__ Id* queue(State* s, Id f) { return s->queues + size_t(f) * s->queue_cap; }

__device__ Id hash(Word x)
{
    x ^= x >> 33;
    x *= 0xff51afd7ed558ccdULL;
    return Id(x ^ (x >> 33));
}
__device__ void fail(State* s, Id kind, Id f)
{
    if (!atomicCAS(&s->error, 0u, kind)) {
        s->fail_step = s->completed;
        s->fail_field = f;
    }
}
#include "label_pool.cuh"

__device__ bool nonempty(const EdgeMask& m)
{
    for (Id w=0;w<MaskWords;++w) if (m.words[w]) return true;
    return false;
}
__device__ bool full(const EdgeMask& m)
{
    for (Id w=0;w<MaskWords;++w) if (m.words[w]!=All) return false;
    return true;
}
__device__ Id first(const EdgeMask& m)
{
    for (Id i = 0; i < MaskWords; ++i) if (m.words[i]) return 64*i + __ffsll(m.words[i]);
    return DOMAIN+1;
}
__device__ Id key_hash(Id field, Id count, const Edge* edges)
{
    Word h = field + 1;
    for (Id i=0; i<count; ++i) {
        h = (h ^ edges[i].target) * 1099511628211ULL;
        for (Id w=0; w<MaskWords; ++w) h = (h ^ edges[i].mask.words[w]) * 1099511628211ULL;
    }
    return hash(h);
}
__device__ bool equal(WideNode a, const Edge* ae, WideNode b, const Edge* be)
{
    if (a.field != b.field || a.degree != b.degree) return false;
    for (Id i=0; i<a.degree; ++i) {
        if (ae[i].target != be[i].target) return false;
        for (Id w=0; w<MaskWords; ++w) if (ae[i].mask.words[w] != be[i].mask.words[w]) return false;
    }
    return true;
}
__device__ Id lookup(State* s, WideNode node, const Edge* edges, Id h)
{
    Id slot = h & (s->unique_cap-1);
    for (Id i=0; i<s->unique_cap; ++i, slot=(slot+1)&(s->unique_cap-1)) {
        Id id = s->unique[slot];
        if (!id) return Missing;
        WideNode old = nodes(s)[id];
        if (old.field!=node.field || old.degree!=node.degree) continue;
        bool match=true;
        for (Id j=0;j<node.degree && match;++j) {
            Edge rhs=read_edge(s,old.offset+j);
            match=edges[j].target==rhs.target;
            for (Id word=0;word<MaskWords;++word) match&=edges[j].mask.words[word]==rhs.mask.words[word];
        }
        if (match) return id;
    }
    fail(s,UniqueFull,node.field);
    return Missing;
}
__device__ void insert(State* s, Id id, Id h, Id field)
{
    Id slot=h&(s->unique_cap-1);
    for (Id i=0; i<s->unique_cap; ++i, slot=(slot+1)&(s->unique_cap-1))
        if (!atomicCAS(s->unique+slot,0u,id)) return;
    fail(s,UniqueFull,field);
}

extern "C" __global__ void build_inputs(State* s)
{
    auto* w=wide(s);
    s->nodes=w->input_nodes;
    w->edge_used=w->input_edges;
    for (Id id=2; id<s->nodes; ++id) {
        WideNode n=nodes(s)[id];
        auto* input=static_cast<Edge*>(LABEL_MODE?w->scratch:w->edges)+n.offset;
        if (LABEL_MODE) for (Id i=0;i<n.degree;++i) write_edge(s,n.offset+i,input[i],n.field);
        if (s->error) return;
        insert(s,id,key_hash(n.field,n.degree,input),n.field);
    }
    for (Id i=0; i<s->inputs+2; ++i) s->roots[i]=w->input_roots[i];
}

struct Work { Id candidates, nonempty, requests, hits; };

__device__ Id pair_ref(State* s, Operation op, Id a, Id b, Work& work)
{
    if ((op==And || op==Or) && a>b) { Id tmp=a; a=b; b=tmp; }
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
        if (nodes(s)[a].field>b/8) return a;
        break;
    default:
        return 0;
    }
    ++work.requests;
    Word key=(Word(op)<<61)|(Word(a)<<32)|b;
    Id slot=hash(key)&(s->cache_cap-1);
    for (Id i=0;i<s->cache_cap;++i,slot=(slot+1)&(s->cache_cap-1)) {
        Word old=atomicCAS(s->cache+slot,0ull,key);
        if (!old) {
            Id f=op==Exist?nodes(s)[a].field:min(nodes(s)[a].field,nodes(s)[b].field);
            Id at=atomicAdd(s->used+f,1u);
            if (at>=s->queue_cap) { fail(s,QueueFull,f); return 0; }
            queue(s,f)[at]=slot;
            s->results[slot]=Missing;
            return Ref|slot;
        }
        if (old==key) { ++work.hits; return Ref|slot; }
    }
    fail(s,CacheFull,nodes(s)[a].field);
    return 0;
}
__device__ Id result_of(State* s, Id ref)
{
    if (!(ref&Ref)) return ref;
    Id r=s->results[ref^Ref];
    return r&Ref ? s->results[r^Ref] : r;
}
__device__ Id stride(State* s, Id length)
{
    return (length<=s->cutoff ? 1:gridDim.x)*blockDim.x;
}
__device__ void begin_apply(State* s, Id step)
{
    if (s->error) return;
    for (Id f=0; f<s->fields; ++f) s->used[f]=s->offsets[f]=0;
    wide(s)->scratch_used=0;
    Work stats{};
    Instruction command=s->instructions[step];
    Id a=s->roots[command.left];
    Id b=command.operation==Exist?command.right:s->roots[command.right];
    if (a==Missing || b==Missing) { fail(s,BadHandle,0); return; }
    s->root_ref=pair_ref(s,command.operation,a,b,stats);
}

__device__ Id at(State* s, Id id, Id field, Id value)
{
    WideNode n=nodes(s)[id];
    if (n.field!=field) return id;
    for (Id i=0; i<n.degree; ++i) {
        Edge edge=read_edge(s,n.offset+i);
        if (edge.mask.words[value/64]&(1ull<<(value%64))) return edge.target;
    }
    return 0;
}

__device__ void emit(Edge* out, Id& count, EdgeMask mask, Id id)
{
    if (!nonempty(mask)) return;
    if (out) out[count]={mask,id};
    ++count;
}

template<Operation Op>
__device__ Id overlaps(State* s, Id a, Id b, Id field, Edge* output, Work& stats)
{
    const WideNode left=nodes(s)[a];
    Id count=0;
    if (Op==Exist) {
        if (field<b/8) {
            if (output) for (Id i=0;i<left.degree;++i) {
                Edge e=read_edge(s,left.offset+i);
                output[i]={e.mask,pair_ref(s,Exist,e.target,b,stats)};
            }
            return left.degree;
        }
        Id bit=1u<<(b%8);
        for (Id v=0;v<DOMAIN;++v) if (!(v&bit)) {
            Id peer=v|bit, x=at(s,a,field,v), y=at(s,a,field,peer);
            if (!x && !y) continue;
            EdgeMask mask{};
            mask.words[v/64]|=1ull<<(v%64);
            mask.words[peer/64]|=1ull<<(peer%64);
            emit(output,count,mask,output?pair_ref(s,Or,x,y,stats):0);
        }
        return count;
    }
    WideNode right=nodes(s)[b];
    if (left.field!=right.field) {
        bool earlier=left.field==field;
        WideNode root=earlier?left:right;
        EdgeMask covered{};
        for (Id i=0;i<root.degree;++i) {
            Edge e=read_edge(s,root.offset+i);
            if (Op!=And) for (Id w=0;w<MaskWords;++w) covered.words[w]|=e.mask.words[w];
            emit(output,count,e.mask,output?pair_ref(s,Op,earlier?e.target:a,earlier?b:e.target,stats):0);
        }
        if (Op==Or || (Op==Diff && !earlier)) {
            for (Id w=0;w<MaskWords;++w) covered.words[w]=~covered.words[w];
            emit(output,count,covered,earlier?b:a);
        }
        return count;
    }
#if LABEL_MODE == 2
    if (Op==And) {
        for (Id i=0;i<left.degree;++i) for (Id j=0;j<right.degree;++j) {
            Id a_edge=left.offset+i, b_edge=right.offset+j;
            EdgeMask mask=sparse_intersection(s,a_edge,b_edge);
            if (nonempty(mask)) emit(output,count,mask,output?pair_ref(s,And,edge_target(s,a_edge),edge_target(s,b_edge),stats):0);
        }
        return count;
    }
#endif
    EdgeMask covered{};
    for (Id i=0;i<left.degree;++i) {
        Edge x=read_edge(s,left.offset+i);
        EdgeMask residual=x.mask;
        if (Op==Or) for (Id w=0;w<MaskWords;++w) covered.words[w]|=residual.words[w];
        for (Id j=0;j<right.degree;++j) {
            Edge y=read_edge(s,right.offset+j);
            EdgeMask mask;
            for (Id w=0;w<MaskWords;++w) {
                mask.words[w]=x.mask.words[w]&y.mask.words[w];
                if (Op!=And) residual.words[w]&=~mask.words[w];
            }
            if (nonempty(mask)) emit(output,count,mask,output?pair_ref(s,Op,x.target,y.target,stats):0);
        }
        if (Op!=And) emit(output,count,residual,x.target);
    }
    if (Op==Or) for (Id j=0;j<right.degree;++j) {
        Edge y=read_edge(s,right.offset+j);
        EdgeMask mask;
        for (Id w=0;w<MaskWords;++w) mask.words[w]=y.mask.words[w]&~covered.words[w];
        emit(output,count,mask,y.target);
    }
    return count;
}

__device__ Id dispatch(State* s, Operation op, Id a, Id b, Id field, Edge* out, Work& work)
{
    switch (op) {
    case And: return overlaps<And>(s,a,b,field,out,work);
    case Or: return overlaps<Or>(s,a,b,field,out,work);
    case Diff: return overlaps<Diff>(s,a,b,field,out,work);
    case Exist: return overlaps<Exist>(s,a,b,field,out,work);
    default: return 0;
    }
}

__device__ void expand_layer(State* s, Id step, Id f)
{
    if (s->error || !s->used[f]) return;
    auto* w=wide(s);
    Id len=s->used[f], jump=stride(s,len), offset=0;
    for (Id i=0; i<f; ++i) offset+=s->used[i];
    if (offset+len>s->pending_cap) {
        if (!blockIdx.x && !threadIdx.x) fail(s,EdgesFull,f);
        return;
    }
    Id index=blockIdx.x*blockDim.x+threadIdx.x;
    if (index>=jump) return;
    bool capturing=w->captured && w->capture_step==step && w->capture_field==f;
    if (!index) {
        s->offsets[f]=offset;
        s->peak_queue=max(s->peak_queue,len);
        s->peak_pending=max(s->peak_pending,offset+len);
        s->cached_pairs+=len;
        if (capturing) w->captured[0]=len;
    }
    Work stats{};
    for (; index<len; index+=jump) {
        Word key=s->cache[queue(s,f)[index]];
        if (capturing) w->captured[index+1]=key;
        auto op=Operation(key>>61);
        Id a=Id(key>>32)&OperandMask, b=Id(key);
        WideNode left=nodes(s)[a];
        if (op==Exist) stats.candidates+=f==b/8?DOMAIN/2:left.degree;
        else {
            WideNode right=nodes(s)[b];
            stats.candidates+=left.field==right.field?left.degree*right.degree:left.field==f?left.degree:right.degree;
        }
        Id count=dispatch(s,op,a,b,f,nullptr,stats);
        stats.nonempty+=count;
        Id pos=atomicAdd(&w->scratch_used,count);
        if (pos+count>w->scratch_capacity) { fail(s,EdgesFull,f); return; }
        if (count) dispatch(s,op,a,b,f,scratch(s)+pos,stats);
        pending(s)[offset+index]={pos,count};
    }
    if (s->diagnostic) {
        Layer& profile=s->layers[step*s->fields+f];
        if (!blockIdx.x && !threadIdx.x) {
            profile.pairs=len;
            profile.blocks=min((len+blockDim.x-1)/blockDim.x,jump/blockDim.x);
            profile.narrow=len<=s->cutoff;
        }
        if (stats.candidates) atomicAdd(&profile.candidates,Word(stats.candidates));
        if (stats.nonempty) atomicAdd(&profile.nonempty,Word(stats.nonempty));
        if (stats.requests) atomicAdd(&profile.requests,Word(stats.requests));
        if (stats.hits) atomicAdd(&profile.duplicates,Word(stats.hits));
    }
}

__device__ void prepare_layer(State* s, Id step, Id f)
{
    if (s->error) return;
    Id len=s->used[f], jump=stride(s,len), index=blockIdx.x*blockDim.x+threadIdx.x, hits=0;
    if (index>=jump) return;
    for (; index<len; index+=jump) {
        WidePending p=pending(s)[s->offsets[f]+index];
        Edge* edges=scratch(s)+p.offset;
        Id keep=0;
        for (Id i=0; i<p.degree; ++i) {
            Edge edge=edges[i];
            edge.target=result_of(s,edge.target);
            if (!edge.target) continue;
            Id j=0;
            while (j<keep && edges[j].target!=edge.target) ++j;
            if (j==keep) edges[keep++]=edge;
            else for (Id w=0; w<MaskWords; ++w) edges[j].mask.words[w]|=edge.mask.words[w];
        }
        Id out=0;
        if (keep==1 && full(edges[0].mask)) out=edges[0].target;
        else if (keep) {
            for (Id i=1; i<keep; ++i) {
                Edge edge=edges[i];
                Id j=i, bit=first(edge.mask);
                while (j && first(edges[j-1].mask)>bit) { edges[j]=edges[j-1]; --j; }
                edges[j]=edge;
            }
            WideNode n{0,p.offset,(unsigned short)keep,(unsigned char)f};
            for (Id i=0; i<keep; ++i) {
                Id card=0;
                for (Id w=0; w<MaskWords; ++w) card+=__popcll(edges[i].mask.words[w]);
                WideNode child=nodes(s)[edges[i].target];
                Id shift=Width*(child.field-f-1);
                if (shift<64) n.count+=(child.count*card)<<shift;
            }
            Id hash=key_hash(f,keep,edges);
            out=lookup(s,n,edges,hash);
            if (out==Missing) keys(s)[index]={n,hash};
            else ++hits;
        }
        s->results[queue(s,f)[index]]=out;
    }
    if (s->diagnostic && hits) atomicAdd(&s->layers[step*s->fields+f].unique_hits,Word(hits));
}

__device__ void deduplicate_layer(State* s, Id step, Id f)
{
    if (s->error) return;
    Id len=s->used[f], jump=stride(s,len), index=blockIdx.x*blockDim.x+threadIdx.x, hits=0;
    if (index>=jump) return;
    Word epoch=Word(1+step*s->fields+f)<<32;
    auto* edges=scratch(s);
    for (; index<len; index+=jump) {
        Id pair=queue(s,f)[index];
        if (s->results[pair]!=Missing) continue;
        WideKey key=keys(s)[index];
        Id slot=key.hash&(s->batch_cap-1), tries=0;
        for (; tries<s->batch_cap; ++tries, slot=(slot+1)&(s->batch_cap-1)) {
            Word old=atomicCAS(s->batch+slot,0ull,0ull);
            if ((old&0xffffffff00000000ull)!=epoch) {
                Word won=atomicCAS(s->batch+slot,old,epoch|index);
                if (won==old) break;
                old=won;
            }
            WideKey leader=keys(s)[Id(old)];
            if (leader.hash==key.hash &&
                equal(key.node,edges+key.node.offset,leader.node,edges+leader.node.offset)) {
                s->results[pair]=Ref|queue(s,f)[Id(old)];
                ++hits;
                break;
            }
        }
        if (tries==s->batch_cap) fail(s,BatchFull,f);
    }
    if (s->diagnostic && hits) atomicAdd(&s->layers[step*s->fields+f].batch_hits,Word(hits));
}

__device__ void publish_layer(State* s, Id f)
{
    if (s->error) return;
    auto* w=wide(s);
    Id len=s->used[f], jump=stride(s,len), index=blockIdx.x*blockDim.x+threadIdx.x;
    if (index>=jump) return;
    for (; index<len; index+=jump) {
        Id pair=queue(s,f)[index];
        if (s->results[pair]!=Missing) continue;
        WideKey key=keys(s)[index];
        Id id=atomicAdd(&s->nodes,1u), pos=atomicAdd(&w->edge_used,key.node.degree);
        if (id>=s->node_cap) { fail(s,NodesFull,f); continue; }
        if (pos+key.node.degree>w->edge_capacity) { fail(s,EdgesFull,f); continue; }
        for (Id i=0; i<key.node.degree; ++i) write_edge(s,pos+i,scratch(s)[key.node.offset+i],f);
        if (s->error) continue;
        key.node.offset=pos;
        nodes(s)[id]=key.node;
        __threadfence();
        insert(s,id,key.hash,f);
        s->results[pair]=id;
    }
}

__device__ void end_apply(State* s, Id step)
{
    if (s->error) return;
    wide(s)->scratch_peak=max(wide(s)->scratch_peak,wide(s)->scratch_used);
    s->roots[2+s->inputs+step]=result_of(s,s->root_ref);
    if (s->trace) s->trace[step]={s->nodes,wide(s)->edge_used,wide(s)->scratch_used};
    ++s->completed;
}

#include "schedule.cuh"

#ifdef PROJECTION_GRID
__device__ ModelCount count_suffix(State* s, Id id, const ModelCount* counts)
{
    auto node=nodes(s)[id];
    ModelCount count{};
    for (Id i=0;i<node.degree;++i) {
        auto edge=read_edge(s,node.offset+i);
        Id card=0;
        for (Id word=0;word<MaskWords;++word) card+=__popcll(edge.mask.words[word]);
        count=count.plus(counts[edge.target].times(card)
                         .shift(Width*(nodes(s)[edge.target].field-node.field-1)));
    }
    return count;
}
#include "count_result.cuh"
#endif

extern "C" __global__ void finish(State* s)
{
    Id id=s->completed?s->roots[1+s->inputs+s->completed]:1;
    WideNode n=nodes(s)[id];
    if (id==1 && s->completed && Width*s->fields>=64 && !s->exact_result) fail(s,CountOverflow,s->fields);
    Word count=Width*n.field>=64?0:n.count<<(Width*n.field);
    *reinterpret_cast<WideReport*>(s->report)={
        {count>>s->count_shift,s->error,s->completed,s->fail_step,s->fail_field,min(s->nodes,s->node_cap),
         s->cached_pairs,s->peak_queue,s->peak_pending},wide(s)->edge_used,wide(s)->scratch_peak,
        wide(s)->label_used,wide(s)->value_used};
}

__device__ Word scramble(Word x)
{
    x ^= x >> 12;
    x ^= x << 25;
    return x ^ (x >> 27);
}

// Every nonterminal path in a nonzero reduced graph has a satisfying assignment.
extern "C" __global__ void cube_models(State* s, Id length, Word* values)
{
    Id i=blockIdx.x*blockDim.x+threadIdx.x;
    if (i>=length) return;
    Word random=scramble(0x82735f7ULL+i*0x9e3779b97f4a7c15ULL), assignment=random;
    Id id=s->roots[1+s->inputs+s->completed];
    while (id>1) {
        WideNode n=nodes(s)[id];
        random=scramble(random);
        Edge edge=read_edge(s,n.offset+Id(random% n.degree));
        Id value=Id(random)&(DOMAIN-1);
        while (!(edge.mask.words[value/64]&(1ull<<(value%64)))) value=(value+1)&(DOMAIN-1);
        assignment=(assignment&~(Word(DOMAIN-1)<<(Width*n.field)))|(Word(value)<<(Width*n.field));
        id=edge.target;
    }
    values[i]=assignment;
}

extern "C" __global__ void cube_membership(State* s, const Word* samples, Id length,
                                             const unsigned char* expected, Id* errors)
{
    Id i=blockIdx.x*blockDim.x+threadIdx.x;
    if (i>=length*s->completed) return;
    Word value=samples[i%length];
    Id id=s->roots[2+s->inputs+i/length];
    while (id>1) {
        WideNode n=nodes(s)[id];
        Id byte=Id(value>>(Width*n.field))&(DOMAIN-1);
        id=0;
        for (Id j=0; j<n.degree; ++j) {
            Edge edge=read_edge(s,n.offset+j);
            if (edge.mask.words[byte/64]&(1ull<<(byte%64))) { id=edge.target; break; }
        }
    }
    if (id!=expected[i]) atomicAdd(errors,1u);
}

extern "C" __global__ void packed_counts(State* s, Word* output)
{
    Id step=blockIdx.x*blockDim.x+threadIdx.x;
    if (step>=s->completed) return;
    WideNode n=nodes(s)[s->roots[2+s->inputs+step]];
    output[step]=Width*n.field>=64?0:n.count<<(Width*n.field);
}

extern "C" __global__ void packed_targets(State* s, Id* output)
{
    for (Id i=blockIdx.x*blockDim.x+threadIdx.x;i<wide(s)->edge_used;i+=gridDim.x*blockDim.x)
        output[i]=edge_target(s,i);
}

extern "C" __global__ void packed_operands(State* s,const OperandRange* source,Id size,WideEdge* output)
{
    for (Id i=blockIdx.x*blockDim.x+threadIdx.x;i<size;i+=gridDim.x*blockDim.x) {
        OperandRange range=source[i];
        WideNode n=nodes(s)[range.node];
        for (Id j=0;j<n.degree;++j) {
            Edge edge=read_edge(s,n.offset+j);
            WideEdge record{};
            for (Id w=0;w<MaskWords;++w) record.mask.words[w]=edge.mask.words[w];
            record.target=edge.target;
            output[range.offset+j]=record;
        }
    }
}

extern "C" __global__ void packed_mark(State* s,Id* map,PackedGc* result)
{
    auto* w=wide(s);
    for (Id i=0;i<s->inputs+2;++i) map[s->roots[i]]=1;
    map[s->roots[1+s->inputs+s->completed]]=1;
    PackedGc info{s->nodes,w->edge_used,2,0,0};
    // Publishing allocates the children of each nonterminal before the parent.
    for (Id id=s->nodes;id-- >2;) if (map[id]) {
        WideNode node=nodes(s)[id];
        ++info.live_nodes;
        info.live_edges+=node.degree;
        for (Id j=0;j<node.degree;++j) map[edge_target(s,node.offset+j)]=1;
    }
    if (info.live_edges>w->scratch_capacity) info.error=EdgesFull;
    *result=info;
}

extern "C" __global__ void packed_relocate(State* s,Id* map)
{
    auto* w=wide(s);
    map[0]=0;
    map[1]=1;
    Id used=2, edge_offset=0;
    // Edges and node IDs are reserved by separate atomics during publishing.
    // Stage the live edges in scratch since the two arena orders can differ.
    for (Id old=2;old<s->nodes;++old) if (map[old]) {
        WideNode node=nodes(s)[old];
        for (Id j=0;j<node.degree;++j) {
            Edge edge=read_edge(s,node.offset+j);
            edge.target=map[edge.target];
            scratch(s)[edge_offset+j]=edge;
        }
        node.offset=edge_offset;
        edge_offset+=node.degree;
        map[old]=used;
        nodes(s)[used++]=node;
    }
    for (Id i=0;i<s->inputs+2;++i) s->roots[i]=map[s->roots[i]];
    Id last=s->inputs+s->completed+1;
    s->roots[last]=map[s->roots[last]];
    for (Id i=s->inputs+2;i<last;++i) s->roots[i]=Missing;
    s->nodes=used;
    w->edge_used=edge_offset;
    w->label_used=w->value_used=0;
}

extern "C" __global__ void packed_rebuild(State* s)
{
    Id i=blockIdx.x*blockDim.x+threadIdx.x, jump=gridDim.x*blockDim.x;
    for (Id id=i+2;id<s->nodes;id+=jump) {
        WideNode n=nodes(s)[id];
        const Edge* edges=scratch(s)+n.offset;
        for (Id j=0;j<n.degree;++j) write_edge(s,n.offset+j,edges[j],n.field);
        if (!s->error) insert(s,id,key_hash(n.field,n.degree,edges),n.field);
    }
}

extern "C" __global__ void packed_final_bits(State* s,const Word* samples,Id length,unsigned char* output)
{
    Id i=blockIdx.x*blockDim.x+threadIdx.x;
    if (i>=length) return;
    Id node=s->roots[1+s->inputs+s->completed];
    while (node>1) {
        Id field=nodes(s)[node].field;
        node=at(s,node,field,(samples[i]>>(Width*field))&(DOMAIN-1));
    }
    output[i]=node;
}

extern "C" __global__ void packed_check_reapply(State* s,Id* result)
{
    *result=!s->error && result_of(s,s->root_ref)==s->roots[s->inputs+s->completed+1];
}

#if LABEL_MODE
extern "C" __global__ void packed_labels(State* s,WideMask* output,Id* size)
{
    auto* w=wide(s);
    for (Id i=blockIdx.x*blockDim.x+threadIdx.x;i<w->label_capacity;i+=gridDim.x*blockDim.x) {
        if (w->label_status[i]>1) output[atomicAdd(size,1u)]=mask_at(s,i);
    }
}
#endif
