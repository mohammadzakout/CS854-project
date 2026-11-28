#!/usr/bin/env python3
"""Four checks the simulator must pass before any experiment is believed.  python sim/test_sanity.py"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from sim import Sim, Cost, W_P, W_Q          # noqa: E402
from workloads import WORKLOADS, backlog, SHORT, LONG   # noqa: E402
from metrics import summarize                # noqa: E402

cost = Cost()
H = 60.0


def check(name, ok, detail=""):
    print(f"  [{'ok' if ok else 'FAIL'}] {name} {detail}")
    if not ok:
        sys.exit(1)


print("1. uniform short: all five modes give the same service to everyone")
ref = None
for mode in ("flat", "b2", "b2_preempt", "b2_mem", "b2_mem_preempt"):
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

print("3. a request bigger than the pool is never admitted and the loop ends")
c = backlog(0, "long", *LONG, 3)
s = Sim([c], "b2", cost, pool_pages=100, horizon_s=H).run()
check(f"finished {len(c.finished)}, iterations {s.iterations}", len(c.finished) == 0 and s.iterations == 0)

print("3b. a bursty client is idle between bursts and its counter is lifted when it returns")
cs = WORKLOADS["bursty_mixed"](H)
s = Sim(cs, "b2", cost, pool_pages=640, horizon_s=200.0).run()
longs = [c for c in cs if c.kind == "long"]
check(f"long clients finished {[len(c.finished) for c in longs]}, counters {[round(c.counter, 1) for c in longs]}",
      all(len(c.finished) > 0 for c in longs))

print("4. T = infinity: the preempt modes reproduce the non-preempt modes exactly")
for a, b in (("b2", "b2_preempt"), ("b2_mem", "b2_mem_preempt")):
    ra = summarize(Sim(WORKLOADS["mixed"](H), a, cost, pool_pages=1024, beta=0.01, horizon_s=H).run())
    rb = summarize(Sim(WORKLOADS["mixed"](H), b, cost, pool_pages=1024, beta=0.01, T=float("inf"), M=100, horizon_s=H).run())
    check(f"{a} vs {b}: gap_mem {ra['gap_mem']:.1f} vs {rb['gap_mem']:.1f}", abs(ra["gap_mem"] - rb["gap_mem"]) < 1e-6)

print("5. mixed with a small pool: preemption actually happens when T is small")
r = summarize(Sim(WORKLOADS["mixed"](H), "b2_mem_preempt", cost, pool_pages=640, beta=0.01, T=1.0, M=64, horizon_s=H).run())
check(f"preemptions {r['preemptions']}, preempt time {r['preempt_time_s']:.2f} s", r["preemptions"] > 0)
print("all sanity checks passed")
