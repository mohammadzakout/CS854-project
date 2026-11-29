#!/usr/bin/env python3
"""Checks the simulator must pass before any experiment is believed.  python sim/test_sanity.py

Sections: 1 symmetry, 2 counters and the lift, 3 edge cases (oversize, empty run, horizon, bursty
arrivals), 4 the T = infinity equivalence, 5 the output-token model and preemption, 6 bookkeeping
invariants and throughput, 7 the interval gap, 8 determinism and seeded lengths."""

import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from sim import Sim, Cost, Client, Request, W_P, W_Q, PAGE      # noqa: E402
from workloads import (WORKLOADS, backlog, SHORT, LONG,           # noqa: E402
                       SHORT_PROMPT_RANGE, SHORT_OUTPUT_RANGE, LONG_PROMPT_RANGE, LONG_OUTPUT_RANGE)
from metrics import summarize, interval_gap                        # noqa: E402

cost = Cost()
H = 60.0
MODES = ("flat", "b2", "b2_preempt", "b2_mem", "b2_mem_preempt")
COUNTERS = ("prompt_tokens", "output_tokens", "prefill_time", "decode_time", "swap_time", "recompute_time",
            "preemptions", "preempt_early", "iterations", "clock")


def check(name, ok, detail=""):
    print(f"  [{'ok' if ok else 'FAIL'}] {name} {detail}")
    if not ok:
        sys.exit(1)


def strip(r):
    """The summary without its labels, with NaN made comparable."""
    return {k: ("nan" if isinstance(v, float) and v != v else v) for k, v in r.items() if k not in ("label", "mode")}


def requests(c):
    """Every request a client created, in creation order."""
    return sorted(c.finished + c.running + c.waiting, key=lambda q: q.id)


def token_service_ok(c):
    """Token service equals w_p * prompt of every admitted request + w_q * every token produced."""
    qs = requests(c)
    expected = W_P * sum(q.n_p for q in qs if q.t_admit is not None) + W_Q * sum(q.done for q in qs)
    return abs(c.service["tokens"] - expected) < 1e-6


def iteration_ends(s):
    return {(row["t"], row["t"] + row["dt"]) for row in s.log}


class Recorder(Sim):
    """Records every eviction: (clock, victim, tokens done, tokens at last admission, KV pages held)."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.evictions = []

    def should_preempt(self):
        v = super().should_preempt()
        if v is not None:
            self.evictions.append((self.clock, v, v.done, v.done_at_admit, v.kv_pages))
        return v


def pair(kind, protect, horizon):
    """A short closed-loop client and a long backlog in a 540-page pool: they do not fit together, so the
    long request is evicted whenever the short client is blocked and the counter gap exceeds T = 1 s."""
    b = Client(0, "short", *SHORT, concurrency=1)
    a = backlog(1, "long", *LONG, 3)
    s = Recorder([b, a], "b2_preempt", cost, pool_pages=540, T=1.0, M=64, preempt_kind=kind,
                 protect_tokens=protect, horizon_s=horizon).run()
    return s, b, a


# ------------------------------------------------------------------------------------------------
print("1. uniform short, fixed lengths, everything fits: every client gets identical service in all five modes")
finished = set()
for mode in MODES:
    cs = WORKLOADS["uniform_short"]()
    s = Sim(cs, mode, cost, pool_pages=1024, beta=0.01, T=5.0, M=100, horizon_s=H).run()
    spread = {k: max(c.service[k] for c in cs) - min(c.service[k] for c in cs) for k in ("tokens", "gpu", "mem")}
    nfin = {len(c.finished) for c in cs}
    finished |= nfin
    check(f"{mode}: finished per client {sorted(nfin)}, service spread {({k: round(v, 12) for k, v in spread.items()})}, "
          f"preemptions {s.preemptions}",
          s.preemptions == 0 and len(nfin) == 1 and all(v <= 1e-9 * max(1.0, cs[0].service[k]) for k, v in spread.items()))
check(f"same finished count in every mode {sorted(finished)}", len(finished) == 1)

print("1b. uniform short in a pool that holds 10 of the 16 requests: per-client token service within one request")
one = W_P * SHORT[0] + W_Q * SHORT[1]
for mode in ("flat", "b2", "b2_mem"):
    cs = WORKLOADS["uniform_short"]()
    Sim(cs, mode, cost, pool_pages=200, beta=0.004, horizon_s=300.0).run()
    spread = max(c.service["tokens"] for c in cs) - min(c.service["tokens"] for c in cs)
    check(f"{mode}: token-service spread {spread:.0f} <= one request ({one:.0f})", spread <= one + 1e-9)

# ------------------------------------------------------------------------------------------------
print("2. one client alone: counter equals its own service, in the units the mode charges")
for mode, key in (("flat", "tokens"), ("b2", "gpu")):
    c = backlog(0, "short", *SHORT, 50)
    s = Sim([c], mode, cost, pool_pages=1024, horizon_s=H).run()
    check(f"{mode}: counter {c.counter:.3f} vs service_{key} {c.service[key]:.3f}", abs(c.counter - c.service[key]) < 1e-6)

print("2b. lift=closed_loop: a closed-loop client next to a long client is never lifted")
cs = WORKLOADS["mixed"]()
s = Sim(cs, "b2", cost, pool_pages=640, horizon_s=H).run()
shorts = [c for c in cs if c.kind == "short"]
check(f"short counters {[round(c.counter, 2) for c in shorts[:3]]} vs their GPU service {[round(c.service['gpu'], 2) for c in shorts[:3]]}",
      all(abs(c.counter - c.service["gpu"]) < 1e-6 for c in shorts))

print("2c. both lifts: a client that is genuinely idle is lifted when it returns")
for lift in ("closed_loop", "paper"):
    busy = backlog(0, "short", *SHORT, 10 ** 6)                                         # always has work
    idle = Client(1, "short", *SHORT, concurrency=1, limit=2, period=1000.0, on_s=1.0)   # one request at t=0, one at t=1000
    s = Sim([busy, idle], "b2", cost, pool_pages=1024, lift=lift, horizon_s=1010.0).run()
    second = idle.finished[1] if len(idle.finished) > 1 else None
    check(f"{lift}: idle client service {idle.service['gpu']:.2f} GPU-s, counter {idle.counter:.1f}; busy counter {busy.counter:.1f}",
          second is not None and idle.counter > idle.service["gpu"] + 100 and idle.counter <= busy.counter + 1e-6)

print("2d. lift=paper lifts a closed-loop client at its immediate resubmission (lift=closed_loop never does)")
lifted = {}
for lift in ("closed_loop", "paper"):
    cs = WORKLOADS["mixed"]()
    Sim(cs, "b2", cost, pool_pages=640, lift=lift, horizon_s=300.0).run()
    lifted[lift] = [round(c.counter - c.service["gpu"], 2) for c in cs]
# after t = 0 every submission in this workload is a resubmission in retire(), so any lift happened there
check(f"counter minus own GPU service, 300 s: closed_loop {lifted['closed_loop']}, paper {lifted['paper']}",
      all(abs(x) < 1e-6 for x in lifted["closed_loop"]) and any(x > 1.0 for x in lifted["paper"]))

print("2e. the two lift rules on a hand-built state: p (counter 10) and r (50) are running, r was admitted last")
p, rr, i = Client(0, "short", *SHORT), Client(1, "short", *SHORT), Client(2, "short", *SHORT)
s = Sim([p, rr, i], "b2", cost)
p.counter, rr.counter, i.counter = 10.0, 50.0, 0.0
for client in (p, rr):
    q = Request(client, 0.0, *SHORT)
    q.state = "running"
    client.running.append(q)
    s.gpu.running.append(q)
s.last_left = rr
floors = {}
for lift in ("closed_loop", "paper"):
    s.lift = lift
    floors[lift] = (s.lift_floor(i, False), s.lift_floor(rr, True))
check(f"Q empty: idle client lifted to {floors}: closed_loop -> min active 10 (r's resubmission: none), "
      f"paper -> last to leave Q 50 (r's resubmission: 50)",
      floors == {"closed_loop": (10.0, None), "paper": (50.0, 50.0)})
q = Request(rr, 0.0, *SHORT)
q.state = "waiting"
rr.waiting.append(q)
s.lift = "paper"
check(f"paper, r has a request in Q: idle client floor {s.lift_floor(i, False)} = min over Q (50); r itself {s.lift_floor(rr, False)}",
      s.lift_floor(i, False) == 50.0 and s.lift_floor(rr, False) is None)
s.lift = "closed_loop"
s.submit(i)
check(f"closed_loop submit() lifts the idle client to {i.counter} (min active 10)", i.counter == 10.0 and len(i.waiting) == 1)

print("2f. lift=paper vs lift=closed_loop on mixed b2, 900 s: the paper rule hands the long clients far more GPU")
share = {}
for lift in ("closed_loop", "paper"):
    share[lift] = summarize(Sim(WORKLOADS["mixed"](), "b2", cost, pool_pages=640, lift=lift, horizon_s=900.0).run())["long_share_gpu"]
check(f"long GPU share closed_loop {share['closed_loop']:.3f}, paper {share['paper']:.3f}",
      share["closed_loop"] < 0.35 and share["paper"] > 0.42)

# ------------------------------------------------------------------------------------------------
print("3. a request bigger than the pool is never admitted, the loop ends, and summarize copes with the empty run")
c = backlog(0, "long", *LONG, 3)
s = Sim([c], "b2", cost, pool_pages=100, horizon_s=H).run()
r = summarize(s)
check(f"finished {len(c.finished)}, iterations {s.iterations}, throughput {r['throughput_tok_s']}, waiting_long {r['waiting_long']}",
      len(c.finished) == 0 and s.iterations == 0 and math.isnan(r["throughput_tok_s"]) and r["waiting_long"] == 1
      and math.isnan(r["ttft_long_s"]) and math.isnan(r["e2e_p95_long_s"]))
r = summarize(Sim([], "flat", cost, horizon_s=H).run())
check(f"a run with no clients: elapsed {r['elapsed_s']}, iterations {r['iterations']}", r["iterations"] == 0)

print("3b. bursty long clients are idle between bursts, are lifted when they return, and still get served")
cs = WORKLOADS["bursty_mixed"]()
s = Sim(cs, "b2", cost, pool_pages=640, horizon_s=900.0).run()
longs = [c for c in cs if c.kind == "long"]
check(f"long clients finished {[len(c.finished) for c in longs]}, counter minus own service {[round(c.counter - c.service['gpu'], 1) for c in longs]}",
      all(len(c.finished) > 0 for c in longs) and any(c.counter > c.service["gpu"] + 1.0 for c in longs))

print("3c. the idle jump stops at the horizon")
idle = Client(0, "short", *SHORT, concurrency=1, limit=2, period=1000.0, on_s=1.0)
s = Sim([idle], "b2", cost, pool_pages=1024, horizon_s=H).run()
check(f"clock at the end {s.clock} (horizon {H}), second request not sent {idle.created == 1}", s.clock == H and idle.created == 1)

print("3d. a bursty request's arrival is when its window opened, not when the simulator noticed")
a = Client(0, "long", 8192, 1, concurrency=1)                                     # 21 s iterations, back to back
b = Client(1, "short", 256, 1, concurrency=1, period=30.0, on_s=15.0)             # window [30, 45) opens mid-iteration
s = Sim([a, b], "b2", cost, pool_pages=1024, horizon_s=50.0).run()
q = requests(b)[1]
check(f"arrival {q.arrival} (window opened at 30), noticed at {q.t_admit:.3f}, TTFT {q.t_first_token - q.arrival:.3f} s",
      q.arrival == 30.0 and q.t_admit > 40.0 and abs(q.t_first_token - q.arrival - (q.t_admit - 30.0 + cost.prefill_s(256)
                                                                                      + cost.prefill_s(8192))) < 1e-9)
cs = WORKLOADS["mixed"]()
Sim(cs, "b2", cost, pool_pages=640, horizon_s=300.0).run()
qs = requests(cs[6])
check("an always-on client's next request arrives exactly when its previous one finished",
      all(qs[k + 1].arrival == qs[k].t_finish for k in range(len(qs) - 1)) and len(qs) > 2)

# ------------------------------------------------------------------------------------------------
print("4. T = infinity: the preempt modes reproduce the non-preempt modes on every summary field, counter and Sim counter")
for seed in (None, 3):
    for a, b in (("b2", "b2_preempt"), ("b2_mem", "b2_mem_preempt")):
        ca, cb = WORKLOADS["mixed"](seed=seed), WORKLOADS["mixed"](seed=seed)
        sa = Sim(ca, a, cost, pool_pages=640, beta=0.01, horizon_s=H).run()
        sb = Sim(cb, b, cost, pool_pages=640, beta=0.01, T=float("inf"), M=64, horizon_s=H).run()
        ra, rb = strip(summarize(sa)), strip(summarize(sb))
        same_clients = all(abs(x.counter - y.counter) < 1e-9 and x.service == y.service for x, y in zip(ca, cb))
        same_counters = all(getattr(sa, k) == getattr(sb, k) for k in COUNTERS)
        diffs = [k for k in ra if ra[k] != rb.get(k)]
        check(f"seed {seed}, {a} vs {b}: differing fields {diffs}", ra == rb and same_clients and same_counters)

# ------------------------------------------------------------------------------------------------
print("5. the first output token comes out of the prefill")
c = backlog(0, "short", *SHORT, 1)
s = Sim([c], "b2", cost, pool_pages=1024, horizon_s=H).run()
q = c.finished[0]
steps = [row["dt"] for row in s.log[1:]]
check(f"one request: first token at {q.t_first_token:.4f} = prefill {cost.prefill_s(SHORT[0]):.4f}; "
      f"{s.iterations} iterations = 1 prefill + {SHORT[1] - 1} decode steps; {q.done} tokens",
      q.t_first_token == cost.prefill_s(SHORT[0]) and s.iterations == SHORT[1] and q.done == SHORT[1]
      and q.t_finish == s.clock)
check(f"second token one decode step later; max gap {q.max_token_gap:.5f} = longest step {max(steps):.5f}; "
      f"token service {c.service['tokens']:.0f}",
      abs(q.t_second_token - q.t_first_token - cost.decode_step_s([SHORT[0] + 1])) < 1e-12
      and abs(q.max_token_gap - max(steps)) < 1e-12
      and c.service["tokens"] == W_P * SHORT[0] + W_Q * SHORT[1] and s.output_tokens == SHORT[1])

print("5b. requests admitted together all get their first token at the end of the whole iteration")
cs = [backlog(0, "short", *SHORT, 1), backlog(1, "long", *LONG, 1)]
s = Sim(cs, "b2", cost, pool_pages=1024, horizon_s=H).run()
end = cost.prefill_s(SHORT[0]) + cost.prefill_s(LONG[0])
check(f"first tokens {[round(c.finished[0].t_first_token, 4) for c in cs]} = end of the prefill iteration {end:.4f}",
      all(abs(c.finished[0].t_first_token - end) < 1e-12 for c in cs))

print("5c. a request with n_q = 1 finishes at the end of its prefill")
for mode in ("flat", "b2"):
    c = backlog(0, "short", 256, 1, 3)
    s = Sim([c], mode, cost, pool_pages=1024, horizon_s=H).run()
    ok = (s.iterations == 3 and all(q.done == 1 and q.t_finish == q.t_first_token and q.t_second_token is None
                                    and q.max_token_gap == 0.0 for q in c.finished)
          and c.service["tokens"] == 3 * (W_P * 256 + W_Q))
    if mode == "flat":
        ok = ok and c.counter == c.service["tokens"]
    check(f"{mode}: {len(c.finished)} finished in {s.iterations} iterations, token service {c.service['tokens']:.0f}, counter {c.counter:.2f}", ok)

print("5d. swapped requests: exactly n_q tokens, token service once, the first token unchanged, swaps copy the KV held")
s, b, a = pair("swap", 100, 200.0)
fin = a.finished
pages_ok = all(pages == math.ceil((v.n_p + done) / PAGE) < v.pages_needed for _, v, done, _, pages in s.evictions)
# each eviction copies out ceil(ctx / 16) pages; ctx does not change while swapped, so the copy back is the
# same size; a request still swapped out at the end has not paid its copy back
expected_swap = 0.0
for k, (_, v, _, _, pages) in enumerate(s.evictions):
    last = all(e[1] is not v for e in s.evictions[k + 1:])
    expected_swap += cost.swap_s(pages) * (1 if last and v.state == "waiting" else 2)
check(f"{len(fin)} long requests finished after {len(s.evictions)} evictions; tokens {[q.done for q in fin]}; "
      f"swap time {s.swap_time:.4f} = {expected_swap:.4f} (pages {sorted({e[4] for e in s.evictions})}, reserved {a.n_p // PAGE + a.n_q // PAGE})",
      len(fin) == 3 and all(q.done == q.n_q and q.suspended > 0 for q in fin) and token_service_ok(a) and token_service_ok(b)
      and pages_ok and abs(s.swap_time - expected_swap) < 1e-12 and s.recompute_time == 0.0
      and all((q.t_admit, q.t_first_token) in iteration_ends(s) for q in fin))

print("5e. recomputed requests: the re-prefill produces no token; exactly n_q tokens and token service once")
s, b, a = pair("recompute", 100, 200.0)
q = a.finished[0] if a.finished else None
check(f"finished {len(a.finished)}, tokens {q.done if q else None}, recompute {s.recompute_time:.2f} s, "
      f"output tokens {s.output_tokens} = sum of done {sum(x.done for c in (a, b) for x in requests(c))}",
      q is not None and q.done == q.n_q and q.suspended > 0 and token_service_ok(a) and token_service_ok(b)
      and s.recompute_time > 0 and s.swap_time == 0.0
      and s.output_tokens == sum(x.done for c in (a, b) for x in requests(c))
      and s.prompt_tokens == sum(x.n_p for c in (a, b) for x in requests(c) if x.t_admit is not None)
      and (q.t_admit, q.t_first_token) in iteration_ends(s))

print("5f. protect_tokens: a victim must have produced that many tokens since its latest (re)admission")
s0, _, _ = pair("swap", 0, 200.0)
s1, _, _ = pair("swap", 100, 200.0)
check(f"protect 0: {s0.preemptions} evictions, {s0.preempt_early} with only the prefill token; "
      f"protect 100: {s1.preemptions} evictions, {s1.preempt_early} early, tokens since admission "
      f"{sorted({done - at for _, _, done, at, _ in s1.evictions})}",
      s0.preempt_early > 0 and s1.preemptions > 0 and s1.preempt_early == 0
      and all(done - at >= 100 for _, _, done, at, _ in s1.evictions))

print("5g. the under-served client is the one admit() would seat next, not the smallest-counter active client")
for protect, expect in ((0, True), (10, False)):
    x = Client(0, "short", *SHORT)          # smallest counter, running, nothing waiting
    y = Client(1, "short", *SHORT)          # waiting, blocked
    z = Client(2, "long", *LONG)            # largest counter, running a long request
    s = Sim([x, y, z], "b2_preempt", cost, pool_pages=540, T=10.0, M=64, protect_tokens=protect)
    x.counter, y.counter, z.counter = 0.0, 5.0, 100.0
    for client, state in ((x, "running"), (y, "waiting"), (z, "running")):
        q = Request(client, 0.0, client.n_p, client.n_q)
        q.state = state
        if state == "running":
            q.done, q.t_admit = 5, 0.0
            client.running.append(q)
            s.gpu.running.append(q)
        else:
            client.waiting.append(q)
    v = s.should_preempt()
    check(f"protect_tokens={protect}: victim {'client ' + str(v.client.id) if v else None}",
          (v is not None and v.client is z and v.preempted_for is y) if expect else v is None)

print("5h. mixed with a small pool: preemption happens when T is small, and swapped requests finish whole")
cs = WORKLOADS["mixed"]()
s = Sim(cs, "b2_preempt", cost, pool_pages=640, T=cost.prefill_s(LONG[0]), M=64, horizon_s=600.0).run()
pre = [q for c in cs for q in c.finished if q.suspended > 0]
check(f"{s.preemptions} preemptions; {len(pre)} finished requests were preempted; tokens {sorted(set(q.done for q in pre))} "
      f"vs n_q {sorted(set(q.n_q for q in pre))}; their largest gap {max((q.max_token_gap for q in pre), default=0):.1f} s",
      s.preemptions > 0 and len(pre) > 0 and all(q.done == q.n_q for q in pre) and token_service_ok(cs[6])
      and any(q.max_token_gap > q.suspended for q in pre))

# ------------------------------------------------------------------------------------------------
print("6. bookkeeping on every mode of the mixed workload, 300 s, fixed and seeded lengths")
for seed in (None, 1):
    for mode in MODES:
        cs = WORKLOADS["mixed"](seed=seed)
        s = Sim(cs, mode, cost, pool_pages=640, beta=0.004, T=cost.prefill_s(LONG[0]), M=64, horizon_s=300.0).run()
        qs = [q for c in cs for q in requests(c)]
        gpu = sum(c.service["gpu"] for c in cs)
        pages_ok = all(sum(row["pages"]) <= 640 for row in s.log)
        mem = sum(c.service["mem"] for c in cs)
        mem_expected = sum(sum(row["pages"]) * row["dt"] for row in s.log)
        tokens_ok = all(token_service_ok(c) for c in cs)
        whole = all(q.done == q.n_q for c in cs for q in c.finished)
        counters_ok = (s.prompt_tokens == sum(q.n_p for q in qs if q.t_admit is not None)
                       and s.output_tokens == sum(q.done for q in qs)
                       and abs(sum(row["overhead"] for row in s.log) - s.preempt_time) < 1e-9)
        stamps = iteration_ends(s)
        first_ok = all((q.t_admit, q.t_first_token) in stamps for q in qs if q.t_admit is not None)
        everyone = all(any(q.t_admit is not None for q in requests(c)) for c in cs)
        check(f"seed {seed}, {mode}: GPU service {gpu:.3f} = prefill + decode {s.prefill_time + s.decode_time:.3f}; "
              f"pages <= pool {pages_ok}; page-seconds {mem:.0f} = {mem_expected:.0f}; token service {tokens_ok}; "
              f"finished whole {whole}; counters {counters_ok}; first token at its iteration's end {first_ok}; "
              f"every client admitted {everyone}",
              abs(gpu - s.prefill_time - s.decode_time) < 1e-6 and pages_ok and abs(mem - mem_expected) < 1e-6
              and tokens_ok and whole and counters_ok and first_ok and everyone)

print("6b. throughput counts a request that is swapped out when the run ends")
s, b, a = pair("swap", 100, 40.0)
parked = [q for q in a.waiting if q.kv_on_cpu]
r = summarize(s)
all_tokens = sum(q.n_p + q.done for c in (a, b) for q in requests(c) if q.t_admit is not None)
old = sum(q.n_p + q.done for c in (a, b) for q in c.finished + c.running)
check(f"parked request: {parked[0].n_p} prompt + {parked[0].done} output tokens; throughput {r['throughput_tok_s']:.2f} tok/s "
      f"= {all_tokens / s.clock:.2f} (finished + running only: {old / s.clock:.2f})" if parked else "no parked request",
      len(parked) == 1 and abs(r["throughput_tok_s"] * s.clock - all_tokens) < 1e-6 and all_tokens > old
      and abs(r["out_tok_s"] * s.clock - s.output_tokens) < 1e-6)

print("6c. utilisation: useful compute excludes swap and recompute, GPU utilisation includes them")
s, b, a = pair("recompute", 100, 200.0)
r = summarize(s)
check(f"useful {r['useful_compute_frac']:.3f}, GPU {r['gpu_util_frac']:.3f}, recompute {r['recompute_time_s']:.1f} s",
      abs((r["gpu_util_frac"] - r["useful_compute_frac"]) * s.clock - s.recompute_time) < 1e-9
      and r["preempt_time_s"] == r["swap_time_s"] + r["recompute_time_s"])

# ------------------------------------------------------------------------------------------------
print("7. the interval gap includes the service delivered in the first iteration of an interval")
cs = [Client(0, "short", *SHORT, concurrency=2), Client(1, "long", *LONG, concurrency=2)]
s = Sim(cs, "b2", cost, pool_pages=528, horizon_s=0.1).run()
g = interval_gap(s, "gpu", "queued")
expected = cost.prefill_s(SHORT[0])         # only the short request is admitted; its prefill is the whole difference
check(f"one iteration, both queued throughout: gap {g:.4f} GPU-s (expected {expected:.4f})",
      len(s.log) == 1 and all(s.log[0]["queued"]) and abs(g - expected) < 1e-9)

# ------------------------------------------------------------------------------------------------
print("8. determinism, and seeded request lengths")
cfg = dict(pool_pages=640, beta=0.004, T=21.0, M=64, horizon_s=300.0)
r1 = summarize(Sim(WORKLOADS["mixed"](), "b2_mem_preempt", cost, **cfg).run())
r2 = summarize(Sim(WORKLOADS["mixed"](), "b2_mem_preempt", cost, **cfg).run())
check("fixed lengths, b2_mem_preempt twice: identical summaries", strip(r1) == strip(r2))
r1 = summarize(Sim(WORKLOADS["mixed"](seed=7), "b2_mem_preempt", cost, **cfg).run())
r2 = summarize(Sim(WORKLOADS["mixed"](seed=7), "b2_mem_preempt", cost, **cfg).run())
check("seed 7, b2_mem_preempt twice: identical summaries", strip(r1) == strip(r2))


def lengths(workload, seed, mode):
    cs = WORKLOADS[workload](seed=seed)
    Sim(cs, mode, cost, **dict(cfg, horizon_s=900.0)).run()     # long enough for every client to send 2+
    return [[(q.n_p, q.n_q) for q in requests(c)] for c in cs]


for workload in ("mixed", "bursty_mixed"):
    seqs = {mode: lengths(workload, 5, mode) for mode in MODES}
    common = [min(len(seqs[m][i]) for m in MODES) for i in range(8)]
    same = all(seqs[m][i][:common[i]] == seqs["flat"][i][:common[i]] for m in MODES for i in range(8))
    check(f"{workload}, seed 5: every client's length sequence is the same in all modes (common prefix {common})",
          same and min(common) >= 2)
fixed = lengths("mixed", None, "b2")
seq5, seq6 = lengths("mixed", 5, "b2"), lengths("mixed", 6, "b2")
in_range = all(SHORT_PROMPT_RANGE[0] <= p <= SHORT_PROMPT_RANGE[1] and SHORT_OUTPUT_RANGE[0] <= o <= SHORT_OUTPUT_RANGE[1]
               for i in range(6) for p, o in seq5[i]) and \
           all(LONG_PROMPT_RANGE[0] <= p <= LONG_PROMPT_RANGE[1] and LONG_OUTPUT_RANGE[0] <= o <= LONG_OUTPUT_RANGE[1]
               for i in (6, 7) for p, o in seq5[i])
check(f"seed None gives the nominal shapes; seeds 5 and 6 differ; seeded lengths are in range {in_range}; "
      f"clients differ from each other {seq5[0][:3]} vs {seq5[1][:3]}",
      all(x == SHORT for i in range(6) for x in fixed[i]) and all(x == LONG for i in (6, 7) for x in fixed[i])
      and seq5 != seq6 and in_range and seq5[0][:3] != seq5[1][:3])
ra = summarize(Sim(WORKLOADS["mixed"](seed=5), "b2", cost, **cfg).run())
rb = summarize(Sim(WORKLOADS["mixed"](seed=6), "b2", cost, **cfg).run())
check("different seeds give different summaries", strip(ra) != strip(rb))
print("all sanity checks passed")
