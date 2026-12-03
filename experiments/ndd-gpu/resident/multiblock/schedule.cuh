extern "C" __global__ void begin_and(State* s, Id step) { begin_apply(s,step); }
extern "C" __global__ void expand(State* s, Id step, Id field) { expand_layer(s,step,field); }
extern "C" __global__ void prepare(State* s, Id step, Id field) { prepare_layer(s,step,field); }
extern "C" __global__ void deduplicate(State* s, Id step, Id field) { deduplicate_layer(s,step,field); }
extern "C" __global__ void publish(State* s, Id field) { publish_layer(s,field); }
extern "C" __global__ void end_and(State* s, Id step) { end_apply(s,step); }

#ifdef PROJECTION_GRID
__device__ __forceinline__ void layered_apply(State* s, Id step, Id first, Id last)
{
    auto grid=cooperative_groups::this_grid();
#ifdef COMPACT_BINARY_NODES
    if (s->queue_chunks) {
        Id entries=s->fields*s->queue_chunk_stride;
        for (Id i=grid.thread_rank();i<entries;i+=grid.size()) s->queue_chunks[i]=0;
        if (!grid.thread_rank()) s->queue_chunk_used=0;
        grid.sync();
    }
#endif
    if (s->recycle_cache && s->cached_pairs >= s->cache_cap/2) {
        // No pending references cross an Apply boundary.
        for (Id i=grid.thread_rank();i<s->cache_cap;i+=grid.size()) s->cache[i]=0;
        grid.sync();
        if (!grid.thread_rank()) s->cached_pairs=0;
    }
    if (!grid.thread_rank()) begin_apply(s,step);
    grid.sync();
    for (Id field=first;field<last;++field) {
        // Earlier layers can enqueue deeper work. A barrier after each active
        // layer makes the queue length uniform before every skip decision.
        if (!s->used[field]) continue;
        expand_layer(s,step,field);
        grid.sync();
    }
    for (Id field=last;field-- > first;) {
        Id length=s->used[field];
        if (!length) continue;
        if (length<=s->cutoff) {
            if (!blockIdx.x) {
                prepare_layer(s,step,field);
                __syncthreads();
                deduplicate_layer(s,step,field);
                __syncthreads();
                publish_layer(s,field);
            }
        } else {
            prepare_layer(s,step,field);
            grid.sync();
            deduplicate_layer(s,step,field);
            grid.sync();
            publish_layer(s,field);
        }
        grid.sync();
    }
    if (!grid.thread_rank()) end_apply(s,step);
}

extern "C" __global__ void run_layered(State* s, Id step, Id first, Id last)
{
    layered_apply(s,step,first,last);
}

extern "C" __global__ void run_chain(State* s, Id first_step, Id past_last_step)
{
    auto grid=cooperative_groups::this_grid();
    for (Id step=first_step;step<past_last_step;++step) {
        const Instruction instruction=s->instructions[step];
        layered_apply(s,step,instruction.first,instruction.last ? instruction.last : s->fields);
        // Publish the output handle before the next command reads it. Only end_apply
        // advances completed, so the next begin_apply cannot race this stop test.
        grid.sync();
        if (s->completed!=step+1) return;
    }
}
#endif
