#!/usr/bin/env python3
"""Drawn diagrams for the project talk: the two request shapes to scale, the KV pool to scale, and one
scheduler iteration illustrated. Same style as the meeting-brief figures (12 in wide, 16 to 20 pt)."""

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Rectangle
import os

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "figures")
os.makedirs(OUT, exist_ok=True)

GREEN = "#1B5E3B"; CLAY = "#C0392B"; GOLD = "#C4A15A"; GRAY = "#888888"
LIGHT_GRAY = "#D5D5D5"; DARK = "#14241F"; WHITE = "#FFFFFF"
SOFT_GREEN = "#E7F1EB"; SOFT_RED = "#FDEDED"; SOFT_GOLD = "#FFF8E1"; BLUE = "#1E5568"; SOFT_BLUE = "#E4EEF2"
S, L, H = 16, 18, 20

plt.rcParams.update({"font.family": "sans-serif", "font.sans-serif": ["Helvetica", "Arial", "DejaVu Sans"],
                     "font.size": L, "axes.linewidth": 0, "figure.facecolor": WHITE, "axes.facecolor": WHITE})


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


# ───────────── 1. the two request shapes, drawn to scale ─────────────
def workload():
    f, ax = fig(12, 4.8)
    scale = 10.5 / 8448          # inches per token
    y = 3.6
    txt(ax, 0.2, y + 0.75, "A long request: 8,192 prompt tokens, 256 output tokens, 528 KV pages", L, CLAY, bold=True)
    ax.add_patch(Rectangle((0.2, y), 8192 * scale, 0.5, facecolor=SOFT_RED, edgecolor=CLAY, lw=2, hatch="////"))
    ax.add_patch(Rectangle((0.2 + 8192 * scale, y), 256 * scale, 0.5, facecolor=CLAY, edgecolor=CLAY, lw=2))
    txt(ax, 0.2 + 4096 * scale, y - 0.3, "prefill: 21 s on this machine", S, CLAY, ha="center")
    txt(ax, 0.2 + 8320 * scale, y - 0.3, "decode: 256 steps", S, CLAY, ha="center")
    y = 2.0
    txt(ax, 0.2, y + 0.75, "A short request: 256 prompt tokens, 64 output tokens, 20 KV pages", L, GREEN, bold=True)
    ax.add_patch(Rectangle((0.2, y), 256 * scale, 0.5, facecolor=SOFT_GREEN, edgecolor=GREEN, lw=2, hatch="////"))
    ax.add_patch(Rectangle((0.2 + 256 * scale, y), 64 * scale, 0.5, facecolor=GREEN, edgecolor=GREEN, lw=2))
    txt(ax, 0.2 + 320 * scale + 0.2, y + 0.25, "prefill 0.6 s, then 64 decode steps", S, GREEN)
    y = 0.9
    txt(ax, 0.2, y, "Who sends them:", L, DARK, bold=True)
    txt(ax, 3.0, y, "6 short clients, each keeps 2 requests in flight", L, GREEN)
    txt(ax, 3.0, y - 0.5, "2 long clients, each keeps 1 request in flight", L, CLAY)
    txt(ax, 0.2, 0.0, "Closed loop: the next request is sent the moment one finishes, so every client is always waiting for something.", S, GRAY)
    save(f, "workload")


# ───────────── 2. the pool to scale, and who fits ─────────────
def pool():
    f, ax = fig(12, 4.4)
    txt(ax, 0.2, 4.05, "The KV pool: 640 pages of 16 tokens = 10K tokens = 1.25 GB on llama3.1:8b", H, DARK, bold=True)
    x0, w, y0, h = 0.2, 11.6, 2.5, 0.9
    per = w / 640
    ax.add_patch(Rectangle((x0, y0), 528 * per, h, facecolor=SOFT_RED, edgecolor=CLAY, lw=2))
    txt(ax, x0 + 264 * per, y0 + h / 2, "one long request: 528 pages", L, CLAY, ha="center", bold=True)
    for i in range(5):
        ax.add_patch(Rectangle((x0 + (528 + 20 * i) * per, y0), 20 * per, h, facecolor=SOFT_GREEN, edgecolor=GREEN, lw=1.5))
    txt(ax, x0 + (528 + 50) * per, y0 - 0.3, "5 short: 100 pages", S, GREEN, ha="center")
    ax.add_patch(Rectangle((x0 + 628 * per, y0), 12 * per, h, facecolor=WHITE, edgecolor=LIGHT_GRAY, lw=1.5))
    txt(ax, x0 + 634 * per, y0 + h + 0.25, "12 free", S, GRAY, ha="center")
    y1 = 1.1
    txt(ax, 0.2, y1 + 0.45, "Waiting outside:", L, DARK, bold=True)
    ax.add_patch(Rectangle((3.0, y1 + 0.15), 528 * per, 0.6, facecolor=WHITE, edgecolor=CLAY, lw=2, ls="--"))
    txt(ax, 3.0 + 264 * per, y1 + 0.45, "the second long request: needs 528 pages, only 12 are free", S, CLAY, ha="center")
    for i in range(7):
        ax.add_patch(Rectangle((3.0 + (528 + 20 * i) * per + 0.1, y1 + 0.15), 20 * per, 0.6, facecolor=WHITE, edgecolor=GREEN, lw=1.5, ls="--"))
    txt(ax, 3.0 + (528 + 140) * per + 0.25, y1 + 0.45, "7 short", S, GREEN)
    txt(ax, 0.2, 0.25, "This is the memory pressure the project is about: a pool that holds one long request, not two. Bigger pools are on the last result slide.", S, GRAY)
    save(f, "pool")


# ───────────── 3. one iteration, illustrated ─────────────
def iteration():
    f, ax = fig(12, 5.0)
    # column 1: counters
    txt(ax, 0.2, 4.65, "1. Smallest counter", H, DARK, bold=True)
    clients = [("short 1", 9.0, GREEN, SOFT_GREEN), ("short 2", 14.0, GREEN, SOFT_GREEN), ("long 1", 31.0, CLAY, SOFT_RED)]
    for i, (name, v, ec, fc) in enumerate(clients):
        y = 3.75 - i * 0.7
        txt(ax, 0.2, y + 0.15, name, S, ec, bold=True)
        ax.add_patch(Rectangle((1.25, y), v * 0.06, 0.3, facecolor=fc, edgecolor=ec, lw=1.5))
        txt(ax, 1.35 + v * 0.06, y + 0.15, f"{v:.0f} s", S, ec)
    box(ax, 0.2, 1.4, 3.3, 0.5, SOFT_GOLD, GOLD, text="short 1 is next", fs=S, tc=DARK)
    arrow(ax, 1.85, 2.3, 1.85, 1.95, GOLD)
    txt(ax, 0.2, 0.75, "Back from idle? Lifted to the", 14, GRAY)
    txt(ax, 0.2, 0.4, "current minimum first.", 14, GRAY)
    # column 2: fit?
    txt(ax, 4.2, 4.65, "2. Does it fit?", H, DARK, bold=True)
    x0, per, y0 = 4.2, 3.4 / 640, 3.4
    ax.add_patch(Rectangle((x0, y0), 528 * per, 0.55, facecolor=SOFT_RED, edgecolor=CLAY, lw=1.5))
    for i in range(4):
        ax.add_patch(Rectangle((x0 + (528 + 20 * i) * per, y0), 20 * per, 0.55, facecolor=SOFT_GREEN, edgecolor=GREEN, lw=1))
    ax.add_patch(Rectangle((x0 + 608 * per, y0), 32 * per, 0.55, facecolor=WHITE, edgecolor=LIGHT_GRAY, lw=1.5))
    txt(ax, x0 + 320 * per, y0 - 0.3, "32 pages free, it needs 20", S, DARK, ha="center")
    box(ax, 4.2, 1.9, 3.4, 0.5, SOFT_GREEN, GREEN, text="yes: admit, prefill 0.6 s", fs=S)
    arrow(ax, 5.9, 3.0, 5.9, 2.45, GREEN)
    box(ax, 4.2, 1.2, 3.4, 0.5, SOFT_RED, CLAY, text="no: nobody enters", fs=S)
    txt(ax, 4.2, 0.75, "Preempt modes: if gap > T and a", 14, CLAY, italic=True)
    txt(ax, 4.2, 0.4, "long one blocks: swap it out first.", 14, CLAY, italic=True)
    # column 3: charge
    txt(ax, 8.2, 4.65, "3. Charge it", H, DARK, bold=True)
    y = 3.75
    txt(ax, 8.2, y + 0.15, "short 1", S, GREEN, bold=True)
    ax.add_patch(Rectangle((9.25, y), 9.0 * 0.06, 0.3, facecolor=SOFT_GREEN, edgecolor=GREEN, lw=1.5))
    ax.add_patch(Rectangle((9.25 + 9.0 * 0.06, y), 0.25, 0.3, facecolor=GREEN, edgecolor=GREEN, lw=1.5))
    txt(ax, 9.25 + 9.0 * 0.06 + 0.35, y + 0.15, "+ 0.6 s prefill", S, GREEN)
    txt(ax, 8.2, 2.85, "then every decode step:", S, DARK)
    txt(ax, 8.2, 2.45, "+ its share of the step", S, BLUE)
    txt(ax, 8.2, 2.05, "+ β × pages × seconds", S, GOLD)
    txt(ax, 8.2, 1.25, "The paper charges tokens:", S, DARK)
    txt(ax, 8.2, 0.85, "+ 1 per prompt token", 14, GRAY)
    txt(ax, 8.2, 0.5, "+ 2 per output token", 14, GRAY)
    save(f, "iteration")


if __name__ == "__main__":
    workload()
    pool()
    iteration()
