#!/usr/bin/env python3
"""Drawn diagrams for the project talk: the two request shapes to scale (with their length ranges), the KV
pool to scale, and one scheduler iteration in the order sim/sim.py runs it. Same style as the meeting-brief
figures (12 in wide, 16 to 20 pt). Request lengths come from sim/workloads.py and times from results/cost.json
through sim/sim.py's Cost, so the pictures cannot drift from the simulator."""

import math
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Rectangle

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "sim"))
from sim import Cost, PAGE                                           # noqa: E402
from workloads import (SHORT_PROMPT_RANGE, SHORT_OUTPUT_RANGE,       # noqa: E402
                       LONG_PROMPT_RANGE, LONG_OUTPUT_RANGE)

OUT = os.path.join(HERE, "figures")
os.makedirs(OUT, exist_ok=True)
COST = Cost()
POOL = 640

GREEN = "#1B5E3B"; CLAY = "#C0392B"; GOLD = "#C4A15A"; GRAY = "#888888"
LIGHT_GRAY = "#D5D5D5"; DARK = "#14241F"; WHITE = "#FFFFFF"
SOFT_GREEN = "#E7F1EB"; SOFT_RED = "#FDEDED"; SOFT_GOLD = "#FFF8E1"; BLUE = "#1E5568"; SOFT_BLUE = "#E4EEF2"
S, L, H = 16, 18, 20

plt.rcParams.update({"font.family": "sans-serif", "font.sans-serif": ["Helvetica", "Arial", "DejaVu Sans"],
                     "font.size": L, "axes.linewidth": 0, "figure.facecolor": WHITE, "axes.facecolor": WHITE})


def pages(n_p, n_q):
    """Pages reserved for a request: prompt plus its output limit (sim.Request.pages_needed)."""
    return math.ceil((n_p + n_q) / PAGE)


def mid(r):
    return (r[0] + r[1]) // 2


LONG_PAGES = (pages(LONG_PROMPT_RANGE[0], LONG_OUTPUT_RANGE[0]), pages(LONG_PROMPT_RANGE[1], LONG_OUTPUT_RANGE[1]))
SHORT_PAGES = (pages(SHORT_PROMPT_RANGE[0], SHORT_OUTPUT_RANGE[0]), pages(SHORT_PROMPT_RANGE[1], SHORT_OUTPUT_RANGE[1]))
LONG_MID = pages(mid(LONG_PROMPT_RANGE), mid(LONG_OUTPUT_RANGE))
SHORT_MID = pages(mid(SHORT_PROMPT_RANGE), mid(SHORT_OUTPUT_RANGE))


def fig(w=12, h=4.2):
    f, ax = plt.subplots(figsize=(w, h))
    ax.set_xlim(0, w); ax.set_ylim(0, h); ax.axis("off")
    return f, ax


def save(f, name):
    f.savefig(os.path.join(OUT, f"{name}.png"), dpi=200, bbox_inches="tight", pad_inches=0.2, facecolor=WHITE)
    plt.close(f)
    print(f"  Saved {name}.png")


def box(ax, x, y, w, h, fc, ec, lw=2, text=None, fs=L, tc=None, bold=True):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.03", facecolor=fc, edgecolor=ec, linewidth=lw))
    if text:
        ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=fs, color=tc or ec,
                fontweight="bold" if bold else "normal")


def txt(ax, x, y, s, fs=L, color=DARK, bold=False, italic=False, ha="left", va="center", **kw):
    return ax.text(x, y, s, fontsize=fs, color=color, ha=ha, va=va, fontweight="bold" if bold else "normal",
                   fontstyle="italic" if italic else "normal", **kw)


def arrow(ax, x0, y0, x1, y1, color=DARK, lw=2):
    ax.annotate("", xy=(x1, y1), xytext=(x0, y0), arrowprops=dict(arrowstyle="-|>", color=color, lw=lw))


def fmt(n):
    return f"{n:,}"


# ───────────── 1. the two request shapes, drawn to scale ─────────────
def workload():
    f, ax = fig(12, 5.0)
    scale = 10.5 / (LONG_PROMPT_RANGE[1] + LONG_OUTPUT_RANGE[1])     # inches per token
    x0 = 0.2

    def shape(y, pr, qr, ec, fc):
        # solid outline: the smallest request; dashed extension: up to the largest
        ax.add_patch(Rectangle((x0, y), pr[0] * scale, 0.5, facecolor=fc, edgecolor=ec, lw=2, hatch="////"))
        ax.add_patch(Rectangle((x0 + pr[0] * scale, y), (pr[1] - pr[0]) * scale, 0.5, facecolor=WHITE, edgecolor=ec,
                               lw=1.5, ls="--", hatch="////", alpha=0.6))
        ax.add_patch(Rectangle((x0 + pr[1] * scale, y), qr[1] * scale, 0.5, facecolor=ec, edgecolor=ec, lw=2))

    y = 3.75
    txt(ax, x0, y + 0.8, f"A long request: prompt {fmt(LONG_PROMPT_RANGE[0])} to {fmt(LONG_PROMPT_RANGE[1])} tokens, "
                         f"output {LONG_OUTPUT_RANGE[0]} to {LONG_OUTPUT_RANGE[1]}; {LONG_PAGES[0]} to {LONG_PAGES[1]} KV pages", L, CLAY, bold=True)
    shape(y, LONG_PROMPT_RANGE, LONG_OUTPUT_RANGE, CLAY, SOFT_RED)
    txt(ax, x0 + LONG_PROMPT_RANGE[1] * scale / 2, y - 0.3,
        f"prefill: {COST.prefill_s(LONG_PROMPT_RANGE[0]):.1f} to {COST.prefill_s(LONG_PROMPT_RANGE[1]):.1f} s on the M1 Max fit", S, CLAY, ha="center")
    txt(ax, x0 + (LONG_PROMPT_RANGE[1] + LONG_OUTPUT_RANGE[1] / 2) * scale, y - 0.3, "decode", S, CLAY, ha="center")
    y = 2.15
    txt(ax, x0, y + 0.8, f"A short request: prompt {SHORT_PROMPT_RANGE[0]} to {SHORT_PROMPT_RANGE[1]} tokens, output "
                         f"{SHORT_OUTPUT_RANGE[0]} to {SHORT_OUTPUT_RANGE[1]}; {SHORT_PAGES[0]} to {SHORT_PAGES[1]} KV pages", L, GREEN, bold=True)
    shape(y, SHORT_PROMPT_RANGE, SHORT_OUTPUT_RANGE, GREEN, SOFT_GREEN)
    txt(ax, x0 + (SHORT_PROMPT_RANGE[1] + SHORT_OUTPUT_RANGE[1]) * scale + 0.2, y + 0.25,
        f"prefill {COST.prefill_s(SHORT_PROMPT_RANGE[0]):.1f} to {COST.prefill_s(SHORT_PROMPT_RANGE[1]):.1f} s, then the decode steps", S, GREEN)
    y = 1.05
    txt(ax, x0, y, "Who sends them:", L, DARK, bold=True)
    txt(ax, 3.0, y, "6 short clients, each keeps 2 requests in flight", L, GREEN)
    txt(ax, 3.0, y - 0.45, "2 long clients, each keeps 1 request in flight", L, CLAY)
    txt(ax, x0, -0.05, "Each length is drawn uniformly from its range, per client, from a seeded generator: the same seed gives every "
                       "configuration\nthe same requests. Solid: the smallest request; dashed: up to the largest. "
                       "Closed loop: a client sends its next request the moment one finishes.", 14, GRAY, va="top")
    save(f, "workload")


# ───────────── 2. the pool to scale, and who fits ─────────────
def pool():
    f, ax = fig(12, 4.6)
    gb = POOL * PAGE * COST.kv_bytes_per_token / 2 ** 30
    txt(ax, 0.2, 4.3, f"The KV pool: {POOL} pages of {PAGE} tokens = {POOL * PAGE // 1024}K tokens = {gb:.2f} GB on llama3.1:8b", H, DARK, bold=True)
    x0, w, y0, h = 0.2, 11.6, 2.75, 0.9
    per = w / POOL
    long_p, short_p = LONG_MID, SHORT_MID
    n_short = (POOL - long_p) // short_p
    free = POOL - long_p - n_short * short_p
    ax.add_patch(Rectangle((x0, y0), long_p * per, h, facecolor=SOFT_RED, edgecolor=CLAY, lw=2))
    txt(ax, x0 + long_p * per / 2, y0 + h / 2, f"one long request: {long_p} pages (range {LONG_PAGES[0]} to {LONG_PAGES[1]})", L, CLAY, ha="center", bold=True)
    for i in range(n_short):
        ax.add_patch(Rectangle((x0 + (long_p + short_p * i) * per, y0), short_p * per, h, facecolor=SOFT_GREEN, edgecolor=GREEN, lw=1.5))
    txt(ax, x0 + (long_p + n_short * short_p / 2) * per, y0 - 0.3, f"{n_short} short, {short_p} pages each", S, GREEN, ha="center")
    ax.add_patch(Rectangle((x0 + (POOL - free) * per, y0), free * per, h, facecolor=WHITE, edgecolor=LIGHT_GRAY, lw=1.5))
    txt(ax, x0 + (POOL - free / 2) * per, y0 + h + 0.25, f"{free} free", S, GRAY, ha="center")
    y1 = 1.25
    txt(ax, 0.2, y1 + 0.45, "Waiting outside:", L, DARK, bold=True)
    xw = 2.9
    ax.add_patch(Rectangle((xw, y1 + 0.15), LONG_PAGES[0] * per, 0.6, facecolor=WHITE, edgecolor=CLAY, lw=2, ls="--"))
    txt(ax, xw + LONG_PAGES[0] * per / 2, y1 + 0.45, f"the second long request: {LONG_PAGES[0]} pages or more", S, CLAY, ha="center")
    xs = xw + LONG_PAGES[0] * per + 0.15
    for i in range(3):
        ax.add_patch(Rectangle((xs + i * (short_p * per + 0.05), y1 + 0.15), short_p * per, 0.6, facecolor=WHITE, edgecolor=GREEN, lw=1.5, ls="--"))
    txt(ax, xs + 1.5 * (short_p * per + 0.05), y1 - 0.15, "short ones", S, GREEN, ha="center")
    txt(ax, 0.2, 0.3, f"Two long requests never fit together ({LONG_PAGES[0]} × 2 > {POOL}). Requests reserve pages for their whole "
                      f"output limit at admission.\nThe pool sweep goes from 560 to 1,536 pages; at 1,296 both long requests and "
                      f"all twelve short ones fit at their nominal size.", 14, GRAY)
    save(f, "pool")


# ───────────── 3. one iteration, in the simulator's order ─────────────
def iteration():
    f, ax = fig(12, 6.0)
    # the order, as a strip
    steps = [("arrivals", GRAY), ("preempt?", CLAY), ("admit", DARK), ("prefill or\ndecode", BLUE),
             ("tokens\nleave", GREEN), ("charge\nmemory", GOLD), ("retire,\nresubmit", GRAY)]
    bw, gap, y = 1.48, 0.2, 5.15
    for i, (name, c) in enumerate(steps):
        x = 0.2 + i * (bw + gap)
        box(ax, x, y, bw, 0.7, WHITE, c, lw=1.8, text=name, fs=13, tc=c)
        if i:
            arrow(ax, x - gap + 0.02, y + 0.35, x - 0.02, y + 0.35, GRAY, 1.5)
    # column 1: counters
    txt(ax, 0.2, 4.55, "1. Smallest counter", H, DARK, bold=True)
    clients = [("short 1", 9.0, GREEN, SOFT_GREEN), ("short 2", 14.0, GREEN, SOFT_GREEN), ("long 1", 31.0, CLAY, SOFT_RED)]
    for i, (name, v, ec, fc) in enumerate(clients):
        yy = 3.75 - i * 0.6
        txt(ax, 0.2, yy + 0.15, name, S, ec, bold=True)
        ax.add_patch(Rectangle((1.25, yy), v * 0.06, 0.3, facecolor=fc, edgecolor=ec, lw=1.5))
        txt(ax, 1.35 + v * 0.06, yy + 0.15, f"{v:.0f} s", S, ec)
    box(ax, 0.2, 1.6, 3.3, 0.5, SOFT_GOLD, GOLD, text="short 1 is next", fs=S, tc=DARK)
    arrow(ax, 1.85, 2.45, 1.85, 2.15, GOLD)
    txt(ax, 0.2, 1.05, "Back from idle? Lifted to the", 13, GRAY)
    txt(ax, 0.2, 0.7, "smallest active counter first.", 13, GRAY)
    txt(ax, 0.2, 0.35, "A closed-loop resubmit: never.", 13, GRAY)
    # column 2: preempt, then fit?
    txt(ax, 4.2, 4.55, "2. Does it fit?", H, DARK, bold=True)
    x0, per, y0 = 4.2, 3.4 / POOL, 3.55
    long_p, short_p = LONG_MID, SHORT_MID
    n = 7
    ax.add_patch(Rectangle((x0, y0), long_p * per, 0.55, facecolor=SOFT_RED, edgecolor=CLAY, lw=1.5))
    for i in range(n):
        ax.add_patch(Rectangle((x0 + (long_p + short_p * i) * per, y0), short_p * per, 0.55, facecolor=SOFT_GREEN, edgecolor=GREEN, lw=1))
    free = POOL - long_p - n * short_p
    ax.add_patch(Rectangle((x0 + (POOL - free) * per, y0), free * per, 0.55, facecolor=WHITE, edgecolor=LIGHT_GRAY, lw=1.5))
    txt(ax, x0 + 1.7, y0 - 0.3, f"{free} pages free, it needs {short_p}", S, DARK, ha="center")
    box(ax, 4.2, 2.25, 3.4, 0.5, SOFT_GREEN, GREEN, text="yes: admit and prefill", fs=S)
    arrow(ax, 5.9, 3.1, 5.9, 2.8, GREEN)
    box(ax, 4.2, 1.6, 3.4, 0.5, SOFT_RED, CLAY, text="no: nobody enters", fs=S)
    txt(ax, 4.2, 1.05, "Preempt modes, first: if it does not", 13, CLAY, italic=True)
    txt(ax, 4.2, 0.7, "fit and the largest counter is more", 13, CLAY, italic=True)
    txt(ax, 4.2, 0.35, "than T ahead, swap out that client's", 13, CLAY, italic=True)
    txt(ax, 4.2, 0.0, "biggest running request.", 13, CLAY, italic=True)
    # column 3: charge
    txt(ax, 8.2, 4.55, "3. Charge it", H, DARK, bold=True)
    yy = 3.75
    txt(ax, 8.2, yy + 0.15, "short 1", S, GREEN, bold=True)
    ax.add_patch(Rectangle((9.25, yy), 9.0 * 0.06, 0.3, facecolor=SOFT_GREEN, edgecolor=GREEN, lw=1.5))
    ax.add_patch(Rectangle((9.25 + 9.0 * 0.06, yy), 0.25, 0.3, facecolor=GREEN, edgecolor=GREEN, lw=1.5))
    txt(ax, 9.25 + 9.0 * 0.06 + 0.35, yy + 0.15, "+ its prefill", S, GREEN)
    txt(ax, 8.2, 3.25, "at admission; the first token", 13, GRAY)
    txt(ax, 8.2, 2.95, "leaves at the end of the prefill", 13, GRAY)
    txt(ax, 8.2, 2.45, "then every decode step:", S, DARK)
    txt(ax, 8.2, 2.05, "+ its share of the step", S, BLUE)
    txt(ax, 8.2, 1.65, "+ β × pages × seconds", S, GOLD)
    txt(ax, 8.2, 1.3, "(memory modes, every iteration)", 13, GOLD)
    txt(ax, 8.2, 0.7, "The paper charges tokens:", S, DARK)
    txt(ax, 8.2, 0.35, "1 per prompt, 2 per output token", 13, GRAY)
    save(f, "iteration")


if __name__ == "__main__":
    workload()
    pool()
    iteration()
