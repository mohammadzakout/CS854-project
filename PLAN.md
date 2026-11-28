# Implementation plan: Memory-Aware Fair Scheduling for LLM Serving

CS 854 project, Mohammad Zakout and Xiyao Wang. Written November 26, 2026.
Project talk December 8. Report December 15. Fairness paper talk December 1 (slides due November 30).

This replaces Section 11 of the proposal notes. The question and the five configurations are unchanged.
What changed: the measurements run with Ollama on Mohammad's Mac (M1 Max, 32 GB) instead of vLLM on
the ECE GPUs, and the preemption cost is modeled from those measurements instead of measured in vLLM.
Everything is Python, numpy, matplotlib, and the Ollama HTTP API. No torch, no CUDA, no vLLM.

## Status, November 26 (evening): implemented, run, and in a deck

Everything below section 0 was the plan written in the morning. By the evening the code existed and the
experiments had run. What differs from the plan, and the results, in one place:

- **Clients are closed-loop**, not infinite backlogs at t = 0: a short client keeps 2 requests in flight, a
  long client 1, and resubmits the moment one finishes. Otherwise TTFT only measured queue position.
- **Pool is 640 pages** (10K tokens, 1.25 GB), not 4,096: one long request (528 pages) plus five short ones
  fill it, which is the memory-pressure regime the project is about. A pool sweep (560 to 1,536 pages) is in
  `results/sweeps.csv`; at 1,536 both long requests fit and all five configurations are identical.
- **A request reserves pages for prompt + max output** at admission (the `max_tokens` the client sent), so the
  pool cannot overflow while outputs grow.
- **The preemption rule has three conditions**, not a cost-benefit estimate: counter gap > T, the smallest-
  counter client's request does not fit, the max-counter client runs a request bigger than M pages. The
  cost side shows up in the T sweep instead.
- **β is measured** (`results/interference.csv`, Ollama with 4 parallel slots): a short request alone takes
  0.9 s and decodes at 25 ms/token; next to a running 8K request it takes 15 s, decodes at 75 ms/token
  (median), and at 1.2 s/token when it lands behind the long prefill. β = steady-state slowdown (2.0) over
  the 520 pages held = 0.0039 GPU-seconds per page-second, 8× the value the decode slope alone predicts
  (`e·16/d` ≈ 0.0005). Medians, not means, because the stalls are a compute effect, not memory.
- **T defaults to one long prefill** (21 GPU-seconds), not two; at two it never fires in 300 s.
- **Measurements** (`results/profile.csv`, `results/cost.json`): prefill 2.5 ms per prompt token, linear;
  decode 20.7 ms per output token plus 0.63 ms per 1K tokens held. In a batch the 20.7 ms is shared, so
  the prompt is the expensive part: in the simulator, in a batch of twelve, a long request costs the GPU 23 s
  and a short one 0.6 s (ratio 38), while flat tokens price them at 8,704 and 384 (ratio 23). Under that
  batching model flat tokens under-charge long requests by almost half, which is why B.2 helps the short
  clients. (November 28: if every sequence pays the fixed decode cost the ratio is 15 and the sign flips;
  the measurements produced 5 to 30 output tokens per call, not 64, which changes no fitted number.)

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

Results on the mixed workload, 30 minutes (`results/runs.csv`):

| Configuration | Short TTFT | Long TTFT (still waiting) | Long end-to-end | Throughput | Jain (GPU time) | Jain (memory-time) | Long requests | Preemptions |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| VTC tokens | 10.6 s | 120 s (2) | 130 s | 440 tok/s | 0.91 | 0.55 | 26 | 0 |
| B.2 GPU time | 8.8 s | 162 s (2) | 176 s | 466 tok/s | 1.00 | 0.67 | 20 | 0 |
| B.2 + preempt (swap) | 6.5 s | 74 s (1) | 181 s | 463 tok/s | 1.00 | 0.68 | 19 | 13 (1.1 s) |
| B.2 + memory term | 7.2 s | 287 s (2) | 301 s | 492 tok/s | 0.94 | 0.93 | 11 | 0 |
| B.2 + both | 5.7 s | 264 s (1) | 371 s | 492 tok/s | 0.93 | 0.95 | 8 | 18 (1.6 s) |

Four findings and a control, as corrected: tokens misprice long prompts in a direction that depends on the
batching model (38% of the GPU for the two long clients with a shared decode step, 19% with an additive one),
while B.2 gives them their 26% either way; preemption with swap brings the first token forward (long TTFT
162 → 74 s, short 8.8 → 6.5 s) without changing shares, throughput or completion time (long end-to-end
176 → 181 s; the long requests are suspended 93 s on average), for 1 s of swapping per 30 minutes; the memory
term works as the proposal predicted and is a policy knob (long requests 20 → 11, memory-time fairness
0.67 → 0.93, GPU-time fairness 1.00 → 0.94), but combined with preemption as written it swaps long requests
out right after their prefill and parks them for 283 s (long TTFT 264 s, end-to-end 371 s); recompute
charged to the victim thrashes at T ≤ 2 prefills (zero long requests, 297 s wasted) while swap works at
every T tried; and with a pool that fits everything VTC never decides and the long clients take 62% of the
GPU (Jain 0.57). The deck with speaker notes is `slides/project-talk.key` (and `.pptx`, `.pdf`), study notes in
`slides/notes.md`; the full explanation is the site page `CS854/project-guide.md`.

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
- Set `temperature` 0 and a fixed `num_predict` so decode length is the same every time.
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
`profile.csv`. Write the five numbers to `results/cost.json`. This is the B.2 cost on our hardware, and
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
Pool size for the experiments: 4,096 pages = 65,536 tokens = 8 GB of KV for the 8B model.

### The iteration loop, in order

1. Arrivals: move requests whose arrival time has passed into their client's `waiting` list.
2. Decode step: every running request gets one token, `done += 1`, pages grow when a page fills.
   The iteration takes `max over running of decode_ms(n_p + done)` plus the prefill time of any
   request admitted this iteration (prefill and decode share the iteration, as in continuous batching).
3. Retire: finished requests free their pages and record `t_finish`.
4. Preempt (modes 3 and 5 only): `should_preempt()` below; a victim's pages go to `swapped`.
5. Admit: while a waiting request fits in free pages, pick the client with the smallest counter among
   clients that have a waiting request, admit its head-of-line request. VTC's counter lift applies: a
   client whose queue was empty has its counter raised to the current minimum when it becomes active,
   so it cannot cash in idle time.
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

## 5. Phase 3: β, T, M (December 2 to 3)

- β from Measurement 2: pick β so that the long request's memory charge over its lifetime equals the
  service the short client lost (the B-minus-A difference in decode time, summed over its requests).
  Report it as a number with one sentence of justification, then sweep 0.5β to 2β.
- T: start from the Theorem 4.4 bound, `2·max(w_p·L_input, w_q·M_tokens)`, sweep 0.5× to 2×.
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
3. What is β in one sentence? The GPU-time price of holding one page for one iteration.
4. Why is the token gap worse under the memory term? Because the scheduler now serves the long
   client less on purpose. That is the point, not a bug.
5. When is preemption worth it? When the service gap exceeds T, the victim holds more than M pages,
   and the swap (or recompute) time is less than the time the waiting client would otherwise lose.
6. Why not charge the admitted client for the preemption? Because it did nothing wrong; charging the
   preempted client is the default, and "nobody" is the comparison.
7. What is simulated and what is measured? Timings and KV sizes are measured on the 8B model.
   The scheduler, the pool, and the counters are simulated. The swap time is computed from bytes and
   bandwidth. Say this unprompted.

## 10. What we will not do

Unchanged from the proposal: no vLLM patch, no new theorem, no Prompt Cache or LoongServe
implementation, no promised numbers. Added: no model above 8B, no prompt above 8K in measurements.
