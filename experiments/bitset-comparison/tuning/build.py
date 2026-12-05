"""Build the optional four-bit WarpDD arena in a separate directory."""
from argparse import ArgumentParser
from pathlib import Path
import os
import subprocess
import sys

from overlay import replace, stage

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE.parent))
from build import cached

parser = ArgumentParser(description=__doc__)
parser.add_argument("--out", type=Path, default=ROOT / ".build/bitset-comparison/tuned")
parser.add_argument("--device-include", type=Path, required=True)
args = parser.parse_args()
args.out.mkdir(parents=True, exist_ok=True)
source = args.out / "source"
stage(ROOT / "libraries/warpdd/ndd-gpu/resident/multiblock", source)
cuda_cache = ROOT / ".build/ndd-gpu/engine/CMakeCache.txt"
cuda_header = cached(cuda_cache, "NDD_CUDA_INCLUDE:")
rtc_header = Path(cached(cuda_cache, "NDD_NVRTC_INCLUDE:"))
rtc_lib = rtc_header.parent / "lib"
binary = args.out / "gpu_run"
runner = args.out / "gpu_run.cpp"
arguments = '''    if (argc<15)
        throw std::runtime_error("tuned GPU runner requires EDGE SCRATCH CHUNKS GC_INTERVAL GC_TRIGGER");
    options.edge_capacity=std::stoul(argv[10]);
    options.scratch_capacity=std::stoul(argv[11]);
    options.compact_queues=std::stoul(argv[12]);
    options.gc_interval=std::stoul(argv[13]);
    options.gc_trigger=std::stoul(argv[14]);
    options.recycle_cache=true;
    if (argc>15) options.step_log=argv[15];
    if (argc>16 && argv[16][0]) {
        options.diagnostic=argv[16];
        options.all_grid=false;
        options.compact_queues=false;
    }
    if (argc>17) options.gc_log=argv[17];'''
code = (HERE.parent / "gpu_run.cpp").read_text()
code = replace(code, "    p.count_large=p.count_on_demand=true;",
               "    p.count_large=p.count_on_demand=steps==1 || count_bits!=4*fields || count_bits>64;")
code = replace(code, '    std::cout << "RESULT " << count_decimal(run.exact)',
               '    auto count=p.count_large?count_decimal(run.exact):std::to_string(run.report.solutions);\n'
               '    std::cout << "RESULT " << count')
code = replace(code, "<< ' ' << run.report.peak_queue << ' ' << run.report.peak_pending << '\\n';",
               "<< ' ' << run.report.peak_queue << ' ' << run.report.peak_pending\n"
               "              << ' ' << run.gc_ms << ' ' << run.recovered_nodes << '\\n';")
runner.write_text(replace(code, "    if (argc>10) options.step_log=argv[10];", arguments))
subprocess.run(["g++", "-O3", "-std=c++17", "-I" + str(source),
                "-I" + cuda_header, "-I" + str(rtc_header), runner, "-L/usr/lib/wsl/lib",
                "-lcuda", rtc_lib / "libnvrtc.so.12", "-Wl,-rpath," + str(rtc_lib), "-o", binary], check=True)
env = {**os.environ, "NDD_CUDA_DEVICE_INCLUDE": str(args.device_include)}
subprocess.run([binary, "compile", source, args.out / "packed16.cubin", "16", "packed"], env=env, check=True)
