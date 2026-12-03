#!/usr/bin/env python3
"""Trace batches at the JNI boundary of the existing one-hot N-Queens driver."""
import argparse
import csv
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[3]
PACKAGE = "org.ants.jndd.parallel"
JAVA = ROOT / "libraries/ndd-parallel/src/main/java/org/ants/jndd/parallel"
BUILD = ROOT / ".build/ndd-gpu"
FIELDS = ("n", "op", "requests", "distinct_left", "distinct_right", "max_nonterminal_left_reuse",
          "max_nonterminal_right_reuse", "requests_with_reused_input", "requests_with_prior_output_input")
HELPER = """
    private final java.util.Set<Long> tracedInputs = new java.util.HashSet<>();
    private final java.util.Set<Long> tracedOutputs = new java.util.HashSet<>();

    private static int peakNonterminal(long[] input) {
        java.util.Map<Long,Integer> counts = new java.util.HashMap<>();
        int peak = 0;
        for (long handle : input) {
            if ((int) handle > 1) peak = Math.max(peak, counts.merge(handle, 1, Integer::sum));
        }
        return peak;
    }

    private void traceBatch(Operation op, long[] left, long[] right, long[] result) {
        int reused = 0, fromOutput = 0;
        for (int i = 0; i < left.length; ++i) {
            if (tracedInputs.contains(left[i]) || tracedInputs.contains(right[i])) ++reused;
            if (tracedOutputs.contains(left[i]) || tracedOutputs.contains(right[i])) ++fromOutput;
        }
        for (long h : left) if ((int) h > 1) tracedInputs.add(h);
        for (long h : right) if ((int) h > 1) tracedInputs.add(h);
        for (long h : result) if ((int) h > 1) tracedOutputs.add(h);
        System.err.printf("NDD_BATCH_TRACE,%s,%d,%d,%d,%d,%d,%d,%d%n",
            op, left.length, java.util.Arrays.stream(left).distinct().count(),
            java.util.Arrays.stream(right).distinct().count(), peakNonterminal(left),
            peakNonterminal(right), reused, fromOutput);
    }
"""


def java_path():
    if os.environ.get("JAVA_HOME"):
        return Path(os.environ["JAVA_HOME"]) / "bin"
    if javac := shutil.which("javac"):
        return Path(javac).resolve().parent
    options = (BUILD / "engine-native/CMakeCache.txt").read_text()
    return Path(re.search(r"^JAVA_HOME:[^=]+=(.+)$", options, re.M)[1]) / "bin"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("sizes", type=int, nargs="*", default=(8, 10, 12))
    args = parser.parse_args()
    scratch = BUILD / "resident/native-batch-trace"
    scratch.mkdir(parents=True, exist_ok=True)
    source = (JAVA / "ParallelNDD.java").read_text()
    method = "    public synchronized NDDNode[] applyBatch("
    call = "        long[] result = batchNative(nativeEngine, operation.ordinal(), left, right);"
    if source.count(method) != 1 or source.count(call) != 1:
        raise RuntimeError("The pinned Java batch entry changed")
    instrumented = scratch / "ParallelNDD.java"
    instrumented.write_text(source.replace(method, HELPER + method)
                            .replace(call, call + "\n        traceBatch(operation, left, right, result);"))
    jdk = java_path()
    subprocess.run([jdk / "javac", "--release", "8", "-d", scratch, instrumented,
                    *(JAVA / f"{name}.java" for name in ("NDDNode", "ParallelNDDConfig", "ParallelNQueens"))],
                   check=True)
    library = Path(os.environ.get("PNDD_NATIVE_LIBDIR", BUILD / "engine-native/pndd")).resolve() / "libpnddjni.so"
    answers = {8: 92, 9: 352, 10: 724, 11: 2680, 12: 14200, 13: 73712}
    with args.output.open("w", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(FIELDS)
        for n in args.sizes:
            result = subprocess.run([jdk / "java", f"-Dpndd.library={library}", "-cp", scratch,
                                     f"{PACKAGE}.ParallelNQueens", str(n), "BDD", "6", "true", "false"],
                                    text=True, capture_output=True, check=True, timeout=120)
            if json.loads(result.stdout)["solutions"] != answers[n]:
                raise RuntimeError(f"wrong number of solutions at N={n}")
            lines = [line.split(",")[1:] for line in result.stderr.splitlines()
                     if line.startswith("NDD_BATCH_TRACE,")]
            if not lines:
                raise RuntimeError("no JNI batches traced")
            writer.writerows((n, *line) for line in lines)


if __name__ == "__main__":
    main()
