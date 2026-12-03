#pragma once

#include "scale_input.h"

struct ScaleDevice {
    CUcontext context{};
    CUmodule module{};
    size_t bytes{};
    std::vector<CUdeviceptr> memory;

    explicit ScaleDevice(const char* image) {
        checked(cuInit(0));
        CUdevice device;
        checked(cuDeviceGet(&device,0));
        checked(cuDevicePrimaryCtxRetain(&context,device));
        try {
            checked(cuCtxSetCurrent(context));
            checked(cuModuleLoad(&module,image));
        } catch (...) {
            cuDevicePrimaryCtxRelease(device);
            throw;
        }
    }
    ~ScaleDevice() {
        for (auto pointer:memory) cuMemFree(pointer);
        cuModuleUnload(module);
        cuDevicePrimaryCtxRelease(0);
    }
    CUdeviceptr allocate(size_t len) {
        CUdeviceptr ptr;
        checked(cuMemAlloc(&ptr,len));
        memory.push_back(ptr);
        bytes+=len;
        return ptr;
    }
    template<class T> CUdeviceptr upload(const std::vector<T>& values) {
        auto ptr=allocate(std::max<size_t>(1,values.size())*sizeof(T));
        if (!values.empty()) checked(cuMemcpyHtoD(ptr,values.data(),values.size()*sizeof(T)));
        return ptr;
    }
    CUfunction function(const char* name) {
        CUfunction kernel;
        checked(cuModuleGetFunction(&kernel,module,name));
        return kernel;
    }
    static void launch(CUfunction kernel, unsigned blocks, void** args) {
        checked(cuLaunchKernel(kernel,blocks,1,1,128,1,1,0,nullptr,args,nullptr));
    }
};

static Word frontier_count(ScaleDevice& gpu, unsigned rows, unsigned cols, const ClauseProgram* cnf)
{
    unsigned layers=rows*cols;
    unsigned capacity=1u<<(cnf?cnf->window:15);
    std::vector<Word> terminal(capacity,cnf?1:0);
    terminal[0]=1;
    auto later=gpu.upload(terminal), earlier=gpu.allocate(capacity*sizeof(Word));
    // Each option whose child is nonempty is stored as an inline edge label.
    // The transition rule implicitly addresses the next layer's child.
    auto graph=gpu.allocate(size_t(layers)*capacity);
    CUdeviceptr clauses=cnf?gpu.upload(cnf->clauses):0;
    auto kernel=gpu.function(cnf?"clause_layer":"cycle_layer");
    for (unsigned k=layers;k--;) {
        auto edge=graph+size_t(k)*capacity;
        if (cnf) {
            unsigned start=cnf->offsets[k],end=cnf->offsets[k+1];
            void* args[]{&clauses,&start,&end,&capacity,&later,&earlier,&edge};
            gpu.launch(kernel,128,args);
        } else {
            unsigned row=k/cols,col=k%cols;
            void* args[]{&rows,&cols,&row,&col,&later,&earlier,&edge};
            gpu.launch(kernel,128,args);
        }
        std::swap(later,earlier);
    }
    Word total;
    checked(cuMemcpyDtoH(&total,later,sizeof(total)));
    return total;
}

static Word knight_frontier(ScaleDevice& gpu, unsigned rows, unsigned cols)
{
    unsigned cells=rows*cols;
    unsigned cap=1u<<(cells<=24?18:cells<=27?20:23);
    if (cells>=58) throw std::runtime_error("knight frontier uses a 58-square bit mask");
    std::vector<Word> adjacency(cells);
    for (unsigned a=0;a<cells;++a) for (unsigned b=0;b<cells;++b) {
        int dr=std::abs(int(a/cols)-int(b/cols)), dc=std::abs(int(a%cols)-int(b%cols));
        if (dr*dc==2) adjacency[a]|=1ull<<b;
    }
    const auto edges=gpu.upload(adjacency);
    struct Layer { CUdeviceptr keys,weights,list; };
    auto create=[&] { return Layer{gpu.allocate(cap*sizeof(Word)),gpu.allocate(cap*sizeof(Word)),
                                   gpu.allocate(cap*sizeof(unsigned))}; };
    auto first=create(), second=create();
    auto counters=gpu.allocate(2*sizeof(unsigned));
    auto clear=[&](const Layer& layer) {
        checked(cuMemsetD32Async(layer.keys,0,2*cap,nullptr));
        checked(cuMemsetD32Async(layer.weights,0,2*cap,nullptr));
        checked(cuMemsetD32Async(counters,0,2,nullptr));
    };
    clear(first);
    void* begin[]{&cells,&first.keys,&first.weights,&first.list,&counters,&cap};
    gpu.launch(gpu.function("knight_start"),1,begin);
    unsigned size=cells;
    auto expand=gpu.function("knight_layer");
    for (unsigned step=1;step<cells && size;++step) {
        clear(second);
        CUdeviceptr adjacency_ptr=edges;
        void* args[]{&adjacency_ptr,&first.keys,&first.weights,&first.list,&size,
                     &second.keys,&second.weights,&second.list,&counters,&cap};
        gpu.launch(expand,std::min(256u,(size+127)/128),args);
        unsigned result[2]{};
        checked(cuMemcpyDtoH(result,counters,sizeof(result)));
        if (result[1]) throw std::runtime_error("knight frontier capacity exhausted at step "+std::to_string(step));
        size=result[0];
        std::swap(first,second);
    }
    auto total=gpu.upload(std::vector<Word>{0});
    void* sum[]{&first.weights,&first.list,&size,&total};
    gpu.launch(gpu.function("knight_count"),128,sum);
    Word result;
    checked(cuMemcpyDtoH(&result,total,sizeof(result)));
    return result;
}

static std::string check_fields(ScaleDevice& gpu, const std::vector<LocalJob>& jobs, unsigned quantify)
{
    auto input=gpu.upload(jobs);
    auto failed=gpu.upload(std::vector<unsigned>{0});
    unsigned size=jobs.size(), failures{};
    void* args[]{&input,&size,&quantify,&failed};
    gpu.launch(gpu.function("local_fields"),(size+127)/128,args);
    checked(cuMemcpyDtoH(&failures,failed,sizeof(failures)));
    return failures?"false":"true";
}

static std::string count_switches(ScaleDevice& gpu,const std::vector<SwitchInput>& switches)
{
    unsigned size=switches.size();
    auto input=gpu.upload(switches), reachable=gpu.allocate(size), disabled=gpu.allocate(size);
    auto counts=gpu.allocate(2*sizeof(ModelCount));
    void* solve[]{&input,&size,&reachable,&disabled};
    gpu.launch(gpu.function("switch_fields"),1,solve);
    void* count[]{&reachable,&disabled,&size,&counts};
    gpu.launch(gpu.function("count_product"),1,count);
    ModelCount result[2];
    checked(cuMemcpyDtoH(result,counts,sizeof(result)));
    return count_decimal(result[0])+"/"+count_decimal(result[1]);
}

static int run_scale(int argc,char** argv)
{
    if (argc<5) throw std::runtime_error("usage: bench scale CUBIN WORKLOAD SCALE [INPUTS...]");
    const auto started=Clock::now();
    std::string task=argv[3], instance=argv[4];
    unsigned size=std::stoul(instance), width=0;
    auto inputs=[&](int n) {
        if (argc!=5+n) throw std::runtime_error("wrong number of scale workload inputs");
    };
    std::vector<LocalJob> jobs;
    std::vector<SwitchInput> switches;
    ClauseProgram clauses;
    if (task=="cnf") {
        inputs(1);
        clauses=load_clauses(size,argv[5]);
    } else if (task=="picotrav") {
        inputs(2);
        jobs=adder_jobs(size,argv[5],argv[6]);
    } else if (task=="qbf") {
        inputs(1);
        jobs=qbf_jobs(size,argv[5]);
    } else if (task=="mcnet") {
        inputs(1);
        switches=switch_program(size,argv[5]);
    } else if (task=="hamiltonian-cycle"||task=="knights-tour") {
        inputs(0);
        auto sep=instance.find('x');
        if (sep==std::string::npos) throw std::runtime_error("missing grid width");
        width=std::stoul(instance.substr(sep+1));
        if (!width || (task=="hamiltonian-cycle" && width>4))
            throw std::runtime_error("unsupported grid width");
    } else throw std::runtime_error("unsupported GPU scale workload");
    if (!size) throw std::runtime_error("empty scale workload");
    const auto encoded=Clock::now();
    ScaleDevice gpu(argv[2]);
    const auto ready=Clock::now();
    std::string result;
    if (task=="cnf") result=std::to_string(frontier_count(gpu,size,1,&clauses));
    else if (task=="hamiltonian-cycle") result=std::to_string(frontier_count(gpu,size,width,nullptr));
    else if (task=="knights-tour") result=std::to_string(knight_frontier(gpu,size,width));
    else if (task=="mcnet") result=count_switches(gpu,switches);
    else result=check_fields(gpu,jobs,task=="qbf");
    std::cout<<"{\"solutions\":\""<<result<<"\",\"device_bytes\":"<<gpu.bytes
             <<",\"build_ms\":"<<std::chrono::duration<double,std::milli>(encoded-started).count()
             <<",\"setup_ms\":"<<std::chrono::duration<double,std::milli>(ready-encoded).count()
             <<",\"apply_ms\":"<<ms(ready)<<"}\n";
    return 0;
}
