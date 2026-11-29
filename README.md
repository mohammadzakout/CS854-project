# Memory-Aware Fair Scheduling for LLM Serving

CS 854 (Fall 2026) project, Mohammad Zakout and Xiyao Wang.

VTC (Sheng et al., OSDI 2024) charges clients for tokens. We add a charge for the KV memory a request
holds over time, implement the preemption rule the paper leaves as future work (Appendix C.3), and compare
five scheduler configurations in a simulator driven by timings measured with Ollama on a laptop.

The plan, what changed while building it, and the results table are in [PLAN.md](PLAN.md). The November 28
audit of the code, data and claims, the second review that followed it, and what was corrected because of
them, are in [AUDIT.md](AUDIT.md). The talk is `slides/project-talk.key` (also `.pptx` and `.pdf`); the
speaker notes are `slides/notes.md`.

## What is where

```
measure/ollama_profile.py       Measurement 1: prefill and decode time vs prompt length       -> results/profile.csv
measure/fit_cost.py             fit prefill_s(n) and decode_ms(ctx) from a profile csv        -> results/cost.json
measure/copy_bandwidth.py       one-way host-memory copy bandwidth, for the swap cost         -> results/bandwidth.json
measure/ollama_interference.py  Measurement 2: a short client alone, next to a long request, next to a short one
                                                                -> results/interference.csv, interference_neighbours.csv
sim/sim.py                      the simulator: Request, Client, GPU, Sim; five modes; reads results/cost.json
sim/workloads.py                the four workloads (closed-loop clients); seeded random request lengths
sim/metrics.py                  service under three definitions, service gaps, Jain, TTFT, end-to-end,
                                largest inter-token gap, time suspended, throughput
sim/test_sanity.py              59 checks that must pass before any result is believed (about 5 s)
sim/try_one.py                  run ONE configuration on one seed with knobs of your choice, print it in words
                                (--gantt also draws figures/try_gantt.png)
sim/run_all.py                  every configuration on 20 seeds: 5 modes x 4 workloads plus the sweeps
                                -> results/runs.csv, runs_per_seed.csv, sweeps.csv, sweeps_per_seed.csv,
                                   paired.csv, legacy_fixed.csv, params.json, run_all.log
sim/plot.py                     regenerates figures/ from the result files
slides/diagrams.py              setup diagrams for the talk
slides/build_talk.py            builds project-talk.pptx and notes.md
slides/make_keynote.py          adds presenter notes in Keynote, saves .key, exports .pdf
```

The result files:

```
results/profile.csv             M1 Max profile, November 26 (the calibration the simulator uses)
results/cost.json               the fit of that profile: prefill a, b, c; decode d, e; fit errors
results/bandwidth.json          the laptop's copy bandwidth (1.0 GB/s) and the 25 GB/s PCIe figure assumed
results/interference.csv        Measurement 2 from November 26: the old script, runs A and B only, old columns
results/ollama_parallel.log     the server log of that run
results/runs.csv                main grid: one row per workload x mode, aggregated over 20 seeds
results/runs_per_seed.csv       the same, one row per simulation (seed)
results/sweeps.csv              sweeps on the mixed workload, aggregated over 20 seeds (columns sweep, x first)
results/sweeps_per_seed.csv     the same, one row per simulation
results/paired.csv              same-seed differences, treatment minus baseline, main grid
results/legacy_fixed.csv        the old fixed-length (lockstep) runs, one each; a labelled comparison, not a result
results/params.json             seeds, T_ref, beta and its reference alternatives, cost, sweep definitions
results/run_all.log             what run_all.py printed: the readable summary of all of the above
results/m4pro/                  the new measurement scripts run on a second machine (M4 Pro, 24 GB, November 28):
                                profile.csv/.log, cost.json, interference.csv/.log, interference_neighbours.csv.
                                A validation and control run. The simulator does not use these files
                                (run_all.py only records the prices they imply in params.json).
```

## Requirements

Python 3.9+. The simulator (`sim/sim.py`, `workloads.py`, `metrics.py`, `run_all.py`, `test_sanity.py`) needs
only the standard library; `numpy` for `fit_cost.py`, `copy_bandwidth.py` and `plot.py`; `matplotlib` for
`plot.py`, `try_one.py --gantt` and the diagrams; `requests` for the Ollama scripts; `python-pptx` and
`Pillow` for the slides. Ollama with `llama3.1:8b` pulled for the measurements; Keynote for the `.key`
export (the `.pptx` builds without it).

## Run order

```
python3 measure/ollama_profile.py          # ~3 minutes of full GPU load; overwrites results/profile.csv
python3 measure/fit_cost.py                 # overwrites results/cost.json
python3 measure/copy_bandwidth.py
python3 sim/test_sanity.py                  # ~5 s; ends with "all sanity checks passed"
python3 sim/run_all.py                      # ~3.5 minutes on 14 cores: 2,588 simulations of 30 simulated minutes
python3 sim/plot.py
python3 slides/diagrams.py && python3 slides/build_talk.py && python3 slides/make_keynote.py
```

Results are committed, so `sim/run_all.py` onward works without rerunning the measurements, and rerunning
them replaces the M1 Max calibration (use `--out` to write somewhere else, as for `results/m4pro/`).

`sim/run_all.py` options: `--seeds N` (seeds 0..N-1, default 20), `--jobs J` (worker processes, default all
cores; the output does not depend on it), `--quick --out DIR` (smoke test: 2 seeds, 300 s horizon, written
to a scratch directory; `--quick` refuses to run without `--out`). The run time grows linearly with the seeds.

`sim/try_one.py` takes `--mode`, `--workload`, `--seed` (an integer, or `none` for identical lengths),
`--pool`, `--T`, `--M`, `--beta`, `--kind`, `--charge`, `--lift`, `--protect`, `--batching`,
`--prefill-speedup`, `--bandwidth`, `--horizon`, `--gantt`. One run is one seed; compare with `results/runs.csv`
before believing a difference.

## How to read the results

- Every configuration runs on seeds 0..19. A seed fixes the sequence of request lengths each client sends
  (short: prompt 128–384, output 32–96 tokens; long: prompt 6,144–8,192, output 128–384), and the same seed
  gives the same sequence under every scheduler mode.
- In `runs.csv` and `sweeps.csv`, a column `k` is the mean over the 20 seeds of that run's summary value and
  `k_sd` its sample standard deviation across seeds. `run_all.log` prints them as mean±sd.
- Percentiles inside one 30-minute run rest on 9 to 29 finished long requests (mixed workload), so the files also pool every finished
  request of all 20 seeds: `e2e_{short,long}_pooled_p50`, `_pooled_p95`, `_pooled_max`,
  `itl_max_{kind}_pooled_p95`, `ttft_{kind}_pooled_p95`, and `finished_{kind}_total`. Use these for tails.
- `paired.csv` compares two modes on the same seed: `mean_diff` is the mean of (treatment − baseline) over
  the 20 seeds, `n_negative` / `n_positive` count the seeds where the difference is below / above zero. A
  claim that "X lowers Y" should come with that count (for example 20 of 20).
- TTFT is the first output token, which leaves at the end of the request's prefill. It cannot see a request
  that is preempted right after that token, so read it next to `e2e_*` (last token), `itl_max_*` (each
  request's largest gap between two tokens) and `suspended_*` (time swapped out or dropped).
- `throughput_tok_s` counts prompt and output tokens processed, `out_tok_s` output tokens only.
- beta is a price for holding memory, a policy knob, not a measured cost; `params.json` records the
  reference value used (0.003868) and the alternatives.
- `legacy_fixed.csv` is the old one-run-per-configuration design with identical lengths, kept to show how
  lockstep behaves. Do not quote it as a result.

## The measurements

Both Ollama scripts send prompts of fresh random words in raw mode (no chat template: the model continues the
text), so every call runs to its output cap; with an instruction prompt the model stopped after 5 to 32
tokens. Calls are streamed and the client-side timings (time to first token, mean and largest gap between
streamed tokens) are recorded next to Ollama's own counters. Each script prints a warning for every call that
does not reach its cap.

```
python3 measure/ollama_profile.py [model] [--out PATH]
python3 measure/fit_cost.py [--src PATH] [--out PATH]
```

`fit_cost.py` fits decode time per decode interval (Ollama's `eval_duration` covers `eval_count − 1`
intervals; the first token comes from the prompt pass) and fits prefill on relative error with non-negative
coefficients. It writes the per-length fit errors into the json.

The interference measurement needs a server with parallel slots (the menu-bar app serves one request at a
time and can stay open). In one terminal:

```
OLLAMA_HOST=127.0.0.1:11435 OLLAMA_NUM_PARALLEL=4 OLLAMA_MAX_LOADED_MODELS=1 ollama serve
```

and in another:

```
OLLAMA_URL=http://127.0.0.1:11435 python3 measure/ollama_interference.py [model] [--out PATH] \
    [--neighbours-out PATH] [--short-n N] [--head-start SECONDS]
```

It makes three runs with the same measured client (10 requests of 256 prompt tokens, 64 output tokens, the
same prompts in every run): A alone; B next to a neighbour loop that keeps one long request (8K prompt,
256 output) running; C next to a neighbour that keeps one short request (256 prompt, 256 output) running. C is
the control: the same concurrency as B with almost no memory held. Each measured request records which phase
the neighbour was in (prefill, decode, mixed, none). It writes `interference.csv` (measured requests) and
`interference_neighbours.csv` (every neighbour request), and writes nothing if the neighbour thread failed or
a measured request in B or C did not overlap a neighbour. About three minutes of full GPU load. Stop the
second server with Ctrl-C afterwards; `pkill -f "ollama serve"` also kills the menu-bar app's server.

`results/interference.csv` is still the November 26 run of the old script (columns run, i, prompt_tokens,
prefill_s, decode_ms_per_tok, wall_s; runs A and B). `run_all.py` derives the reference beta from it.
Careful: if that file is replaced by output of the new script, `run_all.py` switches to the memory-only price
(B minus C, decode phase; 0.000518 on the M4 Pro run, about an eighth of the price used now), which changes
every memory-term result.
To measure without changing the simulation, write elsewhere with `--out`, as was done for `results/m4pro/`.
