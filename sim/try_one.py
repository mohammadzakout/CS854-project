#!/usr/bin/env python3
"""Run ONE configuration with the knobs you choose and print what happened, in words.

Examples (run from the repo folder):
    python3 sim/try_one.py                                   # B.2 + preempt on the mixed workload, default knobs
    python3 sim/try_one.py --mode flat
    python3 sim/try_one.py --mode b2_mem_preempt --beta 0     # memory term switched off
    python3 sim/try_one.py --mode b2_preempt --T 5            # a small threshold: watch the preemption count
    python3 sim/try_one.py --mode b2_preempt --kind recompute --T 5
    python3 sim/try_one.py --mode b2 --pool 1536              # a pool that holds both long requests
    python3 sim/try_one.py --workload bursty_mixed --gantt    # also draws figures/try_gantt.png
"""

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
RES = os.path.join(HERE, "..", "results")

from sim import Sim, Cost                       # noqa: E402
from workloads import WORKLOADS, LONG           # noqa: E402
from metrics import summarize                   # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--mode", default="b2_preempt", choices=["flat", "b2", "b2_preempt", "b2_mem", "b2_mem_preempt"])
ap.add_argument("--workload", default="mixed", choices=list(WORKLOADS))
ap.add_argument("--pool", type=int, default=640, help="KV pages (16 tokens each)")
ap.add_argument("--T", type=float, default=None, help="preemption threshold in GPU-seconds (default: one long prefill)")
ap.add_argument("--M", type=int, default=64, help="smallest request that can be preempted, in pages")
ap.add_argument("--beta", type=float, default=None, help="memory price, GPU-s per page-second (default: measured)")
ap.add_argument("--kind", default="swap", choices=["swap", "recompute"])
ap.add_argument("--charge", default="preempted", choices=["preempted", "admitted", "none"])
ap.add_argument("--horizon", type=float, default=1800.0, help="simulated seconds (30 minutes by default)")
ap.add_argument("--gantt", action="store_true", help="draw figures/try_gantt.png for the first 45 s")
a = ap.parse_args()

params = json.load(open(os.path.join(RES, "params.json")))
cost = Cost(bandwidth_gbps=params["pcie_gbps"])
T = a.T if a.T is not None else cost.prefill_s(LONG[0])
beta = a.beta if a.beta is not None else params["beta"]

sim = Sim(WORKLOADS[a.workload](a.horizon), a.mode, cost, pool_pages=a.pool, beta=beta, T=T, M=a.M,
          charge=a.charge, preempt_kind=a.kind, horizon_s=a.horizon).run()
r = summarize(sim, a.workload)

print(f"\n{a.mode} on {a.workload}: pool {a.pool} pages, T {T:.1f} GPU-s, M {a.M} pages, beta {beta:.4f}, {a.kind}, "
      f"{a.charge} pays, {a.horizon:.0f} s")
print(f"  iterations run: {sim.iterations}   (prefill time {sim.prefill_time:.0f} s, decode time {sim.decode_time:.0f} s)")
print(f"  short clients: mean TTFT {r['ttft_short_s']:.1f} s, end-to-end {r['e2e_short_s']:.1f} s, {r['finished_short']} requests finished")
print(f"  long clients:  mean TTFT {r['ttft_long_s']:.1f} s ({r['waiting_long']} still waiting for a first token at the end), "
      f"end-to-end {r['e2e_long_s']:.1f} s, suspended {r['suspended_long_s']:.1f} s, {r['finished_long']} requests finished")
print(f"  throughput {r['throughput_tok_s']:.0f} tokens/s")
print(f"  Jain's index: tokens {r['jain_tokens']:.2f}, GPU time {r['jain_gpu']:.2f}, memory-time {r['jain_mem']:.2f}")
print(f"  largest service gap over an interval with both clients backlogged: {r['igap_tokens']:.0f} tokens, {r['igap_gpu']:.1f} GPU-s, {r['igap_mem']:.0f} page-s")
print(f"  preemptions: {r['preemptions']} ({r['preempt_zero_token']} before the victim's first token), costing {r['preempt_time_s']:.2f} s in total")
print("\n  per client:")
for c in sim.clients:
    print(f"    {c.kind:5s} {c.id}: counter {c.counter:8.1f}   finished {len(c.finished):3d}   "
          f"GPU time {c.service['gpu']:6.1f} s   page-seconds {c.service['mem']:8.0f}")

if a.gantt:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    f, ax = plt.subplots(figsize=(12, 4.5))
    for c in sim.clients:
        y = 7 - c.id
        color = "#C0392B" if c.kind == "long" else "#1B5E3B"
        for q in c.finished + c.running:
            if q.t_admit is None or q.t_admit > 45:
                continue
            t1 = q.t_first if q.t_first is not None else 45
            t2 = q.t_finish if q.t_finish is not None else 45
            ax.barh(y, t1 - q.t_admit, left=q.t_admit, height=0.7, color="white", edgecolor=color, hatch="////")
            ax.barh(y, t2 - t1, left=t1, height=0.7, color=color)
    ax.set_yticks(range(8)); ax.set_yticklabels([f"{c.kind} {c.id}" for c in reversed(sim.clients)])
    ax.set_xlim(0, 45); ax.set_xlabel("simulated seconds"); ax.set_title(f"{a.mode}, first 45 s: hatched = prefill, solid = decode")
    out = os.path.join(HERE, "..", "figures", "try_gantt.png")
    f.tight_layout(); f.savefig(out, dpi=150); print(f"\n  drew {os.path.relpath(out)}")
