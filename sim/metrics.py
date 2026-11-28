#!/usr/bin/env python3
"""Metrics computed from a finished Sim: service per client under three definitions, two service-gap
metrics, Jain's index, throughput, TTFT, end-to-end latency, time suspended, and preemption cost.

Latency definitions (all per request, from the client's submission time):
    TTFT        the end of the first decode step, when the first output token leaves. The prefill itself
                produces no token in this model, so a request swapped out right after its prefill has no
                TTFT yet; it is counted as still waiting. (Before November 28 TTFT was stamped at the end of
                the prefill, which hid that parking in the combined configuration.)
    e2e         the end of the last decode step: when the client has its whole answer.
    suspended   seconds the request spent swapped out or dropped between preemption and readmission.
"""

DEFS = ("tokens", "gpu", "mem")


def jain(values):
    values = [v for v in values]
    s, s2 = sum(values), sum(v * v for v in values)
    return (s * s) / (len(values) * s2) if s2 > 0 else 1.0


def mean(xs):
    return sum(xs) / len(xs) if xs else float("nan")


def pct(xs, p):
    if not xs:
        return float("nan")
    xs = sorted(xs)
    k = (len(xs) - 1) * p
    f = int(k)
    c = min(f + 1, len(xs) - 1)
    return xs[f] + (xs[c] - xs[f]) * (k - f)


def max_gap(sim, key):
    """Largest difference in cumulative service since t = 0 between two clients that are both active
    (waiting or running), over all iterations. A long-run allocation measure; not the paper's quantity."""
    worst = 0.0
    for row in sim.log:
        vals = [v for v, a in zip(row[key], row["active"]) if a]
        if len(vals) >= 2:
            worst = max(worst, max(vals) - min(vals))
    return worst


def interval_gap(sim, key, flag="active"):
    """The VTC paper's quantity (Theorem 4.4): max over client pairs and over intervals [t1, t2) during
    which both clients are backlogged throughout, of |W_f(t1,t2) - W_g(t1,t2)|. For a pair this is the range
    of D(t) = W_f(0,t) - W_g(0,t) within each maximal run of iterations where both are backlogged.
    flag="active": backlogged = has a request waiting or running (the simulator's definition, the one its
    counter lift uses; a closed-loop client is backlogged for the whole run). flag="queued": backlogged = has
    a request in the waiting queue, the letter of the paper's Table 1; closed-loop clients are in Q only part
    of the time, so these intervals are short and the gap small."""
    n = len(sim.clients)
    worst = 0.0
    for i in range(n):
        for j in range(i + 1, n):
            lo = hi = None
            for row in sim.log:
                if row[flag][i] and row[flag][j]:
                    d = row[key][i] - row[key][j]
                    lo = d if lo is None else min(lo, d)
                    hi = d if hi is None else max(hi, d)
                    worst = max(worst, hi - lo)
                else:
                    lo = hi = None
    return worst


def summarize(sim, label=None):
    out = {"label": label, "mode": sim.mode, "iterations": sim.iterations, "horizon_s": sim.clock}
    per_client = {k: [c.service[k] for c in sim.clients] for k in DEFS}
    for k in DEFS:
        out[f"gap_{k}"] = max_gap(sim, k)                        # cumulative-from-zero, active clients
        out[f"igap_{k}"] = interval_gap(sim, k, "active")        # interval gap, both clients active throughout
        out[f"igapq_{k}"] = interval_gap(sim, k, "queued")       # interval gap, both clients in Q throughout
        out[f"jain_{k}"] = jain(per_client[k])
        out[f"long_share_{k}"] = (sum(c.service[k] for c in sim.clients if c.kind == "long") /
                                  max(sum(per_client[k]), 1e-9))
    tokens = sum(r.n_p + r.done for c in sim.clients for r in c.finished + c.running)
    out["throughput_tok_s"] = tokens / sim.clock
    out["gpu_busy"] = (sim.prefill_time + sim.decode_time) / sim.clock
    for kind in ("short", "long"):
        done = [r for c in sim.clients if c.kind == kind for r in c.finished]
        inflight = [r for c in sim.clients if c.kind == kind for r in c.waiting + c.running]
        # TTFT over requests that have a first token, finished or not
        ttfts = [r.t_token - r.arrival for r in done + inflight if r.t_token is not None]
        out[f"ttft_{kind}_s"] = mean(ttfts)
        # the same with the requests that have no first token yet counted as having waited until the end.
        # Kept for comparison with the November 27 numbers; the slides report ttft_* and waiting_* separately.
        waiting = [sim.clock - r.arrival for r in inflight if r.t_token is None]
        out[f"ttft_all_{kind}_s"] = mean(ttfts + waiting)
        out[f"waiting_{kind}"] = len(waiting)
        # TTFT as it was defined before November 28 (end of prefill), to show the difference
        out[f"ttft_prefill_{kind}_s"] = mean([r.t_first - r.arrival for r in done + inflight if r.t_first is not None])
        out[f"finished_{kind}"] = len(done)
        e2e = [r.t_finish - r.arrival for r in done]
        out[f"e2e_{kind}_s"] = mean(e2e)
        out[f"e2e_p95_{kind}_s"] = pct(e2e, 0.95)
        susp = [r.suspended for r in done]
        out[f"suspended_{kind}_s"] = mean(susp)
        out[f"suspended_{kind}_n"] = sum(1 for s in susp if s > 0)
    out["preemptions"] = sim.preemptions
    out["preempt_zero_token"] = sim.preempt_zero_token
    out["preempt_time_s"] = sim.preempt_time
    return out


def print_summary(rows):
    cols = ["label", "mode", "igap_gpu", "jain_gpu", "jain_mem", "throughput_tok_s", "ttft_short_s", "ttft_long_s",
            "waiting_long", "e2e_long_s", "suspended_long_s", "finished_long", "preemptions", "preempt_time_s"]
    print(" ".join(f"{c:>16s}" for c in cols))
    for r in rows:
        cells = []
        for c in cols:
            v = r.get(c, "")
            cells.append(f"{v:16.3f}" if isinstance(v, float) else f"{str(v):>16s}")
        print(" ".join(cells))
