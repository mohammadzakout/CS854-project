#!/usr/bin/env python3
"""Measurement 3 (modeled): how fast can a KV cache be copied?

Ollama cannot swap a request's KV cache out and back in, so the simulator computes swap time as
    swap_s = kv_bytes / bandwidth
This script measures the bandwidth of a plain one-way host-memory copy (numpy copyto of a 1 GB uint8
buffer) on this machine (unified memory on Apple silicon). It is not a measured GPU swap: nothing here
touches a GPU or the KV cache, and a swap needs the copy out and back, so it moves the bytes twice. The
script also records the PCIe figure a server GPU would see (an assumption, not measured), so the report can
show both. Output: results/bandwidth.json
"""

import json
import os
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "results", "bandwidth.json")
SIZE = 2 ** 30          # 1 GB, about the KV cache of an 8K-token request on llama3.1:8b
PCIE_GBPS = 25.0        # PCIe 4.0 x16 in practice, host <-> device, one direction
NOTE = ("unified_memory_gbps is a one-way host-memory numpy copy (copyto of a 1 GB buffer), not a measured GPU "
        "swap; a swap needs out and back. pcie_gbps_assumed is an assumption, not a measurement.")


def main():
    src = np.ones(SIZE, dtype=np.uint8)
    dst = np.empty_like(src)
    np.copyto(dst, src)                      # warm-up
    times = []
    for _ in range(5):
        t0 = time.perf_counter()
        np.copyto(dst, src)
        times.append(time.perf_counter() - t0)
    best = min(times)
    gbps = SIZE / best / 1e9
    out = {"copy_bytes": SIZE, "best_copy_s": best, "unified_memory_gbps": gbps, "pcie_gbps_assumed": PCIE_GBPS,
           "note": NOTE}
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    json.dump(out, open(OUT, "w"), indent=2)
    print(f"1 GB copy: {best*1000:.0f} ms  ->  {gbps:.1f} GB/s on this machine; PCIe assumption {PCIE_GBPS} GB/s")
    print(f"wrote {os.path.relpath(OUT)}")


if __name__ == "__main__":
    main()
