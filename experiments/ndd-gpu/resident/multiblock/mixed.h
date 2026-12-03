// Host lowering for the repository's existing dependency chains.
#include "common/libbdd_parser.h"
#include "../../../../benchmarks/game-of-life/src/game-of-life.cpp"
#include <functional>

struct BinaryInputs {
    Id fields;
    std::vector<BinaryNode> nodes;
    std::vector<Id> bounds;
    std::unordered_map<Word,Id> unique;

    explicit BinaryInputs(Id n)
        : fields(n), nodes(2), bounds(2, 0)
    {
        nodes[0].field=nodes[1].field=n;
        nodes[1].count={1,0};
    }

    Id node(Id field, Id low, Id high)
    {
        if (low==high) return low;
        if (nodes[low].field<=field || nodes[high].field<=field) throw std::runtime_error("unordered input node");
        Word key=(Word(field)<<56)|(Word(low)<<28)|high;
        auto old=unique.find(key);
        if (old!=unique.end()) return old->second;
        BinaryNode node{};
        node.field=field;
        Id end=field;
        for (Id v=0;v<2;++v) {
            Id child=v?high:low;
            if (!child) continue;
            node.targets[node.degree]=child;
            node.masks[node.degree++]=1u<<v;
            node.count=node.count.plus(nodes[child].count.shift(nodes[child].field-field-1));
            end=std::max(end,bounds[child]);
        }
        Id id=nodes.size();
        nodes.push_back(node);
        bounds.push_back(end);
        unique.emplace(key,id);
        return id;
    }
};

struct Recorder;
struct Recorded {
    Recorder* rec{};
    Id id{};
    Id first{}, last{}; // Empty span for constants; otherwise last is exclusive.
    Recorded operator~() const;
    Recorded operator&(Recorded b) const;
    Recorded operator|(Recorded b) const;
    Recorded& operator&=(Recorded b) { return *this=*this&b; }
    Recorded& operator|=(Recorded b) { return *this=*this|b; }
};

struct Recorder {
    using dd_t=Recorded;
    using build_node_t=Recorded;

    BinaryInputs graph;
    std::vector<Instruction> commands;
    Recorded last_node;
    bool forward_projection;
    explicit Recorder(Id size, bool forward=false)
        : graph(size), last_node{this,0,0,0}, forward_projection(forward) {}

    Recorded top() { return {this,1,0,0}; }
    Recorded bot() { return {this,0,0,0}; }
    Recorded input(Id id) { return {this,id,id>1?graph.nodes[id].field:0u,id>1?graph.bounds[id]+1:0u}; }
    Recorded ithvar(int v) { return input(graph.node(v,0,1)); }
    Recorded nithvar(int v) { return input(graph.node(v,1,0)); }
    Recorded build_node(bool v) { return last_node=v?top():bot(); }
    Recorded build_node(Id field, Recorded low, Recorded high)
    {
        if ((low.id|high.id)&Ref) throw std::runtime_error("static input construction depends on GPU");
        return last_node=input(graph.node(field,low.id,high.id));
    }
    Recorded build() { return last_node; }

    Recorded submit(Operation op, Recorded a, Recorded b, Id parameter=0)
    {
        if (op==And) {
            if (!a.id || !b.id) return bot();
            if (a.id==1 || a.id==b.id) return b;
            if (b.id==1) return a;
        } else if (op==Or) {
            if (a.id==1 || b.id==1) return top();
            if (!a.id || a.id==b.id) return b;
            if (!b.id) return a;
        } else if (op==Diff) {
            if (!a.id || b.id==1 || a.id==b.id) return bot();
            if (!b.id) return a;
        } else if (op==Exist) {
            if (!a.last || b.id/8<a.first || b.id/8>=a.last) return a;
        }
        Id first=a.last&&b.last?std::min(a.first,b.first):a.last?a.first:b.first;
        Id last=std::max(a.last,b.last);
        Id id=Ref|commands.size();
        commands.push_back({a.id,b.id,op,first,last,parameter});
        return {this,id,first,last};
    }
    Recorded apply_imp(Recorded a, Recorded b) { return ~a|b; }
    Recorded apply_diff(Recorded a, Recorded b) { return submit(Diff,a,b); }
    Recorded ite(Recorded c, Recorded t, Recorded f)
    {
        if (!(c.id&Ref) && c.id>1 && graph.nodes[c.id].degree==1) {
            const auto& node=graph.nodes[c.id];
            if (node.masks[0]==2 && node.targets[0]==1 && !((t.id|f.id)&Ref) &&
                graph.nodes[t.id].field>node.field && graph.nodes[f.id].field>node.field)
                return input(graph.node(node.field,f.id,t.id));
        }
        return (c&t)|(~c&f);
    }
    Recorded exists(Recorded r, int field) { return submit(Exist,r,{this,Id(field)*8,0,0}); }
    Recorded exists(Recorded r, const std::function<bool(int)>& select)
    {
        for (Id offset=0; offset<graph.fields; ++offset) {
            Id field=forward_projection?offset:graph.fields-1-offset;
            if (select(field)) r=exists(r,field);
        }
        return r;
    }
    Program program(Recorded result, Id scale, Id shift)
    {
        Program p{graph.fields,2,{},{},{}};
        p.scale=scale;
        p.count_shift=shift;
        p.binary=std::move(graph.nodes);
        Id start=p.binary.size();
        auto resolve=[&](Id id) { return id&Ref ? start+(id^Ref) : id; };
        for (auto op:commands) {
            op.left=resolve(op.left);
            if (op.operation!=Exist) op.right=resolve(op.right);
            p.commands.push_back(op);
        }
        if (!(result.id&Ref) || (result.id^Ref)+1!=commands.size())
            p.commands.push_back({resolve(result.id),1,And,0,1});
        return p;
    }
};

Recorded Recorded::operator~() const { return rec->submit(Diff,rec->top(),*this); }
Recorded Recorded::operator&(Recorded b) const { return rec->submit(And,*this,b); }
Recorded Recorded::operator|(Recorded b) const { return rec->submit(Or,*this,b); }

static Program life(Id nr, bool stream, bool forward_projection)
{
    N_rows=nr;
    N_cols=4;
    sym=symmetry::none;
    var_map vm(sym);
    if (Id(vm.varcount())>MaxFields) throw std::runtime_error("Life variable count exceeds the resident field limit");
    Recorder rec(vm.varcount(),forward_projection);
    auto reached=rec.top();
    if (stream) {
        for (int row=MIN_ROW(prime::post); row<=MAX_ROW(prime::post); ++row) {
            reached &= acc_rel(rec,vm,row);
            reached=rec.exists(reached,[&](int x) {
                return vm[x].prime()==prime::pre && (row==MAX_ROW(prime::post) || vm[x].row()==row-1);
            });
        }
    } else {
        reached=garden_of_eden(rec,vm);
    }
    auto scope=construct_post(rec,vm);
    auto program=rec.program(rec.apply_diff(scope,reached),nr,vm.varcount(prime::pre));
    program.count_large=program.fields>128;
    program.count_on_demand=program.count_large;
    return program;
}

static Id reconstruct_binary(BinaryInputs& graph, const lib_bdd::bdd& src, const lib_bdd::var_map& levels)
{
    if (src.size()<2) return 0;
    std::vector<Id> roots(src.size());
    roots[1]=1;
    for (Id i=2;i<src.size();++i) {
        const auto& node=src[i];
        roots[i]=graph.node(levels.at(node.level()),roots[node.low()],roots[node.high()]);
    }
    return roots.back();
}

static Id reconstruct_wide(CubeInputs& graph,const lib_bdd::bdd& src,const lib_bdd::var_map& levels)
{
    if (src.size()<2) return 0;
    std::vector<Id> translated(src.size(),Missing);
    translated[0]=0;
    translated[1]=1;
    auto visit=[&](auto&& self, Id id)->Id {
        if (translated[id]!=Missing) return translated[id];
        Id field=levels.at(src[id].level())/8;
        std::array<Id,256> targets{};
        for (Id value=0;value<256;++value) {
            Id child=id;
            while (child>1) {
                const auto& node=src[child];
                Id bit=levels.at(node.level());
                if (bit/8!=field) break;
                child=(value&(1u<<(bit%8)))?node.high():node.low();
            }
            targets[value]=self(self,child);
        }
        return translated[id]=graph.node(field,targets);
    };
    return visit(visit,src.size()-1);
}

static std::vector<lib_bdd::bdd> read_graph_pair(const std::string& origin)
{
    const auto split=origin.find(',');
    if (split==std::string::npos) throw std::runtime_error("two input files required");
    return {lib_bdd::deserialize(origin.substr(0,split)),lib_bdd::deserialize(origin.substr(split+1))};
}

static Program imported_apply(const std::string& origin, Id variables, Operation op)
{
    auto graphs=read_graph_pair(origin);
    auto levels=lib_bdd::remap_vars(graphs);
    if (levels.size()!=variables || !variables || variables>224)
        throw std::runtime_error("unsupported Apply variable width");
    const Id fields=(variables+7)/8;
    CubeInputs builder(fields);
    for (const auto& bdd:graphs) builder.roots.push_back(reconstruct_wide(builder,bdd,levels));
    Program p{fields,256,{},{},{}};
    p.scale=variables;
    p.imported_apply=true;
    p.count_large=variables>72;
    p.count_shift=8*fields-variables;
    p.initial_nodes=std::move(builder.nodes);
    p.initial_edges=std::move(builder.edges);
    p.initial_roots=std::move(builder.roots);
    p.commands={{2,3,op}};
    return p;
}

static Program relation(const std::string& origin, bool next, bool fused)
{
    auto graphs=read_graph_pair(origin);
    auto levels=lib_bdd::remap_vars(graphs);
    if (levels.empty() || levels.size()%2 || levels.size()>MaxFields) throw std::runtime_error("invalid relational variables");
    Recorder rec(levels.size());
    Id fields=levels.size();
    auto rel=rec.input(reconstruct_binary(rec.graph,graphs[0],levels));
    auto states=rec.input(reconstruct_binary(rec.graph,graphs[1],levels));
    auto equality=rec.top();
    for (Id f=fields;f>0;f-=2) {
        // Construct the suffix of pairwise equality directly in field order.
        auto p0=rec.build_node(f-1,equality,rec.bot());
        auto p1=rec.build_node(f-1,rec.bot(),equality);
        equality=rec.build_node(f-2,p0,p1);
    }
    auto rename=[&](Recorded value, int parity) {
        return rec.exists(value&equality,[&](int v){return v%2==parity;});
    };
    if (!next) states=rename(states,0);
    auto selected=fused ? rec.submit(Fused,states,rel,next?0:1)
                       : rec.exists(states&rel,[&](int v){return v%2==(next?0:1);});
    if (next) selected=rename(selected,1);
    auto program=rec.program(selected,fields/2,fields/2);
    program.count_large=fields>=128;
    return program;
}

static Program long_session()
{
    Recorder rec(12);
    auto anchor=rec.build_node(0,rec.bot(),rec.ithvar(1));
    auto r=anchor&rec.ithvar(2);
    r=r|rec.ithvar(3);
    std::mt19937 random(0x819bd);
    auto literal=[&] {
        Id f=2+random()%10;
        return random()&1?rec.ithvar(f):rec.nithvar(f);
    };
    for (Id round=0;round<128;++round) {
        auto x=literal(), y=literal(), selector=literal();
        auto differing=(r&~x)|(~r&x);
        r=rec.ite(selector,differing&y,r|literal());
        r=rec.exists(r,2+random()%10)|anchor;
    }
    return rec.program(r&anchor,128,0);
}

static std::vector<std::vector<unsigned char>> fixture_truth(Id domain,Id fields)
{
    Id assignments=domain*domain*(fields==3?domain:1);
    std::vector<std::vector<unsigned char>> roots(5,std::vector<unsigned char>(assignments));
    for (Id x=0;x<assignments;++x) {
        Id a=x%domain, b=(x/domain)%domain, c=fields==3?x/(domain*domain):b;
        roots[1][x]=1;
        roots[2][x]=(a+3*b+c)%5<2;
        roots[3][x]=((3*a+2*b)^c)%7<4;
        roots[4][x]=(c%3)==1;
    }
    return roots;
}

static Program mixed_fixture(Id domain)
{
    Id fields=domain==256?2:3, width=domain==2?1:domain==16?4:8;
    Program p{fields,domain,{},{},{}};
    auto input=fixture_truth(domain,fields);
    std::array<Id,5> actual{0,1,2,3,4};
    if (domain==256) {
        CubeInputs graph(fields);
        for (Id id=2;id<5;++id) {
            std::array<Id,256> outer{};
            for (Id a=0;a<256;++a) {
                std::array<Id,256> inner{};
                for (Id b=0;b<256;++b) inner[b]=input[id][a+256*b];
                outer[a]=graph.node(1,inner);
            }
            graph.roots.push_back(graph.node(0,outer));
        }
        p.initial_nodes=std::move(graph.nodes);
        p.initial_edges=std::move(graph.edges);
        p.initial_roots=std::move(graph.roots);
        p.scale=54;
    } else if (domain==2) {
        BinaryInputs graph(fields);
        for (Id id=2;id<5;++id) {
            auto build=[&](auto&& self,Id f,Id index)->Id {
                if (f==fields) return input[id][index];
                return graph.node(f,self(self,f+1,index),self(self,f+1,index|(1u<<f)));
            };
            actual[id]=build(build,0,0);
        }
        p.binary=std::move(graph.nodes);
    } else {
        for (Id id=2;id<5;++id) {
            p.inputs.push_back({Truth,static_cast<Id>(p.truth.size()),0});
            p.truth.insert(p.truth.end(),input[id].begin(),input[id].end());
        }
    }
    auto emit=[&](Operation op,Id x,Id y) {
        p.commands.push_back({x,y,op});
        return p.input_count()+1+p.commands.size();
    };
    Id a=actual[2],b=actual[3],c=actual[4];
    Id and_ab=emit(And,a,b);
    Id or_ab=emit(Or,a,b);
    emit(Or,b,a);
    Id a_not_b=emit(Diff,a,b), b_not_a=emit(Diff,b,a);
    Id not_a=emit(Diff,1,a);
    Id xor_ab=emit(Or,a_not_b,b_not_a);
    emit(Or,not_a,b);      // IMP
    emit(Diff,1,xor_ab);   // EQUIV
    emit(Diff,1,and_ab);   // NAND
    emit(Diff,1,or_ab);    // NOR
    Id high=emit(And,a,b), low=emit(And,not_a,c);
    Id ite=emit(Or,high,low);
    emit(Exist,c,0);       // Missing field and jump.
    emit(Exist,ite,width-1); // Spans two 64-bit words when width is eight.
    Id projected=ite;
    for (Id bit=0;bit<width;++bit) projected=emit(Exist,projected,8+bit);
    emit(Or,a,b_not_a);  // Same canonical root as OR(a,b), through a different key.
    emit(Diff,projected,or_ab);
    return p;
}
