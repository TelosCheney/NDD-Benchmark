// Included by bench.cpp. All independent checks run after the timed device chain.

struct NativeReference {
    pndd_engine* engine;
    std::vector<pndd_handle> roots;

    explicit NativeReference(const Program& p)
    {
        Id width=p.domain==2?1:p.domain==8?3:p.domain==16?4:8;
        std::vector<pndd_field> fields(p.fields, {width, PNDD_BITSET});
        pndd_config config = pndd_default_config();
        config.memory_bytes = size_t{8192} << 20;
        config.workers = 6;
        // The comparison retains every prefix and evaluates many assignments per root.
        // Keep these reads from triggering periodic collections in the oracle.
        config.gc_interval = 0;
        engine = pndd_open(&config, fields.data(), fields.size());
        if (!engine) throw std::runtime_error(pndd_error(nullptr));
        roots.push_back(constant(false));
        roots.push_back(constant(true));
    }

    ~NativeReference()
    {
        for (auto root : roots) pndd_release(engine, root);
        pndd_close(engine);
    }

    pndd_handle valid(pndd_handle h)
    {
        if (h == PNDD_INVALID) throw std::runtime_error(pndd_error(engine));
        return h;
    }
    pndd_handle constant(bool x) { return valid(pndd_constant(engine, x)); }
    pndd_handle value(Id f, Id x) { return valid(pndd_value(engine, f, x)); }
    pndd_handle apply(pndd_op op, pndd_handle a, pndd_handle b)
    {
        return valid(pndd_apply(engine, op, a, b));
    }
    pndd_handle consume(pndd_op op, pndd_handle a, pndd_handle b)
    {
        auto result = apply(op,a,b);
        pndd_release(engine,a);
        pndd_release(engine,b);
        return result;
    }

    pndd_handle construct_truth(const Program& p, Id field, const unsigned char* truth, Id stride)
    {
        if (field == p.fields) return constant(*truth);
        if (field+1==p.fields) {
            auto result=constant(false);
            for (Id v=0;v<p.domain;++v)
                if (truth[v*stride]) result=consume(PNDD_OR,result,value(field,v));
            return result;
        }
        auto result = constant(false);
        for (Id v=0; v<p.domain; ++v) {
            auto child = construct_truth(p,field+1,truth+v*stride,stride*p.domain);
            auto term = consume(PNDD_AND,value(field,v),child);
            result = consume(PNDD_OR,result,term);
        }
        return result;
    }

    void run(const Program& p, Id completed)
    {
        for (const auto& input : p.inputs) {
            if (input.kind == Truth) {
                roots.push_back(construct_truth(p,0,p.truth.data()+input.first,1));
                continue;
            }
            auto root = constant(false);
            if (input.kind == Row) {
                for (Id v=0; v<p.fields; ++v)
                    root = consume(PNDD_OR,root,value(input.first,v));
            } else {
                for (Id a=0; a<p.fields; ++a) for (Id b=0; b<p.fields; ++b) {
                    Id distance = a > b ? a-b : b-a;
                    if (a != b && distance != input.second-input.first) continue;
                    auto term = consume(PNDD_AND,value(input.first,a),value(input.second,b));
                    root = consume(PNDD_OR,root,term);
                }
                auto negated = valid(pndd_not(engine,root));
                pndd_release(engine,root);
                root = negated;
            }
            roots.push_back(root);
        }
        for (Id i=0; i<completed; ++i) {
            const auto& op = p.commands[i];
            roots.push_back(apply(PNDD_AND,roots[op.left],roots[op.right]));
        }
    }
};

static void verify_assignments(Engine& e, const Program& p, const std::vector<Word>& samples, Id steps)
{
    NativeReference cpu(p);
    cpu.run(p, steps);
    std::vector<Id> indices(cpu.roots.size());
    for (Id i=0; i<indices.size(); ++i) indices[i] = i;
    Id assignments = samples.size(), roots = indices.size(), n = p.fields;
    auto values_d = e.allocate(samples.size()*sizeof(Word));
    auto indices_d = e.allocate(indices.size()*sizeof(Id));
    auto output_d = e.allocate(size_t(roots)*assignments);
    auto counts_d = e.allocate(steps*sizeof(Word));
    checked(cuMemcpyHtoD(values_d,samples.data(),samples.size()*sizeof(Word)));
    checked(cuMemcpyHtoD(indices_d,indices.data(),indices.size()*sizeof(Id)));
    void* evaluate[]{&e.state,&values_d,&assignments,&indices_d,&roots,&output_d};
    e.launch(e.function("evaluate_roots"),(roots*assignments+127)/128,128,evaluate);
    void* counts_args[]{&e.state,&counts_d};
    e.launch(e.function("prefix_counts"),1,128,counts_args);
    std::vector<unsigned char> actual(size_t(roots)*assignments);
    std::vector<Word> counts(steps);
    checked(cuMemcpyDtoH(actual.data(),output_d,actual.size()));
    checked(cuMemcpyDtoH(counts.data(),counts_d,counts.size()*sizeof(Word)));
    Id width = p.domain == 8 ? 3 : 4;
    std::array<uint64_t,MaxFields> values;
    for (Id i=0; i<roots; ++i) for (Id j=0; j<assignments; ++j) {
        for (Id f=0; f<n; ++f) values[f] = (samples[j] >> (width*f)) & (p.domain-1);
        if (pndd_evaluate(cpu.engine,cpu.roots[i],values.data(),n) != actual[i*assignments+j])
            throw std::runtime_error("different membership at root " + std::to_string(i) + ", sample " + std::to_string(j));
    }
    for (Id i=0; i<steps; ++i)
        if (pndd_satcount(cpu.engine,cpu.roots[2+p.inputs.size()+i]) != counts[i])
            throw std::runtime_error("different prefix count at " + std::to_string(i));
}

static void verify_truth(Engine& e, const Program& p, const Report& r, bool bounded)
{
    if (bounded ? (r.error != EdgesFull || r.completed != 1) : (r.error || r.completed != p.commands.size()))
        throw std::runtime_error("incorrect truth test completion");
    std::vector<Word> assignments(512);
    for (Id i=0; i<512; ++i) assignments[i] = i;
    verify_assignments(e,p,assignments,r.completed);
    if (!bounded) {
        std::vector<Id> roots(2+p.inputs.size()+p.commands.size());
        checked(cuMemcpyDtoH(roots.data(),e.device_ptr(e.host.roots),roots.size()*sizeof(Id)));
        if (roots[5] != roots[2] || roots[6] != roots[7] || roots[9] || roots[10] != roots[7])
            throw std::runtime_error("incorrect canonical identities");
    }
}

static void verify_exhaustive(Engine& e, const Program& p)
{
    Id assignments = 1u << (3*p.fields);
    std::vector<unsigned char> accepted(assignments);
    std::vector<Word> counts(p.commands.size()), expected(counts.size());
    for (Id x=0; x<assignments; ++x) {
        unsigned i = 0;
        for (; i<p.inputs.size(); ++i) {
            auto in = p.inputs[i];
            int a = (x >> (3*in.first)) & 7, b = (x >> (3*in.second)) & 7;
            if (in.kind == Row ? a >= int(p.fields) :
                (a == b || std::abs(a-b) == int(in.second-in.first))) break;
        }
        accepted[x] = i;
        if (i) ++expected[i-1];
    }
    for (size_t i=expected.size()-1; i>0; --i) expected[i-1] += expected[i];

    NativeReference cpu(p);
    cpu.run(p,p.commands.size());
    for (Id i=0; i<expected.size(); ++i)
        if (pndd_satcount(cpu.engine,cpu.roots[2+p.inputs.size()+i]) != expected[i])
            throw std::runtime_error("native CPU differs from exhaustive prefix oracle");
    auto expected_d = e.allocate(accepted.size()), errors_d = e.allocate(sizeof(Id));
    auto count_d = e.allocate(counts.size()*sizeof(Word));
    checked(cuMemcpyHtoD(expected_d,accepted.data(),accepted.size()));
    checked(cuMemsetD32(errors_d,0,1));
    void* args[]{&e.state,&expected_d,&assignments,&errors_d,&count_d};
    e.launch(e.function("verify_prefixes"),(assignments+127)/128,128,args);
    Id errors;
    checked(cuMemcpyDtoH(&errors,errors_d,sizeof(errors)));
    checked(cuMemcpyDtoH(counts.data(),count_d,counts.size()*sizeof(Word)));
    if (errors || counts != expected) throw std::runtime_error("exhaustive GPU truth or prefix count differs");
}

static void verify_samples(Engine& e, const Program& p)
{
    std::mt19937_64 random(0x341eff3);
    Id width = p.domain == 8 ? 3 : 4, n = p.packed()?p.scale:p.fields;
    Word mask = (1ull << (width*n)) - 1;
    std::vector<Word> chosen;
    for (Id i=0; i<256; ++i) chosen.push_back(random() & mask);
    // Include actual solutions and nearby disagreements, in addition to uniform samples.
    auto visit = [&](auto&& self, Id row, Id occupied, Id down, Id up, Word x) -> void {
        if (chosen.size() >= 768) return;
        if (row == n) {
            chosen.push_back(x);
            chosen.push_back(x ^ (1ull << (width*(random()%n))));
            return;
        }
        Id allowed = ((1u << n) - 1) & ~(occupied | down | up);
        while (allowed && chosen.size() < 768) {
            Id bit = allowed & -allowed;
            self(self,row+1,occupied|bit,(down|bit)<<1,(up|bit)>>1,
                 x | (Word(__builtin_ctz(bit)) << (width*row)));
            allowed &= allowed-1;
        }
    };
    visit(visit,0,0,0,0,0);
    if (!p.packed()) {
        verify_assignments(e,p,chosen,p.commands.size());
        return;
    }
    auto base=queens(n);
    NativeReference cpu(base);
    Id steps=p.commands.size(), length=chosen.size();
    cpu.run(base,steps);
    std::vector<unsigned char> expected(size_t(steps)*length);
    std::vector<Word> counts(steps);
    for (Id step=0;step<steps;++step) {
        auto root=cpu.roots[2+base.inputs.size()+step];
        counts[step]=pndd_satcount(cpu.engine,root);
        for (Id i=0;i<length;++i) {
            std::array<uint64_t,12> values{};
            for (Id row=0;row<n;++row) values[row]=(chosen[i]>>(4*row))&15;
            expected[step*length+i]=pndd_evaluate(cpu.engine,root,values.data(),n);
        }
    }
    auto values=e.allocate(length*sizeof(Word)), labels=e.allocate(expected.size()), errors=e.allocate(sizeof(Id));
    auto d_counts=e.allocate(steps*sizeof(Word));
    checked(cuMemcpyHtoD(values,chosen.data(),length*sizeof(Word)));
    checked(cuMemcpyHtoD(labels,expected.data(),expected.size()));
    checked(cuMemsetD32(errors,0,1));
    void* args[]{&e.state,&values,&length,&labels,&errors};
    e.launch(e.function("cube_membership"),(expected.size()+127)/128,128,args);
    void* count_args[]{&e.state,&d_counts};
    e.launch(e.function("packed_counts"),(steps+127)/128,128,count_args);
    Id mismatches;
    std::vector<Word> actual(steps);
    checked(cuMemcpyDtoH(&mismatches,errors,sizeof(Id)));
    checked(cuMemcpyDtoH(actual.data(),d_counts,actual.size()*sizeof(Word)));
    if (mismatches || actual!=counts) throw std::runtime_error("different grouped N-Queens prefix");
}

static void packed_prefix_report(Engine& e,const Program& p,const Engine::Run& run)
{
    Id steps=run.report.completed;
    if (!steps) throw std::runtime_error("no committed prefix to report");
    std::vector<WideNode> nodes(run.report.nodes);
    std::vector<Id> roots(steps), targets(run.wide_edges);
    auto d_targets=e.allocate(targets.size()*sizeof(Id));
    void* args[]{&e.state,&d_targets};
    e.launch(e.function("packed_targets"),256,128,args);
    checked(cuMemcpyDtoH(nodes.data(),e.device_ptr(e.host.node_data),nodes.size()*sizeof(WideNode)));
    checked(cuMemcpyDtoH(roots.data(),e.device_ptr(e.host.roots)+(2+p.input_count())*sizeof(Id),steps*sizeof(Id)));
    checked(cuMemcpyDtoH(targets.data(),d_targets,targets.size()*sizeof(Id)));
    std::vector<Id> visited(nodes.size()), pending;
    Id width=p.domain==16?4:8;
    std::ofstream out(e.options.prefix_report);
    out << "prefix,satcount,reachable_nodes,reachable_edges\n";
    for (Id step=1;step<=steps;++step) {
        Id root=roots[step-1], total_nodes=0, total_edges=0;
        pending.push_back(root);
        while (!pending.empty()) {
            Id id=pending.back();
            pending.pop_back();
            if (id<2 || visited[id]==step) continue;
            visited[id]=step;
            const auto& node=nodes[id];
            ++total_nodes;
            total_edges+=node.degree;
            for (Id i=0;i<node.degree;++i) pending.push_back(targets[node.offset+i]);
        }
        const auto& node=nodes[root];
        if (width*node.field>=64 && node.count) throw std::runtime_error("prefix count exceeds 64 bits");
        Word count=node.count?node.count<<(width*node.field):0;
        out << step << ',' << count << ',' << total_nodes << ',' << total_edges << '\n';
    }
    if (!out) throw std::runtime_error("cannot write packed prefix report");
}

static void packed_operand_report(Engine& e,const Engine::Run& run)
{
    auto capture=e.device_ptr(e.host_wide.captured);
    Word length;
    checked(cuMemcpyDtoH(&length,capture,sizeof(length)));
    if (!length || length>e.host.queue_cap) throw std::runtime_error("requested field has no captured requests");
    std::vector<Word> keys(length);
    std::vector<WideNode> nodes(run.report.nodes);
    checked(cuMemcpyDtoH(keys.data(),capture+sizeof(Word),keys.size()*sizeof(Word)));
    checked(cuMemcpyDtoH(nodes.data(),e.device_ptr(e.host.node_data),nodes.size()*sizeof(WideNode)));
    std::vector<OperandRange> ranges;
    std::vector<Id> offsets(nodes.size(),Missing);
    std::vector<std::array<Id,5>> pairs;
    Id size=0;
    Word candidates=0;
    auto extend=[&](Id node) {
        if (offsets[node]==Missing) {
            offsets[node]=size;
            ranges.push_back({node,size});
            size+=nodes[node].degree;
        }
        return offsets[node];
    };
    for (Word key:keys) {
        Operation op=Operation(key>>61);
        if (op==Exist) continue;
        Id a=Id(key>>32)&OperandMask, b=Id(key);
        if (nodes[a].field!=nodes[b].field || !nodes[a].degree || !nodes[b].degree) continue;
        pairs.push_back({extend(a),extend(b),nodes[a].degree,nodes[b].degree,Id(op)});
        candidates+=Word(nodes[a].degree)*nodes[b].degree;
    }
    if (!size) throw std::runtime_error("captured layer has no same-field label pairs");
    std::vector<WideEdge> edges(size);
    auto source=e.allocate(ranges.size()*sizeof(OperandRange)), output=e.allocate(edges.size()*sizeof(WideEdge));
    checked(cuMemcpyHtoD(source,ranges.data(),ranges.size()*sizeof(OperandRange)));
    Id total=ranges.size();
    void* args[]{&e.state,&source,&total,&output};
    e.launch(e.function("packed_operands"),256,128,args);
    checked(cuMemcpyDtoH(edges.data(),output,edges.size()*sizeof(WideEdge)));
    std::ofstream out(e.options.operand_log,std::ios::binary);
    auto write=[&](const void* data,size_t bytes) { out.write(static_cast<const char*>(data),bytes); };
    Word metadata[]{size,pairs.size(),length,candidates};
    write(metadata,sizeof(metadata));
    for (const auto& edge:edges) {
        Id target[]{edge.target,0};
        write(edge.mask.words,2*sizeof(Word));
        write(target,sizeof(target));
        write(edge.mask.words+2,2*sizeof(Word));
    }
    write(pairs.data(),pairs.size()*sizeof(pairs.front()));
    if (!out) throw std::runtime_error("cannot write packed operand trace");
}

static void verify_packed_gc(Engine& e,const Program& p,const Engine::Run& original)
{
    Id length=256, step=p.commands.size()-1;
    auto samples=e.allocate(length*sizeof(Word)), bits=e.allocate(length);
    auto map=e.allocate(original.report.nodes*sizeof(Id)), gc=e.allocate(sizeof(PackedGc));
    auto identity=e.allocate(sizeof(Id));
    void* models[]{&e.state,&length,&samples};
    e.launch(e.function("cube_models"),2,128,models);
    void* eval[]{&e.state,&samples,&length,&bits};
    e.launch(e.function("packed_final_bits"),2,128,eval);
    std::vector<unsigned char> before(length), after(length);
    checked(cuMemcpyDtoH(before.data(),bits,length));
    if (std::find(before.begin(),before.end(),0)!=before.end()) throw std::runtime_error("invalid pre-GC model");
    auto start=Clock::now();
    checked(cuMemsetD32Async(map,0,original.report.nodes,nullptr));
    void* mark[]{&e.state,&map,&gc};
    e.launch(e.function("packed_mark"),1,1,mark);
    PackedGc info{};
    checked(cuMemcpyDtoH(&info,gc,sizeof(info)));
    if (info.error) throw std::runtime_error("packed GC scratch cannot hold retained edges");
    void* move[]{&e.state,&map};
    void* state[]{&e.state};
    e.launch(e.function("packed_relocate"),1,1,move);
    auto clear=[&](const void* ptr, Id size, Id words) {
        checked(cuMemsetD32Async(e.device_ptr(ptr),0,size_t(size)*words,nullptr));
    };
    clear(e.host.cache,e.host.cache_cap,2);
    clear(e.host.unique,e.host.unique_cap,1);
    clear(e.host.batch,e.host.batch_cap,2);
    if (e.host_wide.label_status) clear(e.host_wide.label_status,e.host_wide.label_capacity,1);
    e.launch(e.function("packed_rebuild"),256,128,state);
    e.launch(e.finish,1,1,state);
    WideReport compacted{};
    checked(cuMemcpyDtoH(&compacted,e.report,sizeof(compacted)));
    double elapsed=ms(start);
    if (compacted.base.error || compacted.base.solutions!=original.report.solutions ||
        compacted.base.nodes!=info.live_nodes || compacted.allocated_edges!=info.live_edges)
        throw std::runtime_error("packed collection changed retained result or arena shape");
    e.launch(e.function("packed_final_bits"),2,128,eval);
    checked(cuMemcpyDtoH(after.data(),bits,length));
    if (after!=before) throw std::runtime_error("packed collection lost an existing model");

    // The final root already implies the last constraint. Applying it again
    // must find the same canonical root in the rebuilt unique table.
    Instruction command{1+e.host.inputs+e.host.steps,p.commands.back().right};
    checked(cuMemcpyHtoD(e.commands+step*sizeof(Instruction),&command,sizeof(command)));
    void* prefix[]{&e.state,&step};
    e.launch(e.begin,1,1,prefix);
    for (Id field=0;field<p.fields;++field) {
        void* args[]{&e.state,&step,&field};
        e.launch(e.expand,e.blocks,e.options.threads,args);
    }
    for (Id field=p.fields;field--;) {
        void* args[]{&e.state,&step,&field}, *layer[]{&e.state,&field};
        e.launch(e.prepare,e.blocks,e.options.threads,args);
        e.launch(e.dedup,e.blocks,e.options.threads,args);
        e.launch(e.publish,e.blocks,e.options.threads,layer);
    }
    void* compare[]{&e.state,&identity};
    e.launch(e.function("packed_check_reapply"),1,1,compare);
    Id equal;
    checked(cuMemcpyDtoH(&equal,identity,sizeof(equal)));
    if (!equal) throw std::runtime_error("post-collection Apply did not reuse the retained root");
    std::ofstream out(e.options.packed_gc);
    out << "before_nodes,before_edges,live_nodes,live_edges,before_labels,live_labels,before_value_bytes,"
           "live_value_bytes,satcount,reapply_identity,wall_ms\n";
    out << info.before_nodes << ',' << info.before_edges << ',' << info.live_nodes << ',' << info.live_edges << ','
        << original.distinct_labels << ',' << compacted.labels << ',' << original.value_bytes << ',' << compacted.value_bytes << ','
        << compacted.base.solutions << ',' << equal << ',' << elapsed << '\n';
    if (!out) throw std::runtime_error("cannot write packed collection record");
}

static void verify_label_pool(Engine& e,Id expected)
{
    auto masks=e.allocate(size_t(e.host_wide.label_capacity)*sizeof(WideMask));
    auto count=e.allocate(sizeof(Id));
    checked(cuMemsetD32(count,0,1));
    void* args[]{&e.state,&masks,&count};
    e.launch(e.function("packed_labels"),256,128,args);
    Id observed;
    checked(cuMemcpyDtoH(&observed,count,sizeof(Id)));
    if (observed!=expected) throw std::runtime_error("unexpected label pool cardinality");
    std::vector<WideMask> all(observed);
    checked(cuMemcpyDtoH(all.data(),masks,all.size()*sizeof(WideMask)));
    auto less=[](const WideMask& a,const WideMask& b) {
        return std::lexicographical_compare(a.words,a.words+4,b.words,b.words+4);
    };
    std::sort(all.begin(),all.end(),less);
    if (std::adjacent_find(all.begin(),all.end(),[](const auto& a,const auto& b){
        return std::equal(a.words,a.words+4,b.words);
    })!=all.end()) throw std::runtime_error("label pool contains duplicate predicates");
}

static void verify_cube(Engine& e, const Program& p)
{
    Id model_count=256;
    auto models_d=e.allocate(model_count*sizeof(Word));
    void* model_args[]{&e.state,&model_count,&models_d};
    e.launch(e.function("cube_models"),2,128,model_args);
    std::vector<Word> models(model_count), samples;
    checked(cuMemcpyDtoH(models.data(),models_d,models.size()*sizeof(Word)));
    auto lines=winning_lines();
    auto accepts=[&](Id prefix, Word assignment) {
        if ((assignment&p.pinned_cells)||Id(__builtin_popcountll(assignment))!=p.cube_crosses) return false;
        for (Id i=0; i<prefix; ++i) {
            unsigned xs=0;
            for (Id cell:lines[i]) xs+=(assignment>>cell)&1;
            if (!xs || xs==4) return false;
        }
        return true;
    };
    std::mt19937_64 random(0x341eff3);
    for (Word model:models) {
        if (!accepts(lines.size(),model)) throw std::runtime_error("cube witness violates original constraints");
        samples.push_back(model);
        samples.push_back(model^(1ull<<(random()%64)));
    }
    std::vector<Id> free;
    for (Id i=0; i<64; ++i) if (!(p.pinned_cells&(1ull<<i))) free.push_back(i);
    for (Id trial=0; trial<256; ++trial) {
        std::shuffle(free.begin(),free.end(),random);
        Word assignment=0;
        for (Id i=0; i<p.cube_crosses; ++i) assignment|=1ull<<free[i];
        samples.push_back(assignment);
    }
    Id length=samples.size();
    std::vector<unsigned char> expected(size_t(length)*p.commands.size());
    for (Id prefix=0; prefix<p.commands.size(); ++prefix) for (Id i=0; i<length; ++i)
        expected[prefix*length+i]=accepts(prefix,samples[i]);
    auto samples_d=e.allocate(length*sizeof(Word)), expected_d=e.allocate(expected.size()), errors_d=e.allocate(sizeof(Id));
    checked(cuMemcpyHtoD(samples_d,samples.data(),length*sizeof(Word)));
    checked(cuMemcpyHtoD(expected_d,expected.data(),expected.size()));
    checked(cuMemsetD32(errors_d,0,1));
    void* check_args[]{&e.state,&samples_d,&length,&expected_d,&errors_d};
    e.launch(e.function("cube_membership"),(expected.size()+127)/128,128,check_args);
    Id errors;
    checked(cuMemcpyDtoH(&errors,errors_d,sizeof(errors)));
    if (errors) throw std::runtime_error("cube prefix membership differs from the direct cell/line oracle");
}

static Word choose(Id n, Id k)
{
    unsigned __int128 value=1;
    for (Id i=1;i<=k;++i) value=value*(n-k+i)/i;
    if (value>~Word(0)) throw std::runtime_error("answer does not fit");
    return value;
}

static void verify_mixed(Engine& e,const Program& p,bool life_run)
{
    if (p.domain==256) {
        // Counts for the imported original benchmark, plus an independent
        // host walk over its two input partitions for deterministic samples.
        std::mt19937_64 random(0x341eff3);
        std::vector<Word> samples(4096);
        std::vector<unsigned char> expected(samples.size());
        auto accept=[&](Id node,Word input) {
            while (node>1) {
                auto n=p.initial_nodes[node];
                Id value=(input>>(8*n.field))&255;
                node=0;
                for (Id j=0;j<n.degree;++j) {
                    auto edge=p.initial_edges[n.offset+j];
                    if (edge.mask.words[value/64]&(1ull<<(value%64))) { node=edge.target; break; }
                }
            }
            return node==1;
        };
        for (Id i=0;i<samples.size();++i) {
            samples[i]=random();
            expected[i]=accept(p.initial_roots[2],samples[i])||accept(p.initial_roots[3],samples[i]);
        }
        auto values=e.allocate(samples.size()*sizeof(Word)), labels=e.allocate(expected.size()), errors=e.allocate(sizeof(Id));
        checked(cuMemcpyHtoD(values,samples.data(),samples.size()*sizeof(Word)));
        checked(cuMemcpyHtoD(labels,expected.data(),expected.size()));
        checked(cuMemsetD32(errors,0,1));
        Id length=samples.size();
        void* args[]{&e.state,&values,&length,&labels,&errors};
        e.launch(e.function("cube_membership"),(length+127)/128,128,args);
        Id mismatches;
        checked(cuMemcpyDtoH(&mismatches,errors,sizeof(mismatches)));
        if (mismatches) throw std::runtime_error("wide OR sampled membership differs");
        return;
    }

    NativeReference cpu(p);
    for (Id i=2;i<p.binary.size();++i) {
        const auto& node=p.binary[i];
        auto condition=cpu.value(node.field,1);
        pndd_handle children[2]{cpu.roots[0],cpu.roots[0]};
        for (Id j=0;j<node.degree;++j) children[node.masks[j]>>1]=cpu.roots[node.targets[j]];
        cpu.roots.push_back(cpu.valid(pndd_ite(cpu.engine,condition,children[1],children[0])));
        pndd_release(cpu.engine,condition);
    }
    for (auto op:p.commands) {
        auto a=cpu.roots[op.left];
        if (op.operation==Exist) {
            cpu.roots.push_back(cpu.valid(pndd_exist(cpu.engine,a,op.right/8)));
        } else if (op.operation==Fused) {
            auto r=cpu.apply(PNDD_AND,a,cpu.roots[op.right]);
            for (Id f=p.fields;f--;) if (f%2==op.parameter) {
                auto next=cpu.valid(pndd_exist(cpu.engine,r,f));
                pndd_release(cpu.engine,r);
                r=next;
            }
            cpu.roots.push_back(r);
        } else cpu.roots.push_back(cpu.apply(static_cast<pndd_op>(op.operation),a,cpu.roots[op.right]));
    }
    Id steps=p.commands.size();
    auto counts_d=e.allocate(steps*sizeof(Exact));
    void* count_args[]{&e.state,&counts_d};
    e.launch(e.function("exact_prefixes"),(steps+127)/128,128,count_args);
    std::vector<Exact> gpu_counts(steps);
    checked(cuMemcpyDtoH(gpu_counts.data(),counts_d,steps*sizeof(Exact)));
    std::ofstream prefix;
    if (!e.options.prefix_log.empty()) {
        prefix.open(e.options.prefix_log);
        if (!prefix) throw std::runtime_error("cannot write prefix counts");
        prefix << "step,operation,quantified_field,gpu_count_high_word,gpu_count_low_word,native_cpu_count\n";
        prefix.precision(17);
    }
    for (Id s=0;s<steps;++s) {
        Exact exact=gpu_counts[s];
        if (exact.high==~0ull && exact.low==~0ull && (e.options.gc_interval || e.options.retry)) continue;
        long double count=std::ldexp((long double)exact.high,64)+exact.low;
        double ref=pndd_satcount(cpu.engine,cpu.roots[p.binary.size()+s]);
        if (count<=0x20000000000000ULL ? ref!=count : std::abs(ref-count)>count*0x1p-50L)
            throw std::runtime_error("mixed prefix count differs at instruction "+std::to_string(s));
        if (prefix.is_open()) {
            auto op=p.commands[s];
            prefix << s << ',' << op.operation << ',';
            if (op.operation==Exist) prefix << op.right/8;
            prefix << ',' << exact.high << ',' << exact.low << ',' << ref << '\n';
        }
    }

    std::mt19937_64 random(0x341eff3);
    std::vector<Exact> samples;
    for (Id i=0;i<256;++i) samples.push_back({random(),random()});
    if (life_run) {
        var_map vm(symmetry::none);
        for (Id sample=0;sample<128;++sample) {
            Exact input{random(),random()};
            auto bit=[&](Id p) { return p<64?(input.low>>p)&1:(input.high>>(p-64))&1; };
            for (Id i=0;i<p.fields;++i) {
                cell post=vm[i];
                if (post.prime()!=prime::post) continue;
                Id live=0;
                for (Id f=0;f<p.fields;++f) if (vm[f].prime()==prime::pre && post.in_neighbourhood(vm[f])) live+=bit(f);
                bool value=live==3 || (live==4 && bit(vm[cell(post,prime::pre)]));
                auto& word=i<64?input.low:input.high;
                word=(word&~(1ull<<(i%64)))|(Word(value)<<(i%64));
            }
            samples.push_back(input);
        }
    }
    if (!life_run && p.count_shift) {
        // Rebuild the GPU's final diagram in the reference manager and check
        // the symmetric difference, which covers all assignments at once.
        Report report;
        checked(cuMemcpyDtoH(&report,e.report,sizeof(report)));
        Id root;
        auto last=e.device_ptr(e.host.roots)+(p.binary.size()+steps-1)*sizeof(Id);
        checked(cuMemcpyDtoH(&root,last,sizeof(root)));
        std::vector<BinaryNode> nodes(report.nodes);
        checked(cuMemcpyDtoH(nodes.data(),e.device_ptr(e.host.node_data),nodes.size()*sizeof(BinaryNode)));
        std::vector<pndd_handle> cache(nodes.size(),PNDD_INVALID);
        cache[0]=cpu.roots[0];
        cache[1]=cpu.roots[1];
        auto import=[&](auto&& self,Id id)->pndd_handle {
            if (cache[id]!=PNDD_INVALID) return cache[id];
            const auto& node=nodes[id];
            pndd_handle branch[]{cache[0],cache[0]};
            for (Id j=0;j<node.degree;++j) branch[node.masks[j]>>1]=self(self,node.targets[j]);
            auto selector=cpu.value(node.field,1);
            cache[id]=cpu.valid(pndd_ite(cpu.engine,selector,branch[1],branch[0]));
            pndd_release(cpu.engine,selector);
            return cache[id];
        };
        auto final=import(import,root);
        auto difference=cpu.apply(PNDD_XOR,final,cpu.roots.back());
        if (pndd_satcount(cpu.engine,difference)!=0)
            throw std::runtime_error("RelProd differs functionally from the native result");
        pndd_release(cpu.engine,difference);
        for (Id i=2;i<cache.size();++i) if (cache[i]!=PNDD_INVALID) pndd_release(cpu.engine,cache[i]);
    }
    Id length=samples.size(), roots=cpu.roots.size();
    auto input=e.allocate(samples.size()*sizeof(Exact)), output=e.allocate(roots*length);
    checked(cuMemcpyHtoD(input,samples.data(),samples.size()*sizeof(Exact)));
    void* check_args[]{&e.state,&input,&length,&roots,&output};
    e.launch(e.function("evaluate_binary"),(roots*length+127)/128,128,check_args);
    std::vector<unsigned char> actual(roots*length);
    checked(cuMemcpyDtoH(actual.data(),output,actual.size()));
    std::array<uint64_t,MaxFields> fields;
    for (Id i=0;i<length;++i) {
        for (Id f=0;f<p.fields;++f) fields[f]=f<64?(samples[i].low>>f)&1:(samples[i].high>>(f-64))&1;
        for (Id j=0;j<roots;++j)
            if (!(actual[j*length+i]==2 && j+1<roots && (e.options.gc_interval||e.options.retry)) &&
                pndd_evaluate(cpu.engine,cpu.roots[j],fields.data(),p.fields)!=actual[j*length+i])
                throw std::runtime_error("mixed prefix membership differs");
    }
    std::cout.flush();
}

static void verify_fixture(Engine& e,const Program& p)
{
    auto source=fixture_truth(p.domain,p.fields);
    Id length=source[0].size(), inputs=p.input_count()+2;
    Id width=p.domain==2?1:p.domain==16?4:8;
    std::vector<std::vector<unsigned char>> expected(inputs);
    if (p.domain==2) {
        for (Id node=0;node<inputs;++node) {
            expected[node].resize(length);
            for (Id x=0;x<length;++x) {
                Id id=node;
                while (id>1) {
                    const auto& n=p.binary[id];
                    Id mask=1u<<((x>>n.field)&1);
                    id=0;
                    for (Id i=0;i<n.degree;++i) if (n.masks[i]&mask) { id=n.targets[i]; break; }
                }
                expected[node][x]=id;
            }
        }
    } else expected=source;
    for (auto op:p.commands) {
        std::vector<unsigned char> result(length);
        for (Id x=0;x<length;++x) {
            bool a=expected[op.left][x];
            if (op.operation==Exist) {
                Id bit=(op.right/8)*width+op.right%8;
                result[x]=a||expected[op.left][x^(1u<<bit)];
            } else {
                bool b=expected[op.right][x];
                result[x]=op.operation==And?a&&b:op.operation==Or?a||b:a&&!b;
            }
        }
        expected.push_back(std::move(result));
    }

    // Packed single-bit projection uses the truth oracle. The final whole-field
    // projection and the composed operations also use the native entry points.
#ifdef PNDD_REFERENCE_WIDE
    const bool check_native=true;
#else
    const bool check_native=p.domain!=256;
#endif
    if (check_native) {
        NativeReference cpu(p);
        for (Id i=2;i<inputs;++i) cpu.roots.push_back(cpu.construct_truth(p,0,expected[i].data(),1));
        auto a=cpu.roots[p.commands[0].left], b=cpu.roots[p.commands[0].right];
        auto c=cpu.roots[p.commands[12].right];
        for (Id i=0;i<p.commands.size();++i) {
            const auto op=p.commands[i];
            pndd_handle result;
            if (i==5) result=cpu.valid(pndd_not(cpu.engine,a));
            else if (i>=6 && i<=10) result=cpu.apply(static_cast<pndd_op>(PNDD_XOR+i-6),a,b);
            else if (i==13) result=cpu.valid(pndd_ite(cpu.engine,a,b,c));
            else if (i==15+width) result=cpu.valid(pndd_exist(cpu.engine,cpu.roots[inputs+13],1));
            else if (op.operation!=Exist) result=cpu.apply(static_cast<pndd_op>(op.operation),cpu.roots[op.left],cpu.roots[op.right]);
            else if (width==1) result=cpu.valid(pndd_exist(cpu.engine,cpu.roots[op.left],op.right/8));
            else result=cpu.construct_truth(p,0,expected[inputs+i].data(),1);
            cpu.roots.push_back(result);
        }
        std::array<uint64_t,MaxFields> values;
        for (Id i=inputs;i<expected.size();++i) for (Id x=0;x<length;++x) {
            for (Id f=0;f<p.fields;++f) values[f]=(x>>(width*f))&(p.domain-1);
            if (pndd_evaluate(cpu.engine,cpu.roots[i],values.data(),p.fields)!=expected[i][x])
                throw std::runtime_error("original CPU differs from independent truth table");
        }
    }
    Id roots=expected.size();
    if (p.domain==256) {
        std::vector<Word> samples(length);
        std::vector<unsigned char> oracle;
        for (Id x=0;x<length;++x) samples[x]=x;
        for (Id i=inputs;i<roots;++i) oracle.insert(oracle.end(),expected[i].begin(),expected[i].end());
        auto values=e.allocate(samples.size()*sizeof(Word)), labels=e.allocate(oracle.size()), errors=e.allocate(sizeof(Id));
        checked(cuMemcpyHtoD(values,samples.data(),samples.size()*sizeof(Word)));
        checked(cuMemcpyHtoD(labels,oracle.data(),oracle.size()));
        checked(cuMemsetD32(errors,0,1));
        void* args[]{&e.state,&values,&length,&labels,&errors};
        e.launch(e.function("cube_membership"),(oracle.size()+127)/128,128,args);
        Id failures;
        checked(cuMemcpyDtoH(&failures,errors,sizeof(failures)));
        if (failures) throw std::runtime_error("256-value truth table differs");
    } else {
        auto outputs=e.allocate(roots*length);
        if (p.domain==2) {
            std::vector<Exact> samples(length);
            for (Id x=0;x<length;++x) samples[x]={x,0};
            auto values=e.allocate(length*sizeof(Exact));
            checked(cuMemcpyHtoD(values,samples.data(),length*sizeof(Exact)));
            void* args[]{&e.state,&values,&length,&roots,&outputs};
            e.launch(e.function("evaluate_binary"),(roots*length+127)/128,128,args);
        } else {
            std::vector<Word> samples(length);
            std::vector<Id> indices(roots);
            for (Id x=0;x<length;++x) samples[x]=x;
            for (Id i=0;i<roots;++i) indices[i]=i;
            auto values=e.allocate(length*sizeof(Word)), ids=e.allocate(roots*sizeof(Id));
            checked(cuMemcpyHtoD(values,samples.data(),length*sizeof(Word)));
            checked(cuMemcpyHtoD(ids,indices.data(),roots*sizeof(Id)));
            void* args[]{&e.state,&values,&length,&ids,&roots,&outputs};
            e.launch(e.function("evaluate_roots"),(roots*length+127)/128,128,args);
        }
        std::vector<unsigned char> actual(roots*length);
        checked(cuMemcpyDtoH(actual.data(),outputs,actual.size()));
        for (Id i=0;i<roots;++i)
            if (!std::equal(expected[i].begin(),expected[i].end(),actual.begin()+i*length))
                throw std::runtime_error("mixed GPU truth table differs at root "+std::to_string(i));
    }
    Id ids[2]{};
    auto start=e.device_ptr(e.host.roots)+(inputs+1)*sizeof(Id);
    checked(cuMemcpyDtoH(ids,start,sizeof(ids)));
    if (ids[0]!=ids[1]) throw std::runtime_error("OR commuted result not canonical");
    auto separate=e.device_ptr(e.host.roots)+(roots-2)*sizeof(Id);
    checked(cuMemcpyDtoH(ids+1,separate,sizeof(Id)));
    if (ids[0]!=ids[1]) throw std::runtime_error("equivalent OR results did not reuse the canonical root");
}
