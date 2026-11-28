#!/usr/bin/env python3
"""Run every configuration over many seeds and write the result files.

    python sim/run_all.py [--seeds N] [--jobs J] [--quick] [--out DIR]

Why many seeds. With identical request lengths every short request moves in lockstep with the others, and
one extra preemption can halve a latency: the old single deterministic run per configuration measured
phase accidents. Here every configuration runs on seeds 0..N-1 (seeded request lengths, the same sequence
per client under every scheduler mode), and the files report the mean and spread over seeds, plus paired
same-seed differences between modes. The fixed-length lockstep case is kept only as a labelled legacy run.

What runs (all with the pool, horizon and bandwidth below unless a sweep varies them):
    main grid        4 workloads x 5 modes                                        -> runs*.csv
    sweeps (mixed)   beta, T, who pays for the preemption, pool size, batching model, counter-lift rule,
                     hardware (prefill speed, batching), swap bandwidth, protect_tokens   -> sweeps*.csv
    legacy           seed=None (identical lengths), one run per configuration             -> legacy_fixed.csv
    paired.csv       treatment - baseline on the same seed, main grid
    params.json      everything needed to reproduce;  run_all.log  this script's own printed output

Reproducibility. Each simulation is deterministic; results are gathered in job order (never in completion
order) and aggregated in the main process, so the files do not depend on --jobs.

The preemption threshold. T = T_factor * T_ref with T_ref = prefill_s(MAX_LONG_PROMPT), the largest single
admission charge of the GPU-time counter. With fixed lengths a long prompt's charge equals T_ref exactly and
the rule compares counter gaps with `<=`, so a 1e-12 change in T flipped results (the legacy rows at
T_ref * (1 -/+ 1e-9) show it). With random prompt lengths the charge of an admission almost never equals T
exactly, which removes that knife edge.
"""

import argparse
import csv
import json
import math
import os
import statistics
import sys
import time
from array import array
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
RES = os.path.join(HERE, "..", "results")

from sim import Sim, Cost, PAGE                          # noqa: E402
from workloads import WORKLOADS, LONG, MAX_LONG_PROMPT   # noqa: E402
from metrics import summarize, pct                       # noqa: E402

MODES = ["flat", "b2", "b2_preempt", "b2_mem", "b2_mem_preempt"]
POOL_PAGES = 640           # 10K tokens of KV = 1.25 GB for llama3.1:8b: one long request plus five short ones fill it
HORIZON = 1800.0           # simulated seconds per run: long enough for each long client to get 10+ requests
BANDWIDTH_GBPS = 25.0      # swap bandwidth assumed for a server GPU
DEFAULT_SEEDS = 20
QUICK_SEEDS, QUICK_HORIZON = 2, 300.0
LONG_PAGES = (LONG[0] + LONG[1] // 2) / PAGE    # 520: the pages a long request holds on average (prompt + half its output)

SET = {"beta": None, "horizon": HORIZON}         # filled in by main(); read by config() in the main process only
LOG = []

# every column of a run row that is a knob and not a measurement
KNOBS = ["workload", "mode", "seed", "beta", "T", "T_factor", "M", "pool_pages", "charge", "preempt_kind", "lift",
         "protect_tokens", "batching", "prefill_speedup", "bandwidth_gbps"]
PAIRED_COMPARISONS = [("b2", "flat"), ("b2_preempt", "b2"), ("b2_mem", "b2"), ("b2_mem_preempt", "b2_mem"),
                      ("b2_mem_preempt", "b2")]
PAIRED_METRICS = ["ttft_short_s", "e2e_short_s", "ttft_long_s", "e2e_long_s", "e2e_p95_long_s", "itl_max_long_s",
                  "suspended_long_s", "finished_long", "long_share_gpu", "jain_gpu", "jain_mem", "throughput_tok_s",
                  "out_tok_s"]


def say(text=""):
    """Print and remember: the log file is this script's own output, so it cannot go stale."""
    print(text)
    LOG.append(text)


# ---- the memory price -------------------------------------------------------------------------------
def slowdown_price(a_ms, b_ms):
    """(median(b) - median(a)) / median(a), clipped at 0, divided by the pages a long request holds."""
    if not a_ms or not b_ms:
        return None
    ma = statistics.median(a_ms)
    if ma <= 0:
        return None
    return max((statistics.median(b_ms) - ma) / ma, 0.0) / LONG_PAGES


def interference_prices(path):
    """Prices implied by one interference csv (old or new schema); every value is None when it cannot be computed.
      all_rows       short client next to a long request ("B_with_long", all rows) against alone ("A_alone"):
                     relative slowdown of the median decode time, over the 520 pages the long request holds.
                     In the November 26 csv that median mixes requests stalled behind the long prefill with
                     requests that were not, so it blends a compute stall with a memory effect.
      below_200ms    the same on the "B_with_long" rows below 200 ms/token (the requests that were not stalled).
      decode_phase   new schema only (`neighbour_phase` column): "B_with_long" rows whose neighbour was decoding,
                     against "A_alone". Still includes the cost of a second sequence being in the batch at all.
      memory_only    new schema only, needs the "C_with_short" control: (B decode-phase - C decode-phase) / A.
                     The control has the same second sequence in the batch but almost no KV held, so this is
                     the part of the slowdown that the long neighbour's memory accounts for."""
    out = {"all_rows": None, "below_200ms": None, "decode_phase": None, "memory_only": None,
           "rows": 0, "columns": [], "n_decode_phase": {"B_with_long": 0, "C_with_short": 0}}
    if not os.path.exists(path):
        return None
    rows = list(csv.DictReader(open(path)))
    out["rows"], out["columns"] = len(rows), (list(rows[0].keys()) if rows else [])

    def values(run, phase=None):
        sel = [r for r in rows if r.get("run") == run and (phase is None or r.get("neighbour_phase") == phase)]
        return [float(r["decode_ms_per_tok"]) for r in sel if r.get("decode_ms_per_tok") not in (None, "")]

    a, b = values("A_alone"), values("B_with_long")
    out["all_rows"] = slowdown_price(a, b)
    out["below_200ms"] = slowdown_price(a, [v for v in b if v < 200.0])
    if "neighbour_phase" in out["columns"]:
        bd, cd = values("B_with_long", "decode"), values("C_with_short", "decode")
        out["n_decode_phase"] = {"B_with_long": len(bd), "C_with_short": len(cd)}
        if a and len(bd) >= 3:
            out["decode_phase"] = slowdown_price(a, bd)
            if len(cd) >= 3:
                ma = statistics.median(a)
                out["memory_only"] = max(statistics.median(bd) - statistics.median(cd), 0.0) / ma / LONG_PAGES
    return out


def reference_prices(cost):
    """Reference prices for beta, the memory price of the counter. beta is a POLICY KNOB that the sweeps vary,
    not a measured per-page memory cost. The numbers that frame it:
      reference_all_rows, reference_below_200ms, reference_decode_phase, reference_memory_only
                       from results/interference.csv, see interference_prices().
      fit_implied      the price the simulator's own decode model implies: e * PAGE / d, the fraction by which
                       one held page slows every decode step.
      control_run      the same four prices from results/m4pro/interference.csv, a run of the new script
                       (with the short-neighbour control) on a second machine. Recorded for reference; never used.
    Used for the runs: for a csv without a `neighbour_phase` column (the November 26 one), reference_all_rows,
    the price every earlier result of the project used; for a csv from the new script, reference_memory_only,
    or fit_implied when there are too few decode-phase rows; with no csv, fit_implied."""
    out = {"fit_implied": cost.e * PAGE / cost.d, "reference_all_rows": None, "reference_below_200ms": None,
           "reference_decode_phase": None, "reference_memory_only": None, "long_pages": LONG_PAGES,
           "interference_csv": None, "control_run": interference_prices(os.path.join(RES, "m4pro", "interference.csv"))}
    main = interference_prices(os.path.join(RES, "interference.csv"))
    new_schema = False
    if main is not None:
        out["interference_csv"] = {"rows": main["rows"], "columns": main["columns"], "n_decode_phase": main["n_decode_phase"]}
        for k in ("all_rows", "below_200ms", "decode_phase", "memory_only"):
            out["reference_" + k] = main[k]
        new_schema = "neighbour_phase" in main["columns"]
    if new_schema:
        name = "reference_memory_only" if out["reference_memory_only"] is not None else "fit_implied"
    else:
        name = "reference_all_rows" if out["reference_all_rows"] is not None else "fit_implied"
    out["used"], out["used_name"] = out[name], name
    return out


# ---- configurations ---------------------------------------------------------------------------------
def make_cost(batching="shared", speedup=1, bandwidth=BANDWIDTH_GBPS):
    cost = Cost(bandwidth_gbps=bandwidth, shared=(batching == "shared"))
    if speedup != 1:                               # faster prefill hardware: divide the prefill coefficients
        cost.a, cost.b, cost.c = cost.a / speedup, cost.b / speedup, cost.c / speedup
    return cost


def config(workload, mode, beta_factor=1.0, T_factor=1.0, pool=POOL_PAGES, charge="preempted", kind="swap",
           lift="closed_loop", protect=0, batching="shared", speedup=1, bandwidth=BANDWIDTH_GBPS,
           sweep=None, x=None):
    """One fully resolved configuration (everything but the seed). T is T_factor times the reference
    threshold of THIS cost model (a faster prefill makes T_ref smaller)."""
    cost = make_cost(batching, speedup, bandwidth)
    return {"sweep": sweep, "x": x, "workload": workload, "mode": mode,
            "beta": beta_factor * SET["beta"], "T": T_factor * cost.prefill_s(MAX_LONG_PROMPT), "T_factor": T_factor,
            "M": pool // 10, "pool_pages": pool, "charge": charge, "preempt_kind": kind, "lift": lift,
            "protect_tokens": protect, "batching": batching, "prefill_speedup": speedup, "bandwidth_gbps": bandwidth,
            "horizon_s": SET["horizon"]}


def build_main():
    return [config(w, m) for w in WORKLOADS for m in MODES]


def build_sweeps():
    """Returns (configs, definitions). All sweeps run the mixed workload."""
    cfgs, defs = [], {}

    def add(name, desc, x_meaning, items):
        defs[name] = {"workload": "mixed", "x": x_meaning, "description": desc,
                      "modes": sorted({c["mode"] for c in items}, key=MODES.index),
                      "x_values": list(dict.fromkeys(c["x"] for c in items)), "configs": len(items)}
        cfgs.extend(items)

    betas = (0.0, 0.125, 0.25, 0.5, 1.0, 2.0, 4.0)
    for mode in ("b2_mem", "b2_mem_preempt"):
        add(f"beta_{mode}", f"memory price beta = x * beta_used, mode {mode}", "beta / beta_used",
            [config("mixed", mode, beta_factor=f, sweep=f"beta_{mode}", x=f) for f in betas])
    factors = (0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 4.0, 8.0)
    for mode in ("b2_preempt", "b2_mem_preempt"):
        for kind in ("swap", "recompute"):
            name = f"T_{mode}_{kind}"
            add(name, f"preemption threshold T = x * T_ref, mode {mode}, {kind} preemption", "T / T_ref",
                [config("mixed", mode, T_factor=f, kind=kind, sweep=name, x=f) for f in factors])
    for kind in ("swap", "recompute"):
        name = f"charge_{kind}"
        add(name, f"who pays for the {kind} overhead, mode b2_mem_preempt", "payer (counter that is charged)",
            [config("mixed", "b2_mem_preempt", charge=ch, kind=kind, sweep=name, x=ch)
             for ch in ("preempted", "admitted", "none")])
    for mode in ("b2", "b2_mem", "b2_preempt"):
        name = f"pool_{mode}"
        add(name, f"KV pool size, M = pool // 10, mode {mode}", "pool pages",
            [config("mixed", mode, pool=p, sweep=name, x=p) for p in (560, 640, 768, 1024, 1296, 1536)])
    add("batching_additive", "every sequence pays the fixed decode cost d (Cost(shared=False)), five modes",
        "batching model", [config("mixed", m, batching="additive", sweep="batching_additive", x="additive") for m in MODES])
    add("lift_paper", "the letter of Algorithm 2's counter lift (lift='paper'), five modes", "lift rule",
        [config("mixed", m, lift="paper", sweep="lift_paper", x="paper") for m in MODES])
    add("hardware", "prefill speed-up (prefill a, b, c divided by it; T_ref recomputed) x batching model",
        "prefill_x<speed-up>_<batching>",
        [config("mixed", m, speedup=s, batching=b, sweep="hardware", x=f"prefill_x{s}_{b}")
         for m in ("flat", "b2", "b2_preempt", "b2_mem") for s in (1, 10) for b in ("shared", "additive")])
    add("bandwidth", "swap bandwidth in GB/s, mode b2_preempt", "GB/s",
        [config("mixed", "b2_preempt", bandwidth=g, sweep="bandwidth", x=g) for g in (1.0, 5.0, 25.0)])
    for mode in ("b2_preempt", "b2_mem_preempt"):
        name = f"protect_{mode}"
        add(name, f"a victim must have produced x tokens since its (re)admission, mode {mode}", "protect_tokens",
            [config("mixed", mode, protect=p, sweep=name, x=p) for p in (0, 8, 32)])
    return cfgs, defs


def build_legacy():
    """Fixed identical lengths (seed=None): every short request moves in lockstep. One run each."""
    cfgs = [config("mixed", m, sweep="legacy_fixed", x=m) for m in MODES]
    for f in (1 - 1e-9, 1.0, 1 + 1e-9):
        cfgs.append(config("mixed", "b2_preempt", T_factor=f, sweep="legacy_T_edge", x=f))
    return cfgs


# ---- one simulation ---------------------------------------------------------------------------------
def request_values(sim):
    """Per-request values the summary only averages: for each kind, e2e of finished requests, largest
    inter-token gap of finished requests with >= 2 tokens, TTFT of every request that had a first token
    (finished or still in flight, the set metrics.summarize uses). Same selection rules as metrics.py."""
    out = {}
    for kind in ("short", "long"):
        done = [r for c in sim.clients if c.kind == kind for r in c.finished]
        inflight = [r for c in sim.clients if c.kind == kind for r in c.waiting + c.running]
        out[kind] = {"e2e": array("d", (r.t_finish - r.arrival for r in done)),
                     "itl": array("d", (r.max_token_gap for r in done if r.n_q >= 2)),
                     "ttft": array("d", (r.t_first_token - r.arrival for r in done + inflight
                                         if r.t_first_token is not None))}
    return out


def worker(job):
    ci, cfg, seed = job
    cost = make_cost(cfg["batching"], cfg["prefill_speedup"], cfg["bandwidth_gbps"])
    sim = Sim(WORKLOADS[cfg["workload"]](seed=seed), cfg["mode"], cost, pool_pages=cfg["pool_pages"], beta=cfg["beta"],
              T=cfg["T"], M=cfg["M"], charge=cfg["charge"], preempt_kind=cfg["preempt_kind"], lift=cfg["lift"],
              protect_tokens=cfg["protect_tokens"], horizon_s=cfg["horizon_s"]).run()
    label = f"{cfg['sweep']}|{cfg['x']}|{cfg['workload']}|{cfg['mode']}|seed {seed}"
    return ci, seed, summarize(sim, label), request_values(sim)


def run_jobs(jobs, n_procs):
    if n_procs <= 1:
        return [worker(j) for j in jobs]
    with Pool(n_procs) as pool:
        return list(pool.imap(worker, jobs, chunksize=4))     # imap keeps the order of `jobs`


# ---- rows and aggregation ---------------------------------------------------------------------------
def seed_row(cfg, seed, summary):
    row = {}
    if cfg["sweep"] is not None:
        row["sweep"], row["x"] = cfg["sweep"], cfg["x"]
    row.update({k: cfg[k] for k in KNOBS if k != "seed"})
    row["seed"] = "none" if seed is None else seed
    ordered = {k: row[k] for k in (["sweep", "x"] if cfg["sweep"] is not None else []) + KNOBS}
    ordered.update({k: v for k, v in summary.items() if k not in ordered})
    return ordered


def is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def mean_sd(values):
    xs = [v for v in values if not math.isnan(v)]
    if not xs:
        return float("nan"), 0.0
    m = math.fsum(xs) / len(xs)
    sd = math.sqrt(math.fsum((v - m) ** 2 for v in xs) / (len(xs) - 1)) if len(xs) > 1 else 0.0
    return m, sd


def aggregate(rows, pools):
    """One row per configuration: knobs, n_seeds, mean of every numeric summary key, its sample sd (_sd),
    and statistics pooled over every request of every seed."""
    first = rows[0]
    out = {k: first[k] for k in (["sweep", "x"] if "sweep" in first else []) + KNOBS if k != "seed"}
    out["n_seeds"] = len(rows)
    keys = [k for k, v in first.items() if k not in out and k != "seed" and is_num(v)]
    sds = {}
    for k in keys:
        out[k], sds[k] = mean_sd([float(r[k]) for r in rows])
    for k in keys:
        out[f"{k}_sd"] = sds[k]
    for kind in ("short", "long"):
        e2e = [v for p in pools for v in p[kind]["e2e"]]
        itl = [v for p in pools for v in p[kind]["itl"]]
        ttft = [v for p in pools for v in p[kind]["ttft"]]
        out[f"e2e_{kind}_pooled_p50"] = pct(e2e, 0.50)
        out[f"e2e_{kind}_pooled_p95"] = pct(e2e, 0.95)
        out[f"e2e_{kind}_pooled_max"] = max(e2e) if e2e else float("nan")
        out[f"itl_max_{kind}_pooled_p95"] = pct(itl, 0.95)
        out[f"ttft_{kind}_pooled_p95"] = pct(ttft, 0.95)
        out[f"finished_{kind}_total"] = len(e2e)
    return out


def group(cfgs, results):
    """results come back in job order; split them per configuration."""
    rows = [[] for _ in cfgs]
    pools = [[] for _ in cfgs]
    for ci, seed, summary, p in results:
        rows[ci].append(seed_row(cfgs[ci], seed, summary))
        pools[ci].append(p)
    return rows, pools


def paired(main_rows, seeds):
    """treatment - baseline on the same seed, main grid."""
    by = {}
    for rows in main_rows:
        for r in rows:
            by[(r["workload"], r["mode"], r["seed"])] = r
    out = []
    for w in WORKLOADS:
        for treat, base in PAIRED_COMPARISONS:
            for metric in PAIRED_METRICS:
                diffs, tv, bv = [], [], []
                for s in range(seeds):
                    t, b = by.get((w, treat, s)), by.get((w, base, s))
                    if t is None or b is None:
                        continue
                    x, y = float(t[metric]), float(b[metric])
                    if math.isnan(x) or math.isnan(y):
                        continue
                    diffs.append(x - y); tv.append(x); bv.append(y)
                if not diffs:
                    continue
                m, sd = mean_sd(diffs)
                out.append({"workload": w, "treatment": treat, "baseline": base, "metric": metric, "n": len(diffs),
                            "mean_diff": m, "sd_diff": sd, "min_diff": min(diffs), "max_diff": max(diffs),
                            "n_negative": sum(1 for d in diffs if d < 0), "n_positive": sum(1 for d in diffs if d > 0),
                            "baseline_mean": math.fsum(bv) / len(bv), "treatment_mean": math.fsum(tv) / len(tv)})
    return out


def write_csv(out_dir, name, rows):
    with open(os.path.join(out_dir, name), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    say(f"wrote {name} ({len(rows)} rows)")


# ---- printing ---------------------------------------------------------------------------------------
def pm(row, key, nd=1):
    m, sd = row[key], row.get(f"{key}_sd", 0.0)
    return "n/a" if m != m else f"{m:.{nd}f}±{sd:.{nd}f}"


def print_main(agg_main):
    cols = [("ttft_short_s", "TTFT s", 1), ("e2e_short_s", "e2e s", 1), ("ttft_long_s", "TTFT l", 0),
            ("e2e_long_s", "e2e l", 0), ("finished_long", "fin l", 1), ("long_share_gpu", "l GPU", 2),
            ("jain_gpu", "J gpu", 2), ("jain_mem", "J mem", 2), ("throughput_tok_s", "tok/s", 0),
            ("preemptions", "preempt", 1)]
    say("\nmain grid, mean±sd over seeds (TTFT s / e2e s: short clients; TTFT l / e2e l: long clients; fin l: long "
        "requests finished; l GPU: long clients' GPU share)")
    for w in WORKLOADS:
        say(f"\n{w}")
        say(f"  {'mode':15s}" + "".join(f"{h:>13s}" for _, h, _ in cols) + f"{'e2e l p50/p95 pooled':>24s}")
        for r in agg_main:
            if r["workload"] != w:
                continue
            pooled = f"{r['e2e_long_pooled_p50']:.0f}/{r['e2e_long_pooled_p95']:.0f}" if r["e2e_long_pooled_p50"] == r["e2e_long_pooled_p50"] else "n/a"
            say(f"  {r['mode']:15s}" + "".join(f"{pm(r, k, nd):>13s}" for k, _, nd in cols) + f"{pooled:>24s}")


def print_sweeps(agg_sweeps, defs):
    say("\nsweeps on mixed (mean over seeds; range across the sweep's configurations)")
    for name, d in defs.items():
        rs = [r for r in agg_sweeps if r["sweep"] == name]
        parts = []
        for key, label in (("ttft_short_s", "short TTFT"), ("e2e_long_s", "long e2e"), ("finished_long", "long done"),
                           ("jain_mem", "J mem"), ("preemptions", "preempt")):
            v = [r[key] for r in rs if r[key] == r[key]]
            parts.append(f"{label} {min(v):.2f}..{max(v):.2f}" if v else f"{label} n/a")
        say(f"  {name:26s} {len(rs):2d} configs, x = {d['x_values']}: " + "; ".join(parts))


# ---- main -------------------------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--seeds", type=int, default=None, help=f"seeds 0..N-1 (default {DEFAULT_SEEDS}; --quick: {QUICK_SEEDS})")
    ap.add_argument("--jobs", type=int, default=os.cpu_count(), help="worker processes (default: all cores)")
    ap.add_argument("--quick", action="store_true", help=f"smoke test: {QUICK_SEEDS} seeds, {QUICK_HORIZON:.0f} s horizon; needs --out")
    ap.add_argument("--out", default=None, help="output directory (default results/)")
    args = ap.parse_args()
    if args.quick and args.out is None:
        ap.error("--quick writes a different grid than the real run; give it a scratch directory with --out DIR")
    out_dir = args.out or RES
    os.makedirs(out_dir, exist_ok=True)
    seeds = args.seeds if args.seeds is not None else (QUICK_SEEDS if args.quick else DEFAULT_SEEDS)
    horizon = QUICK_HORIZON if args.quick else HORIZON
    t0 = time.time()

    cost = Cost(bandwidth_gbps=BANDWIDTH_GBPS)
    prices = reference_prices(cost)
    SET["beta"], SET["horizon"] = prices["used"], horizon
    T_ref = cost.prefill_s(MAX_LONG_PROMPT)
    say(f"seeds 0..{seeds - 1}, horizon {horizon:.0f} s, pool {POOL_PAGES} pages, M {POOL_PAGES // 10}, swap {BANDWIDTH_GBPS:g} GB/s")
    say(f"T_ref = prefill_s({MAX_LONG_PROMPT}) = {T_ref:.4f} GPU-s; default T = 1.0 * T_ref")
    fmt = lambda v: "n/a" if v is None else f"{v:.6f}"
    say(f"beta (a policy knob, not a measured per-page cost): used {prices['used']:.6f} ({prices['used_name']}); "
        f"reference_all_rows {fmt(prices['reference_all_rows'])}, reference_below_200ms {fmt(prices['reference_below_200ms'])}, "
        f"fit_implied {fmt(prices['fit_implied'])}")
    ctl = prices["control_run"]
    if ctl is not None:
        say(f"  control run (results/m4pro, second machine, not used): next to a decoding long request {fmt(ctl['decode_phase'])} per page, "
            f"of which memory only (long minus short neighbour) {fmt(ctl['memory_only'])}")

    main_cfgs = build_main()
    sweep_cfgs, defs = build_sweeps()
    legacy_cfgs = build_legacy()
    cfgs = main_cfgs + sweep_cfgs + legacy_cfgs
    jobs = [(i, c, s) for i, c in enumerate(cfgs) for s in ([None] if c["sweep"] in ("legacy_fixed", "legacy_T_edge") else range(seeds))]
    say(f"{len(main_cfgs)} main configurations, {len(sweep_cfgs)} sweep configurations, {len(legacy_cfgs)} legacy runs: "
        f"{len(jobs)} simulations")
    n_procs = max(1, min(args.jobs, len(jobs)))
    print(f"running on {n_procs} processes ...", file=sys.stderr)       # not in the log: the log must not depend on --jobs
    results = run_jobs(jobs, n_procs)
    rows, pools = group(cfgs, results)

    nm, ns = len(main_cfgs), len(sweep_cfgs)
    main_seed_rows = [r for rs in rows[:nm] for r in rs]
    sweep_seed_rows = [r for rs in rows[nm:nm + ns] for r in rs]
    agg_main = [aggregate(rows[i], pools[i]) for i in range(nm)]
    agg_sweeps = [aggregate(rows[i], pools[i]) for i in range(nm, nm + ns)]
    legacy_rows = []
    for i in range(nm + ns, len(cfgs)):
        r = rows[i][0]
        r = {"legacy_run": cfgs[i]["sweep"], "x": cfgs[i]["x"], **{k: v for k, v in r.items() if k not in ("sweep", "x")}}
        r["lengths"] = "fixed (seed=None, lockstep)"
        legacy_rows.append(r)

    params = {
        "seeds": list(range(seeds)), "n_seeds": seeds, "quick": args.quick, "horizon_s": horizon,
        "pool_pages": POOL_PAGES, "M": POOL_PAGES // 10, "page_tokens": PAGE,
        "T_ref": T_ref, "T_ref_definition": f"prefill_s({MAX_LONG_PROMPT}) of the fitted cost", "T": T_ref, "T_factor": 1.0,
        "max_long_prompt": MAX_LONG_PROMPT,
        "beta": prices["used"], "beta_used": prices["used"], "beta_used_name": prices["used_name"],
        "beta_reference": {k: prices[k] for k in ("reference_all_rows", "reference_below_200ms", "reference_decode_phase",
                                                  "reference_memory_only", "fit_implied", "long_pages",
                                                  "interference_csv", "control_run")},
        "beta_note": "beta is a calibrated policy knob; the references are not a measured per-page memory cost",
        "bandwidth_gbps": BANDWIDTH_GBPS, "pcie_gbps": BANDWIDTH_GBPS,
        "defaults": {"charge": "preempted", "preempt_kind": "swap", "lift": "closed_loop", "protect_tokens": 0,
                     "batching": "shared", "prefill_speedup": 1},
        "modes": MODES, "workloads": list(WORKLOADS),
        "cost": {"prefill_s": {"a": cost.a, "b": cost.b, "c": cost.c}, "decode_ms": {"d": cost.d, "e": cost.e},
                 "kv_bytes_per_token": cost.kv_bytes_per_token,
                 "file": {k: v for k, v in json.load(open(os.path.join(RES, "cost.json"))).items()
                          if k in ("model", "mean_rel_error", "fitted_up_to_tokens")}},
        "sweeps": defs,
        "legacy": {"description": "seed=None (identical lengths), one run each, mixed workload",
                   "runs": [{"run": c["sweep"], "mode": c["mode"], "T_factor": c["T_factor"]} for c in legacy_cfgs]},
        "paired": {"comparisons": [{"treatment": t, "baseline": b} for t, b in PAIRED_COMPARISONS], "metrics": PAIRED_METRICS},
    }
    with open(os.path.join(out_dir, "params.json"), "w") as f:
        json.dump(params, f, indent=2)
    say("wrote params.json")

    print_main(agg_main)
    print_sweeps(agg_sweeps, defs)
    say("\nlegacy fixed-length runs (seed=None, lockstep; one run each)")
    for r in legacy_rows:
        say(f"  {r['legacy_run']:13s} {r['mode']:15s} T/T_ref {r['T_factor']:.9f}: short TTFT {r['ttft_short_s']:.2f}, "
            f"long e2e {r['e2e_long_s']:.1f}, long done {r['finished_long']}, preemptions {r['preemptions']}")
    say("")
    write_csv(out_dir, "runs_per_seed.csv", main_seed_rows)
    write_csv(out_dir, "sweeps_per_seed.csv", sweep_seed_rows)
    write_csv(out_dir, "runs.csv", agg_main)
    write_csv(out_dir, "sweeps.csv", agg_sweeps)
    write_csv(out_dir, "paired.csv", paired(rows[:nm], seeds))
    write_csv(out_dir, "legacy_fixed.csv", legacy_rows)
    with open(os.path.join(out_dir, "run_all.log"), "w") as f:
        f.write("\n".join(LOG) + "\n")
    print(f"wall time {time.time() - t0:.1f} s on {n_procs} processes", file=sys.stderr)


if __name__ == "__main__":
    main()
