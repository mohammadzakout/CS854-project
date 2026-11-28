#!/usr/bin/env python3
"""Run the five configurations on the four workloads, plus the beta and T sweeps.

Outputs: results/runs.csv (main grid), results/sweeps.csv (sensitivity), results/params.json (what was used).
Run from anywhere:  python sim/run_all.py
"""

import csv
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
RES = os.path.join(HERE, "..", "results")

from sim import Sim, Cost, PAGE                      # noqa: E402
from workloads import WORKLOADS, LONG                # noqa: E402
from metrics import summarize, print_summary        # noqa: E402

MODES = ["flat", "b2", "b2_preempt", "b2_mem", "b2_mem_preempt"]
POOL_PAGES = 640           # 10K tokens of KV = 1.25 GB for llama3.1:8b: one long request plus five short ones fill it
HORIZON = 1800.0           # simulated seconds per run: long enough for each long client to get 10+ requests
PCIE_GBPS = 25.0           # swap bandwidth assumed for a server GPU


def default_beta(cost):
    """GPU seconds that one held page costs the other clients per second it is held.

    From the fitted decode line: each held token slows every decode step by e ms, a step takes about
    d ms, so one page slows the rest of the batch by (e * PAGE) / d of its time.
    """
    return cost.e * PAGE / cost.d


def measured_beta(cost):
    """Same quantity from Measurement 2, if it was run: the short client's decode slowdown next to a long
    request, divided by the pages the long request held."""
    path = os.path.join(RES, "interference.csv")
    if not os.path.exists(path):
        return None
    import statistics
    rows = list(csv.DictReader(open(path)))
    a = [float(r["decode_ms_per_tok"]) for r in rows if r["run"] == "A_alone"]
    b = [float(r["decode_ms_per_tok"]) for r in rows if r["run"] == "B_with_long"]
    if not a or not b:
        return None
    # medians: the steady-state slowdown while the long request is decoding next to the short one.
    # The mean is dominated by short requests that stalled behind the long request's 21 s prefill,
    # which is a compute stall, not the cost of holding memory.
    slowdown = (statistics.median(b) - statistics.median(a)) / statistics.median(a)
    long_pages = (LONG[0] + LONG[1] // 2) / PAGE
    return max(slowdown, 0.0) / long_pages


def run(mode, workload, cost, beta, T, M, charge="preempted", preempt_kind="swap", label=None):
    clients = WORKLOADS[workload](HORIZON)
    sim = Sim(clients, mode, cost, pool_pages=POOL_PAGES, beta=beta, T=T, M=M,
              charge=charge, preempt_kind=preempt_kind, horizon_s=HORIZON).run()
    row = summarize(sim, label or workload)
    row.update(workload=workload, beta=beta, T=T, M=M, charge=charge, preempt_kind=preempt_kind)
    return row, sim


def write_csv(path, rows):
    keys = list(rows[0].keys())
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {os.path.relpath(path)} ({len(rows)} rows)")


def main():
    global POOL_PAGES
    cost = Cost(bandwidth_gbps=PCIE_GBPS)
    beta_fit = default_beta(cost)
    beta_meas = measured_beta(cost)
    beta = beta_meas if beta_meas is not None else beta_fit
    T = cost.prefill_s(LONG[0])              # the gap is already worth one whole long prefill
    M = POOL_PAGES // 10
    print(f"beta from fit {beta_fit:.5f}; from Measurement 2 {beta_meas if beta_meas is None else round(beta_meas, 5)}; using {beta:.5f}")
    print(f"T = {T:.1f} GPU-seconds, M = {M} pages, pool = {POOL_PAGES} pages, swap at {PCIE_GBPS} GB/s")
    json.dump({"beta": beta, "beta_fit": beta_fit, "beta_measured": beta_meas, "T": T, "M": M,
               "pool_pages": POOL_PAGES, "horizon_s": HORIZON, "pcie_gbps": PCIE_GBPS,
               "modes": MODES, "workloads": list(WORKLOADS)}, open(os.path.join(RES, "params.json"), "w"), indent=2)

    # main grid
    rows = []
    for workload in WORKLOADS:
        for mode in MODES:
            row, _ = run(mode, workload, cost, beta, T, M)
            rows.append(row)
    print_summary(rows)
    write_csv(os.path.join(RES, "runs.csv"), rows)

    # sweeps on the mixed workload. The 1/8 point is beta_fit, the slowdown the simulator's own decode model
    # imposes (e * PAGE / d), so the sweep shows what the measured price does relative to the modelled cost.
    sweeps = []
    for k in (0.0, 0.125, 0.25, 0.5, 1.0, 2.0, 4.0):
        for mode, name in (("b2_mem", "beta"), ("b2_mem_preempt", "beta_preempt")):
            row, _ = run(mode, "mixed", cost, beta * k, T, M, label=f"beta x{k} {mode}")
            row["sweep"] = name; row["x"] = k
            sweeps.append(row)
    for kind in ("swap", "recompute"):
        for k in (0.25, 0.5, 1.0, 2.0, 4.0, 8.0):
            row, _ = run("b2_mem_preempt", "mixed", cost, beta, T * k, M, preempt_kind=kind, label=f"T x{k} {kind}")
            row["sweep"] = f"T_{kind}"; row["x"] = k
            sweeps.append(row)
    for charge in ("preempted", "admitted", "none"):
        row, _ = run("b2_mem_preempt", "mixed", cost, beta, T, M, charge=charge, label=f"charge {charge}")
        row["sweep"] = "charge"; row["x"] = charge
        sweeps.append(row)
    # how much memory pressure there is depends on the pool: sweep it for three modes
    saved = POOL_PAGES
    for pool in (560, 640, 768, 1024, 1536):
        POOL_PAGES = pool
        for mode in ("b2", "b2_mem", "b2_preempt"):
            row, _ = run(mode, "mixed", cost, beta, T, pool // 10, label=f"pool {pool} {mode}")
            row["sweep"] = f"pool_{mode}"; row["x"] = pool
            sweeps.append(row)
    POOL_PAGES = saved
    # batching model: the five configurations again with every sequence paying the full fixed decode cost.
    # Finding 1's sign depends on this; findings 2 and 3 do not.
    additive = Cost(bandwidth_gbps=PCIE_GBPS, shared=False)
    for mode in MODES:
        row, _ = run(mode, "mixed", additive, beta, T, M, label=f"additive {mode}")
        row["sweep"] = "batching"; row["x"] = "additive"
        sweeps.append(row)
    write_csv(os.path.join(RES, "sweeps.csv"), sweeps)


if __name__ == "__main__":
    main()
