#!/usr/bin/env python3
"""Checks the simulator must pass before any experiment is believed.  python sim/test_sanity.py

Rewritten November 28 after the audit: the old check 3b ("a bursty client comes back lifted") only asserted
that a request finished, in a run where no lift happened; the old check 4 compared one field. Both are
replaced, and the bookkeeping invariants the audit verified by hand are now asserted here."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from sim import Sim, Cost, Client, W_P, W_Q           # noqa: E402
from workloads import WORKLOADS, backlog, SHORT, LONG   # noqa: E402
from metrics import summarize                           # noqa: E402

cost = Cost()
H = 60.0
MODES = ("flat", "b2", "b2_preempt", "b2_mem", "b2_mem_preempt")


def check(name, ok, detail=""):
    print(f"  [{'ok' if ok else 'FAIL'}] {name} {detail}")
    if not ok:
        sys.exit(1)


def strip(r):
    """The summary without its labels, with NaN (no finished request of a kind) made comparable."""
    return {k: ("nan" if isinstance(v, float) and v != v else v) for k, v in r.items() if k not in ("label", "mode")}


print("1. uniform short: all five modes give the same service to everyone")
ref = None
for mode in MODES:
    s = Sim(WORKLOADS["uniform_short"](H), mode, cost, pool_pages=1024, beta=0.01, T=5.0, M=100, horizon_s=H).run()
    r = summarize(s)
    check(f"{mode}: finished {r['finished_short']}, gap_tokens {r['gap_tokens']:.0f}, preemptions {r['preemptions']}",
          r["preemptions"] == 0 and (ref is None or abs(r["finished_short"] - ref) <= 8), "")
    ref = ref or r["finished_short"]

print("2. one client alone: counter equals its own service, in the units the mode charges")
for mode, key in (("flat", "tokens"), ("b2", "gpu")):
    c = backlog(0, "short", *SHORT, 50)
    s = Sim([c], mode, cost, pool_pages=1024, horizon_s=H).run()
    check(f"{mode}: counter {c.counter:.3f} vs service_{key} {c.service[key]:.3f}", abs(c.counter - c.service[key]) < 1e-6)

print("2b. a closed-loop client next to a long client is never lifted: counter equals its own charges")
cs = WORKLOADS["mixed"](H)
s = Sim(cs, "b2", cost, pool_pages=640, horizon_s=H).run()
shorts = [c for c in cs if c.kind == "short"]
check(f"short counters {[round(c.counter, 2) for c in shorts[:3]]} vs their GPU service {[round(c.service['gpu'], 2) for c in shorts[:3]]}",
      all(abs(c.counter - c.service["gpu"]) < 1e-6 for c in shorts))

print("2c. a client that is genuinely idle is lifted to the minimum active counter when it returns")
busy = backlog(0, "short", *SHORT, 10 ** 6)                                # always has work
idle = Client(1, "short", *SHORT, concurrency=1, limit=2, period=1000.0, on_s=1.0)   # one request at t=0, one at t=1000
s = Sim([busy, idle], "b2", cost, pool_pages=1024, horizon_s=1010.0).run()
second = idle.finished[1] if len(idle.finished) > 1 else None
check(f"idle client: service {idle.service['gpu']:.2f} GPU-s, counter {idle.counter:.1f}; busy client counter {busy.counter:.1f}",
      second is not None and idle.counter > idle.service["gpu"] + 100 and idle.counter <= busy.counter + 1e-6)

print("3. a request bigger than the pool is never admitted and the loop ends")
c = backlog(0, "long", *LONG, 3)
s = Sim([c], "b2", cost, pool_pages=100, horizon_s=H).run()
check(f"finished {len(c.finished)}, iterations {s.iterations}", len(c.finished) == 0 and s.iterations == 0)

print("3b. bursty long clients are idle between bursts, are lifted when they return, and still get served")
cs = WORKLOADS["bursty_mixed"](H)
s = Sim(cs, "b2", cost, pool_pages=640, horizon_s=900.0).run()
longs = [c for c in cs if c.kind == "long"]
check(f"long clients finished {[len(c.finished) for c in longs]}, counter minus own service {[round(c.counter - c.service['gpu'], 1) for c in longs]}",
      all(len(c.finished) > 0 for c in longs) and any(c.counter > c.service["gpu"] + 1.0 for c in longs))

print("4. T = infinity: the preempt modes reproduce the non-preempt modes on every summary field and every counter")
for a, b in (("b2", "b2_preempt"), ("b2_mem", "b2_mem_preempt")):
    ca, cb = WORKLOADS["mixed"](H), WORKLOADS["mixed"](H)
    ra = summarize(Sim(ca, a, cost, pool_pages=640, beta=0.01, horizon_s=H).run())
    rb = summarize(Sim(cb, b, cost, pool_pages=640, beta=0.01, T=float("inf"), M=64, horizon_s=H).run())
    same_summary = strip(ra) == strip(rb)
    same_clients = all(abs(x.counter - y.counter) < 1e-9 and x.service == y.service for x, y in zip(ca, cb))
    diffs = [k for k in strip(ra) if strip(ra)[k] != strip(rb).get(k)]
    check(f"{a} vs {b}: differing fields {diffs}", same_summary and same_clients)

print("5. mixed with a small pool: preemption actually happens when T is small")
cs = WORKLOADS["mixed"](300.0)
s = Sim(cs, "b2_mem_preempt", cost, pool_pages=640, beta=0.01, T=1.0, M=64, horizon_s=300.0).run()
r = summarize(s)
check(f"preemptions {r['preemptions']}, preempt time {r['preempt_time_s']:.2f} s", r["preemptions"] > 0)

print("5b. a preempted request still produces exactly n_q tokens, and its TTFT is at or after its prefill end")
cs = WORKLOADS["mixed"](600.0)
s = Sim(cs, "b2_preempt", cost, pool_pages=640, T=cost.prefill_s(LONG[0]), M=64, horizon_s=600.0).run()
pre = [q for c in cs for q in c.finished if q.suspended > 0]
check(f"{len(pre)} finished requests were preempted; tokens {sorted(set(q.done for q in pre))} vs n_q {sorted(set(q.n_q for q in pre))}",
      len(pre) > 0 and all(q.done == q.n_q and q.t_token >= q.t_first for q in pre))

print("6. bookkeeping on every mode of the mixed workload, 300 s")
for mode in MODES:
    cs = WORKLOADS["mixed"](300.0)
    s = Sim(cs, mode, cost, pool_pages=640, beta=0.004, T=cost.prefill_s(LONG[0]), M=64, horizon_s=300.0).run()
    gpu = sum(c.service["gpu"] for c in cs)
    pages_ok = all(sum(row["pages"]) <= 640 for row in s.log)
    mem = sum(c.service["mem"] for c in cs)
    mem_expected = sum(sum(row["pages"]) * row["dt"] for row in s.log)
    # a preempted request sits in c.waiting with its prefill already charged, so all three lists count
    tokens_ok = all(abs(c.service["tokens"] - (W_P * sum(q.n_p for q in c.finished + c.running + c.waiting if q.t_admit is not None)
                                               + W_Q * sum(q.done for q in c.finished + c.running + c.waiting))) < 1e-6 for c in cs)
    # every client gets served: in 300 s the combined mode has not finished a long request yet (it parks them),
    # so the test is "every client was admitted at least once", and run_all's 1,800 s runs show the finished counts
    everyone = all(any(q.t_admit is not None for q in c.finished + c.running + c.waiting) for c in cs)
    check(f"{mode}: GPU service {gpu:.3f} = prefill + decode {s.prefill_time + s.decode_time:.3f}; pages <= pool {pages_ok}; "
          f"page-seconds {mem:.0f} = {mem_expected:.0f}; token service matches; every client admitted {everyone}",
          abs(gpu - s.prefill_time - s.decode_time) < 1e-6 and pages_ok and abs(mem - mem_expected) < 1e-6 and tokens_ok and everyone)

print("7. two runs of the same configuration give the same summary")
r1 = summarize(Sim(WORKLOADS["mixed"](300.0), "b2_mem_preempt", cost, pool_pages=640, beta=0.004, T=21.0, M=64, horizon_s=300.0).run())
r2 = summarize(Sim(WORKLOADS["mixed"](300.0), "b2_mem_preempt", cost, pool_pages=640, beta=0.004, T=21.0, M=64, horizon_s=300.0).run())
check("b2_mem_preempt twice", strip(r1) == strip(r2))
print("all sanity checks passed")
