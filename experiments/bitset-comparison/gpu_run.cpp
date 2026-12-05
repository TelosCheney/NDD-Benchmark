#define main warpdd_benchmark_main
#include "bench.cpp"
#undef main

struct Workload {
    Program program;
    bool single_apply;
};

static Workload read_workload(const char* path, Id scale)
{
    std::ifstream in(path);
    Id fields, count_bits, nodes, inputs, steps;
    if (!(in>>fields>>count_bits>>nodes>>inputs>>steps) || fields>=MaxFields ||
        count_bits>4*fields || inputs<2 || steps<1 || nodes<2)
        throw std::runtime_error("invalid workload header");
    Program p{fields,16,{},{},{}};
    p.scale=scale;
    p.count_shift=4*fields-count_bits;
    p.count_large=p.count_on_demand=true;
    p.imported_apply=steps==1 && fields>3;
    p.initial_nodes={{0,0,0,static_cast<unsigned char>(fields)},{1,0,0,static_cast<unsigned char>(fields)}};
    for (Id i=2;i<nodes;++i) {
        Id field, degree;
        if (!(in>>field>>degree) || field>=fields || !degree || degree>16)
            throw std::runtime_error("invalid operand node");
        Id offset=p.initial_edges.size();
        Word count=0;
        for (Id j=0;j<degree;++j) {
            Id child, mask;
            if (!(in>>child>>mask) || child>=i || !mask || mask>65535 ||
                p.initial_nodes[child].field<=field)
                throw std::runtime_error("invalid operand edge");
            p.initial_edges.push_back({{mask,0,0,0},child});
            const auto& target=p.initial_nodes[child];
            Id shift=4*(target.field-field-1);
            if (shift<64) count+=(target.count*__builtin_popcount(mask))<<shift;
        }
        p.initial_nodes.push_back({count,offset,static_cast<unsigned short>(degree),
                                    static_cast<unsigned char>(field)});
    }
    p.initial_roots.resize(inputs);
    for (auto& operand:p.initial_roots)
        if (!(in>>operand) || operand>=nodes) throw std::runtime_error("invalid operand root");

    // Translate one logical whole-field projection to the resident bit-projection primitive.
    std::vector<Id> root_map(inputs);
    for (Id i=0;i<inputs;++i) root_map[i]=i;
    for (Id step=0;step<steps;++step) {
        Id op,left,right;
        if (!(in>>op>>left>>right) || op>Exist || left>=root_map.size() ||
            right>=(op==Exist ? fields : root_map.size())) throw std::runtime_error("invalid instruction");
        if (op==Exist) {
            Id previous=root_map[left];
            for (Id bit=0;bit<4;++bit) {
                p.commands.push_back({previous,8*right+bit,Exist});
                previous=inputs+p.commands.size()-1;
            }
        } else p.commands.push_back({root_map[left],root_map[right],Operation(op)});
        root_map.push_back(inputs+p.commands.size()-1);
    }
    const bool single_apply=p.commands.size()==1;
    return {std::move(p),single_apply};
}

static Engine::Run run_apply(Engine& e, const Program& p)
{
    Engine::Run result{};
    auto build=Clock::now();
    const auto& s=e.host;
    auto device=Engine::device_ptr;
    checked(cuMemcpyHtoD(e.state,&e.host_wide,sizeof(e.host_wide)));
    checked(cuMemcpyHtoD(device(s.node_data),p.initial_nodes.data(),p.initial_nodes.size()*sizeof(WideNode)));
    checked(cuMemcpyHtoD(device(e.host_wide.edges),e.packed_inputs16.data(),
                        e.packed_inputs16.size()*sizeof(PackedEdge16)));
    checked(cuMemcpyHtoD(device(e.host_wide.input_roots),p.initial_roots.data(),p.initial_roots.size()*sizeof(Id)));
    checked(cuMemcpyHtoD(e.commands,p.commands.data(),p.commands.size()*sizeof(Instruction)));
    checked(cuMemsetD32Async(device(s.unique),0,s.unique_cap,nullptr));
    checked(cuMemsetD32Async(device(s.cache),0,2*size_t(s.cache_cap),nullptr));
    checked(cuMemsetD32Async(device(s.batch),0,2*size_t(s.batch_cap),nullptr));
    void* state_only[]{&e.state};
    Engine::launch(e.build,1,1,state_only);
    checked(cuCtxSynchronize());
    result.build=ms(build);

    Id step=0, first=0, last=s.fields;
    void* args[]{&e.state,&step,&first,&last};
    auto apply=Clock::now();
    checked(cuLaunchCooperativeKernel(e.layered,e.blocks,1,1,e.options.threads,1,1,0,nullptr,args));
    checked(cuCtxSynchronize());
    result.apply=ms(apply);

    auto count=Clock::now();
    Engine::launch(e.finish,1,1,state_only);
    WideReport report{};
    checked(cuMemcpyDtoH(&report,e.report,sizeof(report)));
    result.report=report.base;
    result.wide_edges=report.allocated_edges;
    result.wide_peak_edges=report.peak_edges;
    if (!report.base.error) {
        e.allocate_count_buffers(report.base.nodes);
        e.launch_count();
        checked(cuMemcpyDtoH(&result.exact,e.count_answer,sizeof(result.exact)));
    }
    result.count=ms(count);
    return result;
}

int main(int argc,char** argv) try {
    if (argc>=2 && std::string(argv[1])=="compile") return warpdd_benchmark_main(argc,argv);
    if (argc<10) throw std::runtime_error(
        "usage: gpu_run CUBIN INPUT SCALE NODES CACHE_LOG2 QUEUE PENDING UNIQUE_LOG2 BATCH_LOG2 [step.csv]");
    auto work=read_workload(argv[2],std::stoul(argv[3]));
    auto& p=work.program;
    Options options;
    options.blocks=32;
    options.cutoff=128;
    options.all_grid=true;
    options.limit_diagnostics=true;
    options.node_limit=std::stoul(argv[4]);
    options.cache_log2=std::stoul(argv[5]);
    options.queue_capacity=std::stoul(argv[6]);
    options.pending_capacity=std::stoul(argv[7]);
    options.unique_log2=std::stoul(argv[8]);
    options.batch_log2=std::stoul(argv[9]);
    if (argc>10) options.step_log=argv[10];
    auto start=Clock::now();
    Engine engine(argv[1],p,options);
    double setup=ms(start);
    auto run=work.single_apply?run_apply(engine,p):engine.run(p);
    if (run.report.error) {
        std::cerr << "CAPACITY " << run.report.error << ' ' << run.report.fail_step << ' ' << run.report.fail_field << '\n';
        return 3;
    }
    Id expected_steps=p.commands.size();
    if (run.report.completed!=expected_steps) throw std::runtime_error("incomplete device execution");
    double exist=run.op_times[Exist];
    std::cout << "RESULT " << count_decimal(run.exact) << ' ' << setup << ' ' << run.build << ' '
              << (run.apply-exist) << ' ' << exist << ' ' << run.count << ' ' << run.report.nodes << " 0 0 "
              << run.collections << ' ' << engine.bytes << ' ' << run.wide_edges << ' ' << run.wide_peak_edges
              << ' ' << run.report.peak_queue << ' ' << run.report.peak_pending << '\n';
    return 0;
} catch (const std::exception& error) {
    std::cerr << error.what() << '\n';
    return 2;
}
