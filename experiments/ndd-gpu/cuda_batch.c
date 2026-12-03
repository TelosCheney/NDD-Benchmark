/* Dynamically resolve CUDA so the CPU controls require no CUDA library. */
#include "edge_batch.h"

#include <cuda.h>
#include <nvrtc.h>
#include <dlfcn.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

#define DRIVER_FUNCTIONS(X) \
    X(cuInit) X(cuDeviceGet) X(cuDeviceGetAttribute) X(cuDriverGetVersion) \
    X(cuDevicePrimaryCtxRetain) X(cuDevicePrimaryCtxRelease) \
    X(cuCtxPushCurrent) X(cuCtxPopCurrent) X(cuMemGetInfo) \
    X(cuModuleLoadData) X(cuModuleGetFunction) X(cuModuleUnload) X(cuLaunchKernel) \
    X(cuMemAlloc) X(cuMemFree) X(cuMemcpyHtoD) X(cuMemcpyDtoH) \
    X(cuEventCreate) X(cuEventRecord) X(cuEventSynchronize) \
    X(cuEventElapsedTime) X(cuEventDestroy)
#define NVRTC_FUNCTIONS(X) \
    X(nvrtcVersion) X(nvrtcCreateProgram) X(nvrtcCompileProgram) \
    X(nvrtcGetProgramLogSize) X(nvrtcGetProgramLog) X(nvrtcGetPTXSize) \
    X(nvrtcGetPTX) X(nvrtcDestroyProgram)
#define DECLARE(function) static __typeof__(&function) f_##function;
DRIVER_FUNCTIONS(DECLARE)
NVRTC_FUNCTIONS(DECLARE)

#define STRING_VALUE_(x) #x
#define STRING_VALUE(x) STRING_VALUE_(x)
#define LOAD(function) \
    f_##function = dlsym(library, STRING_VALUE(function)); \
    if (!f_##function) { fprintf(stderr, "Missing %s\n", STRING_VALUE(function)); return 0; }
#define CHECK(call) do { \
    int status = f_##call; \
    if (status) { fprintf(stderr, "CUDA %s returned %d\n", #call, status); return 0; } \
} while (0)

typedef struct {
    CUdeviceptr ptr;
    size_t capacity;
} DeviceBuffer;

static void *driver, *compiler;
static CUdevice device;
static CUcontext context;
static CUmodule module;
static CUfunction kernel;
static CUevent start_event, end_event;
static DeviceBuffer input, requests, hits, lengths;
static unsigned request_count;
static size_t hit_capacity;
static BatchCudaStats stats;
static int ready;

static uint64_t now(void)
{
    struct timespec time;
    clock_gettime(CLOCK_MONOTONIC, &time);
    return (uint64_t)time.tv_sec * 1000000000 + time.tv_nsec;
}

static char *read_source(void)
{
    FILE *file = fopen(NDD_GPU_SOURCE "/edge_batch.cu", "rb");
    if (!file) return NULL;
    fseek(file, 0, SEEK_END);
    long length = ftell(file);
    rewind(file);
    char *source = length >= 0 ? malloc((size_t)length + 1) : NULL;
    if (source && fread(source, 1, (size_t)length, file) == (size_t)length) {
        source[length] = 0;
    } else {
        free(source);
        source = NULL;
    }
    fclose(file);
    return source;
}

static char *compile_kernel(int major, int minor)
{
    char *source = read_source();
    if (!source) return NULL;
    nvrtcProgram program = NULL;
    int status = f_nvrtcCreateProgram(&program, source, "edge_batch.cu", 0, NULL, NULL);
    free(source);
    if (status) return NULL;

    char arch[64];
    snprintf(arch, sizeof(arch), "--gpu-architecture=compute_%d%d", major, minor);
    const char *options[] = {
        arch, "--include-path=" NDD_GPU_SOURCE, "--std=c++14",
#ifdef NDD_GPU_WIDE_BITS
        "-DNDD_GPU_WIDE_BITS=1",
#endif
    };
    char *ptx = NULL;
    if (f_nvrtcCompileProgram(program, sizeof(options) / sizeof(*options), options) == NVRTC_SUCCESS) {
        size_t size = 0;
        if (f_nvrtcGetPTXSize(program, &size) == NVRTC_SUCCESS) {
            ptx = malloc(size);
            if (ptx && f_nvrtcGetPTX(program, ptx) != NVRTC_SUCCESS) {
                free(ptx);
                ptx = NULL;
            }
        }
    } else {
        size_t size = 0;
        f_nvrtcGetProgramLogSize(program, &size);
        char *log = size ? malloc(size) : NULL;
        if (log && f_nvrtcGetProgramLog(program, log) == NVRTC_SUCCESS) fputs(log, stderr);
        free(log);
    }
    f_nvrtcDestroyProgram(&program);
    return ptx;
}

static void cleanup(void)
{
    if (context && f_cuCtxPushCurrent(context) == CUDA_SUCCESS) {
        DeviceBuffer buffers[] = {input, requests, hits, lengths};
        for (size_t i = 0; i < sizeof(buffers) / sizeof(*buffers); ++i) {
            if (buffers[i].ptr) f_cuMemFree(buffers[i].ptr);
        }
        if (start_event) f_cuEventDestroy(start_event);
        if (end_event) f_cuEventDestroy(end_event);
        if (module) f_cuModuleUnload(module);
        CUcontext popped;
        f_cuCtxPopCurrent(&popped);
        f_cuDevicePrimaryCtxRelease(device);
    }
    if (compiler) dlclose(compiler);
    if (driver) dlclose(driver);
}

int batch_cuda_init(void)
{
    if (ready) return 1;
    uint64_t started = now();
    atexit(cleanup);
    driver = dlopen("libcuda.so.1", RTLD_NOW | RTLD_LOCAL);
    if (!driver) { fprintf(stderr, "%s\n", dlerror()); return 0; }
    void *library = driver;
    DRIVER_FUNCTIONS(LOAD)
    const char *override = getenv("NDD_GPU_NVRTC");
    compiler = dlopen(override ? override : "libnvrtc.so.12", RTLD_NOW | RTLD_LOCAL);
    if (!compiler && !override) compiler = dlopen("libnvrtc.so.13", RTLD_NOW | RTLD_LOCAL);
    if (!compiler) { fprintf(stderr, "%s\n", dlerror()); return 0; }
    library = compiler;
    NVRTC_FUNCTIONS(LOAD)

    int major, minor, driver_version, nvrtc_major, nvrtc_minor;
    CHECK(cuInit(0));
    CHECK(cuDeviceGet(&device, 0));
    CHECK(cuDeviceGetAttribute(&major, CU_DEVICE_ATTRIBUTE_COMPUTE_CAPABILITY_MAJOR, device));
    CHECK(cuDeviceGetAttribute(&minor, CU_DEVICE_ATTRIBUTE_COMPUTE_CAPABILITY_MINOR, device));
    CHECK(cuDriverGetVersion(&driver_version));
    CHECK(nvrtcVersion(&nvrtc_major, &nvrtc_minor));
    char *ptx = compile_kernel(major, minor);
    if (!ptx) return 0;

    CUcontext popped;
    int status = f_cuDevicePrimaryCtxRetain(&context, device);
    if (!status) status = f_cuCtxPushCurrent(context);
    if (!status) {
        status = f_cuModuleLoadData(&module, ptx);
        if (!status) status = f_cuModuleGetFunction(&kernel, module, "expand_edges");
        if (!status) status = f_cuEventCreate(&start_event, CU_EVENT_DEFAULT);
        if (!status) status = f_cuEventCreate(&end_event, CU_EVENT_DEFAULT);
        if (!status) status = f_cuMemGetInfo(&stats.free_bytes, &stats.total_bytes);
        int popped_status = f_cuCtxPopCurrent(&popped);
        if (!status) status = popped_status;
    }
    free(ptx);
    if (status) { fprintf(stderr, "CUDA context/module setup returned %d\n", status); return 0; }
    stats.init_ns = now() - started;
    fprintf(stderr, "NDD_GPU_DEVICE driver=%d nvrtc=%d.%d sm=%d%d free_bytes=%zu total_bytes=%zu init_ns=%llu\n",
            driver_version, nvrtc_major, nvrtc_minor, major, minor, stats.free_bytes, stats.total_bytes,
            (unsigned long long)stats.init_ns);
    return ready = 1;
}

BatchCudaStats batch_cuda_stats(void)
{
    return stats;
}

static int reserve(DeviceBuffer *buffer, size_t size)
{
    if (buffer->capacity >= size) return 1;
    size_t capacity = buffer->capacity ? buffer->capacity * 2 : 4096;
    if (capacity < size) capacity = size;
    if (buffer->ptr) {
        CHECK(cuMemFree(buffer->ptr));
        buffer->ptr = 0;
        buffer->capacity = 0;
    }
    CHECK(cuMemAlloc(&buffer->ptr, capacity));
    buffer->capacity = capacity;
    size_t bytes = input.capacity + requests.capacity + hits.capacity + lengths.capacity;
    if (bytes > stats.device_bytes) stats.device_bytes = bytes;
    return 1;
}

static int detach(int ok)
{
    CUcontext popped;
    CHECK(cuCtxPopCurrent(&popped));
    return ok;
}

int batch_cuda_upload(const BatchEdge *edges, size_t edge_count, const BatchRequest *batch,
                      size_t count, size_t slots)
{
    if (!ready || !count || count > UINT32_MAX) return 0;
    size_t input_bytes = edge_count * sizeof(*edges), request_bytes = count * sizeof(*batch);
    CHECK(cuCtxPushCurrent(context));
    uint64_t begin = now();
    int ok = reserve(&input, input_bytes) && reserve(&requests, request_bytes) &&
             reserve(&hits, slots * sizeof(BatchHit)) && reserve(&lengths, count * sizeof(unsigned));
    if (ok) ok = !f_cuMemcpyHtoD(input.ptr, edges, input_bytes) &&
                 !f_cuMemcpyHtoD(requests.ptr, batch, request_bytes);
    stats.h2d_ns += now() - begin;
    request_count = (unsigned)count;
    hit_capacity = slots;
    return detach(ok);
}

int batch_cuda_launch(void)
{
    CHECK(cuCtxPushCurrent(context));
    void *args[] = {&input.ptr, &requests.ptr, &request_count, &hits.ptr, &lengths.ptr};
    uint64_t begin = now();
    int ok = !f_cuEventRecord(start_event, NULL) &&
             !f_cuLaunchKernel(kernel, (request_count - 1) / 128 + 1, 1, 1, 128, 1, 1, 0, NULL, args, NULL) &&
             !f_cuEventRecord(end_event, NULL) && !f_cuEventSynchronize(end_event);
    stats.sync_ns += now() - begin;
    float milliseconds = 0;
    if (ok) ok = !f_cuEventElapsedTime(&milliseconds, start_event, end_event);
    stats.kernel_ns += (uint64_t)(milliseconds * 1000000);
    return detach(ok);
}

int batch_cuda_download(BatchHit *out, unsigned *counts)
{
    CHECK(cuCtxPushCurrent(context));
    uint64_t begin = now();
    int ok = !f_cuMemcpyDtoH(out, hits.ptr, hit_capacity * sizeof(*out)) &&
             !f_cuMemcpyDtoH(counts, lengths.ptr, request_count * sizeof(*counts));
    stats.d2h_ns += now() - begin;
    return detach(ok);
}
