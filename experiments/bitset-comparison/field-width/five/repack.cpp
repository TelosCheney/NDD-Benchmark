#include <algorithm>
#include <array>
#include <cstdint>
#include <fstream>
#include <iostream>
#include <map>
#include <stdexcept>
#include <unordered_map>
#include <vector>

struct InputNode {
    unsigned field;
    std::array<unsigned,16> targets{};
};
struct OutputNode {
    unsigned field;
    std::array<unsigned,32> targets;
};

class Repack {
    const std::vector<InputNode>& input;
    std::unordered_map<std::uint64_t,unsigned> translated;
    std::map<std::pair<unsigned,std::array<unsigned,32>>,unsigned> canonical;
public:
    std::vector<OutputNode> nodes{{},{}};

    explicit Repack(const std::vector<InputNode>& nodes) : input(nodes) {}

    unsigned convert(unsigned node, unsigned field, unsigned prefix) {
        if (node < 2) return node;
        field=std::max(field,(4*input.at(node).field)/5);
        const auto key=(std::uint64_t(node)<<12)|(field<<4)|prefix;
        if (auto old=translated.find(key); old!=translated.end()) return old->second;
        std::array<unsigned,32> targets;
        const int first=5*field, end=first+5;
        for (unsigned value=0; value<targets.size(); ++value) {
            unsigned child=node, remainder=0;
            while (child>=2) {
                const auto& source=input.at(child);
                const int offset=4*int(source.field)-first;
                if (offset>=5) break;
                const unsigned assignment=offset>=0 ? value>>offset : prefix|(value<<(-offset));
                const int covered=end-4*int(source.field);
                if (covered<4) {
                    remainder=assignment&((1u<<covered)-1);
                    break;
                }
                child=source.targets[assignment&15];
            }
            targets[value]=convert(child,field+1,remainder);
        }
        unsigned result=targets[0];
        if (!std::all_of(targets.begin()+1,targets.end(),[result](unsigned id){return id==result;})) {
            const auto [item,inserted]=canonical.try_emplace({field,targets},nodes.size());
            result=item->second;
            if (inserted) nodes.push_back({field,targets});
        }
        translated.emplace(key,result);
        return result;
    }
};

static unsigned number(std::istream& in) {
    unsigned value;
    if (!(in>>value)) throw std::runtime_error("incomplete input");
    return value;
}
int main(int argc,char** argv) try {
    if (argc!=3) throw std::runtime_error("usage: repack INPUT4 OUTPUT5");
    std::ifstream in(argv[1]);
    unsigned fields=number(in), bits=number(in), size=number(in), inputs=number(in), steps=number(in);
    std::vector<InputNode> source(size);
    for (unsigned i=2;i<size;++i) {
        source[i].field=number(in);
        const auto degree=number(in);
        for (unsigned j=0;j<degree;++j) {
            const auto child=number(in), mask=number(in);
            for (unsigned value=0;value<16;++value)
                if ((mask>>value)&1) source[i].targets[value]=child;
        }
    }
    Repack pack(source);
    std::vector<unsigned> roots;
    for (unsigned i=0;i<inputs;++i) roots.push_back(pack.convert(number(in),0,0));
    std::ofstream out(argv[2]);
    out<<(fields*4+4)/5<<' '<<bits<<' '<<pack.nodes.size()<<' '<<inputs<<' '<<steps<<'\n';
    for (unsigned id=2;id<pack.nodes.size();++id) {
        const auto& node=pack.nodes[id];
        std::vector<std::pair<unsigned,std::uint32_t>> edges;
        for (unsigned v=0;v<node.targets.size();++v) {
            const auto target=node.targets[v];
            if (!target) continue;
            const auto edge=std::find_if(edges.begin(),edges.end(),[target](const auto& e){return e.first==target;});
            if (edge==edges.end()) edges.emplace_back(target,std::uint32_t(1)<<v);
            else edge->second|=std::uint32_t(1)<<v;
        }
        out<<node.field<<' '<<edges.size();
        for (const auto& [target,mask]:edges) out<<' '<<target<<' '<<mask;
        out<<'\n';
    }
    for (const auto root:roots) out<<root<<' ';
    out<<'\n'<<in.rdbuf();
    if (!out) throw std::runtime_error("failed to write output");
    return 0;
} catch (const std::exception& error) {
    std::cerr<<error.what()<<'\n';
    return 2;
}
