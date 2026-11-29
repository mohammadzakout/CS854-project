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
    gpu      fitted GPU seconds spent on the client's requests (prefill and decode; not swap or recompute)
    mem      page-seconds: KV pages reserved, times how long they were held

Output tokens. The first output token is sampled from the logits of the last prompt position, so it leaves
at the end of the request's first prefill, that is at the end of the whole iteration that contained the
prefill (which may also hold a swap-out and other requests' prefills). Every later token takes one decode
step: a request with n_q output tokens needs one prefill and n_q - 1 decode steps, and a request with
n_q = 1 finishes at the end of its prefill. Re-prefilling the context after a recompute preemption
produces no token. Token service is credited once per token emitted, so a finished request has been
credited w_p * n_p + w_q * n_q whatever happened to it in between.

One iteration, in order:
    arrivals -> preempt -> admit -> (prefill or decode step) -> tokens leave at the iteration's end
    -> charge memory -> log -> retire (finished requests leave; closed-loop clients resubmit at once)
A prefill iteration does not advance running decodes (as in vLLM without chunked prefill); that is the
stall a short request feels when a long one is admitted.
"""

import json
import math
import os
import random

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
        """One-way copy of `pages` KV pages between GPU and host memory."""
        return pages * PAGE * self.kv_bytes_per_token / self.bandwidth


class Request:
    _next_id = 0

    def __init__(self, client, arrival, n_p, n_q):
        assert n_p >= 1 and n_q >= 1
        self.id = Request._next_id
        Request._next_id += 1
        self.client = client
        self.arrival = arrival          # when the client could first have sent it (see Client.submit_if_needed)
        self.n_p, self.n_q = n_p, n_q
        self.done = 0                   # output tokens produced so far; the first one comes out of the prefill
        self.state = "pending"          # pending -> waiting -> running -> finished  (running -> waiting again if preempted)
        self.t_admit = None             # start of the iteration in which it was first admitted
        self.t_first_token = None       # end of that iteration: the first output token. TTFT is measured here.
        self.t_second_token = None      # end of its first decode step
        self.t_last_token = None        # time of the latest output token
        self.max_token_gap = 0.0        # largest time between two consecutive output tokens (0 if n_q == 1)
        self.t_finish = None
        self.done_at_admit = 0          # output tokens it had at its latest (re)admission, for protect_tokens
        self.preempted = False          # True between a preemption and the readmission that repairs it
        self.kv_on_cpu = False          # True after a swap-out; readmission pays the swap-in
        self.preempted_for = None       # the client whose request triggered the preemption (for charge="admitted")
        self.t_preempted = None         # clock at the last preemption, until readmission
        self.suspended = 0.0            # seconds spent swapped out or dropped, over the request's life

    @property
    def ctx(self):
        """Tokens of KV the request holds: its prompt plus the output tokens produced so far."""
        return self.n_p + self.done

    @property
    def kv_pages(self):
        """Pages its KV actually fills; this is what a swap copies."""
        return math.ceil(self.ctx / PAGE)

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
    seconds out of every `period`.

    Request lengths are n_p, n_q for every request when seed is None. With a seed, each request draws its
    prompt and output length uniformly from p_range and q_range (inclusive) from the client's own random
    generator, seeded with (seed, client id), at the moment the request is created. So with the same seed
    the k-th request of a client has the same lengths under every scheduler mode."""

    def __init__(self, cid, kind, n_p, n_q, concurrency=1, limit=10 ** 9, period=None, on_s=None,
                 p_range=None, q_range=None, seed=None):
        self.id = cid
        self.kind = kind                                      # "short" or "long", for reporting only
        self.n_p, self.n_q = n_p, n_q
        self.concurrency, self.limit = concurrency, limit
        self.period, self.on_s = period, on_s
        self.p_range, self.q_range = p_range, q_range
        self.rng = None
        if seed is not None:
            assert p_range is not None and q_range is not None
            self.rng = random.Random(f"{seed}:{cid}")
        self.created = 0
        self.counter = 0.0                                    # the virtual token counter
        self.waiting = []                                     # submitted, not in the batch
        self.running = []
        self.finished = []
        self.freed = [0.0] * concurrency                      # when each free in-flight slot became free
        self.service = {"tokens": 0.0, "gpu": 0.0, "mem": 0.0}

    def active(self):
        return bool(self.waiting or self.running)

    def is_on(self, clock):
        return self.period is None or (clock % self.period) < self.on_s

    def window_start(self, clock):
        """Start of the on-window that contains `clock` (0 for a client that is always on)."""
        return 0.0 if self.period is None else (clock // self.period) * self.period

    def next_on(self, clock):
        """When this client will next submit something, or None if never."""
        if self.created >= self.limit:
            return None
        if self.is_on(clock):
            return clock
        return (clock // self.period + 1) * self.period

    def lengths(self):
        if self.rng is None:
            return self.n_p, self.n_q
        n_p = self.rng.randint(*self.p_range)
        n_q = self.rng.randint(*self.q_range)
        return n_p, n_q

    def submit_if_needed(self, clock):
        """Closed loop: top up to `concurrency` requests in flight while on and under the limit.

        The simulator only looks at clients between iterations, so it can notice a bursty client's window
        long after the window opened. The request's arrival is therefore stamped with the time the client
        could first have sent it: the later of when its slot became free and when the current on-window
        opened. For an always-on client that is `clock` itself."""
        new = []
        while (self.is_on(clock) and self.created < self.limit
               and len(self.waiting) + len(self.running) < self.concurrency):
            free_since = self.freed.pop(0)
            r = Request(self, max(free_since, self.window_start(clock)), *self.lengths())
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
    """lift: which clients VTC's counter lift (Algorithm 2, lines 7-13) applies to; see lift_floor().
    protect_tokens: a running request can only be preempted once it has produced at least this many output
    tokens since its latest admission or readmission (0: always eligible)."""

    def __init__(self, clients, mode, cost, pool_pages=1024, beta=0.0, T=float("inf"), M=0,
                 charge="preempted", preempt_kind="swap", lift="closed_loop", protect_tokens=0,
                 horizon_s=300.0):
        assert mode in ("flat", "b2", "b2_preempt", "b2_mem", "b2_mem_preempt")
        assert charge in ("preempted", "admitted", "none")
        assert preempt_kind in ("swap", "recompute")
        assert lift in ("closed_loop", "paper")
        self.clients, self.mode, self.cost = clients, mode, cost
        self.gpu = GPU(pool_pages)
        self.beta, self.T, self.M = beta, T, M
        self.charge, self.preempt_kind = charge, preempt_kind
        self.lift, self.protect_tokens = lift, protect_tokens
        self.horizon = horizon_s
        self.clock = 0.0
        self.iterations = 0
        self.last_left = None           # client of the most recently admitted request (the last to leave Q)
        # Monotone work counters: they only grow, whatever state a request is in when the run ends.
        self.prompt_tokens = 0          # prompt tokens prefilled for the first time (recompute not counted)
        self.output_tokens = 0          # output tokens emitted
        self.prefill_time = 0.0         # GPU seconds of first-time prefills
        self.decode_time = 0.0          # GPU seconds of decode steps
        self.swap_time = 0.0            # GPU seconds copying KV out and back in because of preemption
        self.recompute_time = 0.0       # GPU seconds re-prefilling dropped KV because of preemption
        self.preemptions = 0
        self.preempt_early = 0          # preemptions whose victim had produced only its prefill token
        self.log = []                   # one dict per iteration, used by metrics.py

    @property
    def preempt_time(self):
        """GPU seconds spent swapping or recomputing because of preemption."""
        return self.swap_time + self.recompute_time

    # ---- helpers -------------------------------------------------------------------------------
    def uses_gpu_cost(self):
        return self.mode != "flat"

    def uses_mem(self):
        return "mem" in self.mode

    def uses_preempt(self):
        return "preempt" in self.mode

    def active_clients(self):
        return [c for c in self.clients if c.active()]

    def next_client(self):
        """The client admit() serves next: the smallest counter among clients with a waiting request,
        ties to the client listed first. None if nobody is waiting."""
        candidates = [c for c in self.clients if c.waiting]
        return min(candidates, key=lambda k: k.counter) if candidates else None

    def charge_counter(self, client, amount):
        client.counter += amount

    def pay_preemption(self, victim, amount):
        """Who pays for the preemption overhead: the preempted client, the admitted one, or nobody."""
        if victim.kv_on_cpu:
            self.swap_time += amount
        else:
            self.recompute_time += amount
        if self.charge == "preempted":
            victim.client.counter += amount
        elif self.charge == "admitted" and victim.preempted_for is not None:
            victim.preempted_for.counter += amount

    def emit(self, r, t):
        """Request r produces one output token at time t."""
        r.done += 1
        self.output_tokens += 1
        r.client.service["tokens"] += W_Q
        if r.t_last_token is None:
            r.t_first_token = t
        else:
            r.max_token_gap = max(r.max_token_gap, t - r.t_last_token)
        if r.done == 2:
            r.t_second_token = t
        r.t_last_token = t

    # ---- arrivals and the counter lift ---------------------------------------------------------
    def lift_floor(self, c, resubmit):
        """The counter a submission by client c is lifted to (None: no lift). VTC's lift keeps a client
        that comes back from idle from cashing in the time it was away.

        lift="paper", the letter of Algorithm 2: if c has no request in the waiting queue Q, it is lifted
        to the smallest counter among the clients with a request in Q; if Q is empty, to the counter of the
        last client that left Q (the client of the most recently admitted request). Applies at every
        submission, including the immediate resubmission of a closed-loop client.

        lift="closed_loop", the project's variant: a client with a request waiting OR running counts as
        backlogged, and a closed-loop client that resubmits the instant its request finishes (retire()) is
        never idle and never lifted. An idle client returning is lifted to the smallest counter among the
        active clients."""
        if self.lift == "paper":
            if c.waiting:
                return None
            queued = [k.counter for k in self.clients if k.waiting]
            if queued:
                return min(queued)
            return self.last_left.counter if self.last_left is not None else None
        if resubmit or c.active():
            return None
        active = [k.counter for k in self.clients if k.active()]
        return min(active) if active else None

    def submit(self, c, resubmit=False):
        """Every submission goes through here: top client c up to its concurrency, then apply the lift.
        Clients are visited in list order, so each arrival sees the queue left by the previous one."""
        floor = self.lift_floor(c, resubmit)
        new = c.submit_if_needed(self.clock)
        if new and floor is not None:
            c.counter = max(c.counter, floor)
        return new

    # ---- the steps of one iteration ------------------------------------------------------------
    def arrivals(self):
        for c in self.clients:
            self.submit(c)

    def should_preempt(self):
        """Appendix C.3 rule. lo is the client admit() would serve next, hi the largest-counter active
        client. Preempt when the counter gap exceeds T, lo's head request does not fit, and hi runs a
        request bigger than M pages that has produced at least protect_tokens tokens since its latest
        (re)admission. Returns the victim (the largest such request) or None."""
        lo = self.next_client()
        if lo is None:
            return None
        hi = max(self.active_clients(), key=lambda c: c.counter)
        if hi is lo or hi.counter - lo.counter <= self.T:
            return None
        if lo.waiting[0].pages_needed <= self.gpu.free_pages():
            return None                               # it fits anyway, no need to evict anyone
        victims = [r for r in hi.running
                   if r.pages > self.M and r.done - r.done_at_admit >= self.protect_tokens]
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
        if victim.done <= 1:
            self.preempt_early += 1
        c = victim.client
        self.gpu.running.remove(victim)
        c.running.remove(victim)
        victim.state = "waiting"
        victim.preempted = True
        victim.t_preempted = self.clock
        c.waiting.insert(0, victim)                   # it goes back to the head of its client's queue
        if self.preempt_kind == "swap":
            victim.kv_on_cpu = True
            cost = self.cost.swap_s(victim.kv_pages)  # copy out what it holds; copy back in on readmission
        else:
            victim.kv_on_cpu = False
            cost = 0.0                                # recompute: drop the KV; the prefill is paid on readmission
        self.pay_preemption(victim, cost)
        return cost

    def admit(self):
        """Smallest counter first, head-of-line request, while it fits. The prefill charge lands on the
        counter at admission (as in VTC), so the next pick already sees it. Returns (admitted, seconds)."""
        admitted, t = [], 0.0
        while True:
            c = self.next_client()
            if c is None:
                break
            r = c.waiting[0]
            if r.pages_needed > self.gpu.free_pages():
                break                                 # head-of-line blocking, as in VTC
            c.waiting.pop(0)
            self.last_left = c
            r.state = "running"
            r.done_at_admit = r.done
            c.running.append(r)
            self.gpu.running.append(r)
            admitted.append(r)
            if r.t_admit is None:
                r.t_admit = self.clock
            if r.preempted:
                # back from a preemption: swap-in or recompute, paid by the `charge` switch, no service, no token
                cost = self.cost.swap_s(r.kv_pages) if r.kv_on_cpu else self.cost.prefill_s(r.ctx)
                self.pay_preemption(r, cost)
                r.kv_on_cpu = False
                r.preempted = False
                r.suspended += self.clock - r.t_preempted
                r.t_preempted = None
                t += cost
            else:
                p = self.cost.prefill_s(r.n_p)
                t += p
                self.prefill_time += p
                self.prompt_tokens += r.n_p
                c.service["tokens"] += W_P * r.n_p
                c.service["gpu"] += p
                self.charge_counter(c, p if self.uses_gpu_cost() else W_P * r.n_p)
        return admitted, t

    def prefill_iteration(self, admitted, end):
        """The admitted requests are prefilled; running decodes stall for the whole iteration. A request
        whose first prefill this was produces its first output token at the iteration's end. The GPU modes
        already charged that token's compute with the prefill; flat charges it w_q here."""
        for r in admitted:
            if r.t_first_token is None:
                self.emit(r, end)
                if not self.uses_gpu_cost():
                    self.charge_counter(r.client, W_Q)

    def decode_iteration(self, start):
        """One output token for every running request; the step starts at `start` (after any swap-out).
        Returns the step's duration."""
        running = self.gpu.running
        t = self.cost.decode_step_s([r.ctx for r in running])
        self.decode_time += t
        for r in running:
            c = r.client
            share = self.cost.decode_share_s(r.ctx, len(running))
            c.service["gpu"] += share
            self.charge_counter(c, share if self.uses_gpu_cost() else W_Q)
            self.emit(r, start + t)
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
                c = r.client
                r.state = "finished"
                r.t_finish = self.clock
                self.gpu.running.remove(r)
                c.running.remove(r)
                c.finished.append(r)
                c.freed.append(self.clock)
                # A closed-loop client sends its next request the moment this one finishes. Under
                # lift="closed_loop" it is therefore never idle and never lifted; without this, clients that
                # finish in the same iteration would all look idle for one instant and be lifted to the
                # busiest client's counter.
                self.submit(c, resubmit=True)

    def record(self, start, t, overhead):
        """State during the iteration that just ran: stamped with its start time, before retiring."""
        self.log.append({
            "t": start, "dt": t,
            "overhead": overhead,                                   # swap or recompute seconds inside dt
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
        start, overhead_before = self.clock, self.preempt_time
        t = 0.0
        if self.uses_preempt():
            t += self.preempt()
        admitted, t_admit = self.admit()
        if admitted:
            t += t_admit
            self.prefill_iteration(admitted, start + t)
        elif self.gpu.running:
            t += self.decode_iteration(start + t)
        elif t == 0.0:
            # nothing to do: jump to the next time a client will submit, but not past the horizon
            nxt = min((x for x in (c.next_on(self.clock) for c in self.clients) if x is not None), default=None)
            if nxt is None or nxt <= self.clock:
                return False
            self.clock = min(nxt, self.horizon)
            return True
        self.charge_memory(t)
        self.clock = start + t
        self.record(start, t, self.preempt_time - overhead_before)
        self.retire()
        self.iterations += 1
        return True

    def run(self):
        while self.clock < self.horizon:
            if not self.iteration():
                break
        return self
