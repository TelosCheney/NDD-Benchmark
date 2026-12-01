#include <stdint.h>
#include <stdlib.h>
#include <dlfcn.h>
#include <jni.h>
#include <hostfxr.h>
#include <coreclr_delegates.h>

static intptr_t (*constant)(int);
static intptr_t (*variable)(int);
static intptr_t (*copy)(intptr_t);
static void (*release)(intptr_t);
static int (*equal)(intptr_t, intptr_t);
static intptr_t (*binary)(int, intptr_t, intptr_t);
static intptr_t (*negate)(intptr_t);
static intptr_t (*exists)(intptr_t, int);
static double (*count)(intptr_t);
static int64_t (*nodes)(intptr_t);
static int64_t (*resident)(void);
static int64_t (*created)(void);

JNIEXPORT void JNICALL Java_DotnetBackend_initialize(JNIEnv *env, jclass cls, jint variables, jboolean cbd)
{
    const char *path = getenv("NDD_BENCH_HOSTFXR");
    const char *config = getenv("NDD_BENCH_DOTNET_CONFIG");
    const char *assembly = getenv("NDD_BENCH_DOTNET_ASSEMBLY");
    if (!path || !config || !assembly) goto error;
    void *host = dlopen(path, RTLD_NOW | RTLD_LOCAL);
    if (!host) goto error;
    hostfxr_initialize_for_runtime_config_fn initialize = dlsym(host, "hostfxr_initialize_for_runtime_config");
    hostfxr_get_runtime_delegate_fn get_delegate = dlsym(host, "hostfxr_get_runtime_delegate");
    hostfxr_close_fn close_host = dlsym(host, "hostfxr_close");
    if (!initialize || !get_delegate || !close_host) goto error;

    hostfxr_handle context = NULL;
    if (initialize(config, NULL, &context) < 0 || !context) goto error;
    void *loader = NULL;
    int rc = get_delegate(context, hdt_load_assembly_and_get_function_pointer, &loader);
    close_host(context);
    if (rc != 0 || !loader) goto error;
    load_assembly_and_get_function_pointer_fn load = loader;

    void (*init)(int, int);
#define LOAD(fn, name) \
    if (load(assembly, "Exports, DdBridge", name, UNMANAGEDCALLERSONLY_METHOD, NULL, (void **)&fn) != 0) goto error;
    LOAD(init, "Init")
    LOAD(constant, "Constant")
    LOAD(variable, "Variable")
    LOAD(copy, "Copy")
    LOAD(release, "Release")
    LOAD(equal, "Equal")
    LOAD(binary, "Binary")
    LOAD(negate, "Not")
    LOAD(exists, "Exists")
    LOAD(count, "Count")
    LOAD(nodes, "Nodes")
    LOAD(resident, "Resident")
    LOAD(created, "Created")
#undef LOAD
    init(variables, cbd != 0);
    return;

error:
    (*env)->ThrowNew(env, (*env)->FindClass(env, "java/lang/IllegalStateException"), "Could not load DecisionDiagrams .NET host");
}

JNIEXPORT jlong JNICALL Java_DotnetBackend_constantHandle(JNIEnv *env, jclass cls, jboolean v) { return constant(v); }
JNIEXPORT jlong JNICALL Java_DotnetBackend_variableHandle(JNIEnv *env, jclass cls, jint v) { return variable(v); }
JNIEXPORT jlong JNICALL Java_DotnetBackend_copyHandle(JNIEnv *env, jclass cls, jlong v) { return copy(v); }
JNIEXPORT void JNICALL Java_DotnetBackend_releaseHandle(JNIEnv *env, jclass cls, jlong v) { release(v); }
JNIEXPORT jboolean JNICALL Java_DotnetBackend_equalHandle(JNIEnv *env, jclass cls, jlong a, jlong b) { return equal(a,b); }
JNIEXPORT jlong JNICALL Java_DotnetBackend_binaryHandle(JNIEnv *env, jclass cls, jint op, jlong a, jlong b) { return binary(op,a,b); }
JNIEXPORT jlong JNICALL Java_DotnetBackend_notHandle(JNIEnv *env, jclass cls, jlong v) { return negate(v); }
JNIEXPORT jlong JNICALL Java_DotnetBackend_existsHandle(JNIEnv *env, jclass cls, jlong v, jint x) { return exists(v,x); }
JNIEXPORT jdouble JNICALL Java_DotnetBackend_countHandle(JNIEnv *env, jclass cls, jlong v) { return count(v); }
JNIEXPORT jlong JNICALL Java_DotnetBackend_nodeCount(JNIEnv *env, jclass cls, jlong v) { return nodes(v); }
JNIEXPORT jlong JNICALL Java_DotnetBackend_resident(JNIEnv *env, jclass cls) { return resident(); }
JNIEXPORT jlong JNICALL Java_DotnetBackend_created(JNIEnv *env, jclass cls) { return created(); }
