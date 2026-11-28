# Memory-Aware Fair Scheduling for LLM Serving

CS 854 (Fall 2026) project, Mohammad Zakout and Xiyao Wang.

VTC (Sheng et al., OSDI 2024) charges clients for tokens. We add a charge for the KV memory a request
holds over time, implement the preemption rule the paper leaves as future work (Appendix C.3), and compare
five scheduler configurations in a simulator driven by timings measured with Ollama on a laptop.

The plan, what changed while building it, and the results table are in [PLAN.md](PLAN.md). The November 28
review of the code, data and claims, and what was corrected because of it, is in [AUDIT.md](AUDIT.md).
The talk is `slides/project-talk.key` (also `.pptx` and `.pdf`); the speaker notes are `slides/notes.md`.

## What is where

```
measure/ollama_profile.py       Measurement 1: prefill and decode time vs length   -> results/profile.csv
measure/fit_cost.py             fit prefill_s(n) and decode_ms(ctx)                -> results/cost.json
measure/copy_bandwidth.py       memory-copy bandwidth, for the swap cost           -> results/bandwidth.json
measure/ollama_interference.py  Measurement 2: short client next to a long one    -> results/interference.csv
sim/sim.py                      the simulator: Request, Client, GPU, Sim; five modes; ~300 lines
sim/workloads.py                the four workloads (closed-loop clients)
sim/metrics.py                  three service definitions, interval service gap, Jain, TTFT, end-to-end, suspended time, throughput
sim/test_sanity.py              21 checks that must pass before any result is believed
sim/try_one.py                  run ONE configuration with knobs of your choice and print the result in words
sim/run_all.py                  5 configurations x 4 workloads, plus beta, T, charge and pool sweeps -> results/runs.csv, sweeps.csv
sim/plot.py                     the figures                                       -> figures/*.png
slides/diagrams.py              three setup diagrams for the talk
slides/build_talk.py            builds project-talk.pptx and notes.md
slides/make_keynote.py          adds presenter notes in Keynote, saves .key, exports .pdf
```

## Requirements

Python 3.9+, `numpy`, `matplotlib`, `requests`, `python-pptx`, `Pillow`; Ollama with `llama3.1:8b` pulled;
Keynote for the `.key` export (the `.pptx` builds without it).

## Run order

```
python3 measure/ollama_profile.py          # ~3 minutes, the laptop fan will run
python3 measure/fit_cost.py
python3 measure/copy_bandwidth.py
python3 sim/test_sanity.py
python3 sim/run_all.py                      # ~1 minute (30 simulated minutes per run)
python3 sim/plot.py
python3 slides/diagrams.py && python3 slides/build_talk.py && python3 slides/make_keynote.py
```

Results are committed, so `sim/run_all.py` onward works without rerunning the measurements.

## The interference measurement

Ollama's menu-bar app serves one request at a time, so this one runs against a second server with
parallel slots (the menu-bar app can stay open). In one terminal:

```
OLLAMA_HOST=127.0.0.1:11435 OLLAMA_NUM_PARALLEL=4 OLLAMA_MAX_LOADED_MODELS=1 ollama serve
```

and in another:

```
OLLAMA_URL=http://127.0.0.1:11435 python3 measure/ollama_interference.py
python3 sim/run_all.py && python3 sim/plot.py        # beta is taken from the measurement when the csv exists
```

About two and a half minutes of full GPU load. `results/interference.csv` is the run from November 26.
Stop the second server with Ctrl-C afterwards; `pkill -f "ollama serve"` also kills the menu-bar app's server.
