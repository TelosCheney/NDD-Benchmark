"""Build the isolated benchmark entry points with the prepared repository toolchain."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import shlex
import subprocess

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DEFAULT_OUT = ROOT / ".build/bitset-comparison/bin"


def cached(path, prefix):
    return next(line.split("=", 1)[1] for line in path.read_text().splitlines() if line.startswith(prefix))


def build(out, prepared, java, cuda_cache):
    out.mkdir(parents=True, exist_ok=True)
    jbuild = prepared / "java"
    classpath = ":".join(map(str, [jbuild / "NDD-main", *sorted((jbuild / "deps").glob("*.jar"))]))
    pndd = prepared / "ndd-parallel"
    flags = (pndd / "pndd/CMakeFiles/pndd.dir/flags.make").read_text().splitlines()
    cflags = [arg for line in flags if line.startswith(("C_FLAGS =", "C_DEFINES =", "C_INCLUDES ="))
              for arg in shlex.split(line.split("=", 1)[1])]
    cuda_header = cached(cuda_cache, "NDD_CUDA_INCLUDE:")
    rtc_header = Path(cached(cuda_cache, "NDD_NVRTC_INCLUDE:"))
    rtc_lib = rtc_header.parent / "lib"
    cuda_src = ROOT / "libraries/warpdd/ndd-gpu/resident/multiblock"
    commands = [
        [java / "bin/javac", "-cp", classpath, "-d", out, HERE / "SerialRun.java"],
        ["gcc", *cflags, "-I" + str(ROOT / "libraries/ndd-parallel/native/src"), HERE / "native_run.c",
         pndd / "pndd/sylvan-build/src/libsylvan.a", pndd / "_deps/lace-build/liblace.a",
         "-lm", "-pthread", "-o", out / "native_run"],
        ["g++", "-O3", "-std=c++17", "-I" + str(cuda_src), "-I" + cuda_header, "-I" + str(rtc_header),
         HERE / "gpu_run.cpp", "-L/usr/lib/wsl/lib", "-lcuda", rtc_lib / "libnvrtc.so.12",
         "-Wl,-rpath," + str(rtc_lib), "-o", out / "gpu_run"],
    ]
    with ThreadPoolExecutor() as pool:
        list(pool.map(lambda command: subprocess.run(command, check=True), commands))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--prepared", type=Path, default=ROOT / ".build/ndd-performance")
    parser.add_argument("--java", type=Path, default=Path.home() /
                        ".cache/ndd-bench-tools/sysroot/usr/lib/jvm/java-17-openjdk-amd64")
    parser.add_argument("--cuda-cache", type=Path, default=ROOT / ".build/ndd-gpu/engine/CMakeCache.txt")
    args = parser.parse_args()
    build(args.out, args.prepared, args.java, args.cuda_cache)
