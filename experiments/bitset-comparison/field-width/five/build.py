"""Stage the 32-value packed CUDA representation alongside the matching four-bit build."""
import os
from pathlib import Path
import shutil
import subprocess

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
WORK = ROOT / ".build/bitset-comparison/field-width"
OUT = WORK / "five"
SOURCE = OUT / "source"
SOURCE.mkdir(parents=True, exist_ok=True)
for p in (ROOT/".build/bitset-comparison/tuned/source").iterdir():
    if p.is_file():
        shutil.copyfile(p,SOURCE/p.name)

def patch(path,before,after):
    old = path.read_text()
    if old.count(before)!=1:
        raise ValueError(f"Unexpected source for {path.name}: {before}")
    path.write_text(old.replace(before,after))

patch(SOURCE/"layout.h","struct PackedEdge16", """struct PackedMask32 { Id words[1]; };
struct PackedEdge32 { PackedMask32 mask; Id target; };
struct PackedEdge16""")
patch(SOURCE/"and_wide.cu","constexpr Mask All = ~Mask(0);",
      """constexpr Mask All = ~Mask(0);
#elif DOMAIN == 32
using Edge = PackedEdge32;
using EdgeMask = PackedMask32;
constexpr Id Width = 5, MaskWords = 1, All = ~Id(0);""")
patch(SOURCE/"bench.cpp", 'bool packed=domain==256 || mode=="packed";',
      'bool packed=domain==256 || domain==32 || mode=="packed";')
patch(SOURCE/"bench.cpp","    std::vector<PackedEdge16> packed_inputs16;",
      "    std::vector<PackedEdge16> packed_inputs16;\n    std::vector<PackedEdge32> packed_inputs32;\n"
      "    const void* packed_edges(const Program& p) const {\n"
      "        if (p.domain==16) return packed_inputs16.data();\n"
      "        if (p.domain==32) return packed_inputs32.data();\n"
      "        return p.initial_edges.data();\n    }")
patch(SOURCE/"bench.cpp","                packed_inputs16.push_back({{Mask(e.mask.words[0])},e.target});",
      """                packed_inputs16.push_back({{Mask(e.mask.words[0])},e.target});
            if (p.domain==32) for (const auto& e:p.initial_edges)
                packed_inputs32.push_back({{Id(e.mask.words[0])},e.target});""")
patch(SOURCE/"bench.cpp","p.domain==16?static_cast<const void*>(packed_inputs16.data()):p.initial_edges.data()",
      "packed_edges(p)")
host = OUT/"gpu_run.cpp"
host.write_text((WORK/"gpu_run_inline.cpp").read_text())
patch(host,"width!=4 && width!=8","width!=4 && width!=5 && width!=8")
patch(host,"(width==4 ? 1u : 4u)","(width<=5 ? 1u : 4u)")
patch(host,"(width==4 && edge.mask.words[0]>65535)",
      "(width<=5 && edge.mask.words[0]>>(1u<<width))")
patch(host,"p.domain==16 ? static_cast<const void*>(e.packed_inputs16.data()) : p.initial_edges.data()",
      "e.packed_edges(p)")
cache = dict(line.split("=",1) for line in (ROOT/".build/ndd-gpu/engine/CMakeCache.txt").read_text().splitlines()
             if line.startswith(("NDD_CUDA_INCLUDE:", "NDD_NVRTC_INCLUDE:")))
rtc = Path(cache["NDD_NVRTC_INCLUDE:PATH"])
lib = rtc.parent/"lib"
binary = OUT/"gpu_run"
subprocess.run(["g++","-O3","-std=c++17","-I"+str(SOURCE),"-I"+cache["NDD_CUDA_INCLUDE:PATH"],
                "-I"+str(rtc),host,"-L/usr/lib/wsl/lib","-lcuda",lib/"libnvrtc.so.12",
                "-Wl,-rpath,"+str(lib),"-o",binary],check=True)
subprocess.run(["g++","-O3","-std=c++17",HERE/"repack.cpp","-o",OUT/"repack"],check=True)
subprocess.run([binary,"compile",SOURCE,OUT/"domain32.cubin","32"],env=os.environ,check=True)
