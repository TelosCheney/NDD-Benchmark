// Construct and serialize the same localized eight-bit input predicates on the host.
#include "../../../../benchmarks/tic-tac-toe/src/tictactoe_layout.h"
#include <sstream>
#include <unordered_map>

static std::vector<std::array<int,4>> winning_lines()
{
    std::vector<std::array<int,4>> lines;
    for (int x=0; x<4; ++x) for (int y=0; y<4; ++y) for (int z=0; z<4; ++z)
        for (int dx=-1; dx<=1; ++dx) for (int dy=-1; dy<=1; ++dy) for (int dz=-1; dz<=1; ++dz) {
            if (dx<0 || (!dx && dy<0) || (!dx && !dy && dz<=0)) continue;
            if (x+3*dx<0 || x+3*dx>=4 || y+3*dy<0 || y+3*dy>=4 || z+3*dz<0 || z+3*dz>=4) continue;
            std::array<int,4> line;
            for (int j=0; j<4; ++j) line[j]=(x+j*dx)*16+(y+j*dy)*4+z+j*dz;
            std::sort(line.begin(),line.end());
            lines.push_back(line);
        }
    if (lines.size()!=76) throw std::runtime_error("wrong number of cube lines");
    order_lines(lines,tictactoe_layout::localized,8);
    return lines;
}

struct CubeInputs {
    std::vector<WideNode> nodes{{0,0,0,8},{1,0,0,8}};
    Id width, domain;
    explicit CubeInputs(Id fields=8, Id bits=8) : width(bits), domain(1u<<bits)
    { nodes[0].field=nodes[1].field=fields; }
    std::vector<WideEdge> edges;
    std::unordered_multimap<Word,Id> unique;
    std::vector<Id> roots{0,1};

    Id node(Id field, const std::array<Id,256>& targets)
    {
        if (std::all_of(targets.begin()+1,targets.begin()+domain,[&](Id target){return target==targets[0];}))
            return targets[0];
        std::vector<WideEdge> grouped;
        Word hash=field+1, suffix=0;
        for (Id v=0; v<domain; ++v) {
            Id target=targets[v];
            if (!target) continue;
            auto edge=std::find_if(grouped.begin(),grouped.end(),[&](const auto& e){return e.target==target;});
            if (edge==grouped.end()) { grouped.push_back({{},target}); edge=grouped.end()-1; }
            edge->mask.words[v/64]|=Word(1)<<(v%64);
            const auto& child=nodes[target];
            Id shift=width*(child.field-field-1);
            if (shift<64) suffix+=child.count<<shift;
            hash=(hash^((Word(v)<<32)|target))*1099511628211ULL;
        }
        auto range=unique.equal_range(hash);
        for (auto it=range.first; it!=range.second; ++it) {
            const auto& old=nodes[it->second];
            if (old.field==field && old.degree==grouped.size() &&
                std::equal(grouped.begin(),grouped.end(),edges.begin()+old.offset,[](const auto& a,const auto& b){
                    return a.target==b.target && std::equal(a.mask.words,a.mask.words+4,b.mask.words);
                })) return it->second;
        }
        Id id=nodes.size();
        nodes.push_back({suffix,static_cast<Id>(edges.size()),static_cast<unsigned short>(grouped.size()),
                         static_cast<unsigned char>(field)});
        edges.insert(edges.end(),grouped.begin(),grouped.end());
        unique.emplace(hash,id);
        return id;
    }
};

static Program packed_program(CubeInputs& graph, Id fields, Id scale)
{
    Program p{fields,graph.domain,{},{},{}};
    p.scale=scale;
    Id previous=1;
    for (Id i=0; i+2<graph.roots.size(); ++i) {
        p.commands.push_back({previous,2+i});
        previous=graph.roots.size()+i;
    }
    p.initial_nodes=std::move(graph.nodes);
    p.initial_edges=std::move(graph.edges);
    p.initial_roots=std::move(graph.roots);
    return p;
}

static Program cube(Id scale, const std::string& pins, Id width, Id crosses)
{
    Id fields=64/width, domain=1u<<width;
    std::array<Id,16> pinned{};
    Word pinned_cells=0;
    std::istringstream in(pins);
    std::string coordinate;
    Id seen=0;
    while (std::getline(in,coordinate,',')) {
        Id position=std::stoul(coordinate);
        if (position>=64 || (pinned_cells&(1ull<<position))) throw std::runtime_error("invalid pinned cell");
        pinned[position/width]|=1u<<(position%width);
        pinned_cells|=1ull<<position;
        ++seen;
    }
    if (seen!=64-scale) throw std::runtime_error("pinned-cell count differs from the selected scale");
    CubeInputs graph(fields,width);
    std::vector<Id> cardinality(crosses+1);
    cardinality[0]=1;
    for (Id f=fields; f-- >0;) {
        auto children=cardinality;
        for (Id count=0; count<=crosses; ++count) {
            std::array<Id,256> target{};
            for (Id v=0; v<domain; ++v) {
                Id weight=__builtin_popcount(v);
                if (!(v&pinned[f]) && weight<=count) target[v]=children[count-weight];
            }
            cardinality[count]=graph.node(f,target);
        }
    }
    graph.roots.push_back(cardinality[crosses]);
    for (const auto& line:winning_lines()) {
        std::array<Id,16> cells{};
        for (Id pos:line) cells[pos/width]|=1u<<(pos%width);
        std::array<Id,4> states{0,0,0,1};
        for (Id f=fields; f-- >0;) {
            auto children=states;
            for (Id flags=0; flags<4; ++flags) {
                std::array<Id,256> target{};
                for (Id v=0; v<domain; ++v) {
                    Id available=cells[f]&~pinned[f];
                    bool cross=(v&available)!=0;
                    bool circle=((~v&available)|(cells[f]&pinned[f]))!=0;
                    target[v]=children[flags|(cross?1:0)|(circle?2:0)];
                }
                states[flags]=graph.node(f,target);
            }
        }
        graph.roots.push_back(states[0]);
    }
    auto p=packed_program(graph,fields,scale);
    p.pinned_cells=pinned_cells;
    p.cube_crosses=crosses;
    return p;
}

static Program grouped_queens(Id width)
{
    constexpr Id n=12;
    Id rows_per_field=width/4, fields=n/rows_per_field, domain=1u<<width;
    CubeInputs graph(fields,width);
    auto column=[=](Id row,Id value) { return (value>>(4*(row%rows_per_field)))&15; };
    for (Id row=0;row<n;++row) {
        std::array<Id,256> targets{};
        for (Id v=0;v<domain;++v) targets[v]=column(row,v)<n;
        graph.roots.push_back(graph.node(row/rows_per_field,targets));
    }
    for (Id a=0;a<n;++a) for (Id b=a+1;b<n;++b) {
        Id f=a/rows_per_field, g=b/rows_per_field;
        auto allowed=[=](Id x,Id y) {
            Id distance=x>y?x-y:y-x;
            return x>=n || y>=n || (x!=y && distance!=b-a);
        };
        std::array<Id,16> tails{};
        if (f!=g) for (Id x=0;x<16;++x) {
            std::array<Id,256> children{};
            for (Id v=0;v<domain;++v) children[v]=allowed(x,column(b,v));
            tails[x]=graph.node(g,children);
        }
        std::array<Id,256> targets{};
        for (Id v=0;v<domain;++v) {
            Id x=column(a,v);
            targets[v]=f==g?Id(allowed(x,column(b,v))):tails[x];
        }
        graph.roots.push_back(graph.node(f,targets));
    }
    return packed_program(graph,fields,n);
}
