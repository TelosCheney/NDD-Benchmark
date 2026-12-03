"""Build pinned workload sources and compare backends in isolated build directories."""
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / ".build"
BENCHMARKS = ROOT / "benchmarks"
DATA = ROOT / "data/local"
LIBRARIES = ROOT / "libraries"
QUEENS = BENCHMARKS / "nqueens"
JAVA = ROOT / "backends" / "java"
NATIVE_BUILD = ROOT / "suite/native"

NATIVE_TARGETS = {
    "BuDDy": ("buddy", "bdd"),
    "CUDD": ("cudd", "bcdd"),
    "Sylvan": ("sylvan", "bcdd"),
    "OxiDD-BDD": ("oxidd", "bdd"),
    "Adiar-BDD": ("adiar", "bdd"),
}
JAVA_TARGETS = {
    "NDD": "SoABackend",
    "NDD-Parallel": "ParallelNddBackend",
    "NDD-Origin": "OriginBackend",
    "JDD": "JddBackend",
    "JavaBDD": "JavaBddBackend",
    "JavaBDD-C": "JavaBddBackend",
    "JSylvan": "JSylvanBackend",
    "DD-BDD": "DotnetBackend",
}
WORKLOADS = {
    "nqueens": "queens", "tic-tac-toe": "tic-tac-toe", "game-of-life": "game-of-life",
    "hamiltonian-cycle": "hamiltonian", "knights-tour": "knights-tour", "cnf": "cnf",
    "picotrav": "picotrav", "qbf": "qbf", "apply": "apply", "relprod": "relprod", "mcnet": "mcnet",
}


def run(cmd, **kwargs):
    subprocess.run([str(x) for x in cmd], check=True, **kwargs)


def put(path, contents):
    contents = contents.encode() if isinstance(contents, str) else contents
    if not path.is_symlink() and path.exists() and path.read_bytes() == contents:
        return
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_bytes(contents)
    temporary.replace(path)


def binary_name(benchmark, target):
    label = WORKLOADS[benchmark]
    if target in JAVA_TARGETS:
        return f"java_{label}"
    lib, kind = NATIVE_TARGETS[target]
    return f"{lib}_{label}_{kind}"


def oxidd_statistics_source():
    source = LIBRARIES / "oxidd"
    revision = subprocess.check_output(["git", "-C", source, "rev-parse", "HEAD"], text=True).strip()
    checkout = BUILD / f"oxidd-node-stats-{revision[:12]}"
    if not checkout.exists():
        with TemporaryDirectory(dir=BUILD) as temporary:
            archive = Path(temporary) / "source.tar"
            tree = Path(temporary) / "source"
            tree.mkdir()
            run(["git", "-C", source, "archive", "--output", archive, "HEAD"])
            run(["tar", "-xf", archive, "-C", tree])
            tree.rename(checkout)
    manager = Path("crates/oxidd-manager-index/src/manager.rs")
    patch = ROOT / "backends/native/oxidd/node-statistics.patch"
    patched = subprocess.check_output(["patch", "--silent", "--output=-", source / manager, patch])
    put(checkout / manager, patched)
    return checkout


def build_native(workloads, targets, jobs, configure=True, *, node_statistics=False):
    workloads = sorted(set(workloads))
    java = any(name in JAVA_TARGETS for name in targets)
    libs = {NATIVE_TARGETS[name][0].upper() for name in targets if name in NATIVE_TARGETS}
    flag_names = sorted({name.upper() for name, _ in NATIVE_TARGETS.values()})
    key = "-".join(sorted(libs) + (["java"] if java else []))
    output = BUILD / ("native-benchmarks-" + key.lower() + ("-node-stats" if node_statistics else ""))
    if not configure:
        return output / "src"
    names = sorted({binary_name(b, t) for b in workloads for t in targets})
    if not names:
        return output / "src"
    env = os.environ.copy()
    javac = shutil.which("javac")
    if java and javac:
        env["JAVA_HOME"] = str(Path(javac).resolve().parents[1])
    stats_options = ["-DNDD_NODE_STATS=ON"] if node_statistics else []
    if node_statistics and "OXIDD" in libs:
        stats_options.append(f"-DNDD_OXIDD_SOURCE={oxidd_statistics_source()}")
    generator = os.environ.get("CMAKE_GENERATOR", "Ninja")
    run(["cmake", "-S", NATIVE_BUILD, "-B", output, "-G", generator, "-DCMAKE_BUILD_TYPE=Release",
         "-DNDD_WORKLOADS=" + ";".join(workloads), f"-DNDD_JAVA={'ON' if java else 'OFF'}",
         *stats_options,
         *[f"-D{flag}={'ON' if flag in libs else 'OFF'}" for flag in flag_names]], env=env)
    run(["cmake", "--build", output, "-j", jobs, "--target", *names], env=env)
    return output / "src"


def link_source(path, source):
    if path.is_symlink():
        if path.readlink() == source:
            return
        path.unlink()
    path.symlink_to(source, target_is_directory=source.is_dir())


def build_java(target, *, memoized_origin=False, jobs=6):
    name = JAVA_TARGETS[target]
    runtime_environment = {"NDD_BENCH_BACKEND": name}
    build_name = "NDD-main" if target == "NDD" else target
    if memoized_origin:
        build_name = "NDD-Origin-memoized"
    output = BUILD / "java" / build_name
    output.mkdir(parents=True, exist_ok=True)
    dependencies = []
    sources = []
    release = "11" if target == "NDD" else "8"
    if target in {"NDD", "NDD-Origin"}:
        backend = "ndd" if target == "NDD" else "ndd-origin"
        checkout = LIBRARIES / backend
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
        if target == "NDD":
            sources.extend((checkout / "src/main/java/jdd").rglob("*.java"))
        else:
            dependencies.append(jdd)
        sources.extend(path for path in (checkout / "src/main/java/org/ants/jndd").rglob("*.java")
                       if not path.name.startswith("Atomized"))
        if memoized_origin:
            original = checkout / "src/main/java/org/ants/jndd/diagram/NDD.java"
            patch = BENCHMARKS / "game-of-life/src/ndd-origin-memoized-exists.patch"
            projected_source = output / "source" / original.name
            projected_source.parent.mkdir(exist_ok=True)
            patched = subprocess.run(["patch", "--silent", "--output=-", original, patch],
                                     check=True, stdout=subprocess.PIPE).stdout
            put(projected_source, patched)
            sources[sources.index(original)] = projected_source
        sources.append(QUEENS / "src" / backend / "NDDSolution.java")
    elif target == "NDD-Parallel":
        src = LIBRARIES / "ndd-parallel/src/main/java/org/ants/jndd/parallel"
        runtime_environment.update(build_parallel_ndd(jobs))
        header = BUILD / "ndd-parallel/benchmark-include/pndd.h"
        field_limit = re.search(r"^#define PNDD_MAX_FIELDS (\d+)$", header.read_text(), re.M)[1]
        parallel_source = output / "source/ParallelNDD.java"
        parallel_source.parent.mkdir(exist_ok=True)
        text, replacements = re.subn(r"(?<=MAX_FIELDS = )\d+", field_limit,
                                     (src / "ParallelNDD.java").read_text(), count=1)
        if replacements != 1:
            raise RuntimeError("Cannot reconcile the Java and native parallel field limits")
        put(parallel_source, text)
        sources.extend((src / "NDDNode.java", parallel_source, src / "ParallelNDDConfig.java"))
    elif target == "JDD":
        sources.extend((LIBRARIES / "jdd/src/jdd").rglob("*.java"))
    elif target in {"JavaBDD", "JavaBDD-C"}:
        checkout = LIBRARIES / "javabdd"
        dependencies.append(checkout / "jdd.jar")
        sources.extend((checkout / "net/sf/javabdd").glob("*.java"))
        if target == "JavaBDD":
            sources.append(QUEENS / "src/javabdd/JavaBDDNQueens.java")
        if target == "JavaBDD-C":
            runtime_environment["NDD_BENCH_JAVABDD"] = "buddy"
    elif target == "JSylvan":
        checkout = LIBRARIES / "jsylvan"
        src = checkout / "src/main/java/jsylvan"
        sources.extend(src / f"{name}.java" for name in ("JSylvan", "NativeUtils"))
        sources.append(QUEENS / "src/jsylvan/JSylvanNQueens.java")
        native = build_jsylvan(checkout)
        resource = output / "linux-x64" / native.name
        resource.parent.mkdir(exist_ok=True)
        shutil.copy2(native, resource)
    elif target == "DD-BDD":
        runtime_environment.update(build_dotnet())
    sources += [JAVA / f"{n}.java" for n in ("JavaBackend", "Bridge", name)]
    digest = hashlib.sha256()
    for path in sorted(sources + dependencies):
        digest.update(str(path).encode())
        digest.update(path.read_bytes())
    stamp = output / ".inputs"
    if not stamp.exists() or stamp.read_text() != digest.hexdigest():
        classpath = os.pathsep.join(map(str, dependencies))
        run(["javac", "--release", release, "-cp", classpath, "-h", output, "-d", output, *sources])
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
            link_source(native_source / item, checkout / item)
        config = (checkout / "CMakeLists.txt").read_text().replace(
            "find_package(JNI REQUIRED)", "find_package(JNI REQUIRED COMPONENTS JVM)")
        put(native_source / "CMakeLists.txt", config)
        run(["cmake", "-S", native_source, "-B", native_output, "-G", "Ninja",
             "-DCMAKE_BUILD_TYPE=Release", f"-DJAVA_HOME={javac.parents[1]}"])
        run(["cmake", "--build", native_output, "-j", "2"])
        runtime_environment["NDD_BENCH_JAVA_LIB"] = str(native_output / "native")
    runtime_environment["NDD_BENCH_CLASSPATH"] = os.pathsep.join(map(str, [output, *dependencies]))
    return runtime_environment


def build_parallel_ndd(jobs):
    output = BUILD / "ndd-parallel"
    java_home = Path(shutil.which("javac")).resolve().parents[1]
    generator = os.environ.get("CMAKE_GENERATOR", "Ninja")
    run(["cmake", "-S", ROOT / "backends/native/ndd-parallel", "-B", output, "-G", generator,
         "-DCMAKE_BUILD_TYPE=Release", "-DBUILD_TESTING=OFF", f"-DJAVA_HOME={java_home}"])
    run(["cmake", "--build", output, "-j", jobs, "--target", "pnddjni", "ndd_parallel_queens"])
    return {"NDD_BENCH_JAVA_LIB": str(output / "pndd"),
            "NDD_BENCH_PARALLEL_QUEENS": str(output / "ndd_parallel_queens")}


def build_dotnet():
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
        "NDD_BENCH_CBDD": "0",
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
    link_source(source / "src", jni / "src")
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
