#pragma once

#include "scale_types.h"

#include <pugixml.hpp>
#include <sstream>
#include <unordered_map>
#include <unordered_set>

static std::vector<std::string> words(const std::string& line)
{
    std::istringstream stream(line);
    return {std::istream_iterator<std::string>(stream), {}};
}

struct LocalDefinition {
    std::vector<std::string> args;
    unsigned table;
};
using Definitions=std::unordered_map<std::string,LocalDefinition>;

struct LocalBuilder {
    LocalJob job{};
    const Definitions& defs;
    std::unordered_map<std::string,unsigned> slots;

    unsigned lower(std::string name, unsigned depth=0)
    {
        if (depth>=16 || name.empty()) throw std::runtime_error("invalid local gate dependencies");
        unsigned sign=0;
        if (name.front()=='-') { name.erase(0,1); sign=128; }
        if (const auto old=slots.find(name);old!=slots.end()) return old->second|sign;
        const auto& def=defs.at(name);
        LocalGate gate{};
        gate.arity=def.args.size();
        if (gate.arity>3 || job.size>=16) throw std::runtime_error("field gate exceeds local capacity");
        for (unsigned i=0;i<gate.arity;++i) gate.args[i]=lower(def.args[i],depth+1);
        if (job.size>=16) throw std::runtime_error("field program exceeds local capacity");
        gate.table=def.table;
        const unsigned slot=3+job.size;
        job.gates[job.size++]=gate;
        slots.emplace(name,slot);
        return slot|sign;
    }
};

struct Circuit {
    Definitions defs;
    std::vector<std::string> inputs,outputs;
};

static Circuit read_blif(const std::string& path, const std::string& prefix)
{
    std::ifstream in(path);
    if (!in) throw std::runtime_error("cannot read BLIF");
    Circuit circuit;
    LocalDefinition* cover=nullptr;
    for (std::string line;std::getline(in,line);) {
        auto tokens=words(line);
        if (tokens.empty() || tokens[0][0]=='#') continue;
        if (tokens[0]==".names") {
            if (tokens.size()<2 || tokens.size()>5) throw std::runtime_error("unsupported BLIF arity");
            std::vector<std::string> args;
            for (size_t i=1;i+1<tokens.size();++i) args.push_back(prefix+tokens[i]);
            auto inserted=circuit.defs.emplace(prefix+tokens.back(),LocalDefinition{std::move(args),0});
            if (!inserted.second) throw std::runtime_error("repeated BLIF output");
            cover=&inserted.first->second;
        } else if (tokens[0]==".inputs" || tokens[0]==".outputs") {
            auto& list=tokens[0]==".inputs"?circuit.inputs:circuit.outputs;
            list.insert(list.end(),tokens.begin()+1,tokens.end());
            cover=nullptr;
        } else if (tokens[0]==".model" || tokens[0]==".end") {
            cover=nullptr;
        } else {
            if (!cover || tokens.size()!=2 || tokens[1]!="1" || tokens[0].size()!=cover->args.size())
                throw std::runtime_error("unsupported BLIF row");
            for (char bit:tokens[0])
                if (bit!='0'&&bit!='1'&&bit!='-') throw std::runtime_error("invalid BLIF cube");
            for (unsigned row=0;row<(1u<<cover->args.size());++row) {
                bool matches=true;
                for (unsigned i=0;i<cover->args.size();++i)
                    matches&=tokens[0][i]=='-' || tokens[0][i]==char('0'+((row>>i)&1u));
                if (matches) cover->table|=1u<<row;
            }
        }
    }
    return circuit;
}

static std::vector<LocalJob> adder_jobs(unsigned n,const std::string& left,const std::string& right)
{
    Circuit a=read_blif(left,"A:"), b=read_blif(right,"B:");
    std::unordered_set<std::string> ports{"cin"}, outputs{"c"+std::to_string(n)};
    for (unsigned i=0;i<n;++i) {
        auto k=std::to_string(i);
        ports.insert("a"+k); ports.insert("b"+k); outputs.insert("s"+k);
    }
    for (const Circuit* net:{&a,&b})
        if (net->inputs.size()!=ports.size()||net->outputs.size()!=outputs.size()||
            std::unordered_set<std::string>(net->inputs.begin(),net->inputs.end())!=ports||
            std::unordered_set<std::string>(net->outputs.begin(),net->outputs.end())!=outputs)
            throw std::runtime_error("unsupported adder ports");
    a.defs.merge(b.defs);
    std::vector<LocalJob> jobs;
    for (unsigned i=0;i<n;++i) {
        auto k=std::to_string(i), carry=i?"c"+k:"cin", next="c"+std::to_string(i+1);
        LocalBuilder builder{{},a.defs,{{"A:a"+k,0},{"B:a"+k,0},{"A:b"+k,1},{"B:b"+k,1},
                                        {"A:"+carry,2},{"B:"+carry,2}}};
        builder.job.roots[0]=builder.lower("A:s"+k);
        builder.job.roots[1]=builder.lower("B:s"+k);
        builder.job.roots[2]=builder.lower("A:"+next);
        builder.job.roots[3]=builder.lower("B:"+next);
        jobs.push_back(builder.job);
    }
    return jobs;
}

static std::vector<std::string> qcir_args(std::string line)
{
    auto first=line.find('('),last=line.rfind(')');
    if (first==std::string::npos || last==std::string::npos || last<=first) throw std::runtime_error("invalid QCIR line");
    auto parameters=line.substr(first+1,last-first-1);
    std::replace(parameters.begin(),parameters.end(),',',' ');
    return words(parameters);
}

static std::vector<LocalJob> qbf_jobs(unsigned n,const std::string& path)
{
    std::ifstream in(path);
    if (!in) throw std::runtime_error("cannot read QCIR");
    Definitions defs;
    std::unordered_set<std::string> universals, existentials;
    std::vector<std::string> root_terms;
    std::string root;
    for (std::string line;std::getline(in,line);) {
        if (line.empty()||line[0]=='#') continue;
        auto args=qcir_args(line);
        if (line.rfind("forall(",0)==0) universals.insert(args.begin(),args.end());
        else if (line.rfind("exists(",0)==0) existentials.insert(args.begin(),args.end());
        else if (line.rfind("output(",0)==0 && args.size()==1) root=args[0];
        else {
            auto assign=line.find('=');
            if (assign==std::string::npos) throw std::runtime_error("invalid QCIR gate");
            auto lhs=words(line.substr(0,assign)), fn=words(line.substr(assign+1,line.find('(')-assign-1));
            if (lhs.size()!=1 || fn.size()!=1) throw std::runtime_error("invalid QCIR definition");
            if (fn[0]=="and" && lhs[0]==root) root_terms=std::move(args);
            else if (fn[0]=="xor" && args.size()==2 && defs.emplace(lhs[0],LocalDefinition{args,6}).second) {}
            else throw std::runtime_error("unsupported QCIR gate");
        }
    }
    if (universals.size()!=n || existentials.size()!=n || root_terms.size()!=n || defs.size()!=size_t(2)*n)
        throw std::runtime_error("unsupported QCIR prefix or decomposition");
    std::vector<LocalJob> jobs;
    std::unordered_set<std::string> used;
    for (const auto& term:root_terms) {
        auto support=[&](auto&& visit,const std::string& input,std::unordered_set<std::string>& leaves,unsigned depth)->void {
            if (depth>2) throw std::runtime_error("unsupported QCIR cone");
            std::string name=input[0]=='-'?input.substr(1):input;
            auto def=defs.find(name);
            if (def==defs.end()) { leaves.insert(name); return; }
            for (const auto& operand:def->second.args) visit(visit,operand,leaves,depth+1);
        };
        std::unordered_set<std::string> leaves;
        support(support,term,leaves,0);
        LocalBuilder builder{{},defs,{}};
        unsigned x=0;
        for (const auto& name:leaves) {
            if (universals.count(name)) {
                if (x==2) throw std::runtime_error("QCIR cone exceeds two universal inputs");
                builder.slots.emplace(name,x++);
            } else if (existentials.count(name) && used.insert(name).second) {
                builder.slots.emplace(name,2);
            } else throw std::runtime_error("existential variable spans multiple QCIR cones");
        }
        if (x!=2 || leaves.size()!=3) throw std::runtime_error("unsupported quantified cone");
        builder.job.roots[0]=builder.lower(term);
        jobs.push_back(builder.job);
    }
    return jobs;
}

struct ClauseProgram {
    std::vector<ClauseMask> clauses;
    std::vector<unsigned> offsets;
    unsigned window{};
};

static ClauseProgram load_clauses(unsigned variables,const std::string& path)
{
    std::ifstream in(path);
    if (!in) throw std::runtime_error("cannot read DIMACS");
    std::vector<std::vector<ClauseMask>> by_last(variables);
    ClauseProgram result;
    unsigned declared=0, count=0;
    int literal;
    std::vector<int> clause;
    for (std::string line;std::getline(in,line);) {
        std::istringstream row(line);
        row>>std::ws;
        if (row.peek()=='c' || row.peek()==EOF) continue;
        if (row.peek()=='p') {
            char p;
            std::string format;
            unsigned n;
            if (!(row>>p>>format>>n>>declared) || format!="cnf" || n!=variables)
                throw std::runtime_error("invalid CNF header");
            continue;
        }
        while (row>>literal) {
            if (literal) {
                if (unsigned(std::abs(literal))>variables) throw std::runtime_error("CNF variable out of range");
                clause.push_back(literal);
                continue;
            }
            if (clause.empty()) throw std::runtime_error("empty DIMACS clause");
            unsigned last=0;
            for (auto lit:clause) last=std::max(last,unsigned(std::abs(lit)));
            ClauseMask encoded{};
            bool tautology=false;
            for (auto lit:clause) {
                unsigned age=last-std::abs(lit);
                if (age>16) throw std::runtime_error("CNF window wider than 16 bits");
                const unsigned bit=1u<<age;
                result.window=std::max(result.window,age);
                tautology|=(encoded.mask&bit) && bool(encoded.rejected&bit)!=(lit<0);
                encoded.mask|=bit;
                if (lit<0) encoded.rejected|=bit;
            }
            if (!tautology) by_last[last-1].push_back(encoded);
            ++count;
            clause.clear();
        }
    }
    if (!clause.empty()||declared!=count) throw std::runtime_error("incomplete DIMACS");
    for (const auto& layer:by_last) {
        result.offsets.push_back(result.clauses.size());
        result.clauses.insert(result.clauses.end(),layer.begin(),layer.end());
    }
    result.offsets.push_back(result.clauses.size());
    return result;
}

static std::vector<SwitchInput> switch_program(unsigned n,const std::string& path)
{
    pugi::xml_document xml;
    if (!xml.load_file(path.c_str())) throw std::runtime_error("cannot read PNML");
    auto page=xml.child("pnml").child("net").child("page");
    std::unordered_map<std::string,unsigned> places;
    std::unordered_map<std::string,std::pair<std::string,std::string>> transitions;
    for (const auto& item:page.children("place")) {
        unsigned marked=item.child("initialMarking").child("text").text().as_uint();
        if (marked>1 || !places.emplace(item.attribute("id").value(),marked).second)
            throw std::runtime_error("invalid independent-switch marking");
    }
    for (const auto& item:page.children("transition"))
        transitions.emplace(item.attribute("id").value(),std::pair<std::string,std::string>{});
    for (const auto& item:page.children("arc")) {
        std::string from=item.attribute("source").value(),to=item.attribute("target").value();
        if (item.child("inscription") && item.child("inscription").child("text").text().as_uint()!=1)
            throw std::runtime_error("unsupported PNML arc weight");
        if (transitions.count(from)&&places.count(to)&&transitions.at(from).second.empty())
            transitions.at(from).second=to;
        else if (places.count(from)&&transitions.count(to)&&transitions.at(to).first.empty())
            transitions.at(to).first=from;
        else throw std::runtime_error("PNML transitions must have one input and one output");
    }
    std::vector<SwitchInput> inputs;
    std::unordered_set<std::string> used_places;
    if (places.size()!=2*n || transitions.size()!=n || n>=256)
        throw std::runtime_error("invalid independent-switch dimensions");
    for (const auto& transition:transitions) {
        const auto& from=transition.second.first;
        const auto& to=transition.second.second;
        if (!used_places.insert(from).second||!used_places.insert(to).second||places.at(from)+places.at(to)!=1)
            throw std::runtime_error("PNML switches must be independent and conserve one token");
        inputs.push_back({places.at(from)?0u:1u,0,1});
    }
    return inputs;
}
