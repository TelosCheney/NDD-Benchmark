"""Build a shared GPU benchmark host for four- and eight-bit fields."""
import os
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
BASE = ROOT / ".build/bitset-comparison/tuned"
OUT = ROOT / ".build/bitset-comparison/field-width"
OUT.mkdir(parents=True, exist_ok=True)
cache = dict(line.split("=", 1) for line in
             (ROOT / ".build/ndd-gpu/engine/CMakeCache.txt").read_text().splitlines()
             if line.startswith(("NDD_CUDA_INCLUDE:", "NDD_NVRTC_INCLUDE:")))
cuda = cache["NDD_CUDA_INCLUDE:PATH"]
rtc = Path(cache["NDD_NVRTC_INCLUDE:PATH"])
lib = rtc.parent / "lib"
host = (BASE / "gpu_run.cpp").read_text()
host = host.replace("    Id fields, count_bits, nodes, inputs, steps;",
                    """    const Id width=std::getenv("BITSET_FIELD_WIDTH") ? std::stoul(std::getenv("BITSET_FIELD_WIDTH")) : 4;
    if (width!=4 && width!=8) throw std::runtime_error("unsupported field width");
    Id fields, count_bits, nodes, inputs, steps;""")
host = host.replace("4*fields", "width*fields").replace("fields,16,", "fields,1u<<width,")
host = host.replace("degree>16", "degree>p.domain").replace("bit<4", "bit<width")
start = host.index("            Id child, mask;")
end = host.index("\n        }", start)
host = host[:start] + """            Id child;
            WideEdge edge{};
            if (!(in>>child) || child>=i || p.initial_nodes[child].field<=field)
                throw std::runtime_error("invalid operand target");
            unsigned card=0;
            for (Id word=0; word<(width==4 ? 1u : 4u); ++word) {
                if (!(in>>edge.mask.words[word])) throw std::runtime_error("invalid operand mask");
                card+=__builtin_popcountll(edge.mask.words[word]);
            }
            if (!card || (width==4 && edge.mask.words[0]>65535))
                throw std::runtime_error("invalid operand mask");
            edge.target=child;
            p.initial_edges.push_back(edge);
            const auto& target=p.initial_nodes[child];
            Id shift=width*(target.field-field-1);
            if (shift<64) count+=(target.count*card)<<shift;""" + host[end:]
start = host.index("    checked(cuMemcpyHtoD(device(e.host_wide.edges)")
end = host.index("    checked(cuMemcpyHtoD(device(e.host_wide.input_roots)", start)
host = host[:start] + """    const void* edges=p.domain==16 ? static_cast<const void*>(e.packed_inputs16.data()) : p.initial_edges.data();
    checked(cuMemcpyHtoD(device(e.host_wide.edges),edges,p.initial_edges.size()*e.element_sizes[4]));
""" + host[end:]
def compile_host(name, code):
    source = OUT / (name+".cpp")
    source.write_text(code)
    binary = OUT / name
    subprocess.run(["g++", "-O3", "-std=c++17", "-I"+str(BASE/"source"), "-I"+cuda, "-I"+str(rtc),
                    source, "-L/usr/lib/wsl/lib", "-lcuda", lib/"libnvrtc.so.12", "-Wl,-rpath,"+str(lib),
                    "-o", binary], check=True)
    return binary


binary = compile_host("gpu_run", host)
compile_host("gpu_run_inline", host.replace("steps==1 || count_bits!=width*fields || count_bits>64",
                                           "steps==1 || width*fields>64"))
if "NDD_CUDA_DEVICE_INCLUDE" not in os.environ:
    raise RuntimeError("Set NDD_CUDA_DEVICE_INCLUDE to the cooperative CUDA headers")
for width in (4, 8):
    subprocess.run([binary, "compile", BASE/"source", OUT/f"domain{1<<width}.cubin", str(1<<width),
                    *(["packed"] if width==4 else [])], check=True)
