#!/usr/bin/env python3
"""The figures for the talk and the report, from results/*.csv. Writes figures/*.png.

Same drawing style as the meeting-brief deck: 12 in wide, 18 pt labels, the same five colours.
"""

import csv
import json
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
RES = os.path.join(HERE, "..", "results")
FIG = os.path.join(HERE, "..", "figures")
os.makedirs(FIG, exist_ok=True)

GREEN = "#1B5E3B"; CLAY = "#C0392B"; GOLD = "#C4A15A"; GRAY = "#888888"; BLUE = "#1E5568"; DARK = "#14241F"
LIGHT = "#D5D5D5"
plt.rcParams.update({"font.family": "sans-serif", "font.sans-serif": ["Helvetica", "Arial", "DejaVu Sans"],
                     "font.size": 18, "axes.titlesize": 20, "axes.labelsize": 18, "xtick.labelsize": 16,
                     "ytick.labelsize": 16, "legend.fontsize": 16, "axes.spines.top": False,
                     "axes.spines.right": False, "figure.facecolor": "white"})

MODE_NAME = {"flat": "VTC\ntokens", "b2": "B.2\nGPU time", "b2_preempt": "B.2\n+ preempt",
             "b2_mem": "B.2\n+ memory", "b2_mem_preempt": "B.2\n+ both"}
MODE_COLOR = {"flat": GRAY, "b2": BLUE, "b2_preempt": GREEN, "b2_mem": GOLD, "b2_mem_preempt": CLAY}
MODES = list(MODE_NAME)


def rows(name):
    return list(csv.DictReader(open(os.path.join(RES, name))))


def save(f, name):
    f.savefig(os.path.join(FIG, name), dpi=200, bbox_inches="tight", pad_inches=0.2)
    plt.close(f)
    print(f"  wrote figures/{name}")


def fig_cost():
    """Measurement 1: one request alone on the GPU, 21 calls. Left: how long reading the prompt took.
    Right: how long each output token took, against the prompt length that sits in the KV cache meanwhile."""
    prof = rows("profile.csv")
    cost = json.load(open(os.path.join(RES, "cost.json")))
    n = np.array([float(r["prompt_tokens"]) for r in prof])
    pre = np.array([float(r["prefill_s"]) for r in prof])
    dec = np.array([float(r["decode_ms_per_tok"]) for r in prof])
    p, d = cost["prefill_s"], cost["decode_ms"]
    xs = np.linspace(0, n.max() * 1.02, 200)
    f, (a1, a2) = plt.subplots(1, 2, figsize=(12, 5.0))
    a1.scatter(n, pre, s=70, color=BLUE, zorder=3, label="one call: a prompt of this length, alone")
    a1.plot(xs, p["a"] + p["b"] * xs + p["c"] * xs ** 2, color=GOLD, lw=3, label="fitted line: 2.5 ms per prompt token")
    a1.set_xlabel("length of the prompt sent, in tokens"); a1.set_ylabel("seconds until the first output token")
    a1.set_title("Step 1, prefill: reading the prompt")
    a1.legend(frameon=False, fontsize=14, loc="upper left")
    a2.scatter(n, dec, s=70, color=CLAY, zorder=3, label="same call: its output tokens, averaged (64 allowed, 5 to 30 produced)")
    a2.plot(xs, d["d"] + d["e"] * xs, color=GOLD, lw=3, label="fitted line: 20.7 ms + 0.63 ms per 1K tokens held")
    a2.set_xlabel("that prompt's length, now held in the KV cache"); a2.set_ylabel("milliseconds per output token")
    a2.set_title("Step 2, decode: each output token")
    a2.set_ylim(0, dec.max() * 1.35)
    a2.legend(frameon=False, fontsize=14, loc="upper left")
    f.suptitle("One request alone on the GPU, 21 calls (7 prompt lengths × 3 repeats), llama3.1:8b, M1 Max, Ollama", fontsize=16, color=GRAY, y=1.02)
    f.tight_layout()
    save(f, "fig_cost.png")


def bars(ax, data, ylabel, title, fmt="{:.0f}"):
    xs = np.arange(len(MODES))
    vals = [data[m] for m in MODES]
    ax.bar(xs, vals, color=[MODE_COLOR[m] for m in MODES], width=0.65)
    for x, v in zip(xs, vals):
        ax.text(x, v, fmt.format(v), ha="center", va="bottom", fontsize=15, color=DARK)
    ax.set_xticks(xs); ax.set_xticklabels([])
    ax.set_ylabel(ylabel); ax.set_title(title); ax.set_ylim(0, max(vals) * 1.22)


def mode_legend(f):
    """One legend row under the panels instead of five crowded tick labels per panel."""
    from matplotlib.patches import Patch
    handles = [Patch(color=MODE_COLOR[m], label=MODE_NAME[m].replace("\n", " ")) for m in MODES]
    f.legend(handles=handles, loc="lower center", ncol=5, frameon=False, bbox_to_anchor=(0.5, -0.06), fontsize=16)


def fig_gaps(workload="mixed", name="fig_gaps.png"):
    rs = {r["mode"]: r for r in rows("runs.csv") if r["workload"] == workload}
    f, axes = plt.subplots(1, 3, figsize=(13, 4.8))
    bars(axes[0], {m: float(rs[m]["igap_tokens"]) / 1000 for m in MODES}, "max gap, K tokens", "Service = tokens", "{:.1f}")
    bars(axes[1], {m: float(rs[m]["igap_gpu"]) for m in MODES}, "max gap, GPU seconds", "Service = GPU time")
    bars(axes[2], {m: float(rs[m]["igap_mem"]) / 1000 for m in MODES}, "max gap, K page-seconds", "Service = memory-time")
    f.suptitle(f"Largest service gap over any interval with both clients backlogged, {workload} workload, 30 min", fontsize=17, color=GRAY, y=1.03)
    f.tight_layout(); mode_legend(f)
    save(f, name)


def fig_jain(workload="mixed"):
    rs = {r["mode"]: r for r in rows("runs.csv") if r["workload"] == workload}
    f, axes = plt.subplots(1, 3, figsize=(13, 4.8))
    for ax, key, title in zip(axes, ("tokens", "gpu", "mem"), ("Service = tokens", "Service = GPU time", "Service = memory-time")):
        bars(ax, {m: float(rs[m][f"jain_{key}"]) for m in MODES}, "Jain's index (1 = equal)", title, "{:.2f}")
        ax.set_ylim(0, 1.15)
    f.suptitle(f"Jain's fairness index over the 8 clients, {workload} workload", fontsize=17, color=GRAY, y=1.03)
    f.tight_layout(); mode_legend(f)
    save(f, "fig_jain.png")


def fig_ttft(workload="mixed"):
    rs = {r["mode"]: r for r in rows("runs.csv") if r["workload"] == workload}
    f, axes = plt.subplots(1, 3, figsize=(13, 4.8))
    bars(axes[0], {m: float(rs[m]["ttft_short_s"]) for m in MODES}, "seconds", "Short clients: mean TTFT", "{:.1f}")
    bars(axes[1], {m: float(rs[m]["ttft_long_s"]) for m in MODES}, "seconds", "Long clients: mean TTFT", "{:.0f}")
    bars(axes[2], {m: float(rs[m]["e2e_long_s"]) for m in MODES}, "seconds", "Long clients: mean end-to-end", "{:.0f}")
    f.suptitle(f"What the clients feel, {workload} workload", fontsize=17, color=GRAY, y=1.03)
    f.tight_layout(); mode_legend(f)
    save(f, "fig_ttft.png")


def fig_T_sweep():
    sw = rows("sweeps.csv")
    f, (a1, a2) = plt.subplots(1, 2, figsize=(12, 4.6))
    for kind, color in (("swap", GREEN), ("recompute", CLAY)):
        pts = sorted((float(r["x"]), r) for r in sw if r["sweep"] == f"T_{kind}")
        x = [p[0] for p in pts]
        a1.plot(x, [float(r["igap_gpu"]) for _, r in pts], "o-", color=color, lw=3, ms=9, label=kind)
        a2.plot(x, [float(r["throughput_tok_s"]) for _, r in pts], "o-", color=color, lw=3, ms=9, label=kind)
    base = [r for r in rows("runs.csv") if r["workload"] == "mixed" and r["mode"] == "b2_mem"][0]
    for ax, key in ((a1, "igap_gpu"), (a2, "throughput_tok_s")):
        ax.axhline(float(base[key]), color=GRAY, ls="--", lw=2, label="no preemption")
        ax.set_xscale("log", base=2); ax.set_xlabel("threshold T, in units of one long prefill (21 s)")
        ax.set_xticks([0.25, 0.5, 1, 2, 4, 8]); ax.set_xticklabels(["¼", "½", "1", "2", "4", "8"])
    a1.set_ylabel("max gap, GPU seconds"); a1.set_title("Fairness"); a1.legend(frameon=False)
    a2.set_ylabel("tokens / s"); a2.set_title("Throughput"); a2.set_ylim(0, 480)
    a2.text(0.26, 60, "recompute thrashes:\nlong never finishes", color=CLAY, fontsize=15)
    f.suptitle("Preemption threshold T, mixed workload, GPU time + memory counter", fontsize=17, color=GRAY, y=1.03)
    f.tight_layout()
    save(f, "fig_T_sweep.png")


def fig_beta_sweep():
    """The memory term alone, and together with preemption, as beta grows."""
    sw = rows("sweeps.csv")
    labels = {0.0: "0", 0.125: "1/8", 0.25: "¼", 0.5: "½", 1.0: "1", 2.0: "2", 4.0: "4"}
    f, (a1, a2) = plt.subplots(1, 2, figsize=(12, 4.6))
    for name, color, lab in (("beta", GOLD, "memory term alone"), ("beta_preempt", CLAY, "memory term + preemption")):
        pts = sorted((float(r["x"]), r) for r in sw if r["sweep"] == name)
        x = list(range(len(pts)))
        a1.plot(x, [float(r["jain_gpu"]) for _, r in pts], "o-", color=color, lw=3, ms=9, label=lab)
        a2.plot(x, [float(r["ttft_short_s"]) for _, r in pts], "o-", color=color, lw=3, ms=9, label=lab)
        ticks = [labels.get(v, str(v)) for v, _ in pts]
    base = [r for r in rows("runs.csv") if r["workload"] == "mixed" and r["mode"] == "b2_preempt"][0]
    a1.axhline(float(base["jain_gpu"]), color=GREEN, ls="--", lw=2, label="preemption alone")
    a2.axhline(float(base["ttft_short_s"]), color=GREEN, ls="--", lw=2)
    a1.set_ylabel("Jain's index, GPU time"); a1.set_title("Fairness"); a1.set_ylim(0, 1.1); a1.legend(frameon=False, loc="lower right")
    a2.set_ylabel("seconds"); a2.set_title("Short clients: mean TTFT"); a2.set_ylim(0, 25)
    for ax in (a1, a2):
        ax.set_xlabel("β, as a multiple of the measured value"); ax.set_xticks(list(range(len(ticks)))); ax.set_xticklabels(ticks)
    f.suptitle("The memory term, mixed workload", fontsize=17, color=GRAY, y=1.03)
    f.tight_layout()
    save(f, "fig_beta_sweep.png")


def fig_pool_sweep():
    sw = rows("sweeps.csv")
    f, (a1, a2) = plt.subplots(1, 2, figsize=(12, 4.6))
    for mode in ("b2", "b2_mem", "b2_preempt"):
        pts = sorted((float(r["x"]), r) for r in sw if r["sweep"] == f"pool_{mode}")
        x = [p[0] * 16 / 1000 for p in pts]
        a1.plot(x, [float(r["igap_gpu"]) for _, r in pts], "o-", color=MODE_COLOR[mode], lw=3, ms=9, label=MODE_NAME[mode].replace("\n", " "))
        a2.plot(x, [float(r["ttft_short_s"]) for _, r in pts], "o-", color=MODE_COLOR[mode], lw=3, ms=9)
    a1.axvline(8.448, color=LIGHT, lw=2); a1.text(8.6, 5, "one long request", color=GRAY, fontsize=14)
    a1.set_ylabel("max gap, GPU seconds"); a1.set_title("Fairness"); a1.legend(frameon=False)
    a2.set_ylabel("seconds"); a2.set_title("Short clients: mean TTFT")
    for ax in (a1, a2):
        ax.set_xlabel("KV pool, K tokens"); ax.set_ylim(bottom=0)
    f.suptitle("How much memory pressure there is depends on the pool", fontsize=17, color=GRAY, y=1.03)
    f.tight_layout()
    save(f, "fig_pool_sweep.png")


def fig_timeline():
    """Pages held by the long clients over time: the admit-hold-drain cycle, with and without preemption."""
    from sim import Sim, Cost
    from workloads import WORKLOADS
    params = json.load(open(os.path.join(RES, "params.json")))
    cost = Cost(bandwidth_gbps=params["pcie_gbps"])
    f, axes = plt.subplots(2, 1, figsize=(12, 5.6), sharex=True)
    for ax, mode, title in zip(axes, ("b2", "b2_preempt"), ("GPU-time counter, no preemption   (red: long clients, green: short clients)", "GPU-time counter + preemption (swap)")):
        s = Sim(WORKLOADS["mixed"](), mode, cost, pool_pages=params["pool_pages"], beta=params["beta"],
                T=params["T"], M=params["M"], horizon_s=600.0).run()
        t = np.array([r["t"] for r in s.log])
        longp = np.array([sum(p for p, c in zip(r["pages"], s.clients) if c.kind == "long") for r in s.log])
        shortp = np.array([sum(p for p, c in zip(r["pages"], s.clients) if c.kind == "short") for r in s.log])
        ax.fill_between(t, 0, longp, color=CLAY, alpha=0.8, step="post", label="long clients")
        ax.fill_between(t, longp, longp + shortp, color=GREEN, alpha=0.8, step="post", label="short clients")
        ax.axhline(params["pool_pages"], color=GRAY, ls="--", lw=2)
        ax.set_ylabel("KV pages held"); ax.set_ylim(0, params["pool_pages"] * 1.12); ax.set_title(title, fontsize=17)
        ax.text(3, params["pool_pages"] * 1.0, " pool", color=GRAY, fontsize=14, va="bottom")
    axes[1].set_xlabel("simulated seconds")
    f.tight_layout()
    save(f, "fig_timeline.png")


def fig_interference():
    """Measurement 2: what a short request pays for running next to a long one."""
    path = os.path.join(RES, "interference.csv")
    if not os.path.exists(path):
        print("  (no interference.csv yet; skipping fig_interference)")
        return
    rs = rows("interference.csv")
    a_dec = [float(r["decode_ms_per_tok"]) for r in rs if r["run"] == "A_alone"]
    b_dec = [float(r["decode_ms_per_tok"]) for r in rs if r["run"] == "B_with_long"]
    a_wall = [float(r["wall_s"]) for r in rs if r["run"] == "A_alone"]
    b_wall = [float(r["wall_s"]) for r in rs if r["run"] == "B_with_long"]
    f, (a1, a2) = plt.subplots(1, 2, figsize=(12, 4.6))
    vals = [np.median(a_wall), np.median(b_wall)]
    a1.bar([0, 1], vals, color=[GREEN, CLAY], width=0.6)
    for x, v in enumerate(vals):
        a1.text(x, v, f"{v:.1f} s", ha="center", va="bottom", fontsize=16)
    a1.set_xticks([0, 1]); a1.set_xticklabels(["alone", "next to a long request"])
    a1.set_ylabel("seconds per short request"); a1.set_title("Wall time, median of 10"); a1.set_ylim(0, max(vals) * 1.2)
    vals = [np.median(a_dec), np.median(b_dec), max(b_dec)]
    a2.bar([0, 1, 2], vals, color=[GREEN, CLAY, CLAY], width=0.6)
    for x, v in enumerate(vals):
        a2.text(x, v, f"{v:.0f}", ha="center", va="bottom", fontsize=16)
    a2.set_yscale("log"); a2.set_ylim(10, 4000)
    a2.set_xticks([0, 1, 2]); a2.set_xticklabels(["alone", "next to a long,\nmedian", "landed behind\nits prefill"], fontsize=14)
    a2.set_ylabel("ms per output token (log)"); a2.set_title("Decode step")
    f.suptitle("A short client next to a long request, Ollama with 4 parallel slots, llama3.1:8b", fontsize=17, color=GRAY, y=1.03)
    f.tight_layout()
    save(f, "fig_interference.png")



# ───────────────────────── single-panel figures for the talk ─────────────────────────
SHORT_NAME = {"flat": "VTC\ntokens", "b2": "B.2\nGPU time", "b2_preempt": "B.2\n+ preempt",
              "b2_mem": "B.2\n+ memory", "b2_mem_preempt": "B.2\n+ both"}


def one_bar(key, ylabel, title, fmt, name, scale=1.0, workload="mixed", highlight=None, waiting_key=None):
    """One panel, five bars, names under the bars. `highlight` greys out the modes not in the list.
    `waiting_key` names a count column: when it is above zero the bar label says how many requests had
    not received a first token when the run ended (they are not in the mean)."""
    rs = {r["mode"]: r for r in rows("runs.csv") if r["workload"] == workload}
    vals = [float(rs[m][key]) * scale for m in MODES]
    f, ax = plt.subplots(figsize=(12, 4.6))
    colors = [MODE_COLOR[m] if (highlight is None or m in highlight) else LIGHT for m in MODES]
    xs = np.arange(len(MODES))
    ax.bar(xs, vals, color=colors, width=0.62)
    for x, v, m in zip(xs, vals, MODES):
        label = fmt.format(v)
        if waiting_key and int(rs[m][waiting_key]) > 0:
            label += f"\n+{int(rs[m][waiting_key])} still waiting"
        ax.text(x, v, label, ha="center", va="bottom", fontsize=18 if waiting_key is None else 15,
                color=DARK if (highlight is None or m in highlight) else GRAY)
    ax.set_xticks(xs); ax.set_xticklabels([SHORT_NAME[m] for m in MODES], fontsize=17)
    ax.set_ylabel(ylabel); ax.set_title(title); ax.set_ylim(0, max(vals) * 1.2)
    f.tight_layout()
    save(f, name)


def fig_gantt(horizon=45.0):
    """What the simulator does: the first 45 s of the mixed workload under B.2, every request as a bar
    (prefill hatched, decode solid), and two counters underneath."""
    from sim import Sim, Cost
    from workloads import WORKLOADS
    params = json.load(open(os.path.join(RES, "params.json")))
    cost = Cost(bandwidth_gbps=params["pcie_gbps"])
    s = Sim(WORKLOADS["mixed"](), "b2", cost, pool_pages=params["pool_pages"], horizon_s=horizon).run()
    f, (a1, a2) = plt.subplots(2, 1, figsize=(12, 6.2), sharex=True, gridspec_kw={"height_ratios": [3, 1.4]})
    for c in s.clients:
        y = 7 - c.id
        color = CLAY if c.kind == "long" else GREEN
        for r in c.finished + c.running:
            if r.t_admit is None:
                continue
            t1 = r.t_first if r.t_first is not None else horizon
            t2 = r.t_finish if r.t_finish is not None else horizon
            a1.barh(y, t1 - r.t_admit, left=r.t_admit, height=0.7, color="white", edgecolor=color, hatch="////", lw=1.5)
            a1.barh(y, t2 - t1, left=t1, height=0.7, color=color, edgecolor=color, lw=1.5)
    a1.set_yticks(range(8)); a1.set_yticklabels([f"{'long' if c.kind == 'long' else 'short'} {c.id + 1 if c.kind == 'short' else c.id - 5}" for c in reversed(s.clients)], fontsize=15)
    a1.set_title("Every request in the batch: hatched = its prefill, solid = its decode", fontsize=18)
    a1.text(14.5, 7.1, "while a long prefill runs,\nno other request advances", ha="center", va="center", fontsize=16, color=CLAY)
    t = np.array([r["t"] for r in s.log])
    for cid, color, lab in ((0, GREEN, "short 1"), (6, CLAY, "long 1")):
        a2.step(t, [r["counter"][cid] for r in s.log], where="post", color=color, lw=3, label=lab)
    a2.set_ylabel("counter\n(GPU s)"); a2.set_xlabel("simulated seconds"); a2.legend(frameon=False, loc="upper left", fontsize=15)
    a2.set_xlim(0, horizon)
    f.tight_layout()
    save(f, "fig_gantt.png")


def fig_beta_jain():
    """The memory term alone: GPU-time fairness falls while memory-time fairness rises as beta grows."""
    sw = rows("sweeps.csv")
    labels = {0.0: "0", 0.125: "1/8", 0.25: "¼", 0.5: "½", 1.0: "1", 2.0: "2", 4.0: "4"}
    pts = sorted((float(r["x"]), r) for r in sw if r["sweep"] == "beta")
    x = list(range(len(pts)))
    f, ax = plt.subplots(figsize=(12, 4.6))
    ax.plot(x, [float(r["jain_gpu"]) for _, r in pts], "o-", color=BLUE, lw=3.5, ms=11, label="Jain's index on GPU time received")
    ax.plot(x, [float(r["jain_mem"]) for _, r in pts], "s-", color=GOLD, lw=3.5, ms=11, label="Jain's index on memory-time (page-seconds)")
    for xi, (_, r) in zip(x, pts):
        ax.text(xi, 0.08, f"{r['finished_long']} long\nrequests", ha="center", fontsize=14, color=CLAY)
    ax.set_ylabel("Jain's index (1 = equal)"); ax.set_ylim(0, 1.12); ax.legend(frameon=False, loc="center right")
    ax.set_xlabel("β, as a multiple of the measured price (0 = plain B.2; 1/8 = what the fitted decode slope alone predicts)"); ax.set_xticks(x)
    ax.set_xticklabels([labels.get(v, str(v)) for v, _ in pts])
    ax.set_title("The memory term alone: two definitions of fair pull apart, mixed workload, 30 min")
    f.tight_layout()
    save(f, "fig_beta_jain.png")


def fig_T_throughput():
    sw = rows("sweeps.csv")
    f, ax = plt.subplots(figsize=(12, 4.6))
    for kind, color in (("swap", GREEN), ("recompute", CLAY)):
        pts = sorted((float(r["x"]), r) for r in sw if r["sweep"] == f"T_{kind}")
        ax.plot([p[0] for p in pts], [float(r["throughput_tok_s"]) for _, r in pts], "o-", color=color, lw=3.5, ms=11, label=kind)
    base = [r for r in rows("runs.csv") if r["workload"] == "mixed" and r["mode"] == "b2_mem"][0]
    ax.axhline(float(base["throughput_tok_s"]), color=GRAY, ls="--", lw=2.5, label="no preemption")
    ax.set_xscale("log", base=2); ax.set_xticks([0.25, 0.5, 1, 2, 4, 8]); ax.set_xticklabels(["¼", "½", "1", "2", "4", "8"])
    ax.set_xlabel("threshold T, in units of one long prefill (21 GPU-seconds)"); ax.set_ylabel("tokens / s"); ax.set_ylim(0, 500)
    ax.text(0.26, 90, "recompute thrashes: the long request is dropped\nafter every prefill and never finishes", color=CLAY, fontsize=16)
    ax.legend(frameon=False, loc="lower right"); ax.set_title("Throughput against the preemption threshold, mixed workload")
    f.tight_layout()
    save(f, "fig_T_throughput.png")


def fig_pool_ttft():
    sw = rows("sweeps.csv")
    f, ax = plt.subplots(figsize=(12, 4.6))
    for mode in ("b2", "b2_mem", "b2_preempt"):
        pts = sorted((float(r["x"]), r) for r in sw if r["sweep"] == f"pool_{mode}")
        ax.plot([p[0] * 16 / 1000 for p in pts], [float(r["ttft_short_s"]) for _, r in pts], "o-", color=MODE_COLOR[mode], lw=3.5, ms=11, label=SHORT_NAME[mode].replace("\n", " "))
    ax.axvline(8.448, color=LIGHT, lw=3); ax.text(8.7, 1.5, "one long request", color=GRAY, fontsize=15)
    ax.axvline(2 * 8.448, color=LIGHT, lw=3); ax.text(17.1, 1.5, "two long requests fit", color=GRAY, fontsize=15)
    ax.set_xlabel("KV pool, K tokens"); ax.set_ylabel("short clients: mean TTFT, s"); ax.set_ylim(0, 33)
    ax.legend(frameon=False, loc="upper right"); ax.set_title("Short-client TTFT against the pool size, mixed workload")
    f.tight_layout()
    save(f, "fig_pool_ttft.png")


def fig_legend():
    from matplotlib.patches import Patch
    f, ax = plt.subplots(figsize=(12, 1.2)); ax.axis("off")
    handles = [Patch(color=MODE_COLOR[m], label=SHORT_NAME[m].replace("\n", " ")) for m in MODES]
    ax.legend(handles=handles, loc="center", ncol=5, frameon=False, fontsize=20, handlelength=1.6)
    save(f, "fig_legend.png")


def fig_batching():
    """Finding 1's sensitivity: the long clients' share of the GPU under the shared-step model (the main grid)
    and under additive batching (every sequence pays the full fixed decode cost), five modes each."""
    main = {r["mode"]: r for r in rows("runs.csv") if r["workload"] == "mixed"}
    add = {r["mode"]: r for r in rows("sweeps.csv") if r["sweep"] == "batching"}
    f, ax = plt.subplots(figsize=(12, 4.6))
    xs = np.arange(len(MODES)); w = 0.38
    s_vals = [100 * float(main[m]["long_share_gpu"]) for m in MODES]
    a_vals = [100 * float(add[m]["long_share_gpu"]) for m in MODES]
    ax.bar(xs - w / 2, s_vals, w, color=[MODE_COLOR[m] for m in MODES], label="shared decode step (server assumption, main results)")
    ax.bar(xs + w / 2, a_vals, w, color=[MODE_COLOR[m] for m in MODES], alpha=0.45, hatch="//", edgecolor="white", label="additive decode step (every sequence pays the fixed cost)")
    for x, v in zip(xs - w / 2, s_vals):
        ax.text(x, v + 0.5, f"{v:.0f}%", ha="center", va="bottom", fontsize=16, color=DARK)
    for x, v in zip(xs + w / 2, a_vals):
        ax.text(x, v + 0.5, f"{v:.0f}%", ha="center", va="bottom", fontsize=16, color=GRAY)
    ax.axhline(25, color=GRAY, ls="--", lw=2); ax.text(4.45, 25.8, "fair share: 25%", color=GRAY, fontsize=14, ha="right")
    ax.set_xticks(xs); ax.set_xticklabels([SHORT_NAME[m] for m in MODES], fontsize=17)
    ax.set_ylabel("long clients' share of GPU time, %"); ax.set_ylim(0, 48)
    ax.set_title("Two long clients out of eight: their share of the GPU under two batching models")
    ax.legend(frameon=False, loc="upper right", fontsize=14)
    f.tight_layout()
    save(f, "fig_batching.png")


def talk_figures():
    one_bar("ttft_short_s", "seconds", "Short clients: mean time to first token", "{:.1f} s", "fig_f_ttft_short.png")
    one_bar("ttft_long_s", "seconds", "Long clients: mean time to first token", "{:.0f} s", "fig_f_ttft_long.png", waiting_key="waiting_long")
    one_bar("e2e_long_s", "seconds", "Long clients: mean end-to-end latency (submission to last token)", "{:.0f} s", "fig_f_e2e_long.png")
    one_bar("throughput_tok_s", "tokens / s", "Throughput, all clients", "{:.0f}", "fig_f_throughput.png")
    one_bar("jain_gpu", "Jain's index (1 = equal)", "Fairness: Jain's index on GPU time received", "{:.2f}", "fig_f_jain_gpu.png")
    one_bar("finished_long", "requests", "Long requests finished in 30 minutes", "{:.0f}", "fig_f_finished_long.png")
    one_bar("ttft_short_s", "seconds", "Short clients: mean time to first token", "{:.1f} s", "fig_f1_ttft_short.png", highlight=["flat", "b2"])
    one_bar("throughput_tok_s", "tokens / s", "Throughput, all clients", "{:.0f}", "fig_f1_throughput.png", highlight=["flat", "b2"])
    one_bar("jain_gpu", "Jain's index (1 = equal)", "Fairness: Jain's index on GPU time received", "{:.2f}", "fig_f2_jain_gpu.png", highlight=["b2", "b2_preempt"])
    one_bar("ttft_long_s", "seconds", "Long clients: mean time to first token", "{:.0f} s", "fig_f2_ttft_long.png", highlight=["b2", "b2_preempt"], waiting_key="waiting_long")
    one_bar("e2e_long_s", "seconds", "Long clients: mean end-to-end latency (submission to last token)", "{:.0f} s", "fig_f2_e2e_long.png", highlight=["b2", "b2_preempt"])
    one_bar("finished_long", "requests", "Long requests finished in 30 minutes", "{:.0f}", "fig_f3_finished_long.png", highlight=["b2", "b2_mem"])
    fig_batching()
    fig_gantt()
    fig_beta_jain()
    fig_T_throughput()
    fig_pool_ttft()
    fig_legend()


if __name__ == "__main__":
    fig_cost()
    fig_gaps()
    fig_gaps("bursty_mixed", "fig_gaps_bursty.png")
    fig_jain()
    fig_ttft()
    fig_T_sweep()
    fig_beta_sweep()
    fig_pool_sweep()
    fig_timeline()
    fig_interference()
    talk_figures()
