// Compile the host side with C++ and the kernels in this same file with NVRTC.
#ifdef __CUDACC_RTC__
struct Node { unsigned depth, low, high; };
struct Pair { unsigned left, right; };
struct Data {
    const unsigned *masks, *roots, *offsets;
    const unsigned short *values;
    const Node* nodes;
    const Pair* pairs;
    unsigned char* out;
    unsigned count, words, width;
};

extern "C" __global__ void bitset(Data d) {
    unsigned i=blockIdx.x*blockDim.x+threadIdx.x;
    if (i>=d.count) return;
    Pair p=d.pairs[i];
    const unsigned *a=d.masks+p.left*d.words, *b=d.masks+p.right*d.words;
    for (unsigned w=0;w<d.words;++w)
        if (a[w]&b[w]) { d.out[i]=1; return; }
    d.out[i]=0;
}

extern "C" __global__ void warp_bitset(Data d) {
    unsigned tid=blockIdx.x*blockDim.x+threadIdx.x, i=tid/32, lane=tid%32;
    if (i>=d.count) return;
    Pair p=d.pairs[i];
    const unsigned *a=d.masks+p.left*d.words, *b=d.masks+p.right*d.words;
    for (unsigned base=0;base<d.words;base+=32) {
        unsigned w=base+lane;
        if (__any_sync(0xffffffff,w<d.words && (a[w]&b[w]))) {
            if (!lane) d.out[i]=1;
            return;
        }
    }
    if (!lane) d.out[i]=0;
}

extern "C" __global__ void sparse(Data d) {
    unsigned i=blockIdx.x*blockDim.x+threadIdx.x;
    if (i>=d.count) return;
    Pair p=d.pairs[i];
    unsigned l=d.offsets[p.left], r=d.offsets[p.right];
    unsigned left_end=d.offsets[p.left+1], right_end=d.offsets[p.right+1];
    while (l<left_end && r<right_end) {
        unsigned a=d.values[l], b=d.values[r];
        if (a==b) { d.out[i]=1; return; }
        l+=a<b;
        r+=a>b;
    }
    d.out[i]=0;
}

extern "C" __global__ void bdd(Data d) {
    unsigned i=blockIdx.x*blockDim.x+threadIdx.x;
    if (i>=d.count) return;
    Pair p=d.pairs[i], pending[17];
    unsigned count=0, a=d.roots[p.left], b=d.roots[p.right];
    for (;;) {
        if (a && b) {
            if (a==1 || b==1 || a==b) { d.out[i]=1; return; }
            Node x=d.nodes[a], y=d.nodes[b];
            unsigned depth=max(x.depth,y.depth);
            Pair high{x.depth==depth?x.high:a,y.depth==depth?y.high:b};
            if (high.left && high.right) pending[count++]=high;
            if (x.depth==depth) a=x.low;
            if (y.depth==depth) b=y.low;
            continue;
        }
        if (!count) break;
        Pair next=pending[--count];
        a=next.left; b=next.right;
    }
    d.out[i]=0;
}

extern "C" __global__ void bitset_materialize(Data d) {
    unsigned i=blockIdx.x*blockDim.x+threadIdx.x;
    if (i>=d.count) return;
    Pair p=d.pairs[i];
    auto* result=reinterpret_cast<unsigned*>(d.out)+i*d.words;
    for (unsigned w=0;w<d.words;++w) result[w]=d.masks[p.left*d.words+w]&d.masks[p.right*d.words+w];
}

extern "C" __global__ void sparse_materialize(Data d) {
    unsigned i=blockIdx.x*blockDim.x+threadIdx.x;
    if (i>=d.count) return;
    Pair p=d.pairs[i];
    auto* result=reinterpret_cast<unsigned*>(d.out)+i*d.words;
    for (unsigned w=0;w<d.words;++w) result[w]=0;
    unsigned a=d.offsets[p.left], b=d.offsets[p.right];
    while (a<d.offsets[p.left+1] && b<d.offsets[p.right+1]) {
        unsigned x=d.values[a], y=d.values[b];
        if (x==y) result[x/32]|=1u<<(x%32);
        a+=x<=y;
        b+=y<=x;
    }
}

extern "C" __global__ void bdd_materialize(Data d) {
    unsigned i=blockIdx.x*blockDim.x+threadIdx.x;
    if (i>=d.count) return;
    Pair p=d.pairs[i];
    auto* result=reinterpret_cast<unsigned*>(d.out)+i*d.words;
    for (unsigned w=0;w<d.words;++w) result[w]=0;
    struct Frame { unsigned a,b,base,left; };
    Frame stack[17]{{d.roots[p.left],d.roots[p.right],0,d.width}};
    unsigned top=1;
    while (top) {
        auto f=stack[--top];
        if (!f.a || !f.b) continue;
        if (f.a==1 && f.b==1) {
            unsigned size=1u<<f.left;
            if (size>=32) for (unsigned w=f.base/32;w<(f.base+size)/32;++w) result[w]=~0u;
            else result[f.base/32]|=((1u<<size)-1)<<(f.base%32);
            continue;
        }
        Node a=d.nodes[f.a], b=d.nodes[f.b];
        stack[top++]={a.depth==f.left?a.high:f.a,b.depth==f.left?b.high:f.b,f.base+(1u<<(f.left-1)),f.left-1};
        stack[top++]={a.depth==f.left?a.low:f.a,b.depth==f.left?b.low:f.b,f.base,f.left-1};
    }
}
#else
#include <cuda.h>
#include <nvrtc.h>
#include <algorithm>
#include <array>
#include <fstream>
#include <iostream>
#include <iterator>
#include <stdexcept>
#include <string>
#include <vector>
using U = unsigned;
struct Data {
    CUdeviceptr masks, roots, offsets, values, nodes, pairs, out;
    U count, words, width;
};
static void check(CUresult r) {
    if (r!=CUDA_SUCCESS) { const char* msg=nullptr; cuGetErrorString(r,&msg); throw std::runtime_error(msg); }
}
static void check(nvrtcResult r) {
    if (r!=NVRTC_SUCCESS) throw std::runtime_error(nvrtcGetErrorString(r));
}
static void read_input(void* dest, size_t size) {
    if (!std::cin.read(static_cast<char*>(dest),size)) throw std::runtime_error("truncated corpus");
}
static CUdeviceptr upload(size_t bytes) {
    std::vector<char> host(bytes);
    read_input(host.data(),bytes);
    CUdeviceptr ptr;
    check(cuMemAlloc(&ptr,bytes));
    check(cuMemcpyHtoD(ptr,host.data(),bytes));
    return ptr;
}
int main(int argc,char** argv) try {
    if (argc!=2 && argc!=3) throw std::runtime_error("label_probe path/to/label_probe.cpp [materialize-width] < corpus");
    unsigned width=argc==3?std::stoul(argv[2]):0;
    if (width>16) throw std::runtime_error("materialization is limited to 16 bits");
    check(cuInit(0));
    CUdevice dev; CUcontext ctx;
    check(cuDeviceGet(&dev,0)); check(cuDevicePrimaryCtxRetain(&ctx,dev)); check(cuCtxSetCurrent(ctx));
    int major,minor;
    check(cuDeviceGetAttribute(&major,CU_DEVICE_ATTRIBUTE_COMPUTE_CAPABILITY_MAJOR,dev));
    check(cuDeviceGetAttribute(&minor,CU_DEVICE_ATTRIBUTE_COMPUTE_CAPABILITY_MINOR,dev));
    std::string arch="--gpu-architecture=sm_"+std::to_string(major)+std::to_string(minor);
    std::ifstream in(argv[1]);
    std::string source{std::istreambuf_iterator<char>(in),{}};
    nvrtcProgram prog; const char* opts[]={arch.c_str(),"--std=c++14"};
    check(nvrtcCreateProgram(&prog,source.c_str(),"probe.cu",0,nullptr,nullptr));
    auto status=nvrtcCompileProgram(prog,2,opts);
    if (status!=NVRTC_SUCCESS) {
        size_t len; check(nvrtcGetProgramLogSize(prog,&len));
        std::vector<char> log(len); check(nvrtcGetProgramLog(prog,log.data()));
        throw std::runtime_error(log.data());
    }
    size_t size; check(nvrtcGetCUBINSize(prog,&size));
    std::vector<char> cubin(size); check(nvrtcGetCUBIN(prog,cubin.data())); check(nvrtcDestroyProgram(&prog));
    CUmodule mod; check(cuModuleLoadData(&mod,cubin.data()));
    std::array<U,5> dims; read_input(dims.data(),sizeof(dims));
    auto [count,words,labels,nodes,values]=dims;
    Data data{upload(size_t(words)*labels*4),upload(labels*4),upload((labels+1)*4),upload(values*2),
              upload(nodes*12),upload(count*8),0,count,words,width};
    size_t bytes=width?size_t(words)*4*count:count;
    check(cuMemAlloc(&data.out,bytes));
    std::vector<unsigned char> intersects(count),expected(bytes),result(bytes);
    read_input(intersects.data(),count);
    if (width) read_input(expected.data(),bytes);
    else expected=intersects;
    auto hits=std::count(intersects.begin(),intersects.end(),1);
    void* args[]={&data};
    std::vector<const char*> names=width?std::vector<const char*>{"bitset_materialize","bdd_materialize","sparse_materialize"}
                                       :std::vector<const char*>{"bitset","warp_bitset","bdd","sparse"};
    CUevent begin,end; check(cuEventCreate(&begin,0)); check(cuEventCreate(&end,0));
    for (unsigned turn=0;turn<=12;++turn) for (unsigned slot=0;slot<names.size();++slot) {
        unsigned mode=(turn+slot)%names.size();
        CUfunction fn; check(cuModuleGetFunction(&fn,mod,names[mode]));
        unsigned threads=count*(!width && mode==1?32:1);
        check(cuMemsetD8(data.out,255,bytes));
        check(cuEventRecord(begin,nullptr));
        check(cuLaunchKernel(fn,(threads+127)/128,1,1,128,1,1,0,nullptr,args,nullptr));
        check(cuEventRecord(end,nullptr)); check(cuEventSynchronize(end));
        float ms; check(cuEventElapsedTime(&ms,begin,end));
        check(cuMemcpyDtoH(result.data(),data.out,bytes));
        if (result!=expected) throw std::runtime_error(names[mode]+std::string(" result mismatch"));
        if (turn) std::cout<<names[mode]<<','<<turn<<','<<count<<','<<hits<<','<<labels<<','<<nodes-2<<','<<ms<<'\n';
    }
    check(cuEventDestroy(begin)); check(cuEventDestroy(end)); check(cuModuleUnload(mod));
    for (auto ptr:{data.out,data.pairs,data.nodes,data.values,data.offsets,data.roots,data.masks}) check(cuMemFree(ptr));
    check(cuDevicePrimaryCtxRelease(dev));
} catch (const std::exception& e) { std::cerr<<e.what()<<'\n'; return 1; }
#endif
