#!/usr/bin/env python3
"""Iteration-level simulator of a VTC scheduler with a KV memory pool.

The model is never run. Every iteration's duration comes from results/cost.json, which was fitted to
Ollama measurements (measure/fit_cost.py). What is simulated: the scheduler decision, the counters, the
memory pool, and preemption.

Five modes (the five configurations of the proposal):
    flat            counter charges tokens (w_p per prompt token, w_q per output token), as in the VTC paper
    b2              counter charges fitted GPU seconds (the Appendix B.2 idea on our hardware)
    b2_preempt      b2 + the Appendix C.3 preemption rule
    b2_mem          b2 + beta * pages held * seconds held  (the memory term, our idea 1)
    b2_mem_preempt  both

Service is recorded under three definitions for every client, whatever the mode charges:
    tokens   w_p * prompt tokens + w_q * output tokens
    gpu      fitted GPU seconds spent on the client's requests
    mem      page-seconds: KV pages held, times how long they were held

One iteration, in order:  arrivals -> preempt -> admit -> (prefill or decode step) -> charge -> retire -> log.
A prefill iteration does not advance running decodes (as in vLLM without chunked prefill); that is the
stall a short request feels when a long one is admitted.
"""

import json
import math
import os

PAGE = 16                 # tokens per KV page
W_P, W_Q = 1.0, 2.0       # VTC's default token weights (prompt, output)

HERE = os.path.dirname(os.path.abspath(__file__))
COST_JSON = os.path.join(HERE, "..", "results", "cost.json")


class Cost:
    """The fitted cost model. prefill_s(n) and decode_ms(ctx) are the two lines from fit_cost.py."""

    def __init__(self, path=COST_JSON, bandwidth_gbps=25.0, shared=True):
        j = json.load(open(path))
        p, d = j["prefill_s"], j["decode_ms"]
        self.a, self.b, self.c = p["a"], p["b"], p["c"]
        self.d, self.e = d["d"], d["e"]
        self.kv_bytes_per_token = j["kv_bytes_per_token"]
        self.bandwidth = bandwidth_gbps * 1e9
        # shared=True: the fixed step cost d is paid once per batch (a server GPU reads the weights once per
        # step; the convention of the paper's Appendix B.2). shared=False: every sequence pays d (additive
        # batching, the pessimistic end; the laptop measured worse than that). Used as a sensitivity check.
        self.shared = shared

    def prefill_s(self, n):
        return self.a + self.b * n + self.c * n * n

    def decode_step_s(self, contexts):
        """One decode iteration for a batch: weights are read once (d), every request's KV is read (e * ctx)."""
        fixed = self.d if self.shared else self.d * len(contexts)
        return (fixed + self.e * sum(contexts)) / 1000.0

    def decode_share_s(self, ctx, batch_size):
        """The part of a decode iteration attributable to one request."""
        fixed = self.d / batch_size if self.shared else self.d
        return (fixed + self.e * ctx) / 1000.0

    def swap_s(self, pages):
        return pages * PAGE * self.kv_bytes_per_token / self.bandwidth


class Request:
    _next_id = 0

    def __init__(self, client, arrival, n_p, n_q):
        self.id = Request._next_id
        Request._next_id += 1
        self.client = client
        self.arrival = arrival
        self.n_p, self.n_q = n_p, n_q
        self.done = 0                   # output tokens produced so far
        self.state = "pending"          # pending -> waiting -> running -> finished  (running -> waiting again if preempted)
        self.t_admit = None             # time of first admission
        self.t_first = None             # end of the prefill (the hatched part of the Gantt chart)
        self.t_token = None             # end of the first decode step: the first output token. TTFT is measured here.
        self.t_finish = None
        self.preempted = False          # True between a preemption and the readmission that repairs it
        self.kv_on_cpu = False          # True after a swap-out; readmission pays the swap-in
        self.preempted_for = None       # the client whose request triggered the preemption (for charge="admitted")
        self.t_preempted = None         # clock at the last preemption, until readmission
        self.suspended = 0.0            # seconds spent swapped out or dropped, over the request's life

    @property
    def ctx(self):
        return self.n_p + self.done

    @property
    def pages_needed(self):
        """Pages reserved for the whole life of the request: prompt plus the output limit the client asked
        for (max_tokens). Reserving up front keeps the pool from overflowing while outputs grow."""
        return math.ceil((self.n_p + self.n_q) / PAGE)

    @property
    def pages(self):
        return self.pages_needed if self.state == "running" else 0


class Client:
    """A closed-loop client: it keeps `concurrency` requests in flight and submits the next one the
    moment one finishes (the usual serving-benchmark client). A bursty client is only "on" for `on_s`
    seconds out of every `period`."""

    def __init__(self, cid, kind, n_p, n_q, concurrency=1, limit=10 ** 9, period=None, on_s=None):
        self.id = cid
        self.kind = kind                                      # "short" or "long", for reporting only
        self.n_p, self.n_q = n_p, n_q
        self.concurrency, self.limit = concurrency, limit
        self.period, self.on_s = period, on_s
        self.created = 0
        self.counter = 0.0                                    # the virtual token counter
        self.waiting = []                                     # submitted, not in the batch
        self.running = []
        self.finished = []
        self.service = {"tokens": 0.0, "gpu": 0.0, "mem": 0.0}

    def active(self):
        return bool(self.waiting or self.running)

    def is_on(self, clock):
        return self.period is None or (clock % self.period) < self.on_s

    def next_on(self, clock):
        """When this client will next submit something, or None if never."""
        if self.created >= self.limit:
            return None
        if self.is_on(clock):
            return clock
        return (clock // self.period + 1) * self.period

    def submit_if_needed(self, clock):
        """Closed loop: top up to `concurrency` requests in flight while on and under the limit."""
        new = []
        while (self.is_on(clock) and self.created < self.limit
               and len(self.waiting) + len(self.running) < self.concurrency):
            r = Request(self, clock, self.n_p, self.n_q)
            r.state = "waiting"
            self.created += 1
            self.waiting.append(r)
            new.append(r)
        return new


class GPU:
    def __init__(self, total_pages):
        self.total_pages = total_pages
        self.running = []

    def free_pages(self):
        return self.total_pages - sum(r.pages for r in self.running)


class Sim:
    def __init__(self, clients, mode, cost, pool_pages=1024, beta=0.0, T=float("inf"), M=0,
                 charge="preempted", preempt_kind="swap", horizon_s=300.0):
        assert mode in ("flat", "b2", "b2_preempt", "b2_mem", "b2_mem_preempt")
        assert charge in ("preempted", "admitted", "none")
        assert preempt_kind in ("swap", "recompute")
        self.clients, self.mode, self.cost = clients, mode, cost
        self.gpu = GPU(pool_pages)
        self.beta, self.T, self.M = beta, T, M
        self.charge, self.preempt_kind = charge, preempt_kind
        self.horizon = horizon_s
        self.clock = 0.0
        self.iterations = 0
        self.preemptions = 0
        self.preempt_zero_token = 0     # preemptions whose victim had produced no output token yet
        self.preempt_time = 0.0         # GPU seconds spent swapping or recomputing because of preemption
        self.prefill_time = 0.0
        self.decode_time = 0.0
        self.log = []                   # one dict per iteration, used by metrics.py

    # ---- helpers -------------------------------------------------------------------------------
    def uses_gpu_cost(self):
        return self.mode != "flat"

    def uses_mem(self):
        return "mem" in self.mode

    def uses_preempt(self):
        return "preempt" in self.mode

    def active_clients(self):
        return [c for c in self.clients if c.active()]

    def charge_counter(self, client, amount):
        client.counter += amount

    def pay_preemption(self, victim, amount):
        """Who pays for the preemption overhead: the preempted client, the admitted one, or nobody."""
        self.preempt_time += amount
        if self.charge == "preempted":
            victim.client.counter += amount
        elif self.charge == "admitted" and victim.preempted_for is not None:
            victim.preempted_for.counter += amount

    # ---- the seven steps -----------------------------------------------------------------------
    def arrivals(self):
        """VTC's counter lift (Algorithm 2, lines 7-13): a client coming back from idle cannot cash in the
        time it was away. Two deliberate deviations from the letter of the algorithm, both declared in the
        talk and the report: (a) a client with a running request counts as backlogged, not only one with a
        request in the waiting queue; (b) a closed-loop client resubmits in the same instant its previous
        request finishes (see retire()), so it is never idle and never lifted. Applying the lift at every
        resubmission would hand the long clients about half the GPU under every configuration."""
        active_counters = [c.counter for c in self.active_clients()]
        for c in self.clients:
            was_idle = not c.active()
            c.submit_if_needed(self.clock)
            if was_idle and c.waiting and active_counters:
                c.counter = max(c.counter, min(active_counters))

    def should_preempt(self):
        """Appendix C.3 rule: a large service gap, the waiting request does not fit, and the max-counter
        client holds a big request. Returns the victim or None."""
        active = self.active_clients()
        if len(active) < 2:
            return None
        lo = min(active, key=lambda c: c.counter)
        hi = max(active, key=lambda c: c.counter)
        if hi.counter - lo.counter <= self.T or not lo.waiting:
            return None
        if lo.waiting[0].pages_needed <= self.gpu.free_pages():
            return None                               # it fits anyway, no need to evict anyone
        victims = [r for r in hi.running if r.pages > self.M]
        if not victims:
            return None
        victim = max(victims, key=lambda r: r.pages)
        victim.preempted_for = lo
        return victim

    def preempt(self):
        victim = self.should_preempt()
        if victim is None:
            return 0.0
        self.preemptions += 1
        if victim.done == 0:
            self.preempt_zero_token += 1
        c = victim.client
        self.gpu.running.remove(victim)
        c.running.remove(victim)
        victim.state = "waiting"
        victim.preempted = True
        victim.t_preempted = self.clock
        c.waiting.insert(0, victim)                   # it goes back to the head of its client's queue
        if self.preempt_kind == "swap":
            cost = self.cost.swap_s(victim.pages_needed)   # copy out; copy back in is paid on readmission
            victim.kv_on_cpu = True
        else:
            cost = 0.0                                # recompute: just drop the KV; the prefill is paid on readmission
            victim.kv_on_cpu = False
        self.pay_preemption(victim, cost)
        return cost

    def admit(self):
        """Smallest counter first, head-of-line request, while it fits. The prefill charge lands on the
        counter at admission (as in VTC), so the next pick already sees it. Returns (admitted, seconds)."""
        admitted, t = [], 0.0
        while True:
            candidates = [c for c in self.clients if c.waiting]
            if not candidates:
                break
            c = min(candidates, key=lambda k: k.counter)
            r = c.waiting[0]
            if r.pages_needed > self.gpu.free_pages():
                break                                 # head-of-line blocking, as in VTC
            c.waiting.pop(0)
            r.state = "running"
            c.running.append(r)
            self.gpu.running.append(r)
            admitted.append(r)
            if r.t_admit is None:
                r.t_admit = self.clock
            if r.preempted:
                # coming back from a preemption: swap-in or recompute, paid by the `charge` switch, no service
                cost = self.cost.swap_s(r.pages_needed) if r.kv_on_cpu else self.cost.prefill_s(r.ctx)
                r.kv_on_cpu = False
                r.preempted = False
                r.suspended += self.clock - r.t_preempted
                r.t_preempted = None
                self.pay_preemption(r, cost)
                t += cost
            else:
                p = self.cost.prefill_s(r.n_p)
                t += p
                self.prefill_time += p
                c.service["tokens"] += W_P * r.n_p
                c.service["gpu"] += p
                self.charge_counter(c, p if self.uses_gpu_cost() else W_P * r.n_p)
        return admitted, t

    def prefill_iteration(self, admitted, t):
        """The admitted requests are prefilled; running decodes stall for the whole iteration."""
        for r in admitted:
            if r.t_first is None:
                r.t_first = self.clock + t
        return t

    def decode_iteration(self):
        """One output token for every running request."""
        running = self.gpu.running
        t = self.cost.decode_step_s([r.ctx for r in running])
        self.decode_time += t
        for r in running:
            c = r.client
            share = self.cost.decode_share_s(r.ctx, len(running))
            c.service["tokens"] += W_Q
            c.service["gpu"] += share
            self.charge_counter(c, share if self.uses_gpu_cost() else W_Q)
            if r.done == 0:
                r.t_token = self.clock + t        # the first output token leaves at the end of this step
            r.done += 1
        return t

    def charge_memory(self, t):
        """Page-seconds for every running request; charged to the counter only in the mem modes."""
        for r in self.gpu.running:
            ps = r.pages * t
            r.client.service["mem"] += ps
            if self.uses_mem():
                self.charge_counter(r.client, self.beta * ps)

    def retire(self):
        for r in list(self.gpu.running):
            if r.done >= r.n_q:
                r.state = "finished"
                r.t_finish = self.clock
                self.gpu.running.remove(r)
                r.client.running.remove(r)
                r.client.finished.append(r)
                # A closed-loop client sends its next request the moment this one finishes, so it is never
                # idle and VTC's counter lift does not apply to it. Without this, clients that finish in the
                # same iteration all look idle for one instant and get lifted to the busiest client's counter.
                r.client.submit_if_needed(self.clock)

    def record(self, t):
        """State during the iteration that just ran: stamped with its start time, before retiring."""
        self.log.append({
            "t": self.clock - t, "dt": t,
            "counter": [c.counter for c in self.clients],
            "active": [c.active() for c in self.clients],
            "queued": [bool(c.waiting) for c in self.clients],     # has a request in Q, the paper's "backlogged"
            "tokens": [c.service["tokens"] for c in self.clients],
            "gpu": [c.service["gpu"] for c in self.clients],
            "mem": [c.service["mem"] for c in self.clients],
            "pages": [sum(r.pages for r in c.running) for c in self.clients],
            "free_pages": self.gpu.free_pages(),
        })

    def iteration(self):
        self.arrivals()
        t = 0.0
        if self.uses_preempt():
            t += self.preempt()
        admitted, t_prefill = self.admit()
        if admitted:
            t += self.prefill_iteration(admitted, t_prefill)
        elif self.gpu.running:
            t += self.decode_iteration()
        else:
            # nothing to do: jump to the next time a client will submit
            nxt = min((t for t in (c.next_on(self.clock) for c in self.clients) if t is not None), default=None)
            if nxt is None or nxt <= self.clock:
                return False
            self.clock = nxt
            return True
        self.charge_memory(t)
        self.clock += t
        self.record(t)
        self.retire()
        self.iterations += 1
        return True

    def run(self):
        while self.clock < self.horizon:
            if not self.iteration():
                break
        return self
