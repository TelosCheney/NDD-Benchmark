"""Probe eight-bit capacity with a larger edge arena after the paired runs."""
import csv

from compare import CASES, M, OUT, WORK, capacity, classify, cold

with (OUT/"runs.csv").open() as f:
    rows = list(csv.DictReader(f))
with (OUT/"expanded-eight-bit.csv").open("w", newline="") as f:
    fields = ("case", "repeat", "status", "count", "expected", "wall_sec", "apply_ms",
              "allocated_bytes", "edges", "scratch_edges", "detail", "command")
    writer = csv.DictWriter(f,fields)
    writer.writeheader()
    for name, expected in CASES.items():
        wide = [r for r in rows if r["case"]==name and r["width"]=="8"]
        if not wide or not all(r["status"]=="arena_capacity" for r in wide):
            continue
        apply = name.startswith("apply-")
        scale = int(name.split("-")[1]) if apply else 63
        limits = list(capacity(name,8))
        if name.startswith("queens-14"):
            limits[-2:] = [96*M,120*M]
        elif name.startswith("queens-15"):
            limits[-2:] = [100*M,84*M]
        elif apply:
            limits[-2:] = [limits[-2]*5, limits[-1]*5]
        for repeat in (1,2,3):
            stem = OUT/f"{name}-expanded-w8-{repeat}"
            stdout,stderr=stem.with_suffix(".out"),stem.with_suffix(".err")
            command = list(map(str, ["env","BITSET_FIELD_WIDTH=8",WORK/"gpu_run",WORK/"domain256.cubin",
                WORK/(name+"-8.txt"),scale,*limits,1,0,0]))
            code,wall,_,expired = cold(command,stdout,stderr,120 if apply else 1000)
            status,detail=classify(code,expired,stderr.read_text())
            result=next((line.split()[1:] for line in stdout.read_text().splitlines() if line.startswith("RESULT ")), [])
            row=dict(case=name,repeat=repeat,status=status,expected=expected,wall_sec=wall,detail=detail,command=repr(command))
            if result:
                row.update(count=result[0],apply_ms=result[3],allocated_bytes=result[10],edges=result[11],scratch_edges=result[12])
                if int(result[0])!=expected:
                    row.update(status="invalid_result",detail="unexpected model count")
            elif status=="ok":
                row.update(status="error",detail="missing result")
            writer.writerow(row)
            f.flush()
            print("expanded",name,repeat,row["status"],f"{wall:.3f}s",row["detail"],flush=True)
            if row["status"]!="ok":
                break
