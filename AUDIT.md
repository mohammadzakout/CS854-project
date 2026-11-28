# Technical audit of the CS854 project, November 28

Scope: the eleven concerns raised by the independent reviewer. Method: read `sim/*.py`, `measure/*.py`, `results/*.csv`,
`slides/build_talk.py`, the VTC paper (Algorithm 2, Table 1, Theorem 4.4, Appendices B.2 and C.3), and ran read-only
diagnostics against the repo's simulator (scripts and outputs in the session scratchpad, `audit/audit1.py`, `audit2.py`,
`audit3.py`). No code, result, figure or slide was changed. All simulator numbers below are from the same deterministic
runs as `results/runs.csv` (mixed workload, 1,800 simulated seconds, pool 640 pages) unless stated otherwise.

Severity scale: critical = a headline conclusion is wrong; high = a headline claim must be reworded or re-qualified;
medium = a number, an explanation or a method is wrong but no conclusion changes; low = cosmetic or test hygiene.

---

## 1. TTFT correctness

**Verdict.** Partially valid, and confirmed for one configuration.

**Evidence.**
- `sim/sim.py:276-281`: `t_first = clock + t` at the end of the prefill iteration. `sim/sim.py:283-295`: `done` is
  incremented only in `decode_iteration`. A finished request with `n_q = 64` has 64 decode steps (checked), so in the
  model the prefill emits no token; the first token comes out of the first decode step. TTFT is stamped one step early.
  For a request that is not preempted this is one decode step (20 to 30 ms) and does not matter.
- Preemption runs at the start of the next iteration (`sim.py:331-335`) and the admitted requests are already in
  `gpu.running`, so a request can be swapped out after its prefill and before any decode step. Counted:
  `b2_preempt` 0 of 13 preemptions, `b2_mem_preempt` 9 of 18, `uniform_long b2_preempt` 1 of 56.
- Long clients, TTFT measured at prefill end vs at the first decode step (finished requests):

  | mode | prefill end | first decode step | requests that differ by > 1 s |
  | --- | --- | --- | --- |
  | b2 | 161.9 | 162.0 | 0 of 20 |
  | b2_preempt | 73.9 | 73.9 | 0 of 19 |
  | b2_mem | 287.1 | 287.1 | 0 of 11 |
  | b2_mem_preempt | 69.5 | 260.1 | 7 of 8 (max difference 232 s) |

- Why only the combined mode: at admission a long request is charged its prefill (21.2 GPU-s) and, in the same
  iteration, the memory charge for holding 528 pages during that 21.2 s prefill (528 × 21.2 × 0.0039 = 43.7), a jump of
  about 65 against T = 21.2. The next iteration a short request does not fit, the gap exceeds T, and the long request is
  swapped out with zero tokens produced. It sits swapped out for 280 s on average (section 2).
- Censoring (`sim/metrics.py:40-45`): `ttft_all_*` averages real TTFTs together with the elapsed wait of requests that
  never got a first token. For `b2` long: 20 finished with mean 161.9 s; two still waiting at 21 s and 70 s; reported
  151.3 s. Here censoring *lowers* the mean; the deck quotes 151.

**Explanation.** The 151 → 73 s result (finding 2, `b2` vs `b2_preempt`) does not depend on the TTFT definition. The
71 s quoted for "memory term plus preemption" does: with the simulator's own token accounting, those requests had no
token when they were parked, and the honest number is 260 s. Averaging censored waits as if they were observations is
not a valid estimator; it happens to bias the mean downward here.

**Impact.** Numerical results for one configuration; wording of the F3-continued slide and the summary. Finding 2
unaffected.

**Severity.** High for the combined configuration's TTFT, low for the one-step offset and the censoring.

**Recommended action.** Define TTFT as the end of the first decode step (or make prefill emit the first token and run
`n_q − 1` decode steps; either is consistent). Report the uncensored mean and the number of requests still waiting, as two
numbers, not one. Replace "71 s" with "260 s, after a 21 s prefill whose result was parked for 4.5 minutes".

**Expected consequences.** `fig_f3_finished_long` bullet, the summary slide and the numbers card change for the red
(combined) bar only. Long TTFT for `b2` becomes 162 instead of 151 everywhere; the comparison to 73 stays.

## 2. Missing latency metrics

**Verdict.** Confirmed issue.

**Evidence.** Computed from the same runs (finished requests, mixed workload):

| mode | short TTFT / e2e | long TTFT / e2e mean / e2e p95 | long time suspended, mean (requests suspended) | long longest silence between tokens, mean |
| --- | --- | --- | --- | --- |
| flat | 10.6 / 12.1 | 120 / 130 / 138 | 0 | 1.3 s |
| b2 | 8.8 / 10.3 | 162 / 176 / 196 | 0 | 2.4 s |
| b2_preempt | 6.5 / 10.3 | 74 / 181 / 338 | 93 s (12 of 19) | 95 s |
| b2_mem | 7.2 / 8.7 | 287 / 301 / 360 | 0 | 2.3 s |
| b2_mem_preempt | 5.6 / 8.5 | 70 / 372 / 394 | 283 s (8 of 8) | 221 s |

Short clients' time after the first token rises from 1.5 s to 3.8 s with preemption (they are stalled by the swapped-in
long request's return and by new long prefills), so their end-to-end latency is unchanged at 10.3 s.

**Explanation.** Preemption with the C.3 rule moves the *first* token earlier for both groups and leaves the *last*
token where it was: long requests get in sooner, are then parked for a minute and a half, and finish at the same time as
without preemption. In the combined mode the parking is 4.7 minutes and completion is 70 s later than without preemption.
"Both sides wait less, for the same amount of service" is true of the first token only. The 8 long requests (vs 20) are
the intended effect of the memory price (long share of the GPU 26% → 13%); the parking is an unintended effect of
preempting right after admission.

**Impact.** Research conclusion wording for finding 2; the combined configuration is a regression in completion time.

**Severity.** High.

**Recommended action.** Add end-to-end mean and p95, time suspended, and requests finished to the finding-2 slides and
the results table. Reword finding 2: "preemption brings the first token forward for both groups; completion times do not
move; the long requests' service is delivered in two pieces with a 90 s gap". For the combined mode say plainly that it
parks requests after prefilling them. Optional experiment: do not preempt a request admitted in the previous iteration
(one line in `should_preempt`), which removes the zero-token preemptions; report both.

**Expected consequences.** Slides F2, F2-continued, F3-continued, summary bullet 2 and the confidence table ("High" →
"High for first-token latency, not for completion"). No rerun of the simulator needed beyond recomputing metrics.

## 3. Beta derivation

**Verdict.** Partially valid concern.

**Evidence.**
- `sim/run_all.py:36-53`: slowdown = (median_B − median_A) / median_A = (75.165 − 24.96) / 24.96 = 2.011; pages =
  (8,192 + 256/2) / 16 = 520; β = 0.003868.
- Dimensions: slowdown is dimensionless, so β is 1/page; the charge `β × pages × seconds` (`sim.py:297-303`) is seconds.
  It is the extra decode time *one* victim client spends per second of overlap, per page. Calling it "GPU-seconds" is a
  convention; with six short clients the aggregate externality would be six times larger, and the simulated GPU does not
  actually impose it (next point).
- The simulator's own decode model (`sim.py:50-56`, step = d + e·Σctx) makes a 528-page request lengthen everyone's
  step by e·8,400 = 5.3 ms on 20.7, i.e. 25%. That externality per page-second is β_fit = e·16/d = 0.000485
  (`run_all.py:27-33`). The measured 0.0039 is eight times that. The remainder is laptop-specific: two sequences cost three
  times one on the M1 Max (Measurement 2), the short request's *prefill* also slowed from 0.6 s to 1.3–3.4 s (not in β,
  and not modelled: prefill is exclusive in the simulator), and unified-memory bandwidth contention.
- Double charging: no. In `b2` the long client pays its own e·ctx per step; the slowdown it causes others is not charged
  to anyone. The memory term charges that slowdown, so there is no double charge in the counter. But the *measured* β
  bundles batching inefficiency that the token or GPU-time charge already partly covers.
- What the charge does inside the simulator (`b2_mem`): a long request pays 528 × 27.9 s × 0.0039 = 56.9 GPU-s on top
  of 23.0 GPU-s of compute (×3.5); a short one 20 × 4.33 s × 0.0039 = 0.34 on top of 0.61 (+55%). The guide's
  section 5.7 says "+18%" for the short request; that assumed a 2 s residence and is wrong.
- The sweep (0, ¼, ½, 1, 2, 4 ×) is monotone in every metric (`results/sweeps.csv`): long requests 20, 14, 12, 11, 10,
  8; Jain-mem 0.67, 0.84, 0.89, 0.93, 0.96, 0.99; Jain-GPU 1.00, 0.99, 0.97, 0.94, 0.93, 0.91.

**Explanation.** β is not a measured physical cost of memory. It is a price, calibrated from one laptop experiment that
mixes several effects, and inside the simulator it charges eight times the interference the simulated GPU actually
produces. The deck's bullet "measured β makes a long request's memory cost the others about twice its own compute" is
not true of the simulated system.

**Impact.** Wording of finding 3 and of the F3 slide; one wrong number in the guide. The direction of finding 3 is
unaffected because the sweep is monotone.

**Severity.** Medium.

**Recommended action.** Describe β as "an empirically motivated memory price; we calibrated it to the slowdown a short
request suffered next to a long one on the laptop, and swept it". Add β_fit (⅛ ×) as an explicit sweep point. Remove the
"twice its own compute" bullet. Fix the guide's +18% to +55% and "triples" to "×3.5".

**Expected consequences.** F3 bullet text, guide §5.6–5.7, numbers card. Rerun `run_all.py` only if the ⅛ point is added
(one minute).

## 4. Batching model vs measured hardware

**Verdict.** Confirmed issue for finding 1; invalid for findings 2 and 3.

**Evidence.**
- Model (`sim.py:50-56`): a decode step costs d + e·Σctx and the fixed d is shared by the batch. Measured laptop: one
  short request decodes at 25 ms alone and 75 ms next to a long one (3×); the shared model predicts 1.25×; an additive
  model (every sequence pays d) predicts 2×. The laptop is worse than additive.
- Evidence for the shared model: it is the standard description of decode on a server GPU (weights are read once per
  step; the step is memory-bound), and it is the convention of the paper's own Appendix B.2, which profiles with a
  full-pool batch and divides the batch time by the batch size. It is not supported by any measurement of ours.
- Per-request GPU cost of the two shapes under the model:

  | | short | long | ratio | tokens ratio |
  | --- | --- | --- | --- | --- |
  | shared, batch of 12 | 0.61 s | 23.0 s | 37.7 | 22.7 |
  | shared, batch of 1 | 1.83 s | 27.9 s | 15.3 | 22.7 |
  | additive, any batch | 1.83 s | 27.9 s | 15.3 | 22.7 |

  The "40×" in the deck is the fitted model at batch 12, not a measurement. Under additive batching the GPU ratio is
  *below* the token ratio.
- Full grid rerun with an additive cost model (same workload, 1,800 s):

  | mode | long share of GPU | Jain GPU | short TTFT / e2e | long TTFT / e2e | long finished | preemptions |
  | --- | --- | --- | --- | --- | --- | --- |
  | flat | **18.6%** | 0.98 | 12.3 / 26.9 | 237 / 265 | 12 | 0 |
  | b2 | 25.7% | 1.00 | 15.0 / 29.1 | 181 / 204 | 16 | 0 |
  | b2_preempt | 25.7% | 1.00 | 13.3 / 29.0 | 54 / 222 | 16 | 15 |
  | b2_mem | 12.4% | 0.92 | 10.3 / 24.9 | 331 / 415 | 8 | 0 |
  | b2_mem_preempt | 11.7% | 0.91 | 8.4 / 24.9 | 81 / 521 | 6 | 20 |

  Under the shared model flat gives the long clients 38%; under additive it gives them 19%. Finding 1's *direction*
  flips. Findings 2 (first-token earlier, completion not) and 3 (memory price moves share 26% → 12%) hold under both.

**Explanation.** Whether "tokens over-serve long prompts" depends on how well the hardware amortises the fixed decode
cost across the batch, and we assumed the server-friendly answer while calibrating on a laptop that showed the opposite.
The deck's confidence table says "Direction is right; the ratio would shrink". The direction is not guaranteed.

**Impact.** Research conclusion for finding 1 (confidence, not the mechanism); the 40× number; the guide's
"a long request = 40 short ones".

**Severity.** High.

**Recommended action.** Keep the shared model as the primary (it is the server assumption and the paper's), add the
additive run as a one-slide sensitivity, and restate finding 1 as conditional: "if decode steps are shared across the
batch, as on a server GPU, tokens over-serve long prompts (38% vs 26%); if they are not, tokens under-serve them (19%).
B.2's GPU-time counter gives 26% either way, which is the real point." Replace "40× measured" with "38× in the fitted
model at batch 12".

**Expected consequences.** F1 slides, confidence table (finding 1 → "low to medium; sign depends on batching"), numbers
card, guide §4 and §9. One extra table or figure; the additive numbers above can be used directly.

## 5. Ollama measurement correctness

**Verdict.** Confirmed issue (interpretation and description); the fitted numbers survive.

**Evidence.**
- `results/profile.csv`, column `eval_tokens`: 7, 8, 19, 9, 5, 30, 9, 12, 14, 17, 14, 13, 13, 14, 7, 12, 16, 12, 7, 14,
  14. `NUM_PREDICT = 64` (`measure/ollama_profile.py:25`) is a cap; the prompt ends with "Repeat the last ten words of
  the text above" (`:38`), so the model stops after about ten words.
- `measure/ollama_interference.py:54-57` does not record `eval_count`. Estimating tokens as (wall − prefill) / decode
  per token gives 5.5 to 23 for the ten "alone" rows. 0.61 s prefill + 64 × 25 ms would be 2.2 s; the measured wall
  time is 0.9 s. The reviewer's arithmetic is right.
- For the rows with wall time 18 to 26 s next to the long request, (wall − prefill) exceeds 10 tokens of decode by
  14 to 23 s: queueing before Ollama started the request, invisible to Ollama's timers (guide §5.4 "case 3" is correct).
- Means and medians: mean decode with long 449.5 ms, median 75.165, wall median 15.27 s; these match the deck, notes
  and guide.

**Explanation.** Every description that says the measurements used 64 output tokens is wrong; they used 5 to 30. The
prefill times and the per-token decode times are unaffected, so the cost fit (`results/cost.json`), the simulator and β
are unaffected. What changes: the per-token decode values are averages over about 13 tokens, not 64, which is why they
scatter by ±3 ms (the guide's "noise floor" explanation of the 4K outlier assumed 64); the stall rows (0.8 to 1.2 s per
token) average a 10 s stall over about 10 tokens; the wall-time bar (0.9 vs 15.3 s) is for a 10-token request. The
simulator's workload (64 and 256 output tokens) is a separate choice and is fine.

**Impact.** Presentation and documentation wording in slides 7 and 8, notes, guide §4 and §5, numbers card. No
numerical result.

**Severity.** Medium.

**Recommended action.** Correct the wording to "up to 64 output tokens requested; the model stopped after 5 to 30".
Record `eval_count` in the interference script. Optional: rerun both measurements with a prompt that does not invite a
short answer (six minutes of GPU); the fit will move within its error bars and the per-token averages will be over 64.

**Expected consequences.** Text only, unless the rerun is done, in which case `cost.json` and `interference.csv` change
slightly and `run_all.py` and `plot.py` are rerun (one minute).

## 6. VTC implementation faithfulness

**Verdict.** Partially valid: two deliberate deviations from the letter of Algorithm 2, both defensible, neither stated;
one minor omission; counters and preemption bookkeeping are correct.

**Evidence.** Against Algorithm 2 (paper p. 970):
- Selection, lines 20–23: `sim.py:246-252` picks the smallest counter among clients with a waiting request, takes its
  earliest request, breaks at the first that does not fit. Matches.
- Charges, lines 24 and 30: `sim.py:268-273` charges w_p·n_p (or the GPU prefill time) at admission; `sim.py:283-294`
  charges w_q (or the GPU share) per decode step. Matches.
- Lift, lines 7–13: the paper lifts when a request arrives for a client with **no request in Q, the waiting queue**, to
  the minimum over clients **with requests in Q**; if Q is empty, to the counter of the last client that left Q. Ours
  (`sim.py:193-200`): lifts when the client had **no waiting and no running** request, to the minimum over clients with
  waiting **or running** requests; the Q-empty rule is absent (never triggers in our workloads). Deviation (a): a running
  request counts as backlogged for us. Deviation (b): `retire()` (`sim.py:305-316`) resubmits a closed-loop client's
  next request in the same instant its previous one finishes, so it is never idle.
- How much (b) matters: applying Algorithm 2 literally to the closed-loop clients (lift whenever a client submits with
  nothing in Q) gives, for `b2`, long share 50.6% and Jain 0.74 instead of 26.2% and 1.00; for `flat` 66.5%. Every
  result in the project depends on this choice.
- Defence: Theorem 4.4 covers clients backlogged throughout an interval; a closed-loop client's idle gap has zero length;
  the lift exists "to fill the gap created by a low load period", and there is none. The paper's own experiments are
  open-loop with non-empty queues. The simulator's choice follows the intent, not the letter.
- Bursty workload (`sim/workloads.py:40-41`, long clients on 40 s of every 100): zero lifts occur in 1,800 s. The long
  clients' queueing wait (150 s and more) is longer than their 60 s off period, so they are never idle, and
  `results/runs.csv` shows `bursty_mixed` identical to `mixed` for flat, b2 and b2_mem. The lift code path is not
  exercised by any experiment; the deck's slide 9 notes say "a bursty client comes back lifted".
- Preemption bookkeeping: swap-out cost to the victim's counter at preemption (`sim.py:232-238`), swap-in or recompute
  cost at readmission (`sim.py:260-266`), no service recharged, `done` preserved, recompute re-prefills n_p + done. No
  double charge. Recompute time is not added to `prefill_time`, so `gpu_busy` excludes it (cosmetic).
- Conservation (checked): Σ GPU service = prefill time + decode time to the last digit in all five modes; pages in use
  never exceed 628 of 640; `b2_preempt` with T = ∞ equals `b2` on every summary field and per-client service; two runs
  are identical.

**Explanation.** The November 27 fix is correct for the intended semantics, and sanity check 2b verifies it. What is
missing is the sentence in the talk and report that says: "we treat a closed-loop client as continuously backlogged; the
literal Algorithm 2 would lift it at every resubmission and give the long clients half the GPU".

**Impact.** Presentation and report (a modelling decision must be declared); no numbers.

**Severity.** Medium.

**Recommended action.** State the two deviations and the reason. Either drop the bursty workload or make it bursty in
effect (off period longer than the queueing wait, for example on 40 s of every 400) so the lift is exercised once.

**Expected consequences.** One sentence on the setup slide and in the report; optionally one rerun of `bursty_mixed`.

## 7. Sanity test coverage

**Verdict.** Confirmed issue (test weakness), low impact on results.

**Evidence.** `sim/test_sanity.py:51-56` (check 3b) asserts only that both long clients finished at least one request;
no lift occurs in that run (section 6). `test_sanity.py:58-62` (check 4) compares `gap_mem` only; the full equivalence
does hold (section 6) but the test would not catch a difference in TTFT, throughput or counters.

**Missing tests, in order of value.** (1) Lift fires after a genuine idle period and lands on the current minimum
(one client with `limit=1`, then a second request after a 50 s gap). (2) No lift for closed-loop clients (2b already
does this). (3) Zero-token preemption: a request preempted after prefill reports a TTFT consistent with the chosen
definition. (4) A preempted request finishes with exactly `n_q` tokens and its client is charged once for its prefill.
(5) Σ GPU service = prefill + decode time. (6) Pages in use ≤ pool at every iteration. (7) Σ page-seconds = Σ pages × dt.
(8) T = ∞ equivalence on the whole summary dict. (9) Every client finishes at least one request in every mode of the
mixed workload. (10) Two runs give identical summaries.

**Severity.** Low.

**Recommended action.** Add the ten checks; most are three lines each. Do not advertise checks 3b and 4 as they stand.

## 8. Swap and recomputation assumptions

**Verdict.** Partially valid; the conclusion survives a 25× worse swap.

**Evidence.**
- `sim.py:58-59`: 528 pages × 16 tokens × 131,072 B = 1.08 GB; at 25 GB/s, 44.3 ms. Both directions are charged
  (out at `sim.py:233`, in at `sim.py:262`).
- Not modelled: per-block copy overhead (vLLM swaps block by block and does not reach link bandwidth), allocation and
  synchronisation, CPU memory capacity, concurrent transfers. 25 GB/s is a realistic PCIe 4.0 ×16 figure with pinned
  memory; the laptop's measured copy is 1.0 GB/s (`results/bandwidth.json`).
- Recompute: `prefill_s(r.ctx)` with `ctx = n_p + done` (`sim.py:81-82, 262`), so generated tokens are included.
- Bandwidth sensitivity (same workload):

  | swap bandwidth | per swap | b2_preempt long TTFT / e2e | throughput | swap time in 1,800 s |
  | --- | --- | --- | --- | --- |
  | 25 GB/s | 44 ms | 73 / 181 | 463 | 1.1 s |
  | 5 GB/s | 221 ms | 77 / 193 | 458 | 5.8 s |
  | 1 GB/s | 1.1 s | 96 / 190 | 465 | 19.9 s |

- Recompute thrash (`sweeps.csv`, T ≤ 2 prefills): zero long requests, 297 s of recompute. Mechanism: the recomputed
  prefill is charged to the victim (`charge="preempted"`), its counter stays the maximum, it is always the next victim.

**Explanation.** "Nearly free" holds for throughput even at the laptop's copy speed. "Preemption must use swap" is too
strong: recompute works at T ≥ 4 prefills, and the thrash at small T is partly a consequence of charging the recompute
to the victim and of having no hysteresis.

**Severity.** Low to medium (wording).

**Recommended action.** Say "computed from bytes and bandwidth, not measured"; add the bandwidth row; reword to
"recompute thrashes below two prefills when its cost is charged to the preempted client; swap does not".

## 9. Service-gap metric

**Verdict.** Values verified; metric definition differs from the paper; partially valid.

**Evidence.**
- Reported values reproduced exactly: 197.13, 27.86, 21.31, 140.54, 149.72 GPU-s.
- `sim/metrics.py:14-22` computes max over iterations of (max − min) of **cumulative service from t = 0** among clients
  **active at that instant** (waiting or running). The paper's quantity (Theorem 4.4) is |W_f(t1,t2) − W_g(t1,t2)| over
  **any interval** in which both are **backlogged throughout**, where backlogged means having a request in Q (Table 1,
  Section 2.2). The interval version equals the range of D(t) = W_f(0,t) − W_g(0,t), which can be up to twice ours.
- Recomputed for `b2`: interval gap with "active" = 46.9 GPU-s; interval gap with "in Q throughout" = 27.9; the paper's
  bound 2U with U = one long prefill = 42.4. Under the paper's definition the bound holds; under ours it appears not to.
  55% of (client, iteration) pairs are active but not in Q (short clients with both requests running), which is also why
  the lift question in section 6 matters.
- Token units, `flat`: 8,960 ≤ 2·max(w_p·L_input, w_q·M) = 2·max(8,192, 2·10,240) = 40,960. Holds.

**Explanation.** Our reported numbers happen to coincide with the paper's metric for `b2` and `flat` but the code
computes something else. Jain's index on 30-minute totals is a long-term allocation measure and hides a 47 s swing; the
paper's guarantee is about the short-term interval gap. Both should be reported, with the gap as the primary fairness
metric because it is what the theorem bounds, and Jain as the long-term summary.

**Severity.** Medium.

**Recommended action.** Implement the interval gap over clients with a waiting request throughout the interval (range
of D(t) over pairs); report it next to Jain. Check it against 2U for every mode.

**Expected consequences.** `gap_*` columns change (b2 27.9 → 27.9 under the paper's definition, larger under "active");
the gaps figure is redrawn; no conclusion changes.

## 10. Workload design and bias

**Verdict.** Partially valid: two controls are legitimate, one explanation in the deck is wrong, and finding 2's size is
partly an artifact of fixed lengths.

**Evidence** (all mixed workload, 1,800 s, shared cost model):
- Equal concurrency (6 shorts × 1, 2 longs × 1): flat long share 34.6%, b2 26.3%, b2_mem 12.0%; b2 → b2_preempt long
  TTFT 151 → 55 with e2e 176 → 183. Same picture as the main grid.
- Random lengths (short prompt 128–512, output 16–128; long prompt 4,096–8,192, output 64–512), three seeds: flat long
  share 34.2–34.5%, b2 25.4–25.8%, b2_mem 13.2–16.4% (findings 1 and 3 hold). Preemption fires 1 to 6 times; long TTFT
  100 → 79 / 79 / 96, long e2e 130–147 → 130–136, short TTFT 3.9–4.6 → 4.2–4.3 (slightly worse). Finding 2's size with
  fixed lengths comes from lockstep: all twelve short requests finish together and the pool empties all at once.
- Skip-if-blocked admission instead of head-of-line break: b2 short TTFT 8.7 vs 8.8, b2_mem 7.1 vs 7.2, throughput
  469 vs 466. No difference. Reason: one long request (528 pages) plus five short ones (100) fill 628 of 640 pages; the
  sixth short request needs 20 and 12 are free. Pool space binds, not head-of-line order. The "Why" slide's story ("the
  second long client has the smallest counter, its request does not fit, and VTC's admission stops") and the limits
  slide's "a skip-if-blocked variant would help the shorts too" are not supported.
- Horizon: 8 to 20 long requests per run; p95 on 8 samples is meaningless. The simulator is deterministic, so
  "confidence intervals" need variation in the input (seeds over lengths or arrivals), as above.
- Pool sized to one long request: a deliberate control, stated on the slides, and swept (560–1,536). Legitimate, with the
  caveat that it selects the regime where VTC decides at all.
- The deck's "long clients take 57% of the GPU" at 1,536 pages is wrong: `sweeps.csv` gives long share 0.623 and Jain
  0.574; the share and the Jain value were swapped (also in `PLAN.md` and the guide).

**Severity.** Medium (one wrong mechanism on a slide, one wrong number, one overstated effect size).

**Recommended action.** Fix the "Why" slide: preemption helps the short clients by freeing 528 pages, not by bypassing
head-of-line order; drop the skip-if-blocked follow-up or report that it changes nothing. Add the random-length seeds as
a robustness row. Replace 57% with 62%. Report long-client latencies with their sample size.

## 11. Contribution and claims

**Classification.**
- Reproductions: VTC's Algorithm 2 in a simulator; B.2's idea of a profiled cost (our fit replaces their quadratic); the
  C.3 sentence "if the difference in service is larger than a threshold, preempt and swap in lower counters".
- Extensions of the paper: the page-second term in the counter (not in the paper; memory-time pricing exists in cluster
  scheduling and the report needs that related work); C.3 made concrete (victim choice, M, who pays, swap vs recompute,
  T sweep) and measured; service reported under three definitions; the pool sweep.
- Novel implementation choices: reserving prompt plus maximum output; charging memory during stalls; treating
  closed-loop clients as continuously backlogged.
- New empirical findings: the Ollama cost curves and the interference measurement on an M1 Max; preemption moves the
  first token and not completion; recompute thrash when charged to the victim; the memory price's monotone trade.
- Consequences of modelling assumptions: finding 1's sign (batching model); finding 2's size (fixed lengths); the
  control (definition of work-conserving); the combined mode's parking (preemption right after admission).

**Claims.**
1. "Preemption improves waiting time for both groups without changing shares": partially supported. First-token latency
   yes, shares yes, completion time no (unchanged for `b2_preempt`, 70 s worse for the combined mode). Overstated as
   "wait less".
2. "Memory pricing is a policy knob, not a universal fairness improvement": supported. Holds under both batching
   models, equal concurrency, random lengths and three seeds; monotone in β.
3. "Swapping is nearly free": supported within the model, including at 25× lower bandwidth; the cost is computed, not
   measured.
4. "T must exceed the largest single counter charge": partially supported. True for recompute charged to the victim;
   swap works at T = ¼ prefill (70 preemptions, 6 s). Summary bullet 4 should say "for recompute".
5. "Without memory pressure VTC does not meaningfully influence scheduling": supported, and definitional (a
   work-conserving admission with room for everyone admits everyone); the 57% figure is wrong (62%).

---

## Overall assessment

The simulator is internally correct: service is conserved to the last digit, the pool is never exceeded, preemption
bookkeeping charges once, T = ∞ reproduces the non-preemptive modes exactly, and the runs are deterministic. The
reported numbers reproduce. The problems are in what the numbers are claimed to mean: one metric (TTFT) hides parking
in the combined configuration, one finding (1) has a sign that depends on an unmeasured assumption, one slide explains
the wrong mechanism (head-of-line blocking), the measurements are described with the wrong output length, and the single
most consequential modelling decision (closed-loop clients are never lifted) is presented as a bug fix rather than as a
decision.

**Confirmed problems, by priority.**
1. Finding 2 is stated as "wait less"; completion times do not improve and the combined mode parks long requests after
   prefill (sections 1, 2). High.
2. Finding 1's direction depends on the shared-step batching assumption; under additive batching tokens under-serve
   long prompts (section 4). High.
3. The "Why" slide attributes the short clients' wait to head-of-line blocking; skip-if-blocked changes nothing; pool
   space is the constraint (section 10). Medium.
4. Measurements described as 64 output tokens; actual 5 to 30; the interference script did not record token counts
   (section 5). Medium.
5. β presented as a measured resource cost; it is a price that charges 8× the interference the simulator models; the
   "+18%" guide number is wrong (+55%) (section 3). Medium.
6. The closed-loop lift semantics and the two deviations from Algorithm 2 are undeclared; the bursty workload never
   exercises the lift (section 6). Medium.
7. Gap metric differs from the paper's definition (section 9). Medium.
8. "57%" should be 62%; long TTFT for b2 should be 162 (uncensored) not 151 (sections 1, 10). Low to medium.
9. Sanity checks 3b and 4 do not test what they claim (section 7). Low.
10. "T must exceed one prefill" applies to recompute only (section 8). Low.

**Mandatory.** Items 1–8 above are wording, metric and documentation fixes plus one metrics change. **Optional.** The
hysteresis variant, the additive-batching slide (numbers already computed above), random-length seeds as a robustness
row, the ten sanity tests, a measurement rerun with forced 64-token outputs, the bandwidth row.

**Experiments that must be rerun.** None of the simulator runs is invalid; they must be re-summarised with the new
metrics (end-to-end latency, suspended time, interval gap, uncensored TTFT, TTFT at the first decode step), which is
`run_all.py` and `plot.py` again, about two minutes. Measurements: optional rerun.

**Will the conclusions survive?** Evidence, not speculation: finding 3 survives every variant tried (batching model,
concurrency, random lengths, seeds). Finding 2 survives as "first token earlier, completion unchanged, same shares"; the
"both sides wait less" sentence does not. Finding 4 survives for recompute. The control survives with the number fixed.
Finding 1 survives only as a conditional statement; which condition a real server satisfies is not something this
project measured, and the laptop evidence points the other way. That is speculation either way and should be said so.

**Minimal correction plan.** (1) Add e2e, suspended time, interval gap and uncensored TTFT to `metrics.py`; define TTFT
at the first decode step; rerun `run_all.py` and `plot.py`. (2) Reword findings 1 and 2, the "Why" slide, the confidence
table and the summary; fix 57%, 151, 40×, "64 output tokens", β wording. (3) Add one sensitivity slide with the additive
batching grid and the random-length seeds. (4) Add a sentence declaring the closed-loop lift decision. (5) Record
`eval_count` in the interference script and fix the two tests. Everything else is optional for a course project.

---

## Status, November 28 (evening): corrections applied

Mandatory items 1–8 of the list above are done; the ten-test item and the measurement rerun were done in part
(21 sanity checks; the interference script records `eval_count` but was not rerun). What changed in the repo:

- `sim/sim.py`: `t_token` (first decode step) next to `t_first` (prefill end); `suspended` and
  `t_preempted` per request; `preempt_zero_token` counter; `queued` flag in the log; `Cost(shared=False)`
  for additive batching; the lift decision documented in `arrivals()`.
- `sim/metrics.py`: TTFT at the first decode step, mean over served requests, with `waiting_*` separate;
  `ttft_prefill_*` and `ttft_all_*` kept for comparison; `e2e_*`, `e2e_p95_*`, `suspended_*`; `igap_*`
  (interval gap, both clients active throughout) and `igapq_*` (both in Q throughout); `gap_*` kept.
- `sim/run_all.py`: ⅛× point in the β sweep; `batching` sweep (five modes, additive cost).
- `sim/workloads.py`: bursty period 100 → 400 s, so the lift fires.
- `sim/test_sanity.py`: rewritten, 21 checks (lift on a genuinely idle client, full T = ∞ equivalence,
  preempted request completes with n_q tokens, conservation, pool bound, page-second sum, determinism).
- `sim/plot.py`, `sim/try_one.py`: new columns; `fig_f2_e2e_long`, `fig_f_e2e_long`, `fig_batching`.
- `measure/ollama_interference.py`: records `eval_tokens`.
- `results/runs.csv`, `sweeps.csv`, `figures/*`: regenerated. No simulator result changed; the reported
  latency numbers changed as predicted in sections 1 and 2.
- `slides/build_talk.py` → `project-talk.pptx`, `notes.md` (29 slides; one new: the batching sensitivity).
  `.key` and `.pdf` still need `python3 slides/make_keynote.py` with Keynote closed.
- `PLAN.md`, `README.md`, and the site page `CS854/project-guide.md` (sections 4–14) updated.

Not done, optional: the hysteresis variant of the preemption rule (do not preempt a request admitted in the
previous iteration); random lengths as a workload in the repo (the audit's three-seed numbers are quoted in
the guide from the scratchpad runs); a measurement rerun with 64-token outputs; the bandwidth row as a figure.

---

## Second review, November 28: what it added and what was done

Two later reviews of the corrected repository found the problems below, which this audit did not have. All were
fixed on the branch `fix/review-findings`; the new numbers
are in `results/` and in the status section of `PLAN.md`. Every number in sections 1–11 above comes from the old
design (one deterministic run per configuration, identical request lengths, the old cost fit) and is superseded
by the result files; the sections are kept as the record.

**Findings and what changed.**

1. *Lockstep.* With identical lengths the twelve short requests moved together and results depended on phase
   accidents: in the old pool sweep at 768 pages one preemption halved short TTFT (11.4 → 5.7 s). Section 10 saw
   the effect on finding 2 with three seeds but kept the single runs. Changed: each client draws its request
   lengths from its own seeded generator; every configuration runs on 20 seeds; `runs.csv` and `sweeps.csv`
   report mean, sd and pooled percentiles, `paired.csv` same-seed differences; the fixed-length runs are kept
   only as `legacy_fixed.csv`.
2. *T on a knife edge, and T not swept for `b2_preempt`.* T was exactly one long prefill charge and the rule
   tests `gap <= T`, so a change of T in the twelfth digit changed the `b2_preempt` results; only the combined
   mode had a T sweep. Changed: random prompt lengths remove the exact tie (`legacy_T_edge` rows show the old
   case); T = T_factor × T_ref with T_ref = prefill_s(8,192) = 21.74 GPU-s, swept 0.25× to 8× for both
   preemptive modes, swap and recompute. Result: with swap the rule fires only in a narrow band
   (never at T ≥ 1.5 T_ref).
3. *β's median and the missing control.* The 0.003868 is a median over a bimodal sample (requests stalled
   behind the long prefill and requests that were not), and nothing separated "a second sequence in the batch"
   from "a sequence holding a lot of KV". Changed: the interference script has a control run C (short client next
   to a short request); a run on an M4 Pro (`results/m4pro/`) shows about 70% of the slowdown also happens next to
   a 262-token request, and a memory-only price of 0.000518 per page; β is described as a reference price for a
   policy knob; `params.json` records the alternatives (below-200-ms rows 0.002040, decode-fit 0.000467, the
   control run's values); the simulator still uses 0.003868 and does not read the m4pro files.
4. *First token at prefill.* Real engines sample the first token from the logits of the prefill. Changed: the
   first token leaves at the end of the prefill and `n_q − 1` decode steps follow; because TTFT then cannot see a request parked right after its first token, each
   request's largest inter-token gap (`itl_max_*`), end-to-end p50/p95 and time suspended are reported next to it.
5. *Pooled tail latency.* A p95 over the 9 to 29 long requests one run finishes (mixed workload) says little.
   Changed: percentiles pooled over all finished requests of all 20 seeds (`*_pooled_p50/p95/max`).
6. *Throughput counting.* Tokens of a request that was swapped out when the run ended were dropped. Changed:
   throughput comes from monotone prompt and output counters; `out_tok_s` (output tokens only) is reported too.
7. *Interval-gap endpoint.* `interval_gap` dropped the left endpoint of each interval (a one-iteration example
   with a true difference of one short prefill returned 0). Fixed and covered by a sanity check.
8. *The recompute explanation.* Section 8 attributed the recompute thrash to the victim paying for it. The
   `charge_recompute` sweep shows the same collapse when the admitted client or nobody pays (0.45, 0.60, 0.60 long
   requests finished in 30 minutes); the cause is T below the admission jump of a long request.
9. *Interleaving in the Ollama log.* The server log of the November 26 run (`results/ollama_parallel.log`,
   `n_batch = 512`) and the client-side token gaps of the new run (about 1.8 s next to the long prefill, not a full
   stall) show that Ollama interleaves prefill chunks with decodes, while the simulator stalls every decode for a
   whole prefill iteration. Not changed in the model; stated as a limit.
10. *The pool boundary.* The docs said the configurations coincide at 1,536 pages; at the nominal shapes two long
    requests and twelve short ones fit in 1,296. Changed: the pool sweep has a 1,296 point, and from there the
    swept modes agree within 0.3 long requests; the memory term has no effect from 768 pages up.
11. *The memory term under the paper lift rule.* Section 6 measured the literal Algorithm 2 lift for `b2` only.
    Changed: `lift="paper"` is an option of the simulator and the `lift_paper` sweep runs all five modes: the
    long clients get 0.399 to 0.497 of the GPU, and the memory term barely moves their share (`b2` 0.474,
    `b2_mem` 0.457).
12. *Also fixed.* The preemption rule took the smallest counter among all active clients as the under-served
    one; it is now the client admission would seat next. `protect_tokens` option; a swap copies the KV actually
    held; `preempt_zero_token` became `preempt_early`. The cost fit had a negative prefill intercept (37% low at
    149 tokens) and divided decode time by the token count; it now fits decode per interval and prefill on
    relative error with non-negative coefficients. The measurement scripts run in raw mode to their token cap
    and print a warning when a call stops short. The batching model and the prefill speed are sweeps
    (`batching_additive`, `hardware`), as are swap bandwidth and `protect_tokens`. The sanity suite was rewritten
    (59 checks).

**Statements in this audit that are superseded.**

- Section 1, recommended action, "define TTFT as the end of the first decode step": the code now emits the first
  token at the end of the prefill and reports the largest inter-token gap next to TTFT.
- Section 2, the suggested wording "preemption brings the first token forward for both groups": on 20 seeds it
  brings it forward for the long clients only; short TTFT changes by +0.06 s (7 seeds lower, 13 higher).
- Section 8 and claim 4, "recompute works at T ≥ 4 prefills" and the thrash explained by the victim paying:
  see item 8; the T sweeps of both preemptive modes replace the old numbers.
- Section 9, "interval gap with 'in Q throughout' = 27.9" for `b2` and "b2 27.9 → 27.9": the metric as
  implemented gave 2.9 in `results/runs.csv` at commit `22e4d67`, not 27.9; after the endpoint fix it is
  3.9 ± 0.3 over 20 seeds.
- Sections 4, 6 and 8, the additive-batching grid, the 50.6% under the paper lift and the bandwidth table:
  replaced by the `batching_additive`, `lift_paper` and `bandwidth` sweeps on 20 seeds.
- Overall assessment, "the simulator is internally correct": conservation, the pool bound, single charging of
  preemptions, T = ∞ equivalence and determinism held, but the throughput counter, the interval-gap endpoint,
  the under-served client in the preemption rule and the first-token convention were wrong, and the single
  fixed-length runs measured lockstep (items 1, 4, 6, 7, 12).
- Overall assessment, "None of the simulator runs is invalid": every result was rerun on 20 seeds.
- Status section above, "21 sanity checks" and "No simulator result changed": the suite now has 59 checks, and
  every number changed with the new design.
