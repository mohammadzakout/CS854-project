#!/usr/bin/env python3
"""The figures for the talk and the report. Reads only results/; writes figures/*.png.

    python sim/plot.py

Every bar or point that is a mean over seeds carries a +-1 sd error bar (sample sd over the seeds, the `_sd`
columns of runs.csv and sweeps.csv), and each such figure says how many seeds (`n_seeds`). Pooled percentiles
are over every finished request of every seed and have no error bar. The two pictures that need a simulation
(the Gantt chart and the pool timeline) run the simulator on one seed, named in the figure.

Same drawing style as the meeting-brief deck: 12 in wide, 16 to 20 pt labels, the same five colours.
"""

import csv
import glob
import json
import os
import statistics
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import Patch

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
RES = os.path.join(HERE, "..", "results")
FIG = os.path.join(HERE, "..", "figures")
os.makedirs(FIG, exist_ok=True)

GREEN = "#1B5E3B"; CLAY = "#C0392B"; GOLD = "#C4A15A"; GRAY = "#888888"; BLUE = "#1E5568"; DARK = "#14241F"
LIGHT = "#D5D5D5"
plt.rcParams.update({"font.family": "sans-serif", "font.sans-serif": ["Helvetica", "Arial", "DejaVu Sans"],
                     "font.size": 18, "axes.titlesize": 19, "axes.labelsize": 17, "xtick.labelsize": 15,
                     "ytick.labelsize": 15, "legend.fontsize": 15, "axes.spines.top": False,
                     "axes.spines.right": False, "figure.facecolor": "white"})

MODE_NAME = {"flat": "VTC\ntokens", "b2": "B.2\nGPU time", "b2_preempt": "B.2\n+ preempt",
             "b2_mem": "B.2\n+ memory", "b2_mem_preempt": "B.2\n+ both"}
MODE_COLOR = {"flat": GRAY, "b2": BLUE, "b2_preempt": GREEN, "b2_mem": GOLD, "b2_mem_preempt": CLAY}
MODES = list(MODE_NAME)
ERR = dict(ecolor=DARK, capsize=5, elinewidth=1.6, capthick=1.6)
WRITTEN = []


# ───────────────────────── reading results/ ─────────────────────────
def rows(name):
    return list(csv.DictReader(open(os.path.join(RES, name))))


PARAMS = json.load(open(os.path.join(RES, "params.json")))
RUNS = rows("runs.csv")
SWEEPS = rows("sweeps.csv")
PAIRED = rows("paired.csv")
N_SEEDS = PARAMS["n_seeds"]
assert all(int(r["n_seeds"]) == N_SEEDS for r in RUNS + SWEEPS), "runs.csv/sweeps.csv disagree with params.json on n_seeds"
SEEDS = f"{N_SEEDS} seeds"


def num(row, key):
    v = row.get(key, "")
    return float(v) if v not in ("", None) else float("nan")


def ms(row, key):
    """(mean, sd) over seeds."""
    return num(row, key), num(row, f"{key}_sd")


def main_grid(workload="mixed"):
    return {r["mode"]: r for r in RUNS if r["workload"] == workload}


def sweep(name, mode=None):
    """The rows of one sweep, in file order (the order of its x values)."""
    return [r for r in SWEEPS if r["sweep"] == name and (mode is None or r["mode"] == mode)]


def paired(treatment, baseline, metric, workload="mixed"):
    for r in PAIRED:
        if (r["workload"], r["treatment"], r["baseline"], r["metric"]) == (workload, treatment, baseline, metric):
            return r
    return None


def save(f, name):
    f.savefig(os.path.join(FIG, name), dpi=200, bbox_inches="tight", pad_inches=0.2)
    plt.close(f)
    WRITTEN.append(name)
    print(f"  wrote figures/{name}")


def foot(f, text, y=-0.04):
    f.text(0.5, y, text, ha="center", va="top", fontsize=13, color=GRAY)


def bar_group(ax, labels, means, sds, colors, fmt, alpha=None, hatch=None, label_color=None, ymax=None):
    """Bars with +-sd error bars and the mean written above the error bar."""
    xs = np.arange(len(means))
    ax.bar(xs, means, color=colors, width=0.62, alpha=alpha, hatch=hatch, edgecolor="white" if hatch else None)
    ax.errorbar(xs, means, yerr=sds, fmt="none", **ERR)
    top = max(m + (s if s == s else 0) for m, s in zip(means, sds))
    for x, m, s in zip(xs, means, sds):
        ax.text(x, m + (s if s == s else 0) + 0.02 * top, fmt.format(m), ha="center", va="bottom", fontsize=15,
                color=label_color or DARK)
    ax.set_xticks(xs)
    ax.set_xticklabels(labels, fontsize=14)
    ax.set_ylim(0, ymax if ymax is not None else top * 1.25)
    return xs


# ───────────────────────── setup: the two measurements ─────────────────────────
def fig_cost():
    """Measurement 1, the cost fit: one request alone, M1 Max, November 26 (the profile the simulator uses),
    with the refitted lines from results/cost.json; the M4 Pro profile of November 28 drawn for comparison."""
    cost = json.load(open(os.path.join(RES, "cost.json")))
    m4 = os.path.join(RES, "m4pro", "profile.csv")

    def load(path):
        rs = list(csv.DictReader(open(path)))
        n = np.array([float(r["prompt_tokens"]) for r in rs])
        pre = np.array([float(r["prefill_s"]) for r in rs])
        keep = np.array([int(r["eval_tokens"]) >= 2 for r in rs])
        dec = np.array([1000 * float(r["decode_s"]) / (int(r["eval_tokens"]) - 1) if int(r["eval_tokens"]) >= 2 else np.nan
                        for r in rs])
        toks = [int(r["eval_tokens"]) for r in rs]
        return n, pre, dec, keep, toks

    n, pre, dec, keep, toks = load(os.path.join(RES, "profile.csv"))
    p, d = cost["prefill_s"], cost["decode_ms"]
    xs = np.linspace(0, max(n) * 1.03, 200)
    f, (a1, a2) = plt.subplots(1, 2, figsize=(12, 5.0))
    a1.scatter(n, pre, s=70, color=BLUE, zorder=3, label=f"M1 Max, Nov 26: {len(n)} calls (used)")
    a1.plot(xs, p["a"] + p["b"] * xs + p["c"] * xs ** 2, color=GOLD, lw=3,
            label=f"fit: {1000 * p['b']:.2f} ms per prompt token")
    a2.scatter(n[keep], dec[keep], s=70, color=CLAY, zorder=3,
               label=f"M1 Max, Nov 26: {min(toks)} to {max(toks)} output tokens per call")
    a2.plot(xs, d["d"] + d["e"] * xs, color=GOLD, lw=3,
            label=f"fit: {d['d']:.1f} ms + {1000 * d['e']:.2f} ms per 1K tokens held")
    if os.path.exists(m4):
        n4, pre4, dec4, keep4, toks4 = load(m4)
        a1.scatter(n4, pre4, s=60, facecolor="none", edgecolor=GRAY, lw=1.5, zorder=2, label="M4 Pro, Nov 28 (not used)")
        a2.scatter(n4[keep4], dec4[keep4], s=60, facecolor="none", edgecolor=GRAY, lw=1.5, zorder=2,
                   label=f"M4 Pro, Nov 28: {min(toks4)} output tokens per call (not used)")
    a1.set_xlabel("prompt length, tokens"); a1.set_ylabel("prefill, seconds")
    a1.set_title("Prefill: reading the prompt")
    a1.legend(frameon=False, fontsize=13, loc="upper left")
    a2.set_xlabel("prompt length, held in the KV cache"); a2.set_ylabel("ms per decode interval")
    a2.set_title("Decode: each later output token")
    a2.set_ylim(0, np.nanmax(dec) * 1.55)
    a2.legend(frameon=False, fontsize=13, loc="upper left")
    err = cost["mean_rel_error"]
    foot(f, f"One request alone, llama3.1:8b on Ollama. Decode interval = eval_duration / (output tokens - 1). "
            f"Mean fit error {100 * err['prefill']:.1f}% (prefill), {100 * err['decode']:.1f}% (decode), in sample.")
    f.tight_layout()
    save(f, "fig_cost.png")


def fig_interference():
    """Measurement 2. Left: the control run on the M4 Pro (November 28, raw mode, 64 output tokens per request):
    the measured short request alone, next to a decoding short neighbour, next to a decoding long neighbour.
    Right: the November 26 M1 Max run that the reference beta was calibrated on."""
    f, (a1, a2) = plt.subplots(1, 2, figsize=(12, 5.0), gridspec_kw={"width_ratios": [1.25, 1]})
    path = os.path.join(RES, "m4pro", "interference.csv")
    rs = list(csv.DictReader(open(path)))
    groups = [("A_alone", "none", "alone", GREEN), ("C_with_short", "decode", "next to a\nshort neighbour", GOLD),
              ("B_with_long", "decode", "next to a\nlong neighbour", CLAY)]
    meds = []
    for i, (run, phase, label, color) in enumerate(groups):
        v = [float(r["decode_ms_per_tok"]) for r in rs if r["run"] == run and r["neighbour_phase"] == phase]
        med = statistics.median(v)
        meds.append(med)
        a1.bar(i, med, color=color, width=0.6, alpha=0.85)
        a1.scatter(i + np.linspace(-0.17, 0.17, len(v)), sorted(v), s=26, color=DARK, zorder=3)
        a1.text(i, max(v) + 1.5, f"{med:.1f} ms\nn = {len(v)}", ha="center", va="bottom", fontsize=14)
    a1.set_xticks(range(3)); a1.set_xticklabels([g[2] for g in groups], fontsize=14)
    a1.set_ylim(0, 75); a1.set_ylabel("ms per decode interval (median)")
    a1.set_title("M4 Pro, Nov 28: control run", fontsize=17)
    for i, color, word in ((0, DARK, "second\nsequence"), (1, CLAY, "long KV")):
        a1.plot([i + 0.3, i + 0.62], [meds[i], meds[i]], color=color, ls="--", lw=1.5)
        a1.annotate("", xy=(i + 0.55, meds[i + 1]), xytext=(i + 0.55, meds[i]),
                    arrowprops=dict(arrowstyle="->", color=color, lw=1.8))
        a1.text(i + 0.5, meds[i + 1] + 1.0, f"+{meds[i + 1] - meds[i]:.1f} ms\n{word}", fontsize=12, color=color,
                ha="center", va="bottom")
    n_mixed = sum(1 for r in rs if r["run"] != "A_alone" and r["neighbour_phase"] == "mixed")

    old = list(csv.DictReader(open(os.path.join(RES, "interference.csv"))))
    a = sorted(float(r["decode_ms_per_tok"]) for r in old if r["run"] == "A_alone")
    b = sorted(float(r["decode_ms_per_tok"]) for r in old if r["run"] == "B_with_long")
    for i, (v, color) in enumerate(((a, GREEN), (b, CLAY))):
        a2.scatter(i + np.linspace(-0.17, 0.17, len(v)), v, s=40, color=color, zorder=3)
        med = statistics.median(v)
        a2.plot([i - 0.28, i + 0.28], [med, med], color=DARK, lw=2.5)
        a2.text(i + 0.32, med, f"median\n{med:.0f} ms", fontsize=13, va="center")
    a2.set_yscale("log"); a2.set_ylim(10, 3000); a2.set_xlim(-0.5, 1.9)
    a2.set_xticks([0, 1]); a2.set_xticklabels(["alone", "next to a\nlong request"], fontsize=14)
    a2.set_ylabel("ms per output token (log)")
    a2.set_title("M1 Max, Nov 26: what β was\nfirst calibrated on", fontsize=17)
    stalled = sum(1 for v in b if v > 200)
    a2.text(1.0, 1400, f"{stalled} of {len(b)} stalled\nbehind its prefill", fontsize=13, color=CLAY, ha="center")
    foot(f, f"Left: llama3.1:8b, Ollama with parallel slots, raw mode, every request 64 output tokens; only requests whose "
            f"neighbour was decoding ({n_mixed} overlapped a neighbour's prefill and are left out).\n"
            f"Right: the old script, instruction mode, few output tokens; the median of a bimodal sample.", y=-0.03)
    f.tight_layout()
    save(f, "fig_interference.png")


# ───────────────────────── setup: the simulator on one seed ─────────────────────────
def _sim(mode, seed, horizon):
    from sim import Sim, Cost
    from workloads import WORKLOADS
    cost = Cost(bandwidth_gbps=PARAMS["bandwidth_gbps"])
    return Sim(WORKLOADS["mixed"](seed=seed), mode, cost, pool_pages=PARAMS["pool_pages"], beta=PARAMS["beta"],
               T=PARAMS["T"], M=PARAMS["M"], horizon_s=horizon).run()


def _label(c):
    return f"short {c.id + 1}" if c.kind == "short" else f"long {c.id - 5}"


def fig_gantt(seed=0, horizon=75.0):
    """The first 75 s of the mixed workload under B.2, one seed: every admitted request as a bar (prefill hatched,
    from admission to its first token; decode solid, to its last token) and two counters underneath."""
    s = _sim("b2", seed, horizon)
    f, (a1, a2) = plt.subplots(2, 1, figsize=(12, 6.2), sharex=True, gridspec_kw={"height_ratios": [3, 1.4]})
    for c in s.clients:
        y = len(s.clients) - 1 - c.id
        color = CLAY if c.kind == "long" else GREEN
        reqs = [r for r in c.finished + c.running if r.t_admit is not None]
        for k, r in enumerate(sorted(reqs, key=lambda q: q.t_admit)):
            dy = 0.0 if c.kind == "long" else (-0.18 if k % 2 else 0.18)
            hh = 0.7 if c.kind == "long" else 0.34
            t1 = r.t_first_token if r.t_first_token is not None else horizon
            t2 = r.t_finish if r.t_finish is not None else horizon
            a1.barh(y + dy, t1 - r.t_admit, left=r.t_admit, height=hh, color="white", edgecolor=color, hatch="////", lw=1.2)
            a1.barh(y + dy, t2 - t1, left=t1, height=hh, color=color, edgecolor=color, lw=1.2)
    a1.set_yticks(range(len(s.clients)))
    a1.set_yticklabels([_label(c) for c in reversed(s.clients)], fontsize=14)
    a1.set_title(f"B.2 counter, mixed workload, seed {seed}, first {horizon:.0f} s: hatched = prefill (ends with the first "
                 f"token), solid = decode", fontsize=15)
    t = np.array([r["t"] for r in s.log])
    for cid, color in ((0, GREEN), (6, CLAY)):
        a2.step(t, [r["counter"][cid] for r in s.log], where="post", color=color, lw=3, label=_label(s.clients[cid]))
    a2.set_ylabel("counter\n(GPU s)"); a2.set_xlabel("simulated seconds")
    a2.legend(frameon=False, loc="center right", fontsize=14)
    a2.set_xlim(0, horizon)
    f.tight_layout()
    save(f, "fig_gantt.png")


def fig_timeline(seed=0, horizon=600.0):
    """KV pages held by each long client and by the short clients over time, B.2 without and with preemption, one
    seed. Ticks on top: iterations that swapped a request out or back in."""
    f, axes = plt.subplots(2, 1, figsize=(12, 5.8), sharex=True)
    pool = PARAMS["pool_pages"]
    for ax, mode, title in zip(axes, ("b2", "b2_preempt"),
                               ("B.2, no preemption",
                                "B.2 + preemption (swap); black ticks: a swap out or back in")):
        s = _sim(mode, seed, horizon)
        t = np.array([r["t"] for r in s.log])
        longs = [i for i, c in enumerate(s.clients) if c.kind == "long"]
        l1 = np.array([r["pages"][longs[0]] for r in s.log])
        l2 = np.array([r["pages"][longs[1]] for r in s.log])
        shortp = np.array([sum(p for p, c in zip(r["pages"], s.clients) if c.kind == "short") for r in s.log])
        ax.fill_between(t, 0, l1, color=CLAY, alpha=0.85, step="post", label=_label(s.clients[longs[0]]))
        ax.fill_between(t, l1, l1 + l2, color="#E8A39B", step="post", label=_label(s.clients[longs[1]]))
        ax.fill_between(t, l1 + l2, l1 + l2 + shortp, color=GREEN, alpha=0.8, step="post", label="short clients")
        ax.axhline(pool, color=GRAY, ls="--", lw=2)
        for r in s.log:
            if r["overhead"] > 0:
                ax.plot([r["t"], r["t"]], [pool * 1.03, pool * 1.13], color=DARK, lw=2.5)
        ax.set_ylabel("KV pages held"); ax.set_ylim(0, pool * 1.16); ax.set_title(title, fontsize=15, loc="left")
    axes[0].legend(frameon=False, ncol=3, fontsize=13, loc="lower right", bbox_to_anchor=(1.0, 0.98))
    axes[1].set_xlabel(f"simulated seconds (mixed workload, seed {seed}, first {horizon:.0f} s; dashed line: the pool)")
    axes[1].set_xlim(0, horizon)
    f.tight_layout()
    save(f, "fig_timeline.png")


def fig_legend():
    f, ax = plt.subplots(figsize=(12, 1.2)); ax.axis("off")
    handles = [Patch(color=MODE_COLOR[m], label=MODE_NAME[m].replace("\n", " ")) for m in MODES]
    ax.legend(handles=handles, loc="center", ncol=5, frameon=False, fontsize=20, handlelength=1.6)
    save(f, "fig_legend.png")


# ───────────────────────── finding 1 ─────────────────────────
def fig_f1():
    """Long clients' share of GPU time and short clients' TTFT, five modes, flat and B.2 highlighted."""
    g = main_grid()
    f, (a1, a2) = plt.subplots(1, 2, figsize=(12, 4.6))
    hi = ("flat", "b2")
    cols = [MODE_COLOR[m] if m in hi else LIGHT for m in MODES]
    labels = [MODE_NAME[m] for m in MODES]
    sh = [ms(g[m], "long_share_gpu") for m in MODES]
    bar_group(a1, labels, [v[0] for v in sh], [v[1] for v in sh], cols, "{:.2f}", ymax=0.45)
    a1.axhline(0.25, color=GRAY, ls="--", lw=2); a1.text(4.4, 0.262, "2 of 8 clients = 0.25", color=GRAY, fontsize=13, ha="right")
    a1.set_title("Long clients' share of GPU time")
    tt = [ms(g[m], "ttft_short_s") for m in MODES]
    bar_group(a2, labels, [v[0] for v in tt], [v[1] for v in tt], cols, "{:.2f}")
    a2.set_title("Short clients: mean TTFT, s")
    foot(f, f"Mixed workload, 30 simulated minutes, mean ± sd over {SEEDS}. Shared decode step, laptop prefill speed.")
    f.tight_layout()
    save(f, "fig_f1.png")


HW = [("prefill_x1_shared", "laptop prefill\nshared step"), ("prefill_x1_additive", "laptop prefill\nadditive step"),
      ("prefill_x10_shared", "10× prefill\nshared step"), ("prefill_x10_additive", "10× prefill\nadditive step")]


def fig_hardware():
    """Finding 1's sensitivity: flat against B.2 under the four hardware models of the `hardware` sweep."""
    rs = {(r["x"], r["mode"]): r for r in sweep("hardware")}
    f, (a1, a2) = plt.subplots(1, 2, figsize=(12, 4.8))
    xs = np.arange(len(HW)); w = 0.36
    for ax, key, title, fmt in ((a1, "long_share_gpu", "Long clients' share of GPU time", "{:.2f}"),
                                (a2, "ttft_short_s", "Short clients: mean TTFT, s", "{:.2f}")):
        top = 0
        for k, mode in enumerate(("flat", "b2")):
            vals = [ms(rs[(x, mode)], key) for x, _ in HW]
            xx = xs + (k - 0.5) * w
            ax.bar(xx, [v[0] for v in vals], w, color=MODE_COLOR[mode], label=MODE_NAME[mode].replace("\n", " "))
            ax.errorbar(xx, [v[0] for v in vals], yerr=[v[1] for v in vals], fmt="none", **ERR)
            for x, (m, s) in zip(xx, vals):
                ax.text(x, m + s + 0.01 * (1 if key == "long_share_gpu" else 10) * 0.6, fmt.format(m), ha="center",
                        va="bottom", fontsize=12)
                top = max(top, m + s)
        ax.set_xticks(xs); ax.set_xticklabels([h for _, h in HW], fontsize=13)
        ax.set_title(title); ax.set_ylim(0, top * 1.22)
    a1.axhline(0.25, color=GRAY, ls="--", lw=2)
    a1.legend(frameon=False, loc="upper right", fontsize=14)
    foot(f, f"Mixed workload, mean ± sd over {SEEDS}. Leftmost group = the main grid. Additive: every sequence pays the "
            f"fixed decode cost. 10×: prefill coefficients divided by 10.")
    f.tight_layout()
    save(f, "fig_hardware.png")


# ───────────────────────── finding 2 ─────────────────────────
def _pair_note(t, b, metric):
    """Paired same-seed count for the label under a panel."""
    p = paired(t, b, metric)
    if p is None:
        return ""
    neg, pos = int(p["n_negative"]), int(p["n_positive"])
    return f"lower in {neg}, higher in {pos}\nof {p['n']} seeds"


def _pair_panels(axes, panels, a, b):
    g = main_grid()
    for ax, (key, title, fmt, pooled, metric) in zip(axes, panels):
        if pooled:
            vals = [(num(g[m], key), float("nan")) for m in (a, b)]
        else:
            vals = [ms(g[m], key) for m in (a, b)]
        xs = np.arange(2)
        ax.bar(xs, [v[0] for v in vals], color=[MODE_COLOR[a], MODE_COLOR[b]], width=0.62,
               hatch="//" if pooled else None, edgecolor="white" if pooled else None)
        if not pooled:
            ax.errorbar(xs, [v[0] for v in vals], yerr=[v[1] for v in vals], fmt="none", **ERR)
        top = max(m + (s if s == s else 0) for m, s in vals)
        for x, (m, s) in zip(xs, vals):
            text = (f"{m:.1f}" if m < 100 else f"{m:.0f}") if fmt == "auto" else fmt.format(m)
            ax.text(x, m + (s if s == s else 0) + 0.02 * top, text, ha="center", va="bottom", fontsize=15)
        ax.set_xticks(xs); ax.set_xticklabels([MODE_NAME[a], MODE_NAME[b]], fontsize=13)
        ax.set_title(title, fontsize=15); ax.set_ylim(0, top * 1.3)
        if metric:
            ax.set_xlabel(_pair_note(b, a, metric), fontsize=12, color=GRAY)
        elif pooled:
            ax.set_xlabel("pooled over all requests\nof all seeds", fontsize=12, color=GRAY)


def fig_f2():
    """B.2 against B.2 + preemption: the first token comes earlier, then a pause, same completion time, a heavier
    tail, short clients unchanged."""
    panels = [("ttft_short_s", "Short clients\nmean TTFT, s", "{:.2f}", False, "ttft_short_s"),
              ("ttft_long_s", "Long clients\nmean TTFT, s", "{:.0f}", False, "ttft_long_s"),
              ("itl_max_long_s", "Long: mean largest\ngap between tokens, s", "{:.1f}", False, "itl_max_long_s"),
              ("e2e_long_s", "Long clients\nmean end-to-end, s", "{:.0f}", False, "e2e_long_s"),
              ("e2e_long_pooled_p95", "Long clients\np95 end-to-end, s", "{:.0f}", True, None)]
    f, axes = plt.subplots(1, 5, figsize=(14, 4.9))
    _pair_panels(axes, panels, "b2", "b2_preempt")
    foot(f, f"Mixed workload, mean ± sd over {SEEDS}; under each panel, the same-seed paired difference (preempt minus "
            f"no preempt). p95: hatched, no error bar.", y=-0.02)
    f.tight_layout()
    save(f, "fig_f2.png")


T_TICKS = ([0.25, 0.5, 1, 2, 4, 8], ["¼", "½", "1", "2", "4", "8"])


def _T_axis(ax):
    ax.set_xscale("log", base=2)
    ax.set_xticks(T_TICKS[0]); ax.set_xticklabels(T_TICKS[1])
    ax.set_xlabel("T / T_ref")


def fig_T_sweep():
    """B.2 + preemption, threshold T swept, swap and recompute: preemptions, long TTFT, long end-to-end. The
    end-to-end panel is linear and clipped so that the swap curve is readable; recompute points above the top
    are drawn as arrows with their value (a mean over the few long requests that finished)."""
    base = main_grid()["b2"]
    fin = [num(r, "finished_long") for r in sweep("T_b2_preempt_recompute") if float(r["x"]) <= 0.75]
    top = 320.0
    f, axes = plt.subplots(1, 3, figsize=(14, 4.7))
    panels = (("preemptions", "Preemptions per 30 min"),
              ("ttft_long_s", "Long clients: mean TTFT, s"),
              ("e2e_long_s", "Long clients: mean end-to-end, s"))
    for ax, (key, title) in zip(axes, panels):
        for kind, color, ls in (("swap", GREEN, "-"), ("recompute", CLAY, "--")):
            rs = sweep(f"T_b2_preempt_{kind}")
            x = np.array([float(r["x"]) for r in rs])
            m = np.array([num(r, key) for r in rs]); s = np.array([num(r, f"{key}_sd") for r in rs])
            if key == "e2e_long_s":
                over = m > top
                ax.plot(x, np.minimum(m, top), ls=ls, color=color, lw=2.8)
                ax.errorbar(x[~over], m[~over], yerr=s[~over], fmt="o", color=color, ms=8, capsize=4, label=kind)
                for xi, mi in zip(x[over], m[over]):
                    ax.plot(xi, top, marker="^", color=color, ms=11, clip_on=False)
                    ax.text(xi, top - 10, f"{mi:.0f}", color=color, fontsize=12, ha="center", va="top")
            else:
                ax.errorbar(x, m, yerr=s, fmt="o", ls=ls, color=color, lw=2.8, ms=8, capsize=4, label=kind)
        if key != "preemptions":
            ax.axhline(num(base, key), color=BLUE, ls=":", lw=2.5, label="B.2, no preemption")
        ax.axvspan(1.5, 9, color=LIGHT, alpha=0.5, lw=0)
        _T_axis(ax); ax.set_title(title, fontsize=16)
    axes[2].set_ylim(140, top)
    axes[0].text(3.5, axes[0].get_ylim()[1] * 0.55, "never\nfires", ha="center", color=GRAY, fontsize=14)
    axes[0].legend(frameon=False, loc="upper right", fontsize=13, bbox_to_anchor=(1.0, 0.95))
    axes[2].legend(frameon=False, loc="center right", fontsize=12)
    foot(f, f"Mixed workload, mode B.2 + preempt, mean ± sd over {SEEDS}. T_ref = prefill of an 8,192-token prompt = "
            f"{PARAMS['T_ref']:.1f} GPU-s. Grey: T ≥ 1.5 T_ref.\n"
            f"Arrows: recompute end-to-end off scale, a mean over the few long requests that finish ({min(fin):.2f} to {max(fin):.2f} per run).", y=-0.02)
    f.tight_layout()
    save(f, "fig_T_sweep.png")


# ───────────────────────── finding 3 ─────────────────────────
BETA_LABEL = {0.0: "0", 0.125: "1/8", 0.25: "¼", 0.5: "½", 1.0: "1", 2.0: "2", 4.0: "4"}


def fig_beta():
    """The memory term alone (B.2 + memory), beta swept as a multiple of the reference price: Jain's index on GPU
    time and on memory-time, and the long requests finished. Marked: the hardware-implied price (1/8) and the
    reference price (1)."""
    rs = sweep("beta_b2_mem")
    xv = [float(r["x"]) for r in rs]
    x = np.arange(len(rs))
    f, (a1, a2) = plt.subplots(1, 2, figsize=(12, 4.8))
    for ax in (a1, a2):
        for v, lab in ((0.125, "hardware-\nimplied"), (1.0, "reference\nprice")):
            i = xv.index(v)
            ax.axvspan(i - 0.3, i + 0.3, color=LIGHT, alpha=0.6, lw=0)
            ax.text(i, 1.0, lab, transform=ax.get_xaxis_transform(), ha="center", va="bottom", fontsize=12, color=GRAY)
        ax.set_xticks(x); ax.set_xticklabels([BETA_LABEL.get(v, str(v)) for v in xv])
        ax.set_xlabel("β / reference β")
    for key, color, mk, lab in (("jain_gpu", BLUE, "o", "on GPU time"), ("jain_mem", GOLD, "s", "on memory-time")):
        a1.errorbar(x, [num(r, key) for r in rs], yerr=[num(r, f"{key}_sd") for r in rs], fmt=mk + "-", color=color,
                    lw=3, ms=9, capsize=4, label=lab)
    a1.set_ylim(0.5, 1.05); a1.set_ylabel("Jain's index (1 = equal)"); a1.legend(frameon=False, loc="lower right")
    a2.errorbar(x, [num(r, "finished_long") for r in rs], yerr=[num(r, "finished_long_sd") for r in rs], fmt="o-",
                color=CLAY, lw=3, ms=9, capsize=4)
    for xi, r in zip(x, rs):
        a2.text(xi + 0.12, num(r, "finished_long") + 0.6, f"{num(r, 'finished_long'):.1f}", fontsize=12, color=CLAY)
    a2.set_ylim(0, 26); a2.set_ylabel("long requests finished")
    foot(f, f"Mixed workload, mode B.2 + memory, 30 simulated minutes, mean ± sd over {SEEDS}. "
            f"Reference β = {PARAMS['beta']:.4f} GPU-s per page-second; β = 0 is plain B.2.")
    f.tight_layout()
    save(f, "fig_beta.png")


def fig_lift():
    """Long clients' GPU share per mode under the project's lift rule (closed_loop, main grid) and under the
    letter of Algorithm 2 (the lift_paper sweep)."""
    g = main_grid()
    p = {r["mode"]: r for r in sweep("lift_paper")}
    f, ax = plt.subplots(figsize=(12, 4.6))
    xs = np.arange(len(MODES)); w = 0.38
    for k, (src, alpha, hatch, lab) in enumerate(((g, 1.0, None, "closed-loop lift (ours, the main grid)"),
                                                  (p, 0.45, "//", "lift as in Algorithm 2"))):
        vals = [ms(src[m], "long_share_gpu") for m in MODES]
        xx = xs + (k - 0.5) * w
        ax.bar(xx, [v[0] for v in vals], w, color=[MODE_COLOR[m] for m in MODES], alpha=alpha, hatch=hatch,
               edgecolor="white" if hatch else None, label=lab)
        ax.errorbar(xx, [v[0] for v in vals], yerr=[v[1] for v in vals], fmt="none", **ERR)
        for x, (m, s) in zip(xx, vals):
            ax.text(x, m + s + 0.008, f"{m:.2f}", ha="center", va="bottom", fontsize=13, color=DARK if k == 0 else GRAY)
    ax.axhline(0.25, color=GRAY, ls="--", lw=2); ax.text(4.75, 0.257, "0.25", color=GRAY, fontsize=13, ha="right")
    ax.set_xticks(xs); ax.set_xticklabels([MODE_NAME[m] for m in MODES], fontsize=15)
    ax.set_ylabel("long clients' GPU share"); ax.set_ylim(0, 0.65)
    ax.legend(handles=[Patch(color=DARK, label="solid: closed-loop lift (ours, main grid)"),
                       Patch(facecolor=LIGHT, hatch="//", edgecolor="white", label="hatched: lift as in Algorithm 2")],
              frameon=False, loc="upper right", fontsize=13)
    foot(f, f"Mixed workload, mean ± sd over {SEEDS}.")
    f.tight_layout()
    save(f, "fig_lift.png")


# ───────────────────────── finding 4: memory term + preemption ─────────────────────────
def fig_combined():
    panels = [("ttft_long_s", "Long clients\nmean TTFT, s", "{:.0f}", False, "ttft_long_s"),
              ("e2e_long_s", "Long clients\nmean end-to-end, s", "{:.0f}", False, "e2e_long_s"),
              ("itl_max_long_s", "Long: mean largest\ngap between tokens, s", "auto", False, "itl_max_long_s"),
              ("suspended_long_s", "Long: mean time\nswapped out, s", "auto", False, "suspended_long_s")]
    f, axes = plt.subplots(1, 4, figsize=(13, 4.9))
    _pair_panels(axes, panels, "b2_mem", "b2_mem_preempt")
    foot(f, f"Mixed workload, mean ± sd over {SEEDS}; under each panel, the same-seed paired difference "
            f"(B.2 + both minus B.2 + memory).", y=-0.02)
    f.tight_layout()
    save(f, "fig_combined.png")


# ───────────────────────── finding 5: recompute ─────────────────────────
def fig_recompute():
    """Long requests finished against T for both preemptive modes, swap and recompute; and who pays."""
    f, (a1, a2) = plt.subplots(1, 2, figsize=(13, 4.8), gridspec_kw={"width_ratios": [1.5, 1]})
    for mode in ("b2_preempt", "b2_mem_preempt"):
        for kind, ls, mk in (("swap", "-", "o"), ("recompute", "--", "s")):
            rs = sweep(f"T_{mode}_{kind}")
            a1.errorbar([float(r["x"]) for r in rs], [num(r, "finished_long") for r in rs],
                        yerr=[num(r, "finished_long_sd") for r in rs], fmt=mk, ls=ls, color=MODE_COLOR[mode], lw=2.8,
                        ms=8, capsize=4, label=f"{MODE_NAME[mode].replace(chr(10), ' ')}, {kind}")
    _T_axis(a1); a1.set_ylim(0, 31); a1.set_ylabel("long requests finished")
    a1.set_title("Long requests finished in 30 min", fontsize=16)
    a1.legend(frameon=False, fontsize=12, loc="upper center", ncol=2)
    payers = ("preempted", "admitted", "none")
    xs = np.arange(3); w = 0.38
    for k, (kind, hatch) in enumerate((("swap", None), ("recompute", "//"))):
        rs = {r["x"]: r for r in sweep(f"charge_{kind}")}
        vals = [ms(rs[p], "finished_long") for p in payers]
        xx = xs + (k - 0.5) * w
        a2.bar(xx, [v[0] for v in vals], w, color=MODE_COLOR["b2_mem_preempt"], alpha=1.0 if k == 0 else 0.45,
               hatch=hatch, edgecolor="white" if hatch else None, label=kind)
        a2.errorbar(xx, [v[0] for v in vals], yerr=[v[1] for v in vals], fmt="none", **ERR)
        for x, (m, s) in zip(xx, vals):
            a2.text(x, m + s + 0.3, f"{m:.2f}" if m < 1 else f"{m:.1f}", ha="center", va="bottom", fontsize=12)
    a2.set_xticks(xs); a2.set_xticklabels(["the victim", "the admitted\nclient", "nobody"], fontsize=13)
    a2.set_ylim(0, 31); a2.set_title("B.2 + both at T = T_ref:\nwho pays for the preemption", fontsize=16)
    a2.legend(frameon=False, fontsize=13)
    foot(f, f"Mixed workload, mean ± sd over {SEEDS}. T_ref = {PARAMS['T_ref']:.1f} GPU-s.", y=-0.02)
    f.tight_layout()
    save(f, "fig_recompute.png")


# ───────────────────────── control: pool size ─────────────────────────
def fig_pool():
    f, (a1, a2) = plt.subplots(1, 2, figsize=(12, 4.8))
    for mode, mk in (("b2", "o"), ("b2_preempt", "^"), ("b2_mem", "s")):
        rs = sweep(f"pool_{mode}")
        x = [float(r["x"]) for r in rs]
        for ax, key in ((a1, "ttft_short_s"), (a2, "long_share_gpu")):
            ax.errorbar(x, [num(r, key) for r in rs], yerr=[num(r, f"{key}_sd") for r in rs], fmt=mk + "-",
                        color=MODE_COLOR[mode], lw=2.8, ms=8, capsize=4, label=MODE_NAME[mode].replace("\n", " "))
    for ax in (a1, a2):
        ax.axvline(PARAMS["pool_pages"], color=GRAY, ls=":", lw=2)
        ax.axvline(1296, color=LIGHT, lw=3)
        ax.set_xlabel("KV pool, pages (16 tokens each)"); ax.set_ylim(bottom=0)
        ax.set_xticks([560, 640, 768, 1024, 1296, 1536]); ax.set_xticklabels(["560", "640", "768", "1024", "1296", "1536"], fontsize=12)
    a1.text(PARAMS["pool_pages"] + 15, a1.get_ylim()[1] * 0.92, "main", color=GRAY, fontsize=12)
    a2.text(1310, 0.08, "two long +\ntwelve short fit", color=GRAY, fontsize=12)
    a2.axhline(0.25, color=GRAY, ls="--", lw=1.5)
    a1.set_title("Short clients: mean TTFT, s", fontsize=16); a2.set_title("Long clients' GPU share", fontsize=16)
    a1.legend(frameon=False, fontsize=13)
    foot(f, f"Mixed workload, mean ± sd over {SEEDS}. M = pool // 10 in every row.")
    f.tight_layout()
    save(f, "fig_pool.png")


def main():
    before = set(os.path.basename(p) for p in glob.glob(os.path.join(FIG, "*.png")))
    fig_cost()
    fig_interference()
    fig_gantt()
    fig_timeline()
    fig_legend()
    fig_f1()
    fig_hardware()
    fig_f2()
    fig_T_sweep()
    fig_beta()
    fig_lift()
    fig_combined()
    fig_recompute()
    fig_pool()
    stale = sorted(before - set(WRITTEN))
    if stale:
        print("  in figures/ but not written by this script (delete them if nothing else makes them): " + ", ".join(stale))


if __name__ == "__main__":
    main()
