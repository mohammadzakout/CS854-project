#!/usr/bin/env python3
"""Run ONE configuration with the knobs you choose and print what happened, in words.

Examples (run from the repo folder):
    python3 sim/try_one.py                                   # B.2 + preempt on the mixed workload, seed 0
    python3 sim/try_one.py --mode flat
    python3 sim/try_one.py --seed 7                          # another draw of the request lengths
    python3 sim/try_one.py --seed none                       # identical lengths: the lockstep legacy case
    python3 sim/try_one.py --mode b2_mem_preempt --beta 0    # memory term switched off
    python3 sim/try_one.py --mode b2_preempt --T 5           # a small threshold: watch the preemption count
    python3 sim/try_one.py --mode b2_preempt --kind recompute --T 5 --protect 8
    python3 sim/try_one.py --mode b2 --pool 1536             # a pool that holds both long requests
    python3 sim/try_one.py --lift paper --batching additive  # the other counter-lift rule, the other batching model
    python3 sim/try_one.py --workload bursty_mixed --gantt   # also draws figures/try_gantt.png
Every number is one run (one seed): look at several seeds, or at results/runs.csv, before believing a difference.
"""

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
RES = os.path.join(HERE, "..", "results")

from sim import Sim, Cost, PAGE                 # noqa: E402
from workloads import WORKLOADS, MAX_LONG_PROMPT  # noqa: E402
from metrics import summarize                   # noqa: E402

GANTT_S = 45.0


def seed_arg(s):
    return None if s.lower() == "none" else int(s)


def f(x, nd=1, unit=""):
    """A number for a sentence; 'n/a' when it is undefined (nothing finished, nothing ran)."""
    return "n/a" if x != x else f"{x:.{nd}f}{unit}"


def default_beta(cost):
    """The beta run_all.py used last time (results/params.json); else the price the decode fit implies."""
    try:
        return json.load(open(os.path.join(RES, "params.json")))["beta"]
    except (OSError, KeyError, ValueError):
        return cost.e * PAGE / cost.d


def build_cost(a):
    cost = Cost(bandwidth_gbps=a.bandwidth, shared=(a.batching == "shared"))
    if a.prefill_speedup != 1:
        cost.a, cost.b, cost.c = cost.a / a.prefill_speedup, cost.b / a.prefill_speedup, cost.c / a.prefill_speedup
    return cost


def build_sim(a, cost, T, beta, horizon):
    return Sim(WORKLOADS[a.workload](seed=a.seed), a.mode, cost, pool_pages=a.pool, beta=beta, T=T, M=a.M,
               charge=a.charge, preempt_kind=a.kind, lift=a.lift, protect_tokens=a.protect, horizon_s=horizon)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--mode", default="b2_preempt", choices=["flat", "b2", "b2_preempt", "b2_mem", "b2_mem_preempt"])
    ap.add_argument("--workload", default="mixed", choices=list(WORKLOADS))
    ap.add_argument("--seed", type=seed_arg, default=0, help="integer: random request lengths; 'none': identical lengths (lockstep)")
    ap.add_argument("--pool", type=int, default=640, help="KV pages (16 tokens each)")
    ap.add_argument("--T", type=float, default=None, help="preemption threshold in GPU-seconds (default: prefill of the longest long prompt)")
    ap.add_argument("--M", type=int, default=64, help="smallest request that can be preempted, in pages")
    ap.add_argument("--beta", type=float, default=None, help="memory price, GPU-s per page-second (default: results/params.json)")
    ap.add_argument("--kind", default="swap", choices=["swap", "recompute"])
    ap.add_argument("--charge", default="preempted", choices=["preempted", "admitted", "none"])
    ap.add_argument("--lift", default="closed_loop", choices=["closed_loop", "paper"], help="which counter-lift rule")
    ap.add_argument("--protect", type=int, default=0, help="protect_tokens: a victim must have produced this many tokens since (re)admission")
    ap.add_argument("--batching", default="shared", choices=["shared", "additive"], help="decode batching model")
    ap.add_argument("--prefill-speedup", type=float, default=1.0, help="divide the prefill cost by this (faster hardware)")
    ap.add_argument("--bandwidth", type=float, default=25.0, help="swap bandwidth, GB/s")
    ap.add_argument("--horizon", type=float, default=1800.0, help="simulated seconds (30 minutes by default)")
    ap.add_argument("--gantt", action="store_true", help=f"draw figures/try_gantt.png for the first {GANTT_S:.0f} s")
    ap.add_argument("--gantt-out", default=os.path.join(HERE, "..", "figures", "try_gantt.png"), help="where --gantt saves the picture")
    a = ap.parse_args()

    cost = build_cost(a)
    T = a.T if a.T is not None else cost.prefill_s(MAX_LONG_PROMPT)
    beta = a.beta if a.beta is not None else default_beta(cost)
    sim = build_sim(a, cost, T, beta, a.horizon).run()
    r = summarize(sim, a.workload)

    lengths = "identical lengths (lockstep)" if a.seed is None else f"seed {a.seed}"
    print(f"\n{a.mode} on {a.workload}, {lengths}: pool {a.pool} pages, T {T:.1f} GPU-s, M {a.M} pages, beta {beta:.4f}, "
          f"{a.kind} (charge: {a.charge}), lift {a.lift}, protect {a.protect}, {a.batching} batching, "
          f"{a.bandwidth:g} GB/s swap, {a.horizon:.0f} s")
    if sim.iterations == 0:
        print("  nothing ran: no request fits in the pool (or nobody sent one), so there are no latencies to report")
    print(f"  iterations run: {sim.iterations}, simulated time {f(r['elapsed_s'], 1)} s "
          f"(prefill time {sim.prefill_time:.0f} s, decode time {sim.decode_time:.0f} s)")
    for kind in ("short", "long"):
        n = sum(1 for c in sim.clients if c.kind == kind)
        if n == 0:
            continue
        print(f"  {kind} clients ({n}): {r[f'finished_{kind}']} requests finished, {r[f'waiting_{kind}']} still waiting for a first token at the end")
        print(f"    time to first token: mean {f(r[f'ttft_{kind}_s'])} s, 95th percentile {f(r[f'ttft_p95_{kind}_s'])} s")
        print(f"    end to end:          mean {f(r[f'e2e_{kind}_s'])} s, median {f(r[f'e2e_p50_{kind}_s'])} s, 95th percentile {f(r[f'e2e_p95_{kind}_s'])} s")
        print(f"    largest gap between two tokens of one request: mean {f(r[f'itl_max_{kind}_s'], 2)} s, 95th percentile "
              f"{f(r[f'itl_max_p95_{kind}_s'], 2)} s")
        print(f"    time suspended (swapped out or dropped): mean {f(r[f'suspended_{kind}_s'])} s per finished request, "
              f"{r[f'suspended_{kind}_n']} of the finished requests were suspended")
    print(f"  throughput {f(r['throughput_tok_s'], 0)} tokens/s ({f(r['out_tok_s'], 0)} output tokens/s); "
          f"useful compute {f(100 * r['useful_compute_frac'], 0)}% of the time, GPU busy incl. swap/recompute {f(100 * r['gpu_util_frac'], 0)}%")
    print(f"  Jain's index: tokens {f(r['jain_tokens'], 2)}, GPU time {f(r['jain_gpu'], 2)}, memory-time {f(r['jain_mem'], 2)}; "
          f"long clients' share of GPU time {f(r['long_share_gpu'], 2)}")
    print(f"  largest service gap over an interval with both clients backlogged: {r['igap_tokens']:.0f} tokens, "
          f"{r['igap_gpu']:.1f} GPU-s, {r['igap_mem']:.0f} page-s")
    print(f"  preemptions: {r['preemptions']} ({r['preempt_early']} before the victim's second token), costing "
          f"{r['preempt_time_s']:.2f} s in total ({r['swap_time_s']:.2f} s swapping, {r['recompute_time_s']:.2f} s recomputing)")
    print("\n  per client:")
    for c in sim.clients:
        print(f"    {c.kind:5s} {c.id}: counter {c.counter:8.1f}   finished {len(c.finished):3d}   "
              f"GPU time {c.service['gpu']:6.1f} s   page-seconds {c.service['mem']:8.0f}")

    if a.gantt:
        gantt(a, cost, T, beta)


def lanes(requests, end):
    """Greedy lane per request so that a client's overlapping requests do not paint over each other."""
    spans = sorted(requests, key=lambda q: q.arrival)
    free, lane_of = [], {}
    for q in spans:
        stop = q.t_finish if q.t_finish is not None else end
        for i, t in enumerate(free):
            if t <= q.arrival + 1e-9:
                free[i] = stop
                lane_of[q.id] = i
                break
        else:
            free.append(stop)
            lane_of[q.id] = len(free) - 1
    return lane_of, max(len(free), 1)


def gantt(a, cost, T, beta):
    """The first GANTT_S seconds, simulated again with that horizon so the state at the cutoff is real. The
    simulator keeps no per-request segments, only the times of admission, first token, and finish and the total
    time suspended. So: the prefill bar is exact (admission to first token); a request that was never suspended
    is decoding from its first token to its finish, drawn solid; a request that was suspended at some point
    after its first token is drawn as a dashed outline with a label, because when it ran and when it sat swapped
    out is not recorded. Grey: waiting for admission, including requests still waiting at the cutoff."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    end = min(GANTT_S, a.horizon)
    sim = build_sim(a, cost, T, beta, end).run()
    fig, ax = plt.subplots(figsize=(12, 5.5))
    ticks, labels, y0 = [], [], 0.0
    for c in reversed(sim.clients):
        reqs = [q for q in c.finished + c.running + c.waiting if q.arrival < end]
        lane_of, n = lanes(reqs, end)
        h = 0.8 / n
        color = "#C0392B" if c.kind == "long" else "#1B5E3B"
        for q in reqs:
            y = y0 - 0.4 + (lane_of[q.id] + 0.5) * h
            h_bar = h * 0.85
            t_adm = q.t_admit if q.t_admit is not None else end
            if t_adm > q.arrival:
                ax.barh(y, min(t_adm, end) - q.arrival, left=q.arrival, height=h_bar * 0.4, color="#D5D5D5")
            if q.t_admit is None:
                if q.arrival < end:
                    ax.text(min(q.arrival + 0.3, end), y, "waiting", fontsize=7, va="center", color="#555555")
                continue
            t1 = min(q.t_first_token if q.t_first_token is not None else end, end)
            ax.barh(y, t1 - q.t_admit, left=q.t_admit, height=h_bar, color="white", edgecolor=color, hatch="////")
            stop = min(q.t_finish, end) if q.t_finish is not None else end
            if q.preempted or q.suspended > 0:
                ax.barh(y, stop - t1, left=t1, height=h_bar, color="none", edgecolor=color, linestyle="--")
                tag = "swapped out at cutoff" if q.preempted else f"suspended {q.suspended:.0f} s in all"
                if stop - t1 > 2:
                    ax.text(t1 + 0.3, y, tag, fontsize=7, va="center", color=color)
            else:
                ax.barh(y, stop - t1, left=t1, height=h_bar, color=color)
        ticks.append(y0)
        labels.append(f"{c.kind} {c.id}")
        y0 += 1.0
    ax.set_yticks(ticks)
    ax.set_yticklabels(labels)
    ax.set_xlim(0, end)
    ax.set_xlabel("simulated seconds")
    ax.set_title(f"{a.mode}, first {end:.0f} s. hatched: prefill; solid: decoding (never suspended);\n"
                 f"dashed outline: suspended at some point after its first token (when it ran and when it sat swapped out is not recorded); "
                 f"grey: waiting to be admitted", fontsize=8)
    out = a.gantt_out
    fig.tight_layout()
    fig.savefig(out, dpi=150)
    print(f"\n  drew {os.path.normpath(out)}")


if __name__ == "__main__":
    main()
