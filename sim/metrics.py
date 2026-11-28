#!/usr/bin/env python3
"""Metrics computed from a finished Sim: service per client under three definitions, the max service gap
over time, Jain's index, throughput, TTFT, and preemption cost."""

DEFS = ("tokens", "gpu", "mem")


def jain(values):
    values = [v for v in values]
    s, s2 = sum(values), sum(v * v for v in values)
    return (s * s) / (len(values) * s2) if s2 > 0 else 1.0


def max_gap(sim, key):
    """Largest difference in cumulative service between two clients that are both active, over all iterations.
    This is the VTC paper's service-difference metric, with all clients backlogged from t=0."""
    worst = 0.0
    for row in sim.log:
        vals = [v for v, a in zip(row[key], row["active"]) if a]
        if len(vals) >= 2:
            worst = max(worst, max(vals) - min(vals))
    return worst


def summarize(sim, label=None):
    out = {"label": label, "mode": sim.mode, "iterations": sim.iterations, "horizon_s": sim.clock}
    per_client = {k: [c.service[k] for c in sim.clients] for k in DEFS}
    for k in DEFS:
        out[f"gap_{k}"] = max_gap(sim, k)
        out[f"jain_{k}"] = jain(per_client[k])
        out[f"long_share_{k}"] = (sum(c.service[k] for c in sim.clients if c.kind == "long") /
                                  max(sum(per_client[k]), 1e-9))
    tokens = sum(r.n_p + r.done for c in sim.clients for r in c.finished + c.running)
    out["throughput_tok_s"] = tokens / sim.clock
    out["gpu_busy"] = (sim.prefill_time + sim.decode_time) / sim.clock
    for kind in ("short", "long"):
        ttfts = [r.t_first - r.arrival for c in sim.clients if c.kind == kind
                 for r in c.finished + c.running if r.t_first is not None]
        out[f"ttft_{kind}_s"] = sum(ttfts) / len(ttfts) if ttfts else float("nan")
        # the same, but a request still waiting when the run ends counts as having waited until the end.
        # This is a lower bound on its real wait, and it is what makes starvation visible.
        waiting = [sim.clock - r.arrival for c in sim.clients if c.kind == kind
                   for r in c.waiting + c.running if r.t_first is None]
        allw = ttfts + waiting
        out[f"ttft_all_{kind}_s"] = sum(allw) / len(allw) if allw else float("nan")
        out[f"waiting_{kind}"] = len(waiting)
        done = [r for c in sim.clients if c.kind == kind for r in c.finished]
        out[f"finished_{kind}"] = len(done)
    out["preemptions"] = sim.preemptions
    out["preempt_time_s"] = sim.preempt_time
    return out


def print_summary(rows):
    cols = ["label", "mode", "gap_gpu", "jain_gpu", "jain_mem", "throughput_tok_s", "ttft_short_s", "ttft_long_s",
            "ttft_all_long_s", "finished_short", "finished_long", "waiting_long", "preemptions", "preempt_time_s"]
    print(" ".join(f"{c:>16s}" for c in cols))
    for r in rows:
        cells = []
        for c in cols:
            v = r.get(c, "")
            cells.append(f"{v:16.3f}" if isinstance(v, float) else f"{str(v):>16s}")
        print(" ".join(cells))
