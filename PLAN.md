# Implementation plan: Memory-Aware Fair Scheduling for LLM Serving

CS 854 project, Mohammad Zakout and Xiyao Wang. Written November 26, 2026.
Project talk December 8. Report December 15. Fairness paper talk December 1 (slides due November 30).

This replaces Section 11 of the proposal notes. The question and the five configurations are unchanged.
What changed: the measurements run with Ollama on Mohammad's Mac (M1 Max, 32 GB) instead of vLLM on
the ECE GPUs, and the preemption cost is modeled from those measurements instead of measured in vLLM.
Everything is Python, numpy, matplotlib, and the Ollama HTTP API. No torch, no CUDA, no vLLM.

## Status, November 26 (evening), revised November 28: implemented, run, and in a deck

Everything below section 0 was the plan written in the morning. By the evening the code existed and the
experiments had run. What differs from the plan, and the results, in one place. The setup bullets describe
the code and data as they are after the second review of November 28; the dated notes after them are the
record of what was corrected when.

- **Clients are closed-loop**, not infinite backlogs at t = 0: a short client keeps 2 requests in flight, a
  long client 1, and resubmits the moment one finishes. Otherwise TTFT only measured queue position.
- **Request lengths are random, and every configuration runs on 20 seeds.** Each client draws every
  request's prompt and output length uniformly from its own seeded generator (short: prompt 128–384, output
  32–96 tokens; long: prompt 6,144–8,192, output 128–384), so with the same seed every mode sees the same
  requests. Seeds 0..19, 1,800 simulated seconds each. Results are mean ± sd over seeds, percentiles pooled
  over every request of every seed, and same-seed differences between modes (`results/paired.csv`). The old
  identical-length runs are kept only as `results/legacy_fixed.csv`.
- **Pool is 640 pages** (10K tokens, 1.25 GB), not 4,096: one long request plus about five short ones fill it
  (at the nominal shapes a long request reserves 528 pages, a short one 20), which is the memory-pressure
  regime the project is about. A pool sweep (560 to 1,536 pages) is in `results/sweeps.csv`; from 1,296 pages,
  where two nominal long requests and twelve short ones fit, `b2`, `b2_mem` and `b2_preempt` agree within
  0.3 long requests.
- **A request reserves pages for prompt + max output** at admission (the `max_tokens` the client sent), so the
  pool cannot overflow while outputs grow.
- **The preemption rule has three conditions**, not a cost-benefit estimate: the counter gap between the
  largest-counter active client and the client admission would seat next (smallest counter among clients
  with a waiting request) exceeds T; that client's head request does not fit; the largest-counter client runs
  a request bigger than M = 64 pages (with `protect_tokens` > 0, one that has also produced that many tokens
  since its admission; 0 by default). The largest such request is the victim. Swap copies out the KV it
  holds and back in at readmission (25 GB/s; computed, not measured); recompute drops it and re-prefills the
  prompt plus the tokens generated. The cost side shows up in the T, bandwidth and who-pays sweeps.
- **β is a reference price, not a measurement.** The value used, 0.003868 per page (counter seconds per page
  held per second), is the relative slowdown of the median decode time of a short request next to an 8K
  request in the November 26 run (`results/interference.csv`), divided by the 520 pages that request holds.
  That median is taken over a bimodal sample (requests stalled behind the long prefill and requests that were
  not). The control run on a second machine (`results/m4pro/`, M4 Pro, November 28) separates the effects:
  median decode interval of the short request 25.3 ms alone (n = 10), 41.1 ms next to a decoding 262-token
  request (n = 8), 47.9 ms next to a decoding 8K request (n = 7). About 70% of the slowdown comes from a second
  sequence being in the batch, whatever it holds; the memory-only part is 0.000518 per page, close to what the
  decode fit implies (`e·16/d`: 0.000467 for the M1 Max fit, 0.000509 for the M4 Pro). The reference β is
  about 8× that. `results/params.json` records the alternatives; the β sweep (0 to 4×, where 0.125× is close
  to the hardware-implied price) carries the finding, not the single value. One run, one machine, 7 to 10
  requests per cell.
- **T defaults to T_ref, the prefill charge of the largest long prompt**: prefill_s(8,192) = 21.74 GPU-s with
  the refitted cost. With identical lengths every long admission charged exactly T_ref and the rule tests
  `gap <= T`, so T sat on a knife edge; random prompt lengths remove the exact tie. T is swept from 0.25 to
  8 × T_ref for both preemptive modes, with swap and with recompute.
- **Measurements** (`results/profile.csv`, `results/cost.json`): the simulator is calibrated on the November 26
  M1 Max profile, refitted on November 28. Prefill a + b·n + c·n²: a = 0.0143 s, b = 2.185 ms per token,
  c = 5.70e-8 s per token². Decode d + e·ctx per decode interval: d = 22.89 ms, e = 0.668 ms per 1K tokens
  held. Mean relative error in sample 3.4% (prefill) and 4.9% (decode). That profile was taken with an
  instruction prompt and its calls stopped after 5 to 30 output tokens; the decode line is fitted per interval
  (`eval_count − 1`). A raw-mode profile on the M4 Pro with every call at its 64-token cap
  (`results/m4pro/cost.json`) gives prefill 2.26 ms per token and decode 20.64 ms + 0.66 ms per 1K held, close
  to the M1 Max fit. In a batch the simulator pays d once per step (one weight read per step, the convention of
  Appendix B.2); additive batching (every sequence pays d) and a 10× faster prefill are sweeps. On the M4 Pro
  two sequences cost 1.62× one, between the two batching models. A prefill iteration stalls every decode in the
  simulator; the Ollama server interleaves (a short request next to the long prefill saw token gaps of about
  1.8 s, not a full stall).
- **The counter lift is a declared decision.** The default `lift="closed_loop"` counts a client with a request
  waiting or running as backlogged, so a closed-loop client is never lifted. The letter of Algorithm 2
  (`lift="paper"`: lift whenever a request arrives for a client with nothing in the waiting queue) is an option
  and a sweep: under it the long clients get 0.399 to 0.497 of the GPU in the five modes, against 0.132 to
  0.333 under the default. Every share in this file depends on that choice.

**Correction, November 27.** The first results (the evening of November 26) were wrong. Closed-loop clients
resubmitted at the start of the next iteration, so clients that finished in the same iteration all looked
idle for an instant and VTC's counter lift raised them to the busiest client's counter. That handed the long
clients extra service and hid the memory term's effect. Fixed (`retire()` resubmits immediately; sanity check
2b covers it), runs lengthened to 30 simulated minutes, and TTFT now counts a request still waiting at the
end as having waited until the end.

**Correction, November 28.** An independent review of the code, the raw data and the paper (`AUDIT.md`) found
the simulator correct and three sentences of the talk wrong. TTFT is now stamped at the first decode step and
unserved requests are counted rather than averaged in; end-to-end latency and time suspended are reported;
the service gap is computed over intervals as Theorem 4.4 states it; the bursty workload now actually idles
the long clients; the sanity checks were rewritten (21); the interference script records output token
counts. The numbers below are from after this.

**Correction, November 28 (second review).** Two later reviews found problems in the experiment design, the
metrics and the interpretation that the audit did not have; the branch `fix/review-findings` fixes them
(the list, and what each changed, is the last section of `AUDIT.md`).
- One deterministic run per configuration with identical lengths kept the twelve short requests in lockstep,
  so results depended on phase accidents (in the old pool sweep at 768 pages, one preemption halved short
  TTFT, 11.4 → 5.7 s). Now: random lengths, 20 seeds, mean ± sd, pooled percentiles, paired differences.
- T was exactly one long prefill charge and the rule tests `<=`, so a change of T in the twelfth digit changed
  the `b2_preempt` results; T had been swept only for the combined mode. Now both preemptive modes are swept.
- β was called measured. It is a median over a bimodal sample, and the new control run shows that most of the
  slowdown is not memory. It is now a reference price for a policy knob.
- The first token now leaves at the end of the prefill (`n_q − 1` decode steps follow), as in real engines;
  the audit's fix had stamped it after the first decode step. TTFT alone cannot see a request parked right
  after its first token, so each request's largest inter-token gap, end-to-end p50/p95 and time suspended are
  reported next to it.
- Throughput dropped the tokens of a request swapped out when the run ended; the interval gap lost each
  interval's left endpoint; the preemption rule took the smallest counter among all active clients instead of
  the client admission would seat next. Fixed. The recompute thrash was attributed to the victim paying; the
  who-pays sweep shows it is not.
- The cost fit had a negative intercept (37% low at 149 tokens) and divided decode time by the token count
  instead of the interval count; refitted. The measurement scripts run in raw mode to the token cap, with a
  short-neighbour control.
- The lift rule and the hardware model (batching, prefill speed) are sweeps now, not footnotes.
- The sanity checks were rewritten again: 59.

Every number below this note supersedes the numbers in the notes above and in earlier versions of this file.

Results on the mixed workload (6 short clients, 2 long), 1,800 simulated seconds, 20 seeds, mean ± sd over
seeds (`results/runs.csv`). Latencies are seconds from arrival. "p95, pooled" is over all finished long requests
of the 20 seeds. "Largest token gap" is the mean over finished long requests of each request's largest gap
between two output tokens.

| Configuration | Short TTFT (s) | Short end-to-end (s) | Long TTFT (s) | Long end-to-end (s) | Long end-to-end p95, pooled (s) | Long largest token gap (s) | Long requests finished | Long clients' GPU share | Jain (GPU time) | Jain (memory-time) | Output tok/s | Preemptions |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| VTC tokens (`flat`) | 4.74 ± 0.28 | 13.17 ± 0.14 | 102 ± 3 | 124 ± 2 | 161 | 1.3 ± 0.1 | 27.95 ± 0.51 | 0.333 ± 0.004 | 0.964 ± 0.003 | 0.584 ± 0.016 | 62.2 ± 0.6 | 0 |
| B.2 GPU time (`b2`) | 3.40 ± 0.27 | 11.77 ± 0.09 | 133 ± 6 | 156 ± 4 | 225 | 1.3 ± 0.1 | 22.00 ± 0.56 | 0.259 ± 0.003 | 0.999 ± 0.000 | 0.679 ± 0.021 | 68.4 ± 0.6 | 0 |
| B.2 + preempt, swap (`b2_preempt`) | 3.47 ± 0.24 | 11.76 ± 0.10 | 107 ± 10 | 156 ± 4 | 311 | 27.6 ± 10.2 | 21.85 ± 0.67 | 0.259 ± 0.004 | 0.999 ± 0.000 | 0.678 ± 0.018 | 68.4 ± 0.7 | 4.0 ± 1.6 |
| B.2 + memory term (`b2_mem`) | 1.88 ± 0.12 | 9.96 ± 0.09 | 254 ± 10 | 274 ± 12 | 518 | 1.3 ± 0.1 | 11.65 ± 0.67 | 0.137 ± 0.007 | 0.936 ± 0.007 | 0.934 ± 0.009 | 78.5 ± 0.9 | 0 |
| B.2 + both (`b2_mem_preempt`) | 1.86 ± 0.15 | 9.92 ± 0.12 | 56 ± 8 | 329 ± 16 | 448 | 165.4 ± 10.5 | 9.90 ± 0.45 | 0.132 ± 0.008 | 0.930 ± 0.008 | 0.950 ± 0.006 | 78.7 ± 1.0 | 23.9 ± 3.2 |

Same-seed differences, treatment − baseline, mean over the 20 seeds, with the number of seeds below and above
zero (`results/paired.csv`):

- `b2 − flat`: short TTFT −1.34 s (20 lower, 0 higher); long end-to-end +31.6 s (0, 20); long GPU share
  −0.075 (20, 0).
- `b2_preempt − b2`: short TTFT +0.06 s (7, 13); short end-to-end −0.01 s (11, 9); long TTFT −25.5 s (20, 0);
  long end-to-end +0.7 s (10, 10); long GPU share +0.000 (13, 7); long largest token gap +26.3 s (0, 20);
  per-run p95 of long end-to-end +58.6 s (3, 17).
- `b2_mem − b2`: short TTFT −1.52 s (20, 0); long end-to-end +118.7 s (0, 20); long requests finished −10.35
  (20, 0); Jain memory-time +0.256 (0, 20); Jain GPU time −0.064 (20, 0).
- `b2_mem_preempt − b2_mem`: long TTFT −197.8 s (20, 0); long end-to-end +54.3 s (0, 20); long largest token
  gap +164.1 s (0, 20); short TTFT −0.02 s (12, 8).

Findings, as they stand after the second review (mixed workload, 20 seeds, unless stated):

1. **A GPU-time counter (B.2) gives each client its share; what tokens do depends on the hardware.** Long
   clients' GPU share: `flat` 0.333, `b2` 0.259 (two of eight clients: 0.250). Under the shared-step model `b2`
   also lowers short TTFT (4.74 → 3.40 s, 20 of 20 seeds) and delays the long clients (end-to-end 124 → 156 s).
   Under additive batching `flat` gives the long clients 0.186 and `b2` 0.260, and `b2` makes short TTFT worse
   than `flat` (7.67 → 11.55 s, `batching_additive`). With a 10× faster prefill and shared steps the two give
   the same share (0.250 and 0.252) and the same short TTFT (1.01 s) (`hardware`). The robust statement is
   about shares, not about whom tokens over- or under-serve.
2. **Preemption with swap (C.3) does not help the short clients and does not change completion time.** See the
   paired line above: short TTFT +0.06 s, long end-to-end +0.7 s, shares unchanged. What it changes for the long
   requests: the first token comes earlier (133 → 107 s) and is followed by a pause (mean largest token gap
   1.3 → 27.6 s, pooled p95 of that gap 1.9 → 173.7 s; 26 s suspended on average), and the tail of completion
   time grows (pooled p95 225 → 311 s). The rule is active only in a narrow band of T: at T ≥ 1.5 T_ref it never
   fires and the run equals `b2`; at 1.25 T_ref it fires 0.55 times per run; at T ≤ 0.75 T_ref it evicts
   17.7 to 22.3 requests per run, 14.6 to 20.4 of them right after their prefill token, and long end-to-end gets
   worse (166 to 168 s against 156 s). Swapping itself is cheap: 0.29 s per 30 minutes at 25 GB/s, 8.4 s at
   1 GB/s (`bandwidth`). On the bursty workload preemption does lower short TTFT (2.45 → 2.10 s, 20 of 20), but by
   taking GPU share from the long clients (0.179 → 0.131, 20 of 20; long end-to-end +21.7 s).
3. **The memory term is a policy knob that moves service from long to short clients.** `b2_mem − b2` at the
   reference price: short TTFT −1.52 s, long end-to-end +118.7 s, long requests finished 22.00 → 11.65, Jain on
   memory-time 0.679 → 0.934, Jain on GPU time 0.999 → 0.936, each in 20 of 20 seeds. Monotone over the whole
   β sweep (0 to 4×: long requests finished 22.00 → 9.30, Jain on memory-time 0.679 → 0.983). Three conditions
   go with it: (a) the reference price is about 8× what holding memory costs on the measured hardware; at the
   hardware-implied price (the 0.125× row) the effect is smaller (long requests finished 18.30, Jain on
   memory-time 0.763, short TTFT 2.74 s); (b) it acts only under memory pressure: from 768 pages up `b2` and
   `b2_mem` differ by less than 0.2 long requests (pool sweep); (c) it depends on the lift rule: under
   `lift="paper"` it barely moves the long clients' share (`b2` 0.474, `b2_mem` 0.457).
4. **Memory term + preemption parks long requests.** Long TTFT looks excellent (56 s against 254 s for `b2_mem`)
   while mean end-to-end is worse (329 against 274 s, 20 of 20 seeds); the mean largest token gap is 165.4 s and
   a long request is suspended 248 s on average; 10.0 of the 23.9 evictions per run hit a request that had only
   its prefill token. Protecting a request for its first 8 or 32 tokens removes those early evictions but not
   the parking: long end-to-end 324 and 327 s, largest token gap 168.7 and 179.5 s (`protect_b2_mem_preempt`).
5. **Recompute instead of swap thrashes when T is below the admission jump, whoever pays.** `b2_preempt` with
   recompute finishes 0.90 to 0.95 long requests in 30 minutes at T ≤ 0.75 T_ref; the combined mode finishes 0.45
   up to 2 T_ref (its admission jump includes the memory charge during the prefill), 7.20 at 4 T_ref and 11.50 at
   8 T_ref. `charge_recompute` gives 0.45, 0.60 and 0.60 when the preempted client, the admitted client or nobody
   pays, so "the victim pays" is not the cause. Swap does not collapse at any T tried.
6. **Control: without memory pressure VTC never decides.** From 1,296 pages the swept modes agree within 0.3
   long requests and the long clients take 0.547 to 0.550 of the GPU (Jain on GPU time 0.674 to 0.679). At 768
   and 1,024 pages short TTFT is already 1.10 to 1.33 s and the memory term has no effect, while long TTFT is
   still 55 to 72 s.
7. **The lift rule changes everything about shares.** With the letter of Algorithm 2 the long clients get 0.399
   to 0.497 of the GPU in every mode and short TTFT is 6.07 to 9.66 s. The project's variant is a modelling
   decision and is labelled as such.

Limits that remain: the scheduler is simulated; the cost model is fitted on single-sequence calls with no batch
calibration, so the batching model is an assumption (bracketed by the shared and additive sweeps); prefill
iterations are exclusive, while real servers interleave or chunk prefill; clients are closed-loop with fixed
concurrency; the lift rule is a decision; one pool size (640 pages) is the main operating point; swap cost is
computed from bytes and bandwidth, not measured; the reference β is a price, and the control measurement behind
that statement is one run on one machine. The deck with speaker notes is `slides/project-talk.key` (and `.pptx`,
`.pdf`), study notes in `slides/notes.md`.

## 0. The one-paragraph version

VTC keeps a counter per client and gives the next slot to the smallest counter. The counter charges
tokens (or the B.2 profiled compute time). It does not charge for the KV memory a request holds, or for
how long it holds it. We add a memory term (pages × iterations), add the C.3 preemption rule with a
measured cost, and compare five configurations in a simulator driven by real timings from Ollama. The
result we expect to show: which scheduler looks fair depends on whether service is counted in tokens,
in GPU time, or in memory-time, and preemption only pays when the gap is large and the swap is cheap.

## 1. What we measured today (smoke test, llama3.1:8b, M1 Max)

| Prompt tokens | Prefill | Prefill rate | Decode per token |
| --- | --- | --- | --- |
| 220 | 0.49 s | 450 tok/s | 22 ms |
| 2,020 | 4.32 s | 468 tok/s | 24 ms |
| 6,020 | 13.89 s | 434 tok/s | 35 ms |

Two things to notice, because they are the whole project in miniature:

1. Prefill is roughly linear at these lengths (the quadratic attention term is still small), so the
   B.2 cost function on this machine will be close to `a + b·n_p` with a small `c·n_p²`.
2. Decode per token gets slower as the context grows (22 ms → 35 ms). A request with a big context
   costs more per iteration for its whole lifetime. That is the "memory held over time" cost the token
   counter does not see.

The Ollama response gives `prompt_eval_count`, `prompt_eval_duration`, `eval_count`, `eval_duration`
in nanoseconds. That is all Measurement 1 needs.

## 2. Repo layout

```
CS854-project/
  README.md                how to run everything, in order
  PLAN.md                  this file
  measure/
    ollama_profile.py      Measurement 1: prefill and decode time vs length  -> results/profile.csv
    ollama_interference.py Measurement 2: short client alone vs next to a long one -> results/interference.csv
    copy_bandwidth.py      Measurement 3 (modeled): bytes/s for a KV-sized memcpy  -> results/bandwidth.json
    fit_cost.py            fit h(n_p, n_q) from profile.csv                  -> results/cost.json
  sim/
    sim.py                 Request, Client, GPU, the iteration loop, the five modes (one file, ~300 lines)
    workloads.py           the four workloads as plain Python lists of (client, arrival, n_p, n_q)
    metrics.py             three service definitions, max gap, Jain's index, TTFT, throughput
    run_all.py             5 configurations × 4 workloads                   -> results/runs.csv
    plot.py                the three figures for the talk                   -> figures/*.png
  results/                 csv and json, committed so the plots can be rebuilt without rerunning
  figures/
  report/                  the 6 to 8 page report, later
```

[The repository as it is now, with every script and result file, is listed in `README.md`.]

Rule for every file: no classes beyond the four in `sim.py`, no frameworks, no config files. A reader
should be able to open any script and follow it top to bottom in ten minutes.

## 3. Phase 1: Measure (November 26 to 29, Mohammad; Xiyao reruns on her machine if she has one)

### Measurement 1: prefill and decode vs length (`measure/ollama_profile.py`)

- Model: `llama3.1:8b` for the real numbers. Pull `llama3.2:1b` (about 1.3 GB) for fast iteration while
  writing the scripts; it runs the same loop ten times faster.
- Prompt lengths: 128, 256, 512, 1K, 2K, 4K, 8K tokens. Three repeats each. Output fixed at 64 tokens.
- Record per call: `prompt_eval_count`, prefill seconds, `eval_count`, decode seconds, decode ms per token.
- Output: `results/profile.csv` with one row per call.

Ollama details that will bite if ignored:

- Ollama caches the KV of a previous prompt. If two calls share a prefix, the second prefill is nearly
  free and the number is wrong. Build every prompt from fresh random words.
- Set `options.num_ctx` to at least the prompt length plus output (use 16384). The default is 4096 and
  longer prompts are silently truncated.
- Set `keep_alive` to `10m` so the model stays loaded; discard the first call (`load_duration` > 0).
- Set `temperature` 0 and a fixed `num_predict` so decode length is the same every time. [`num_predict` is only
  a cap; the script now sends raw-mode prompts so every call runs to it. See Status.]
- Only one model loaded at a time. Do not run anything else heavy during the run.

### Measurement 2: interference (`measure/ollama_interference.py`)

This is the memory-pressure measurement from the proposal, scaled to one machine.

- Ollama serves one request at a time unless `OLLAMA_NUM_PARALLEL` is set. On macOS, quit the Ollama
  menu-bar app, then in a terminal run `OLLAMA_NUM_PARALLEL=4 OLLAMA_MAX_LOADED_MODELS=1 ollama serve`
  and leave it open. Parallel slots share the one model; the KV pool is split between them.
- Run A: one short client (256 in, 64 out), 10 requests back to back. Record TTFT and decode ms/token.
- Run B: the same short client while a long client (8K in, 256 out) runs in a second thread.
- Output: `results/interference.csv`. The ratio of B to A per-token decode time is the direct
  evidence that a long request slows a short one even when the counters say they are equal.
  [The script now also runs C, the same client next to a short request, as the control, and runs against a
  second server on port 11435; see `README.md`. B against A alone does not isolate memory; see Status.]

### Measurement 3: preemption cost (`measure/copy_bandwidth.py`, modeled)

Ollama cannot swap a request's KV out and back, so we model the two preemption modes from things we
can measure:

- Recompute cost = the prefill time for `n_p` tokens, taken from the fitted cost function. Measured.
- Swap cost = KV bytes ÷ copy bandwidth. KV bytes per token for llama3.1:8b (from `ollama show`):
  2 (K and V) × 32 layers × 8 KV heads × 128 head dim × 2 bytes = 128 KB per token, so 2 MB per
  16-token page and 1 GB for an 8K-token request. Bandwidth: time a numpy copy of a 1 GB array
  (unified memory on the Mac; state in the report that a PCIe swap on a server is slower, about
  25 GB/s, and show both).

This is the honest version of the proposal's Measurement 3. The report says plainly that swap cost is
computed, not measured, and gives the formula.

### Fit (`measure/fit_cost.py`)

Fit `prefill(n_p) = a + b·n_p + c·n_p²` and `decode_ms(context) = d + e·context` by least squares on
`profile.csv`. [Now: decode per decode interval, prefill on relative error with non-negative coefficients;
see Status.] Write the five numbers to `results/cost.json`. This is the B.2 cost on our hardware, and
the simulator reads it instead of hard-coding anything.

## 4. Phase 2: Simulator (November 27 to December 3, Mohammad)

`sim/sim.py` is iteration-level, like the VTC paper's own simulator. Time advances one batch iteration
at a time. The model is never run; each iteration's duration comes from `cost.json`.

### State

```python
class Request:   client, arrival, n_p, n_q, done=0, pages=0, state="waiting"|"running"|"swapped"|"finished",
                 t_arrive, t_first_token, t_finish
class Client:    id, counter=0.0, waiting=[]       # the VTC virtual token counter
class GPU:       total_pages, running=[], swapped=[]
class Sim:       mode, beta, T, M, charge, clock, log
```

Pages: 16 tokens per page, as in vLLM. A request holds `ceil((n_p + done) / 16)` pages while running.
Pool size for the experiments: 4,096 pages = 65,536 tokens = 8 GB of KV for the 8B model. [640 pages; see Status.]

### The iteration loop, in order

1. Arrivals: move requests whose arrival time has passed into their client's `waiting` list.
2. Decode step: every running request gets one token, `done += 1`, pages grow when a page fills.
   The iteration takes `max over running of decode_ms(n_p + done)` plus the prefill time of any
   request admitted this iteration (prefill and decode share the iteration, as in continuous batching).
   [The simulator runs a prefill as its own iteration and running decodes stall during it; the first output
   token leaves at the end of the prefill. See the docstring of `sim/sim.py` and Status.]
3. Retire: finished requests free their pages and record `t_finish`.
4. Preempt (modes 3 and 5 only): `should_preempt()` below; a victim's pages go to `swapped`.
5. Admit: while a waiting request fits in free pages, pick the client with the smallest counter among
   clients that have a waiting request, admit its head-of-line request. VTC's counter lift applies: a
   client whose queue was empty has its counter raised to the current minimum when it becomes active,
   so it cannot cash in idle time. [The default lift counts a running request as backlogged too, so a
   closed-loop client is never lifted; Algorithm 2 as written is `lift="paper"`. See Status.]
6. Charge: for each running request, add this iteration's cost to its client's counter:
   - `flat`: tokens processed this iteration (prefill tokens on admission, one per decode step).
   - `b2`: the fitted GPU time for those tokens.
   - `mem`: `b2 + beta × pages_held`. Pages × iterations is the memory-time term.
7. Log: per iteration, each client's cumulative service under all three definitions, pages held, and
   the counters. This log is the whole evaluation; the metrics are computed from it afterwards.

### Preemption rule (`should_preempt`)

```
gap = max(counter) - min(counter) over active clients
if gap <= T: return None
victim = the running request of the max-counter client with the most pages, if pages > M
if victim is None: return None
cost    = swap_time(victim.pages)            # or recompute_time(victim.n_p), by flag
benefit = the time the min-counter client's head request would otherwise wait for pages
return victim if cost < benefit else None
```

[The rule as implemented has no cost-benefit test, and the under-served client is the one admission would
seat next; see Status.]

Who pays is a switch: `charge="preempted" | "admitted" | "none"`, adding `cost` to that client's counter.
A swapped request returns to the waiting list with its KV marked as held on the CPU; when readmitted it
pays the swap-in time (or the full prefill if mode is recompute).

### The five configurations

| Mode | Counter cost | Preemption |
| --- | --- | --- |
| `flat` | tokens | no |
| `b2` | fitted GPU time | no |
| `b2_preempt` | fitted GPU time | yes |
| `b2_mem` | fitted GPU time + β·pages | no |
| `b2_mem_preempt` | fitted GPU time + β·pages | yes |

### Sanity tests before any experiment (one afternoon)

- Uniform short workload: all five modes give the same schedule and the same metrics.
- One client alone: counter equals the service it got, in every definition.
- Pool too small for a long request: it never admits and the sim says so instead of looping.
- Set `T = ∞`: modes 3 and 5 reproduce modes 2 and 4 exactly.

[`sim/test_sanity.py` now has 59 checks, these four among them.]

## 5. Phase 3: β, T, M (December 2 to 3)

- β from Measurement 2: pick β so that the long request's memory charge over its lifetime equals the
  service the short client lost (the B-minus-A difference in decode time, summed over its requests).
  Report it as a number with one sentence of justification, then sweep 0.5β to 2β. [β is now a reference
  price, swept from 0 to 4×; the measurement does not isolate a memory cost. See Status.]
- T: start from the Theorem 4.4 bound, `2·max(w_p·L_input, w_q·M_tokens)`, sweep 0.5× to 2×. [T is a
  multiple of T_ref, one prefill of 8,192 tokens, swept 0.25× to 8×; see Status.]
- M: start at 10 percent of the pool, sweep 5 to 30 percent.

Output: one sensitivity figure, fairness gain and throughput loss against T and M.

## 6. Phase 4: Evaluate (December 4 to 5)

Four workloads, scaled to the lengths we actually profiled (the fit is trusted up to 8K; the report
says so):

| Workload | Clients | Purpose |
| --- | --- | --- |
| Uniform short | 8 × (256 in, 64 out) | Sanity: all five match |
| Mixed | 6 short + 2 long (8K in, 256 out) | Main result |
| Uniform long | 8 × (8K in, 256 out) | Memory term should change little |
| Bursty mixed | 6 short + 2 long, arrivals in bursts | Sudden memory pressure |

[Request lengths are now drawn per request around these shapes, on 20 seeds; see Status.]

Per run: service per client under tokens, GPU time, and pages × iterations; max gap under each
definition; Jain's index; short-client TTFT; throughput; preemption count and total preemption time.

What we expect, and the sentence for the talk if it holds: charging for memory makes the token gap
worse and the memory-time gap better, because it deliberately gives the long client less. Which
scheduler is "fair" depends on what you count as service. If it does not hold, we report what we got.

### The three figures for December 8

1. `fig_cost.png`: measured prefill and decode vs length, with the fit. Says: memory held over time
   has a real cost on this machine.
2. `fig_gaps.png`: max service gap for the five modes under the three definitions, mixed workload.
   The main result.
3. `fig_preempt.png`: fairness gain vs throughput loss as T varies, swap vs recompute, three "who pays"
   choices. Says: when preemption is worth it.

## 7. Timeline

| Dates | Work | Conflict |
| --- | --- | --- |
| Nov 26 to 27 | `ollama_profile.py`, `fit_cost.py`, first `cost.json` | |
| Nov 28 to 29 | `sim.py` with `flat` and `b2`, sanity tests | Fairness slides due Nov 30 |
| Nov 30 to Dec 1 | No project work | Fairness talk Dec 1 |
| Dec 2 to 3 | memory term, preemption, charging switch; Measurement 2; fit β | |
| Dec 4 to 5 | run_all, the three figures, sensitivity sweep | |
| Dec 6 to 7 | project slides (15 minutes), rehearse | |
| Dec 8 | Project talk | |
| Dec 9 to 15 | Report, 6 to 8 pages | |

Hard rule: by December 3 the simulator produces `fig_gaps.png` with placeholder β, even if ugly.
Everything after that is improvement.

## 8. Who does what

| Piece | Mohammad | Xiyao |
| --- | --- | --- |
| Measurements | Write scripts, run on the Mac | Rerun on any other machine, check the fit |
| Simulator | Write it | Read it, break it with edge cases |
| β, T, M | Fit and sweep | Sanity-check the numbers against the measurements |
| Figures | Plot | Review |
| Dec 8 talk | Problem, mechanism, fairness result | Measurements, preemption cost |
| Report | Intro, gap, mechanism, evaluation, conclusion | Background, measurements, related work |

## 9. What you must be able to explain on December 8 (check yourself)

1. Why does the token counter not see memory? Because a request's charge stops growing when its
   tokens are processed, but its KV pages stay allocated until it finishes.
2. Why does decode get slower with context? Each step reads the whole KV cache; more pages, more
   memory traffic. Measurement 1 shows it: 22 ms to 35 ms per token from 220 to 6K tokens.
3. What is β in one sentence? The GPU-time price of holding one page for one iteration. [In the code, per
   page per second held; a reference price, not a measured cost. See Status.]
4. Why is the token gap worse under the memory term? Because the scheduler now serves the long
   client less on purpose. That is the point, not a bug.
5. When is preemption worth it? When the service gap exceeds T, the victim holds more than M pages,
   and the swap (or recompute) time is less than the time the waiting client would otherwise lose.
   [The implemented rule has no cost test, and the results do not show it paying for the short clients on
   the mixed workload; see Status, finding 2.]
6. Why not charge the admitted client for the preemption? Because it did nothing wrong; charging the
   preempted client is the default, and "nobody" is the comparison.
7. What is simulated and what is measured? Timings and KV sizes are measured on the 8B model.
   The scheduler, the pool, and the counters are simulated. The swap time is computed from bytes and
   bandwidth. Say this unprompted.

## 10. What we will not do

Unchanged from the proposal: no vLLM patch, no new theorem, no Prompt Cache or LoongServe
implementation, no promised numbers. Added: no model above 8B, no prompt above 8K in measurements.
