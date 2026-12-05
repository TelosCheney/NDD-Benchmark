"""Stage the pinned WarpDD four-bit arena with optional chunked queues and GC."""
from pathlib import Path
import shutil

HERE = Path(__file__).resolve().parent


def replace(source, before, after):
    if source.count(before) != 1:
        raise ValueError(f"WarpDD anchor changed: {before}")
    return source.replace(before, after)


def stage(source, dest):
    dest.mkdir(parents=True, exist_ok=True)
    for path in source.iterdir():
        if path.suffix in (".cpp", ".h", ".cuh", ".cu"):
            shutil.copyfile(path, dest / path.name)
    staged = dest / "and_wide.cu"
    wide = staged.read_text()
    binary = (source / "and.cu").read_text()
    queues = binary[binary.index("__device__ Id& queue_item"):binary.index("__device__ void", binary.index("__device__ bool enqueue"))]
    queues = queues[:queues.index("\n}", queues.index("__device__ bool enqueue")) + 3]
    wide = wide.replace("queue(s,f)[index]", "queue_item(s,f,index)").replace(
        "queue(s,f)[Id(old)]", "queue_item(s,f,Id(old))")
    wide = replace(wide, "            queue(s,f)[at]=slot;", "            if (!enqueue(s,f,at,slot)) return 0;")
    wide = replace(wide, '#include "label_pool.cuh"',
                   '#define COMPACT_BINARY_NODES 1\n' + queues + '\n#include "label_pool.cuh"')
    wide = replace(wide, 'extern "C" __global__ void packed_rebuild(State* s)\n{',
                   'extern "C" __global__ void packed_rebuild(State* s)\n{\n    if (s->error) return;')
    wide += "\n" + (HERE / "wide_gc.cuh").read_text()
    staged.write_text(wide)

    host = dest / "bench.cpp"
    code = host.read_text()
    code = replace(code, "    Id chain_size=0, group_width=0, capture_step=0, capture_field=0;",
                   "    Id chain_size=0, group_width=0, capture_step=0, capture_field=0;\n"
                   "    Id edge_capacity=0, scratch_capacity=0;")
    anchor = "            planned+=size_t(host_wide.edge_capacity)"
    code = replace(code, anchor,
                   "            if (options.edge_capacity) host_wide.edge_capacity=options.edge_capacity;\n"
                   "            if (options.scratch_capacity) host_wide.scratch_capacity=options.scratch_capacity;\n"
                   + anchor)
    anchor = "            launch(collect,1,1,args);"
    code = replace(code, anchor, anchor + """
            if (wide_mode) {
                void* state_only[]{&state};
                launch(function("packed_rebuild"), blocks, options.threads, state_only);
            }""")
    host.write_text(code)

    counts = dest / "model_count.h"
    code = counts.read_text().replace("256-bit", "512-bit").replace("2^256", "2^512")
    code = replace(code, "    unsigned long long words[4]{};",
                   "    static constexpr unsigned limbs=8;\n    unsigned long long words[limbs]{};")
    code = code.replace("i<4;", "i<limbs;").replace("i+whole<4", "i+whole<limbs").replace(
        "i+whole+1<4", "i+whole+1<limbs")
    code = replace(code, "unsigned i=4;i--;", "unsigned i=ModelCount::limbs;i--;")
    code = replace(code, "count.words[0]||count.words[1]||count.words[2]||count.words[3]",
                   "std::any_of(count.words, count.words+ModelCount::limbs, [](auto limb){return limb!=0;})")
    counts.write_text(code)
