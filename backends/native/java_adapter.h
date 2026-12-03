#pragma once

#include <algorithm>
#include <cmath>
#include <cstdlib>
#include <functional>
#include <iomanip>
#include <limits>
#include <memory>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>

#include <jni.h>
#include "common/adapter.h"

class java_benchmark_adapter {
    struct Runtime {
        JavaVM* vm = nullptr;
        JNIEnv* env = nullptr;
        jobject bridge = nullptr;
        jmethodID release, equal, constant, variable, and_op, or_op, not_op, ite_op, exists_op,
                  nodes, count, counters, close;
        bool inexact_count = false;

        void check() const {
            if (env->ExceptionCheck()) {
                env->ExceptionDescribe();
                env->ExceptionClear();
                throw std::runtime_error("Java DD operation failed");
            }
        }

        Runtime(int vars) {
            const char* jar = std::getenv("NDD_BENCH_CLASSPATH");
            const char* backend = std::getenv("NDD_BENCH_BACKEND");
            if (!jar || !backend) throw std::invalid_argument("Use scripts/run_benchmarks.py");
            std::string classpath = std::string("-Djava.class.path=") + jar;
            std::string implementation = std::string("-Dbenchmark.backend=") + backend;
            std::string heap = "-Xmx" + std::to_string(M) + "m";
            const char* library_path = std::getenv("NDD_BENCH_JAVA_LIB");
            std::string library = std::string("-Djava.library.path=") + (library_path ? library_path : ".");
            JavaVMOption options[] = {
                {classpath.data(), nullptr}, {implementation.data(), nullptr},
                {heap.data(), nullptr}, {library.data(), nullptr},
                {const_cast<char*>("-Xss16m"), nullptr}, {const_cast<char*>("-XX:ActiveProcessorCount=1"), nullptr}
            };
            JavaVMInitArgs args{JNI_VERSION_1_8, 6, options, JNI_FALSE};
            if (JNI_CreateJavaVM(&vm, reinterpret_cast<void**>(&env), &args) != JNI_OK)
                throw std::runtime_error("Could not initialize JVM");
            const jclass cls = env->FindClass("Bridge");
            check();
            const auto method = [&](const char* name, const char* signature) {
                const auto id = env->GetMethodID(cls, name, signature);
                check();
                return id;
            };
            const char* width = std::getenv("NDD_BENCH_FIELD_WIDTH");
            jobject local = env->NewObject(cls, method("<init>", "(III)V"),
                                           vars, width ? std::stoi(width) : 1, M);
            check();
            bridge = env->NewGlobalRef(local);
            env->DeleteLocalRef(local);
            check();

            release = method("release", "(Ljava/lang/Object;)V");
            equal = method("equal", "(Ljava/lang/Object;Ljava/lang/Object;)Z");
            constant = method("constant", "(Z)Ljava/lang/Object;");
            variable = method("variable", "(I)Ljava/lang/Object;");
            and_op = method("and", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;");
            or_op = method("or", "(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;");
            not_op = method("not", "(Ljava/lang/Object;)Ljava/lang/Object;");
            ite_op = method("ite", "(Ljava/lang/Object;Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;");
            exists_op = method("exists", "(Ljava/lang/Object;I)Ljava/lang/Object;");
            nodes = method("nodes", "(Ljava/lang/Object;)J");
            count = method("count", "(Ljava/lang/Object;)D");
            counters = method("counters", "()[J");
            close = method("close", "()V");
            env->DeleteLocalRef(cls);
        }

        ~Runtime() {
            env->CallVoidMethod(bridge, close);
            env->DeleteGlobalRef(bridge);
            vm->DestroyJavaVM();
        }
    };

    struct Ref {
        Runtime* runtime;
        jobject object;
        Ref(Runtime* runtime, jobject object) : runtime(runtime), object(object) {}
        ~Ref() {
            auto* env = runtime->env;
            env->CallVoidMethod(runtime->bridge, runtime->release, object);
            if (env->ExceptionCheck()) {
                env->ExceptionDescribe();
                std::abort();
            }
            env->DeleteGlobalRef(object);
        }
    };

public:
    class dd_t {
        std::shared_ptr<Ref> ref;
        friend class java_benchmark_adapter;
        explicit dd_t(std::shared_ptr<Ref> ref) : ref(std::move(ref)) {}

        template <typename... Args>
        static dd_t invoke(Runtime& runtime, jmethodID method, Args... args) {
            auto* env = runtime.env;
            jobject local = env->CallObjectMethod(runtime.bridge, method, args...);
            runtime.check();
            jobject global = env->NewGlobalRef(local);
            env->DeleteLocalRef(local);
            runtime.check();
            return dd_t(std::make_shared<Ref>(&runtime, global));
        }

        Runtime& runtime() const { return *ref->runtime; }
        jobject object() const { return ref->object; }
    public:
        dd_t() = default;
        bool operator==(const dd_t& rhs) const {
            if (ref == rhs.ref) return true;
            if (!ref || !rhs.ref) return false;
            auto& rt = runtime();
            const bool equal = rt.env->CallBooleanMethod(rt.bridge, rt.equal, object(), rhs.object());
            rt.check();
            return equal;
        }
        bool operator!=(const dd_t& rhs) const { return !(*this == rhs); }
        dd_t operator&(const dd_t& rhs) const { return invoke(runtime(), runtime().and_op, object(), rhs.object()); }
        dd_t operator|(const dd_t& rhs) const { return invoke(runtime(), runtime().or_op, object(), rhs.object()); }
        dd_t operator-(const dd_t& rhs) const { return *this & ~rhs; }
        dd_t operator^(const dd_t& rhs) const { return (*this - rhs) | (rhs - *this); }
        dd_t operator~() const { return invoke(runtime(), runtime().not_op, object()); }
        dd_t& operator&=(const dd_t& rhs) { return *this = *this & rhs; }
        dd_t& operator|=(const dd_t& rhs) { return *this = *this | rhs; }
    };

    using build_node_t = dd_t;
    static constexpr std::string_view name = "Java";
    static constexpr std::string_view dd = "BDD/NDD";
    static constexpr bool needs_extend = false;
    static constexpr bool needs_frame_rule = true;
    static constexpr bool complement_edges = false;

private:
    Runtime runtime;
    const int vars;
    dd_t last;
    dd_t zero;
    dd_t one;
    dd_t adjacent_equality;

public:
    explicit java_benchmark_adapter(int vars)
        : runtime(vars), vars(vars),
          zero(dd_t::invoke(runtime, runtime.constant, JNI_FALSE)),
          one(dd_t::invoke(runtime, runtime.constant, JNI_TRUE)) {}

    template <typename F> int run(const F& action) {
        int code = action();
        auto* env = runtime.env;
        auto values = static_cast<jlongArray>(env->CallObjectMethod(runtime.bridge, runtime.counters));
        runtime.check();
        jlong counters[4];
        env->GetLongArrayRegion(values, 0, 4, counters);
        env->DeleteLocalRef(values);
        runtime.check();
        std::cerr << "NDD_COUNTERS " << counters[0] << ' ' << counters[1] << ' '
                  << counters[2] << ' ' << counters[3] << '\n';
        if (runtime.inexact_count) std::cerr << "NDD_INEXACT_COUNT\n";
        return code;
    }

    dd_t top() const { return one; }
    dd_t bot() const { return zero; }
    dd_t ithvar(int i) { return dd_t::invoke(runtime, runtime.variable, i); }
    dd_t nithvar(int i) { return ~ithvar(i); }
    dd_t apply_and(const dd_t& a, const dd_t& b) { return a & b; }
    dd_t apply_or(const dd_t& a, const dd_t& b) { return a | b; }
    dd_t apply_diff(const dd_t& a, const dd_t& b) { return a & ~b; }
    dd_t apply_imp(const dd_t& a, const dd_t& b) { return ~a | b; }
    dd_t apply_xor(const dd_t& a, const dd_t& b) { return (a & ~b) | (~a & b); }
    dd_t apply_xnor(const dd_t& a, const dd_t& b) { return ~apply_xor(a, b); }
    dd_t ite(const dd_t& cond, const dd_t& high, const dd_t& low) {
        return dd_t::invoke(runtime, runtime.ite_op, cond.object(), high.object(), low.object());
    }

    template <typename It> dd_t extend(const dd_t& f, It, It) { return f; }
    dd_t cube(const std::function<bool(int)>& selected) {
        auto result = top();
        for (int v = vars - 1; v >= 0; --v) if (selected(v)) result &= ithvar(v);
        return result;
    }
    template <typename It> dd_t cube(It first, It last) {
        auto result = top();
        for (; first != last; ++first) result &= ithvar(*first);
        return result;
    }

    dd_t exists(const dd_t& x, int v) {
        return dd_t::invoke(runtime, runtime.exists_op, x.object(), v);
    }
    dd_t exists(dd_t x, const std::function<bool(int)>& selected) {
        for (int v = vars - 1; v >= 0; --v) if (selected(v)) x = exists(x, v);
        return x;
    }
    template <typename It> dd_t exists(dd_t x, It first, It last) {
        for (; first != last; ++first) x = exists(x, *first);
        return x;
    }
    dd_t forall(const dd_t& x, int v) { return ~exists(~x, v); }
    dd_t forall(const dd_t& x, const std::function<bool(int)>& selected) {
        return ~exists(~x, selected);
    }
    template <typename It> dd_t forall(const dd_t& x, It first, It last) {
        return ~exists(~x, first, last);
    }

    dd_t rename_adjacent(const dd_t& x, int source_parity) {
        if (vars % 2) throw std::logic_error("Expected interleaved current and next variables");
        if (adjacent_equality == dd_t{}) {
            adjacent_equality = top();
            for (int v = vars - 2; v >= 0; v -= 2)
                adjacent_equality &= apply_xnor(ithvar(v), ithvar(v + 1));
        }
        return exists(x & adjacent_equality, [=](int v) { return v % 2 == source_parity; });
    }
    dd_t relnext(const dd_t& state, const dd_t& rel, const dd_t&) {
        return rename_adjacent(exists(state & rel, [](int v) { return v % 2 == 0; }), 1);
    }
    dd_t relprev(const dd_t& state, const dd_t& rel, const dd_t&) {
        return exists(rename_adjacent(state, 0) & rel, [](int v) { return v % 2 == 1; });
    }

    uint64_t nodecount(const dd_t& x) {
        auto count = runtime.env->CallLongMethod(runtime.bridge, runtime.nodes, x.object());
        runtime.check();
        return count;
    }
    size_t allocated_nodes() { return 0; }
    double model_count_as_double(const dd_t& x, size_t count_vars) {
        const double raw = runtime.env->CallDoubleMethod(runtime.bridge, runtime.count, x.object());
        runtime.check();
        const double count = std::ldexp(raw, static_cast<int>(count_vars) - vars);
        if (!std::isfinite(count) || count >= 0x1p53) runtime.inexact_count = true;
        if (std::isfinite(count) && (count < 0 || std::floor(count) != count)) {
            throw std::logic_error("Non-integer model count");
        }
        return count;
    }
    uint64_t satcount(const dd_t& x) { return satcount(x, vars); }
    uint64_t satcount(const dd_t& x, size_t count_vars) {
        const double count = model_count_as_double(x, count_vars);
        if (!std::isfinite(count) || count >= 0x1p64) return std::numeric_limits<uint64_t>::max();
        return static_cast<uint64_t>(count);
    }
    std::string satcount_decimal(const dd_t& x) { return satcount_decimal(x, vars); }
    std::string satcount_decimal(const dd_t& x, size_t count_vars) {
        const double count = model_count_as_double(x, count_vars);
        if (!std::isfinite(count)) throw std::overflow_error("Model count exceeds double range");
        if (count < 0x1p64) return std::to_string(static_cast<uint64_t>(count));
        std::ostringstream decimal;
        decimal.imbue(std::locale::classic());
        decimal << std::fixed << std::setprecision(0) << count;
        return decimal.str();
    }

    std::vector<std::pair<int, char>> pickcube(dd_t x) {
        std::vector<std::pair<int, char>> result;
        if (x == bot()) return result;
        for (int v = 0; v < vars && x != top(); ++v) {
            const auto low = exists(x & nithvar(v), v);
            if (low == bot()) {
                x = exists(x & ithvar(v), v);
                result.emplace_back(v, '1');
            } else {
                if (low != x) result.emplace_back(v, '0');
                x = low;
            }
        }
        return result;
    }

    dd_t satone(const dd_t& x, const dd_t& support) {
        if (x == bot()) return bot();
        auto result = top();
        auto assignment = pickcube(x);
        for (const auto& [v, bit] : assignment) result &= bit == '1' ? ithvar(v) : nithvar(v);
        for (const auto& [v, bit] : pickcube(support)) {
            if (std::none_of(assignment.begin(), assignment.end(), [v](const auto& p) { return p.first == v; }))
                result &= nithvar(v);
        }
        return result;
    }

    dd_t build_node(bool value) {
        auto result = value ? top() : bot();
        if (last == dd_t{} || last == bot()) last = result;
        return result;
    }
    dd_t build_node(int v, const dd_t& low, const dd_t& high) {
        return last = ite(ithvar(v), high, low);
    }
    dd_t build() {
        auto result = last;
        last = bot();
        return result;
    }

    void print_dot(const dd_t&, const std::string&) {
        throw std::invalid_argument("DOT output is unavailable through this adapter");
    }
    void save(const dd_t&, const std::string&) {
        throw std::invalid_argument("DD export is unavailable through this adapter");
    }
    void print_stats() {}
};
