#!/usr/bin/env python3
"""Metrics computed from a finished Sim: service per client under three definitions, two service-gap
metrics, Jain's index, throughput, latency, inter-token gaps, time suspended, and preemption cost.

Latency definitions (all per request, from its arrival, the time the client could first have sent it):
    TTFT        the first output token, which leaves at the end of the iteration that ran the request's
                first prefill. Requests never admitted by the end of the run have none; they are counted
                (waiting_*), not averaged in.
    e2e         the last output token: when the client has its whole answer (finished requests only).
    itl_max     the request's largest gap between two consecutive output tokens (finished requests with at
                least two tokens). A request parked by preemption right after its first token shows here.
    suspended   seconds the request spent swapped out or dropped between preemption and readmission.

Throughput comes from the Sim's monotone counters, so a request that is swapped out or waiting for a
recompute when the run ends still counts the prompt it had prefilled and the tokens it had produced.
Every ratio over elapsed time is NaN for a run that never advanced the clock.
"""

DEFS = ("tokens", "gpu", "mem")
NAN = float("nan")


def jain(values):
    s, s2 = sum(values), sum(v * v for v in values)
    return (s * s) / (len(values) * s2) if s2 > 0 else NAN


def mean(xs):
    return sum(xs) / len(xs) if xs else NAN


def pct(xs, p):
    if not xs:
        return NAN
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
    of D(t) = W_f(0,t) - W_g(0,t) within each maximal run of iterations where both are backlogged, with both
    endpoints included: D at the start of the run's first iteration (the previous row's cumulative service,
    or zero before the first row) as well as D after each iteration of the run.
    flag="active": backlogged = has a request waiting or running (the simulator's definition, the one the
    closed_loop lift uses; a closed-loop client is backlogged for the whole run). flag="queued": backlogged =
    has a request in the waiting queue after admission, the letter of the paper's Table 1; closed-loop
    clients are in Q only part of the time, so these intervals are short and the gap small."""
    n = len(sim.clients)
    worst = 0.0
    for i in range(n):
        for j in range(i + 1, n):
            lo = hi = None
            before = 0.0                                  # D(t) at the start of the current row
            for row in sim.log:
                d = row[key][i] - row[key][j]
                if row[flag][i] and row[flag][j]:
                    if lo is None:
                        lo = hi = before
                    lo, hi = min(lo, d), max(hi, d)
                    worst = max(worst, hi - lo)
                else:
                    lo = hi = None
                before = d
    return worst


def summarize(sim, label=None):
    elapsed = sim.clock

    def per_s(x):
        return x / elapsed if elapsed > 0 else NAN

    out = {"label": label, "mode": sim.mode, "lift": sim.lift, "iterations": sim.iterations,
           "horizon_s": sim.horizon, "elapsed_s": elapsed}
    per_client = {k: [c.service[k] for c in sim.clients] for k in DEFS}
    for k in DEFS:
        total = sum(per_client[k])
        out[f"gap_{k}"] = max_gap(sim, k)                        # cumulative-from-zero, active clients
        out[f"igap_{k}"] = interval_gap(sim, k, "active")        # interval gap, both clients active throughout
        out[f"igapq_{k}"] = interval_gap(sim, k, "queued")       # interval gap, both clients in Q throughout
        out[f"jain_{k}"] = jain(per_client[k])
        out[f"long_share_{k}"] = (sum(c.service[k] for c in sim.clients if c.kind == "long") / total
                                  if total > 0 else NAN)
    out["prompt_tokens"] = sim.prompt_tokens
    out["output_tokens"] = sim.output_tokens
    out["throughput_tok_s"] = per_s(sim.prompt_tokens + sim.output_tokens)   # unique prompt + output tokens
    out["out_tok_s"] = per_s(sim.output_tokens)
    compute = sim.prefill_time + sim.decode_time
    out["prefill_time_s"] = sim.prefill_time
    out["decode_time_s"] = sim.decode_time
    out["useful_compute_frac"] = per_s(compute)                         # prefill + decode, over elapsed
    out["gpu_util_frac"] = per_s(compute + sim.preempt_time)            # also swap and recompute
    for kind in ("short", "long"):
        done = [r for c in sim.clients if c.kind == kind for r in c.finished]
        inflight = [r for c in sim.clients if c.kind == kind for r in c.waiting + c.running]
        ttfts = [r.t_first_token - r.arrival for r in done + inflight if r.t_first_token is not None]
        out[f"ttft_{kind}_s"] = mean(ttfts)
        out[f"ttft_p95_{kind}_s"] = pct(ttfts, 0.95)
        out[f"waiting_{kind}"] = sum(1 for r in inflight if r.t_first_token is None)
        out[f"finished_{kind}"] = len(done)
        e2e = [r.t_finish - r.arrival for r in done]
        out[f"e2e_{kind}_s"] = mean(e2e)
        out[f"e2e_p50_{kind}_s"] = pct(e2e, 0.50)
        out[f"e2e_p95_{kind}_s"] = pct(e2e, 0.95)
        gaps = [r.max_token_gap for r in done if r.n_q >= 2]
        out[f"itl_max_{kind}_s"] = mean(gaps)
        out[f"itl_max_p95_{kind}_s"] = pct(gaps, 0.95)
        susp = [r.suspended for r in done]
        out[f"suspended_{kind}_s"] = mean(susp)
        out[f"suspended_{kind}_n"] = sum(1 for s in susp if s > 0)
    out["preemptions"] = sim.preemptions
    out["preempt_early"] = sim.preempt_early
    out["swap_time_s"] = sim.swap_time
    out["recompute_time_s"] = sim.recompute_time
    out["preempt_time_s"] = sim.preempt_time
    return out


def print_summary(rows):
    cols = ["label", "mode", "igap_gpu", "jain_gpu", "jain_mem", "throughput_tok_s", "ttft_short_s", "ttft_long_s",
            "waiting_long", "e2e_long_s", "itl_max_long_s", "suspended_long_s", "finished_long", "preemptions",
            "preempt_time_s"]
    print(" ".join(f"{c:>16s}" for c in cols))
    for r in rows:
        cells = []
        for c in cols:
            v = r.get(c, "")
            cells.append(f"{v:16.3f}" if isinstance(v, float) else f"{str(v):>16s}")
        print(" ".join(cells))
