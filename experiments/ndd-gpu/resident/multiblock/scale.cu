#include "scale_types.h"
#include "model_count.h"

using Word = unsigned long long;

__device__ unsigned index() { return blockIdx.x * blockDim.x + threadIdx.x; }
__device__ unsigned stride() { return blockDim.x * gridDim.x; }

__device__ unsigned char label(const unsigned char* labels, unsigned id)
{
    return id & 128 ? ~labels[id & 127] : labels[id];
}

extern "C" __global__ void local_fields(const LocalJob* jobs, unsigned size, unsigned quantify, unsigned* failed)
{
    for (unsigned x=index(); x<size; x+=stride()) {
        const LocalJob& task=jobs[x];
        unsigned char labels[19]{0xaa,0xcc,0xf0};
        for (unsigned g=0; g<task.size; ++g) {
            const LocalGate& gate=task.gates[g];
            unsigned result=0;
            for (unsigned row=0; row<(1u<<gate.arity); ++row) {
                if (!(gate.table & (1u<<row))) continue;
                unsigned step=255;
                for (unsigned a=0; a<gate.arity; ++a) {
                    const unsigned value=label(labels,gate.args[a]);
                    step&=(row&(1u<<a))?value:~value;
                }
                result|=step;
            }
            labels[g+3]=result;
        }
        unsigned first=label(labels,task.roots[0]);
        if (quantify ? (((first|(first>>4))&15)!=15)
                     : (first!=label(labels,task.roots[1]) ||
                        label(labels,task.roots[2])!=label(labels,task.roots[3])))
            atomicAdd(failed,1u);
    }
}

extern "C" __global__ void clause_layer(const ClauseMask* clauses, unsigned start, unsigned end,
                                        unsigned states, const Word* later, Word* earlier, unsigned char* edges)
{
    for (unsigned state=index(); state<states; state+=stride()) {
        Word ways=0;
        unsigned mask=0;
        for (unsigned bit=0; bit<2; ++bit) {
            unsigned assignment=(state<<1)|bit;
            bool accepted=true;
            for (unsigned i=start; i<end; ++i)
                accepted &= (assignment & clauses[i].mask)!=clauses[i].rejected;
            Word child=accepted?later[assignment&(states-1)]:0;
            if (child) { ways+=child; mask|=1u<<bit; }
        }
        edges[state]=mask;
        earlier[state]=ways;
    }
}

constexpr unsigned PlugStates=1u<<15;

// Each vertex is a four-valued field (which outgoing edges to take). A
// frontier label pairs the ends of an unfinished path. Joining both ends
// closes a cycle and is legal only at the last vertex.
extern "C" __global__ void cycle_layer(unsigned height, unsigned width, unsigned row, unsigned col,
                                       const Word* later, Word* earlier, unsigned char* edges)
{
    for (unsigned state=index(); state<PlugStates; state+=stride()) {
        unsigned seen[6]{};
        unsigned next_name=1;
        bool valid=true;
        for (unsigned i=0;i<=width;++i) {
            unsigned digit=(state>>(3*i))&7;
            if (digit>=6 || digit>next_name) { valid=false; break; }
            if (digit==next_name) ++next_name;
            if (digit) ++seen[digit];
        }
        if (state>>(3*(width+1))) valid=false;
        for (unsigned i=1;i<next_name;++i) valid&=seen[i]==2;
        unsigned mask=0;
        Word ways=0;
        if (valid) {
            unsigned up=(state>>(3*col))&7, left=(state>>(3*width))&7;
            const unsigned base=state & ~(7u<<(3*col)) & ~(7u<<(3*width));
            for (unsigned choice=0; choice<4; ++choice) {
                unsigned down=choice&1, right=choice>>1;
                if ((down&&row+1==height) || (right&&col+1==width) ||
                    unsigned(up!=0)+unsigned(left!=0)+down+right!=2) continue;
                Word child=0;
                if (up && up==left) {
                    child=(row+1==height && col+1==width && !base)?later[0]:0;
                } else {
                    unsigned names[6]{}, last=0, target=0;
                    for (unsigned i=0;i<=width;++i) {
                        unsigned digit=(base>>(3*i))&7;
                        if ((i==col&&down)||(i==width&&right)) digit=up?up:left?left:next_name;
                        if (up && left && digit==left) digit=up;
                        if (!digit) continue;
                        if (!names[digit]) names[digit]=++last;
                        target|=names[digit]<<(3*i);
                    }
                    child=later[target];
                }
                if (child) { ways+=child; mask|=1u<<choice; }
            }
        }
        edges[state]=mask;
        earlier[state]=ways;
    }
}

__device__ Word mix_key(Word x)
{
    x=(x^(x>>30))*0xbf58476d1ce4e5b9ULL;
    x=(x^(x>>27))*0x94d049bb133111ebULL;
    return x^(x>>31);
}

__device__ void enter(Word key, Word ways, Word* keys, Word* weights, unsigned* list,
                      unsigned* counts, unsigned capacity)
{
    unsigned slot=mix_key(key)&(capacity-1);
    for (unsigned probe=0; probe<256; ++probe, slot=(slot+1)&(capacity-1)) {
        Word old=atomicCAS(keys+slot,0ull,key);
        if (!old || old==key) {
            if (!old) list[atomicAdd(counts,1u)]=slot;
            atomicAdd(weights+slot,ways);
            return;
        }
    }
    atomicExch(counts+1,1u);
}

extern "C" __global__ void knight_start(unsigned cells, Word* keys, Word* weights, unsigned* list,
                                         unsigned* counts, unsigned capacity)
{
    for (unsigned at=index(); at<cells; at+=stride()) enter((1ull<<(at+6))|at,1,keys,weights,list,counts,capacity);
}

// A field chooses the square at the next step. The state (used squares,
// endpoint) identifies all prefixes that have the same remaining choices.
extern "C" __global__ void knight_layer(const Word* adjacency, const Word* keys, const Word* weights,
                                         const unsigned* list, unsigned size, Word* next_keys, Word* next_weights,
                                         unsigned* next_list, unsigned* counts, unsigned capacity)
{
    for (unsigned i=index(); i<size; i+=stride()) {
        const unsigned slot=list[i];
        Word key=keys[slot], used=key>>6;
        for (Word moves=adjacency[key&63]&~used; moves; moves&=moves-1) {
            unsigned at=__ffsll(moves)-1;
            enter(((used|(1ull<<at))<<6)|at,weights[slot],next_keys,next_weights,next_list,counts,capacity);
        }
    }
}

extern "C" __global__ void knight_count(const Word* weights, const unsigned* list, unsigned size, Word* total)
{
    Word count=0;
    for (unsigned i=index(); i<size; i+=stride()) count+=weights[list[i]];
    if (count) atomicAdd(total,count);
}

extern "C" __global__ void switch_fields(const SwitchInput* input, unsigned size, unsigned char* reachable,
                                         unsigned char* disabled)
{
    for (unsigned i=index(); i<size; i+=stride()) {
        auto local=input[i];
        unsigned mask=1u<<local.start;
        unsigned enabled=1u<<local.source;
        if (mask&enabled) mask|=1u<<local.target;
        reachable[i]=mask;
        disabled[i]=mask&~enabled;
    }
}

extern "C" __global__ void count_product(const unsigned char* reachable, const unsigned char* disabled,
                                          unsigned size, ModelCount* counts)
{
    ModelCount a{{1}},b{{1}};
    for (unsigned i=0; i<size; ++i) {
        a=a.times(__popc(reachable[i]));
        b=b.times(__popc(disabled[i]));
    }
    counts[0]=a;
    counts[1]=b;
}
