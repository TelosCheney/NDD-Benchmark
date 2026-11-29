"""Build pinned workload sources and compare backends in isolated build directories."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / ".build"
UPSTREAM = ROOT / "bdd-benchmark"
QUEENS = ROOT / "nqueensBenchmarkDDs"
JAVA = ROOT / "backends" / "java"
NATIVE = ROOT / "backends" / "native"
KNIGHT = "b29ff3c906bf9e1a00a2f6a2db00894ff8cb6e1c"

NATIVE_TARGETS = {
    "BuDDy": ("buddy", "bdd"),
    "CUDD": ("cudd", "bcdd"),
    "Sylvan": ("sylvan", "bcdd"),
    "OxiDD-BDD": ("oxidd", "bdd"),
    "OxiDD-BCDD": ("oxidd", "bcdd"),
    "Adiar-BDD": ("adiar", "bdd"),
    "LibBDD": ("libbdd", "bdd"),
    "CAL": ("cal", "bcdd"),
    "Adiar-ZDD": ("adiar", "zdd"),
    "CUDD-ZDD": ("cudd", "zdd"),
    "OxiDD-ZDD": ("oxidd", "zdd"),
}
JAVA_TARGETS = {
    "NDD": "SoABackend",
    "NDD-Origin": "OriginBackend",
    "JDD": "JddBackend",
    "JavaBDD": "JavaBddBackend",
    "JavaBDD-C": "JavaBddBackend",
    "JSylvan": "JSylvanBackend",
    "DD-BDD": "DotnetBackend",
    "DD-CBDD": "DotnetBackend",
}
DOTNET_TARGETS = {"DD-BDD", "DD-CBDD"}
WORKLOADS = {
    "nqueens": "queens", "tic-tac-toe": "tic-tac-toe", "game-of-life": "game-of-life",
    "hamiltonian-cycle": "hamiltonian", "knights-tour": "knights-tour", "cnf": "cnf",
    "picotrav": "picotrav", "qbf": "qbf", "apply": "apply", "relprod": "relprod", "mcnet": "mcnet",
}


def run(cmd, **kwargs):
    subprocess.run([str(x) for x in cmd], check=True, **kwargs)


def put(path, contents):
    if not path.is_symlink() and path.exists() and path.read_text() == contents:
        return
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(contents)
    temporary.replace(path)


def old_source(name):
    return subprocess.check_output(["git", "-C", UPSTREAM, "show", f"{KNIGHT}:src/{name}"], text=True)


def overlay(workloads, java_enabled):
    src = BUILD / "source"
    (src / "src").mkdir(exist_ok=True, parents=True)
    for name in ("external", "cmake"):
        path = src / name
        if not path.exists():
            path.symlink_to(UPSTREAM / name, target_is_directory=True)
    for path in (UPSTREAM / "src").iterdir():
        if path.name in {"CMakeLists.txt", "cnf.cpp", "apply.cpp"}:
            continue
        dest = src / "src" / path.name
        if path.is_dir() and path.name != "common":
            if dest.is_symlink():
                dest.unlink()
            dest.mkdir(exist_ok=True)
            for source in path.iterdir():
                if source.is_file() and not (path.name == "libbdd" and
                                             source.name in {"apply_bdd.cpp", "relprod_bdd.cpp"}) and not (
                        path.name == "buddy" and source.name == "adapter.h"):
                    put(dest / source.name, source.read_text())
        elif not dest.exists():
            dest.symlink_to(path, target_is_directory=path.is_dir())

    common = src / "src/common"
    if common.is_symlink():
        common.unlink()
    common.mkdir(exist_ok=True)
    for path in (UPSTREAM / "src/common").iterdir():
        if path.name != "adapter.h" and not (common / path.name).exists():
            (common / path.name).symlink_to(path)
    adapter = (UPSTREAM / "src/common/adapter.h").read_text()
    adapter = adapter.replace(
        "  return exit_code;",
        '  const auto resident = adapter.allocated_nodes();\n'
        '  if (resident > 0) std::cerr << "DD_MANAGER_NODES " << resident << "\\n";\n'
        '  return exit_code;')
    put(common / "adapter.h", adapter)
    buddy_adapter = src / "src/buddy/adapter.h"
    buddy = (UPSTREAM / "src/buddy/adapter.h").read_text().replace(
        "    return f();",
        '    const int result = f();\n'
        '    bddStat stats;\n'
        '    bdd_stats(&stats);\n'
        '    std::cerr << "DD_CREATED_NODES " << stats.produced << "\\n";\n'
        '    return result;')
    put(buddy_adapter, buddy)

    # Fix two separators in the pinned upstream's JSON output.
    apply = src / "src/apply.cpp"
    if apply.is_symlink():
        apply.unlink()
    source = (UPSTREAM / "src/apply.cpp").read_text()
    source = source.replace("lib_bdd::print_json(stats, std::cout);\n      std::cout << json::comma",
                            "lib_bdd::print_json(stats, std::cout);\n      std::cout")
    put(apply, source)
    cnf = src / "src/cnf.cpp"
    if cnf.is_symlink():
        cnf.unlink()
    source = (UPSTREAM / "src/cnf.cpp").read_text()
    source = source.replace("json::brace_close << json::endl << json::flush;\n    }",
                            "json::brace_close << json::comma << json::endl << json::flush;\n    }")
    put(cnf, source)

    for workload in ("apply", "relprod"):
        # Use the same parser, variable domain and reconstruction for LibBDD.
        put(src / "src/libbdd" / f"{workload}_bdd.cpp",
            f'#include "../{workload}.cpp"\n#include "adapter.h"\n'
            f'int main(int argc, char** argv) {{ return run_{workload}<libbdd_bdd_adapter>(argc, argv); }}\n')
    top = (UPSTREAM / "CMakeLists.txt").read_text()
    # TPIE resolves its submodule .git paths relative to its CMake source directory.
    top = top.replace("external/adiar adiar EXCLUDE_FROM_ALL",
                      f'"{UPSTREAM / "external/adiar"}" adiar EXCLUDE_FROM_ALL')
    put(src / "CMakeLists.txt", top)
    # Upstream's CUDD ZDD branch applies its compiler flags to an Adiar target.
    cmake = (UPSTREAM / "src/CMakeLists.txt").read_text().replace(
        "set_target_properties(adiar_${NAME}_zdd PROPERTIES C_STANDARD 11",
        "set_target_properties(cudd_${NAME}_zdd PROPERTIES C_STANDARD 11",
    )
    if java_enabled:
        cmake += "\nfind_package(JNI REQUIRED COMPONENTS JVM)\n"
        for name, workload in WORKLOADS.items():
            if workload == "knights-tour":
                continue
            put(src / "src" / f"java_{workload}.cpp",
                f'#include "{NATIVE / "java_adapter.h"}"\n#include "{workload}.cpp"\n'
                f'int main(int argc, char** argv) {{ return run_{java_entry(workload)}<java_benchmark_adapter>(argc, argv); }}\n')
            cmake += f"\nadd_executable(java_{workload} java_{workload}.cpp)\n"
            extra = {"mcnet": " Boost::boost pugixml", "picotrav": " libblifparse"}.get(workload, "")
            cmake += f"target_link_libraries(java_{workload} PRIVATE common JNI::JVM{extra})\n"
    if "knights-tour" in workloads:
        historical = old_source("knights_tour.cpp").split("enum iter_opt", 1)[0]
        historical = historical.replace('#include "common.cpp"\n#include "expected.h"',
                                        '#include "common/adapter.h"\nint knight_rows = 4;\nint knight_cols = 3;')
        historical = historical.replace("return N / 2;", "return knight_cols;")
        historical = historical.replace("return N - cols();", "return knight_rows;")
        kernels = old_source("knights_tour_zdd.cpp").split("\n", 1)[1]
        put(src / "src" / "knight_kernels.h", historical + "\n" + kernels)
        configurations = (
            ("buddy", "bdd", "BUDDY", "buddy"), ("adiar", "bdd", "ADIAR", "adiar"),
            ("adiar", "zdd", "ADIAR", "adiar"), ("cudd", "bcdd", "CUDD", "cudd"),
            ("cudd", "zdd", "CUDD", "cudd"), ("sylvan", "bcdd", "SYLVAN", "sylvan::sylvan"),
            ("oxidd", "bdd", "OXIDD", "oxidd"), ("oxidd", "bcdd", "OXIDD", "oxidd"),
            ("oxidd", "zdd", "OXIDD", "oxidd"), ("libbdd", "bdd", "LIBBDD", "lib-bdd"),
            ("cal", "bcdd", "CAL", "cal"),
        )
        for lib, kind, flag, link in configurations:
            name = f"{lib}_knights-tour_{kind}"
            put(src / "src" / f"{name}.cpp",
                f'#include "{lib}/adapter.h"\n#include "knight_kernels.h"\n#include "{NATIVE / "knights.h"}"\n'
                f'int main(int argc, char** argv) {{ return run_knights<{lib}_{kind}_adapter>(argc, argv); }}\n')
            cmake += (f"\nif ({flag})\nadd_executable({name} {name}.cpp)\n"
                      f"target_compile_features({name} PRIVATE cxx_std_20)\n"
                      f"target_link_libraries({name} PRIVATE common {link})\nendif()\n")
        if java_enabled:
            put(src / "src/java_knights-tour.cpp",
                f'#include "{NATIVE / "java_adapter.h"}"\n#include "knight_kernels.h"\n#include "{NATIVE / "knights.h"}"\n'
                'int main(int argc, char** argv) { return run_knights<java_benchmark_adapter>(argc, argv); }\n')
            cmake += ("\nadd_executable(java_knights-tour java_knights-tour.cpp)\n"
                      "target_link_libraries(java_knights-tour PRIVATE common JNI::JVM)\n")
    put(src / "src/CMakeLists.txt", cmake)
    return src


def java_entry(workload):
    return {"tic-tac-toe": "tictactoe", "game-of-life": "gameoflife"}.get(workload, workload)


def binary_name(benchmark, target):
    label = WORKLOADS[benchmark]
    if target in JAVA_TARGETS:
        return f"java_{label}"
    lib, kind = NATIVE_TARGETS[target]
    if kind == "zdd" and benchmark in {"mcnet", "relprod", "qbf"}:
        return None
    if kind == "zdd" and benchmark == "game-of-life" and lib != "adiar":
        return None
    return f"{lib}_{label}_{kind}"


def build_native(workloads, targets, jobs, configure=True):
    java = any(name in JAVA_TARGETS for name in targets)
    libs = {NATIVE_TARGETS[name][0].upper() for name in targets if name in NATIVE_TARGETS}
    flag_names = sorted({lib.upper() for lib, _ in NATIVE_TARGETS.values()})
    key = "-".join(sorted(libs) + (["java"] if java else []))
    output = BUILD / ("native-" + key.lower())
    if not configure:
        return output / "src"
    names = sorted({binary_name(b, t) for b in workloads for t in targets} - {None})
    if not names:
        return output / "src"
    src = overlay(workloads, java)
    env = os.environ.copy()
    javac = shutil.which("javac")
    if java and javac:
        env["JAVA_HOME"] = str(Path(javac).resolve().parents[1])
    run(["cmake", "-S", src, "-B", output, "-G", "Ninja", "-DCMAKE_BUILD_TYPE=Release",
         "-DBDD_BENCHMARK_STATS=OFF", "-DBDD_BENCHMARK_INCL_INIT=OFF",
         *[f"-D{flag}={'ON' if flag in libs else 'OFF'}" for flag in flag_names]], env=env)
    run(["cmake", "--build", output, "-j", jobs, "--target", *names], env=env)
    return output / "src"


def build_java(target):
    name = JAVA_TARGETS[target]
    runtime_environment = {"NDD_BENCH_BACKEND": name}
    output = BUILD / "java" / target
    output.mkdir(parents=True, exist_ok=True)
    dependencies = []
    sources = []
    if target in {"NDD", "NDD-Origin"}:
        checkout = QUEENS / ("NDD-SoA" if target == "NDD" else "NDD")
        jdd = checkout / "lib/jdd-111.jar"
        deps = BUILD / "java" / "deps"
        deps.mkdir(parents=True, exist_ok=True)
        for group, artifact, version, classifier in (
            ("org/openjfx", "javafx-base", "17.0.12", "-linux"),
            ("javax/validation", "validation-api", "2.0.1.Final", ""),
        ):
            jar_name = f"{artifact}-{version}{classifier}.jar"
            jar = deps / jar_name
            if not jar.exists():
                url = f"https://repo.maven.apache.org/maven2/{group}/{artifact}/{version}/{jar_name}"
                tmp = jar.with_suffix(".tmp")
                run(["curl", "-fLsS", "--retry", "2", "-o", tmp, url])
                tmp.replace(jar)
            dependencies.append(jar)
        dependencies.append(jdd)
        sources.extend(path for path in (checkout / "src/main/java/org/ants/jndd").rglob("*.java")
                       if not path.name.startswith("Atomized"))
    elif target == "JDD":
        sources.extend((QUEENS / "jdd/src/jdd").rglob("*.java"))
    elif target in {"JavaBDD", "JavaBDD-C"}:
        checkout = QUEENS / "JavaBDD"
        dependencies.append(checkout / "jdd.jar")
        sources.extend((checkout / "net/sf/javabdd").glob("*.java"))
        if target == "JavaBDD-C":
            runtime_environment["NDD_BENCH_JAVABDD"] = "buddy"
    elif target == "JSylvan":
        checkout = QUEENS / "jsylvan"
        src = checkout / "src/main/java/jsylvan"
        sources.extend(src / f"{name}.java" for name in ("JSylvan", "NativeUtils"))
        native = build_jsylvan(checkout)
        resource = output / "linux-x64" / native.name
        resource.parent.mkdir(exist_ok=True)
        shutil.copy2(native, resource)
    if target in DOTNET_TARGETS:
        runtime_environment.update(build_dotnet(target))
    sources += [JAVA / f"{n}.java" for n in ("JavaBackend", "Bridge", name)]
    digest = hashlib.sha256()
    for path in sorted(sources + dependencies):
        digest.update(str(path).encode())
        digest.update(path.read_bytes())
    stamp = output / ".inputs"
    if not stamp.exists() or stamp.read_text() != digest.hexdigest():
        classpath = os.pathsep.join(map(str, dependencies))
        run(["javac", "--release", "8", "-cp", classpath, "-h", output, "-d", output, *sources])
        put(stamp, digest.hexdigest())
    if target == "JavaBDD-C":
        javac = Path(shutil.which("javac")).resolve()
        native_output = BUILD / "javabdd-build"
        (native_output / "headers").mkdir(parents=True, exist_ok=True)
        for header in output.glob("*.h"):
            shutil.copy2(header, native_output / "headers" / header.name)
        native_source = BUILD / "javabdd-source"
        native_source.mkdir(exist_ok=True)
        for item in ("buddy", "buddy_jni.c"):
            if not (native_source / item).exists():
                (native_source / item).symlink_to(checkout / item)
        config = (checkout / "CMakeLists.txt").read_text().replace(
            "find_package(JNI REQUIRED)", "find_package(JNI REQUIRED COMPONENTS JVM)")
        put(native_source / "CMakeLists.txt", config)
        run(["cmake", "-S", native_source, "-B", native_output, "-G", "Ninja",
             "-DCMAKE_BUILD_TYPE=Release", f"-DJAVA_HOME={javac.parents[1]}"])
        run(["cmake", "--build", native_output, "-j", "2"])
        runtime_environment["NDD_BENCH_JAVA_LIB"] = str(native_output / "native")
    runtime_environment["NDD_BENCH_CLASSPATH"] = os.pathsep.join(map(str, [output, *dependencies]))
    return runtime_environment


def build_dotnet(target):
    checkout = ROOT / "backends/dotnet"
    dotnet = shutil.which("dotnet") or BUILD / "dotnet/dotnet"
    dotnet = Path(dotnet).resolve()
    if not dotnet.is_file():
        raise RuntimeError("Install the .NET 8 SDK or set PATH to its dotnet executable")
    root = dotnet.parent
    output = BUILD / "dotnet-bridge"
    output.mkdir(parents=True, exist_ok=True)
    environment = {**os.environ, "DOTNET_ROOT": str(root), "DOTNET_CLI_TELEMETRY_OPTOUT": "1"}
    run([dotnet, "build", checkout / "DdBridge.csproj", "-c", "Release", "-o", output,
         f"-p:BaseIntermediateOutputPath={output / 'obj'}/"], env=environment)
    hostfxr = max((root / "host/fxr").glob("*/libhostfxr.so"), key=lambda p: tuple(map(int, p.parent.name.split("."))))
    headers = next((root / "packs/Microsoft.NETCore.App.Host.linux-x64").glob("*/runtimes/linux-x64/native"))
    java_home = Path(shutil.which("javac")).resolve().parents[1]
    shim = output / "libndd_dotnet_shim.so"
    run(["cc", "-shared", "-fPIC", "-O2", "-I", headers, "-I", java_home / "include", "-I",
         java_home / "include/linux", "-o", shim, checkout / "host.c", "-ldl"])
    return {
        "DOTNET_ROOT": str(root),
        "NDD_BENCH_DOTNET_SHIM": str(shim),
        "NDD_BENCH_HOSTFXR": str(hostfxr),
        "NDD_BENCH_DOTNET_CONFIG": str(output / "DdBridge.runtimeconfig.json"),
        "NDD_BENCH_DOTNET_ASSEMBLY": str(output / "DdBridge.dll"),
        "NDD_BENCH_CBDD": "1" if target == "DD-CBDD" else "0",
    }


def build_jsylvan(checkout):
    output = BUILD / "jsylvan-native"
    output.mkdir(exist_ok=True)
    sylvan = output / "sylvan"
    if not (sylvan / ".git").exists():
        run(["git", "clone", "--depth", "1", "--branch", "v1.4.1",
             "https://github.com/trolando/sylvan.git", sylvan])
    build = output / "sylvan-build"
    run(["cmake", "-S", sylvan, "-B", build, "-G", "Ninja", "-DCMAKE_BUILD_TYPE=Release",
         "-DBUILD_SHARED_LIBS=OFF", "-DSYLVAN_STATS=ON", "-DCMAKE_POSITION_INDEPENDENT_CODE=ON",
         "-DCMAKE_C_FLAGS=-Wno-error=array-parameter"])
    run(["cmake", "--build", build, "-j", "2", "--target", "sylvan"])
    source = output / "jni-source"
    source.mkdir(exist_ok=True)
    jni = checkout / "src/main/c/sylvan-java"
    if not (source / "src").exists():
        (source / "src").symlink_to(jni / "src", target_is_directory=True)
    config = (jni / "CMakeLists.txt").read_text().replace(
        "find_package(JNI REQUIRED)", "find_package(JNI REQUIRED COMPONENTS JVM)")
    put(source / "CMakeLists.txt", config)
    binary = output / "jni-build"
    java_home = Path(shutil.which("javac")).resolve().parents[1]
    run(["cmake", "-S", source, "-B", binary, "-G", "Ninja", "-DCMAKE_BUILD_TYPE=Release",
         "-DBUILD_SHARED_LIBS=ON", "-DUSE_NATIVE_JNI=ON", f"-DSYLVAN_SRC_ROOT={sylvan}",
         f"-DSYLVAN_BUILD_ROOT={build}", f"-DJAVA_HOME={java_home}"])
    run(["cmake", "--build", binary, "-j", "2", "--target", "sylvan-java"])
    return binary / "lib/libsylvan-java.so"
