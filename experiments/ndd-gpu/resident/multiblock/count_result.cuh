#pragma once

#ifdef PROJECTION_GRID
// Group the arena by field, then count bottom-up with more precision than the
// compact per-node cache. This pass is used only for the expanded instances.
extern "C" __global__ void count_result(State* s, ModelCount* counts, Id* order,
                                         Id* histogram, Id* offsets, ModelCount* result)
{
    if (s->error) return;
    auto grid=cooperative_groups::this_grid();
    Id rank=grid.thread_rank(), stride=grid.size();

    for (Id f=rank;f<s->fields;f+=stride) histogram[f]=0;
    if (!rank) { counts[0]={}; counts[1]={{1}}; }
    grid.sync();
    for (Id id=rank+2;id<s->nodes;id+=stride) atomicAdd(histogram+nodes(s)[id].field,1u);
    grid.sync();
    if (!rank) {
        Id current=0;
        for (Id f=0;f<s->fields;++f) {
            Id length=histogram[f];
            histogram[f]=offsets[f]=current;
            current+=length;
        }
        offsets[s->fields]=current;
    }
    grid.sync();
    for (Id id=rank+2;id<s->nodes;id+=stride) {
        Id f=nodes(s)[id].field;
        order[atomicAdd(histogram+f,1u)]=id;
    }
    grid.sync();
    for (Id f=s->fields;f--;) {
        for (Id i=offsets[f]+rank;i<offsets[f+1];i+=stride) {
            Id id=order[i];
            counts[id]=count_suffix(s,id,counts);
        }
        grid.sync();
    }
    if (!rank) {
        Id root=s->roots[1+s->inputs+s->completed];
        *result=counts[root].shift(Width*nodes(s)[root].field).down(s->count_shift);
    }
}
#endif
