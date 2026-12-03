// Persistent edges refer to immutable labels. The Apply scratch stores inline
// masks until child resolution, merging and canonicalization are complete.
#if LABEL_MODE
__device__ const PooledEdge* pooled(State* s) { return static_cast<PooledEdge*>(wide(s)->edges); }

__device__ EdgeMask mask_at(State* s, Id slot)
{
#if LABEL_MODE == 1
    return static_cast<EdgeMask*>(wide(s)->labels)[slot];
#else
    auto* w=wide(s);
    SparseLabel label=static_cast<SparseLabel*>(w->labels)[slot];
    EdgeMask mask{};
    for (Id i=0;i<label.size;++i) {
        Id value=w->label_values[label.offset+i];
        mask.words[value/64]|=1ull<<(value%64);
    }
    return mask;
#endif
}

__device__ Id store_label(State* s, const EdgeMask& mask, Id field)
{
    auto* w=wide(s);
    Word key=1469598103934665603ULL;
    for (Id i=0;i<MaskWords;++i) key=(key^mask.words[i])*1099511628211ULL;
    Id h=hash(key), fingerprint=max(h,2u), slot=h&(w->label_capacity-1);
    for (Id visited=0;visited<w->label_capacity && !s->error;) {
        // 0 is empty and 1 is reserved by a writer. A ready slot contains
        // a complete immutable key; compare the complete mask on collision.
        Id* state=w->label_status+slot;
        Id value;
        asm volatile("ld.acquire.gpu.global.u32 %0, [%1];" : "=r"(value) : "l"(state) : "memory");
        if (!value) {
            value=atomicCAS(w->label_status+slot,0u,1u);
            if (!value) {
#if LABEL_MODE == 1
                static_cast<EdgeMask*>(w->labels)[slot]=mask;
#else
                Id card=0;
                for (Id i=0;i<MaskWords;++i) card+=__popcll(mask.words[i]);
                Id pos=atomicAdd(&w->value_used,card);
                if (pos+card>w->value_capacity) {
                    fail(s,ValuesFull,field);
                    atomicExch(w->label_status+slot,0u);
                    return Missing;
                }
                static_cast<SparseLabel*>(w->labels)[slot]={pos,card};
                for (Id i=0;i<MaskWords;++i) for (Word bits=mask.words[i];bits;bits&=bits-1)
                    w->label_values[pos++]=i*64+__ffsll(bits)-1;
#endif
                atomicAdd(&w->label_used,1u);
                asm volatile("st.release.gpu.global.u32 [%0], %1;" :: "l"(state),"r"(fingerprint) : "memory");
                return slot;
            }
            asm volatile("ld.acquire.gpu.global.u32 %0, [%1];" : "=r"(value) : "l"(state) : "memory");
        }
        if (value==1) {
            __nanosleep(32);
            continue;
        }
        if (s->error) return Missing;
        if (value==fingerprint) {
            EdgeMask found=mask_at(s,slot);
            bool match=true;
            for (Id i=0;i<MaskWords;++i) match&=found.words[i]==mask.words[i];
            if (match) return slot;
        }
        ++visited;
        slot=(slot+1)&(w->label_capacity-1);
    }
    if (!s->error) fail(s,LabelsFull,field);
    return Missing;
}
#endif

__device__ Edge read_edge(State* s, Id index)
{
#if LABEL_MODE
    PooledEdge edge=pooled(s)[index];
    return {mask_at(s,edge.label),edge.target};
#else
    return static_cast<Edge*>(wide(s)->edges)[index];
#endif
}

__device__ Id edge_target(State* s, Id index)
{
#if LABEL_MODE
    return pooled(s)[index].target;
#else
    return static_cast<Edge*>(wide(s)->edges)[index].target;
#endif
}

__device__ void write_edge(State* s, Id index, const Edge& edge, Id field)
{
#if LABEL_MODE
    Id label=store_label(s,edge.mask,field);
    if (label!=Missing) static_cast<PooledEdge*>(wide(s)->edges)[index]={label,edge.target};
#else
    static_cast<Edge*>(wide(s)->edges)[index]=edge;
#endif
}

#if LABEL_MODE == 2
__device__ EdgeMask sparse_intersection(State* s, Id a, Id b)
{
    auto* w=wide(s);
    const auto* labels=static_cast<SparseLabel*>(w->labels);
    SparseLabel x=labels[pooled(s)[a].label], y=labels[pooled(s)[b].label];
    Id i=x.offset,j=y.offset, end_i=i+x.size, end_j=j+y.size;
    EdgeMask mask{};
    while (i<end_i && j<end_j) {
        Id left=w->label_values[i],right=w->label_values[j];
        if (left==right) mask.words[left/64]|=1ull<<(left%64);
        i+=left<=right;
        j+=right<=left;
    }
    return mask;
}
#endif
