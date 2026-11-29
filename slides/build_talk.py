#!/usr/bin/env python3
"""Project talk deck, same style as the meeting brief: one picture per slide, two or three short bullets,
speaker notes written as a backup to read when the slide is forgotten.

Every result number in a bullet or a note is read from results/ below (runs.csv, sweeps.csv, paired.csv,
params.json, cost.json, m4pro/) and formatted in one place, so the deck cannot disagree with the files or
with itself. The few constants that are not results (workload ranges, dates) are written out.

Outputs: slides/project-talk.pptx, slides/render/notes.json (for make_keynote.py), slides/notes.md (study notes).
Run after sim/plot.py and slides/diagrams.py.
"""

import csv
import json
import os
import statistics

from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
BRIEF = os.path.join(HERE, "brief")                       # three diagrams from the meeting-brief deck
RES = os.path.join(HERE, "..", "figures")                 # result figures from sim/plot.py
DIAG = os.path.join(HERE, "figures")                      # slides/diagrams.py
DATA = os.path.join(HERE, "..", "results")
OUT = os.path.join(HERE, "project-talk.pptx")


# ═════════════════════════════ the numbers ═════════════════════════════
def _csv(name):
    return list(csv.DictReader(open(os.path.join(DATA, name))))


PARAMS = json.load(open(os.path.join(DATA, "params.json")))
COST = json.load(open(os.path.join(DATA, "cost.json")))
COST_M4 = json.load(open(os.path.join(DATA, "m4pro", "cost.json")))
BANDWIDTH = json.load(open(os.path.join(DATA, "bandwidth.json")))
RUNS = _csv("runs.csv")
SWEEPS = _csv("sweeps.csv")
PAIRED = _csv("paired.csv")
NS = PARAMS["n_seeds"]


def fx(v, nd=0):
    return f"{v:.{nd}f}"


def run(mode, key, wl="mixed"):
    for r in RUNS:
        if r["workload"] == wl and r["mode"] == mode:
            return float(r[key])
    raise KeyError((wl, mode))


def sw(sweep, x, key, mode=None):
    for r in SWEEPS:
        if r["sweep"] == sweep and r["x"] == str(x) and (mode is None or r["mode"] == mode):
            return float(r[key])
    raise KeyError((sweep, x, mode))


def sw_rows(sweep):
    return [r for r in SWEEPS if r["sweep"] == sweep]


def pd(t, b, metric, wl="mixed"):
    for r in PAIRED:
        if (r["workload"], r["treatment"], r["baseline"], r["metric"]) == (wl, t, b, metric):
            return {k: (float(v) if k not in ("workload", "treatment", "baseline", "metric") else v) for k, v in r.items()}
    raise KeyError((wl, t, b, metric))


def seeds_word(p, direction):
    """'20 of 20 seeds' style count for a paired row; direction 'neg' or 'pos'."""
    return f"{int(p['n_negative' if direction == 'neg' else 'n_positive'])} of {int(p['n'])}"


MODES = ["flat", "b2", "b2_preempt", "b2_mem", "b2_mem_preempt"]
V = {}
for m in MODES:
    V[f"ttftS_{m}"] = fx(run(m, "ttft_short_s"), 2)
    V[f"e2eS_{m}"] = fx(run(m, "e2e_short_s"), 1)
    V[f"ttftL_{m}"] = fx(run(m, "ttft_long_s"))
    V[f"e2eL_{m}"] = fx(run(m, "e2e_long_s"))
    V[f"p95L_{m}"] = fx(run(m, "e2e_long_pooled_p95"))
    V[f"itlL_{m}"] = fx(run(m, "itl_max_long_s"), 1) if run(m, "itl_max_long_s") < 100 else fx(run(m, "itl_max_long_s"))
    V[f"itlp95L_{m}"] = fx(run(m, "itl_max_long_pooled_p95"), 1) if run(m, "itl_max_long_pooled_p95") < 100 else fx(run(m, "itl_max_long_pooled_p95"))
    V[f"suspL_{m}"] = fx(run(m, "suspended_long_s"))
    V[f"finL_{m}"] = fx(run(m, "finished_long"), 1)
    V[f"share_{m}"] = fx(run(m, "long_share_gpu"), 2)
    V[f"jg_{m}"] = fx(run(m, "jain_gpu"), 2)
    V[f"jm_{m}"] = fx(run(m, "jain_mem"), 2)
    V[f"thr_{m}"] = fx(run(m, "throughput_tok_s"))
    V[f"pre_{m}"] = fx(run(m, "preemptions"), 1)
    V[f"early_{m}"] = fx(run(m, "preempt_early"), 1)
    V[f"swap_{m}"] = fx(run(m, "swap_time_s"), 1)

P = {
    "f1_ttftS": pd("b2", "flat", "ttft_short_s"),
    "f2_ttftS": pd("b2_preempt", "b2", "ttft_short_s"),
    "f2_e2eS": pd("b2_preempt", "b2", "e2e_short_s"),
    "f2_ttftL": pd("b2_preempt", "b2", "ttft_long_s"),
    "f2_e2eL": pd("b2_preempt", "b2", "e2e_long_s"),
    "f2_itl": pd("b2_preempt", "b2", "itl_max_long_s"),
    "f3_ttftS": pd("b2_mem", "b2", "ttft_short_s"),
    "f3_e2eL": pd("b2_mem", "b2", "e2e_long_s"),
    "f3_fin": pd("b2_mem", "b2", "finished_long"),
    "f4_ttftL": pd("b2_mem_preempt", "b2_mem", "ttft_long_s"),
    "f4_e2eL": pd("b2_mem_preempt", "b2_mem", "e2e_long_s"),
    "f4_fin": pd("b2_mem_preempt", "b2_mem", "finished_long"),
    "bu_ttftS": pd("b2_preempt", "b2", "ttft_short_s", "bursty_mixed"),
    "bu_e2eS": pd("b2_preempt", "b2", "e2e_short_s", "bursty_mixed"),
    "bu_share": pd("b2_preempt", "b2", "long_share_gpu", "bursty_mixed"),
    "bu_fin": pd("b2_preempt", "b2", "finished_long", "bursty_mixed"),
    "bu_e2eL": pd("b2_preempt", "b2", "e2e_long_s", "bursty_mixed"),
    "bu_jg": pd("b2_preempt", "b2", "jain_gpu", "bursty_mixed"),
    "ul_ttftL": pd("b2_preempt", "b2", "ttft_long_s", "uniform_long"),
    "ul_e2eL": pd("b2_preempt", "b2", "e2e_long_s", "uniform_long"),
    "ul_fin": pd("b2_preempt", "b2", "finished_long", "uniform_long"),
}
V["f1_ttftS_n"] = seeds_word(P["f1_ttftS"], "neg")
V["f2_ttftS_d"] = f"{P['f2_ttftS']['mean_diff']:+.2f}"
V["f2_ttftS_neg"], V["f2_ttftS_pos"] = int(P["f2_ttftS"]["n_negative"]), int(P["f2_ttftS"]["n_positive"])
V["f2_e2eS_d"] = f"{P['f2_e2eS']['mean_diff']:+.2f}"
V["f2_ttftL_d"] = fx(-P["f2_ttftL"]["mean_diff"], 1)
V["f2_ttftL_n"] = seeds_word(P["f2_ttftL"], "neg")
V["f2_e2eL_d"] = f"{P['f2_e2eL']['mean_diff']:+.1f}"
V["f2_e2eL_neg"], V["f2_e2eL_pos"] = int(P["f2_e2eL"]["n_negative"]), int(P["f2_e2eL"]["n_positive"])
V["f2_itl_n"] = seeds_word(P["f2_itl"], "pos")
V["f3_ttftS_n"] = seeds_word(P["f3_ttftS"], "neg")
assert V["f3_ttftS_n"] == seeds_word(P["f3_e2eL"], "pos") == seeds_word(P["f3_fin"], "neg"), "finding 3 bullet says 'each in'"
V["f3_e2eL_n"] = seeds_word(P["f3_e2eL"], "pos")
V["f3_e2eL_d"] = fx(P["f3_e2eL"]["mean_diff"])
V["f3_fin_n"] = seeds_word(P["f3_fin"], "neg")
V["f4_e2eL_n"] = seeds_word(P["f4_e2eL"], "pos")
V["f4_ttftL_n"] = seeds_word(P["f4_ttftL"], "neg")
V["f4_e2eL_d"] = fx(P["f4_e2eL"]["mean_diff"])
V["bu_ttftS_b"], V["bu_ttftS_t"] = fx(P["bu_ttftS"]["baseline_mean"], 2), fx(P["bu_ttftS"]["treatment_mean"], 2)
V["bu_ttftS_n"] = seeds_word(P["bu_ttftS"], "neg")
V["bu_e2eS_d"] = fx(-P["bu_e2eS"]["mean_diff"], 2)
V["bu_share_b"], V["bu_share_t"] = fx(P["bu_share"]["baseline_mean"], 2), fx(P["bu_share"]["treatment_mean"], 2)
V["bu_share_n"] = seeds_word(P["bu_share"], "neg")
V["bu_fin_b"], V["bu_fin_t"] = fx(P["bu_fin"]["baseline_mean"], 1), fx(P["bu_fin"]["treatment_mean"], 1)
V["bu_e2eL_d"] = fx(P["bu_e2eL"]["mean_diff"], 1)
V["bu_e2eL_n"] = seeds_word(P["bu_e2eL"], "pos")
V["bu_jg_b"], V["bu_jg_t"] = fx(P["bu_jg"]["baseline_mean"], 2), fx(P["bu_jg"]["treatment_mean"], 2)
V["ul_ttftL_b"], V["ul_ttftL_t"] = fx(P["ul_ttftL"]["baseline_mean"]), fx(P["ul_ttftL"]["treatment_mean"])
V["ul_e2eL_d"] = fx(P["ul_e2eL"]["mean_diff"], 1)
V["ul_e2eL_n"] = seeds_word(P["ul_e2eL"], "pos")
V["ul_fin_d"] = fx(-P["ul_fin"]["mean_diff"], 1)

# hardware sweep (finding 1)
HW = {}
for x in ("prefill_x1_shared", "prefill_x1_additive", "prefill_x10_shared", "prefill_x10_additive"):
    for m in ("flat", "b2"):
        HW[(x, m, "share")] = fx(sw("hardware", x, "long_share_gpu", m), 2)
        HW[(x, m, "ttftS")] = fx(sw("hardware", x, "ttft_short_s", m), 2)
flat_shares = [sw("hardware", x, "long_share_gpu", "flat") for x in ("prefill_x1_shared", "prefill_x1_additive", "prefill_x10_shared", "prefill_x10_additive")]
b2_shares = [sw("hardware", x, "long_share_gpu", "b2") for x in ("prefill_x1_shared", "prefill_x1_additive", "prefill_x10_shared", "prefill_x10_additive")]
V["hw_flat_lo"], V["hw_flat_hi"] = fx(min(flat_shares), 2), fx(max(flat_shares), 2)
V["hw_b2_lo"], V["hw_b2_hi"] = fx(min(b2_shares), 2), fx(max(b2_shares), 2)

# T sweeps (finding 2, finding 5)
TS = {float(r["x"]): r for r in sw_rows("T_b2_preempt_swap")}
TR = {float(r["x"]): r for r in sw_rows("T_b2_preempt_recompute")}
TMR = {float(r["x"]): r for r in sw_rows("T_b2_mem_preempt_recompute")}
never = min(x for x, r in TS.items() if all(float(TS[y]["preemptions"]) == 0 for y in TS if y >= x))
V["T_never"] = fx(never, 1)
low_e2e = [float(TS[x]["e2e_long_s"]) for x in TS if x < 1]
V["T_low_e2e_lo"], V["T_low_e2e_hi"] = fx(min(low_e2e)), fx(max(low_e2e))
V["T_q_ttftL"], V["T_q_e2eL"], V["T_q_pre"] = fx(float(TS[0.25]["ttft_long_s"])), fx(float(TS[0.25]["e2e_long_s"])), fx(float(TS[0.25]["preemptions"]), 1)
V["T_q_early"] = fx(float(TS[0.25]["preempt_early"]), 1)
rec_low = [float(TR[x]["finished_long"]) for x in TR if x <= 0.75]
V["rec_fin_lo"], V["rec_fin_hi"] = fx(min(rec_low), 2), fx(max(rec_low), 2)
V["rec_fin_T1"], V["rec_fin_T1_sd"] = fx(float(TR[1.0]["finished_long"]), 1), fx(float(TR[1.0]["finished_long_sd"]), 1)
memrec = [float(TMR[x]["finished_long"]) for x in TMR if x <= 2]
assert max(memrec) == min(memrec), "combined recompute rows <= 2 T_ref differ"
V["memrec_fin"] = fx(memrec[0], 2)
V["memrec_fin_T4"] = fx(float(TMR[4.0]["finished_long"]), 1)
V["chg_rec_pre"] = fx(sw("charge_recompute", "preempted", "finished_long"), 2)
V["chg_rec_adm"] = fx(sw("charge_recompute", "admitted", "finished_long"), 2)
V["chg_rec_none"] = fx(sw("charge_recompute", "none", "finished_long"), 2)
V["chg_swap_lo"] = fx(min(sw("charge_swap", x, "finished_long") for x in ("preempted", "admitted", "none")), 1)
V["chg_swap_hi"] = fx(max(sw("charge_swap", x, "finished_long") for x in ("preempted", "admitted", "none")), 1)
V["bw1_swap"] = fx(sw("bandwidth", 1.0, "swap_time_s"), 1)
V["bw1_e2eL"] = fx(sw("bandwidth", 1.0, "e2e_long_s"))
V["prot8_e2eL"] = fx(sw("protect_b2_mem_preempt", 8, "e2e_long_s"))
V["prot32_e2eL"] = fx(sw("protect_b2_mem_preempt", 32, "e2e_long_s"))
V["prot8_itl"] = fx(sw("protect_b2_mem_preempt", 8, "itl_max_long_s"))
V["prot32_itl"] = fx(sw("protect_b2_mem_preempt", 32, "itl_max_long_s"))

# beta sweep (finding 3)
for x, tag in ((0.125, "b8"), (4.0, "b4")):
    V[f"{tag}_fin"] = fx(sw("beta_b2_mem", x, "finished_long"), 1)
    V[f"{tag}_jm"] = fx(sw("beta_b2_mem", x, "jain_mem"), 2)
    V[f"{tag}_jg"] = fx(sw("beta_b2_mem", x, "jain_gpu"), 2)
    V[f"{tag}_ttftS"] = fx(sw("beta_b2_mem", x, "ttft_short_s"), 2)
    V[f"{tag}_e2eL"] = fx(sw("beta_b2_mem", x, "e2e_long_s"))
beta_rows = sw_rows("beta_b2_mem")
monotone = all(float(a["jain_mem"]) < float(b["jain_mem"]) and float(a["jain_gpu"]) > float(b["jain_gpu"])
               and float(a["finished_long"]) > float(b["finished_long"]) for a, b in zip(beta_rows, beta_rows[1:]))
assert monotone, "the beta sweep is no longer monotone: the deck says it is"

# lift rule, pool control
LP = {r["mode"]: float(r["long_share_gpu"]) for r in sw_rows("lift_paper")}
V["lift_lo"], V["lift_hi"] = fx(min(LP.values()), 2), fx(max(LP.values()), 2)
V["lift_b2"], V["lift_b2_mem"] = fx(LP["b2"], 2), fx(LP["b2_mem"], 2)
V["main_share_lo"] = fx(min(run(m, "long_share_gpu") for m in MODES), 2)
V["main_share_hi"] = fx(max(run(m, "long_share_gpu") for m in MODES), 2)
pool_modes = ("b2", "b2_mem", "b2_preempt")
V["pool_big_share"] = fx(sw("pool_b2", 1296, "long_share_gpu"), 2)
V["pool_big_jg"] = fx(sw("pool_b2", 1296, "jain_gpu"), 2)
V["pool_big_ttftL"] = fx(sw("pool_b2", 1296, "ttft_long_s"), 1)
V["pool_big_pre"] = fx(sw("pool_b2_preempt", 1296, "preemptions"), 1)
mid_ttft = [sw(f"pool_{m}", p, "ttft_short_s") for m in pool_modes for p in (768, 1024)]
V["pool_mid_ttftS_lo"], V["pool_mid_ttftS_hi"] = fx(min(mid_ttft), 2), fx(max(mid_ttft), 2)
mid_ttftL = [sw(f"pool_{m}", p, "ttft_long_s") for m in pool_modes for p in (768, 1024)]
V["pool_mid_ttftL_lo"], V["pool_mid_ttftL_hi"] = fx(min(mid_ttftL)), fx(max(mid_ttftL))
V["pool_768_share_b2"], V["pool_768_share_mem"] = fx(sw("pool_b2", 768, "long_share_gpu"), 2), fx(sw("pool_b2_mem", 768, "long_share_gpu"), 2)

# measurements
pf, dc = COST["prefill_s"], COST["decode_ms"]
V["pf_b"] = fx(1000 * pf["b"], 2)
V["dc_d"], V["dc_e"] = fx(dc["d"], 1), fx(1000 * dc["e"], 2)
V["err_p"], V["err_d"] = fx(100 * COST["mean_rel_error"]["prefill"], 1), fx(100 * COST["mean_rel_error"]["decode"], 1)
V["T_ref"] = fx(PARAMS["T_ref"], 1)
V["pf_256"] = fx(pf["a"] + pf["b"] * 256 + pf["c"] * 256 ** 2, 2)
V["m4_pf_b"] = fx(1000 * COST_M4["prefill_s"]["b"], 2)
V["m4_d"], V["m4_e"] = fx(COST_M4["decode_ms"]["d"], 1), fx(1000 * COST_M4["decode_ms"]["e"], 2)
prof = _csv("profile.csv")
V["prof_n"] = len(prof)
V["prof_tok_lo"] = min(int(r["eval_tokens"]) for r in prof)
V["prof_tok_hi"] = max(int(r["eval_tokens"]) for r in prof)
m4i = _csv(os.path.join("m4pro", "interference.csv"))


def m4med(run_name, phase):
    v = [float(r["decode_ms_per_tok"]) for r in m4i if r["run"] == run_name and r["neighbour_phase"] == phase]
    return statistics.median(v), len(v)


(a_ms, a_n), (c_ms, c_n), (b_ms, b_n) = m4med("A_alone", "none"), m4med("C_with_short", "decode"), m4med("B_with_long", "decode")
V["m4_alone"], V["m4_short"], V["m4_long"] = fx(a_ms, 1), fx(c_ms, 1), fx(b_ms, 1)
V["m4_alone_n"], V["m4_short_n"], V["m4_long_n"] = a_n, c_n, b_n
V["m4_second"], V["m4_mem"] = fx(c_ms - a_ms, 1), fx(b_ms - c_ms, 1)
V["m4_second_pct"] = fx(100 * (c_ms - a_ms) / (b_ms - a_ms))
V["m4_mem_pct"] = fx(100 * (b_ms - c_ms) / a_ms)
V["m4_two_vs_one"] = fx(c_ms / a_ms, 2)
V["m4_tokens"] = sorted({int(r["eval_tokens"]) for r in m4i})[0]
mixed_gaps = [float(r["max_gap_ms"]) for r in m4i if r["run"] == "B_with_long" and r["neighbour_phase"] == "mixed"]
V["m4_gap_s"] = fx(statistics.median(mixed_gaps) / 1000, 1)
ref = PARAMS["beta_reference"]
V["beta"] = fx(PARAMS["beta"], 4)
V["beta_fit"] = fx(ref["fit_implied"], 5)
V["beta_memonly"] = fx(ref["control_run"]["memory_only"], 5)
V["beta_m4fit"] = fx(COST_M4["decode_ms"]["e"] * 16 / COST_M4["decode_ms"]["d"], 5)
V["beta_ratio"] = fx(PARAMS["beta"] / ref["fit_implied"])
old_i = _csv("interference.csv")
V["old_stalled"] = sum(1 for r in old_i if r["run"] == "B_with_long" and float(r["decode_ms_per_tok"]) > 200)
V["old_n"] = sum(1 for r in old_i if r["run"] == "B_with_long")
V["copy_gbps"] = fx(BANDWIDTH["unified_memory_gbps"], 1)
V["swap_ms"] = fx(1000 * ((8192 + 384 + 15) // 16) * 16 * COST["kv_bytes_per_token"] / (PARAMS["bandwidth_gbps"] * 1e9))
V["kv_kb"] = COST["kv_bytes_per_token"] // 1024
V["NS"] = NS

# ═════════════════════════════ drawing helpers ═════════════════════════════
BLACK = RGBColor(0x14, 0x24, 0x1F)
GOLD = RGBColor(0xC4, 0xA1, 0x5A)
GRAY = RGBColor(0x88, 0x88, 0x88)
DGRAY = RGBColor(0x3E, 0x4C, 0x46)
GREEN = RGBColor(0x1B, 0x5E, 0x3B)
CLAY = RGBColor(0xB0, 0x3A, 0x2E)
BLUE = RGBColor(0x1E, 0x55, 0x68)
LIGHT = RGBColor(0xF2, 0xF2, 0xF2)

prs = Presentation()
prs.slide_width = Inches(13.333)
prs.slide_height = Inches(7.5)
SW = 13.333
N = [0]
TITLES = {}
NOTES = {}


def _text(s, text, x, y, w, h, size, color=DGRAY, bold=False, italic=False, align=None, wrap=True):
    tb = s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = wrap
    p = tf.paragraphs[0]
    p.text = text
    p.font.size = Pt(max(size, 16))
    p.font.bold = bold
    p.font.italic = italic
    p.font.color.rgb = color
    if align:
        p.alignment = align
    return tb


def _rect(s, x, y, w, h, fill):
    shp = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    shp.fill.solid()
    shp.fill.fore_color.rgb = fill
    shp.line.fill.background()
    return shp


def slide(title_text):
    N[0] += 1
    TITLES[N[0]] = title_text
    s = prs.slides.add_slide(prs.slide_layouts[6])
    _rect(s, 0, 0, SW, 0.05, GOLD)
    _text(s, "Memory-Aware Fair Scheduling  ·  CS 854 project", 0.6, 7.1, 8, 0.3, 10, GRAY)
    _text(s, str(N[0]), 12.2, 7.1, 0.8, 0.3, 10, GRAY, align=PP_ALIGN.RIGHT)
    _text(s, title_text, 0.6, 0.3, 12.1, 0.8, 30, BLACK, bold=True)
    _rect(s, 0.6, 0.95, 1.5, 0.035, GOLD)
    return s


def divider(heading, sub):
    N[0] += 1
    TITLES[N[0]] = heading
    s = prs.slides.add_slide(prs.slide_layouts[6])
    _rect(s, 0.7, 2.5, 0.06, 2.4, GOLD)
    _text(s, heading, 1.1, 2.55, 11, 1, 38, BLACK, bold=True)
    _text(s, sub, 1.1, 3.75, 11, 1.2, 18, GRAY)
    _text(s, str(N[0]), 12.2, 7.1, 0.8, 0.3, 10, GRAY, align=PP_ALIGN.RIGHT)
    return s


def bullets(s, items, x=0.8, y=1.4, w=11.6, size=18, gap=9, h=None, center=False):
    if h is None:
        h = 6.9 - y
    tb = s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    if center:
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    size = max(size, 16)
    first = True
    for item in items:
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        first = False
        if item == "":
            p.font.size = Pt(6)
            continue
        if isinstance(item, tuple):
            head, rest = item[0], item[1]
            color = item[2] if len(item) > 2 else BLACK
            r = p.add_run()
            r.text = ("• " if rest else "") + head
            r.font.size = Pt(size)
            r.font.bold = True
            r.font.color.rgb = color
            if rest:
                r2 = p.add_run()
                r2.text = "  " + rest
                r2.font.size = Pt(size)
                r2.font.color.rgb = DGRAY
        else:
            sub = item.startswith("  ")
            p.text = ("– " if sub else "• ") + item.strip()
            p.font.size = Pt(size)
            p.font.color.rgb = GRAY if sub else DGRAY
            if sub:
                p.level = 1
        p.space_after = Pt(gap)
    return tb


def _aspect(path):
    with Image.open(path) as im:
        return im.width / im.height


def picture(s, path, x=None, y=1.25, w=None, h=None):
    a = _aspect(path)
    if h and not w:
        w = h * a
    elif w and not h:
        h = w / a
    if x is None:
        x = (SW - w) / 2
    s.shapes.add_picture(path, Inches(x), Inches(y), Inches(w), Inches(h))
    return x, y, w, h


def cite(s, text, x, y, w):
    _text(s, text, x, y, w, 0.45, 16, GRAY, italic=True, align=PP_ALIGN.CENTER)


def fig_slide(title_text, path, items, h=4.1, size=17, caption=None, lead=None):
    """Optional one-line lead above the figure (the bridge from the previous slide), figure, bullets."""
    s = slide(title_text)
    y0 = 1.2
    if lead:
        _text(s, lead, 0.8, 1.1, 11.8, 0.5, 18, BLUE, italic=True)
        y0 = 1.65
    h = min(h, 11.8 / _aspect(path))
    x, y, w, hh = picture(s, path, y=y0, h=h)
    if caption:
        cite(s, caption, 0.6, y + hh + 0.02, SW - 1.2)
    bullets(s, items, y=y + hh + (0.5 if caption else 0.2), size=size, gap=6)
    return s


def text_slide(title_text, items, size=20, gap=14):
    s = slide(title_text)
    bullets(s, items, y=1.35, h=5.5, size=size, gap=gap, center=True)
    return s


def table_slide(title_text, header, rows, widths, size=15):
    s = slide(title_text)
    n_rows, n_cols = len(rows) + 1, len(header)
    shape = s.shapes.add_table(n_rows, n_cols, Inches(0.7), Inches(1.3), Inches(sum(widths)), Inches(0.4 * n_rows))
    t = shape.table
    for j, wd in enumerate(widths):
        t.columns[j].width = Inches(wd)
    for j, h in enumerate(header):
        c = t.cell(0, j); c.text = h
        c.fill.solid(); c.fill.fore_color.rgb = BLACK
        p = c.text_frame.paragraphs[0]; p.font.size = Pt(size); p.font.bold = True; p.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
    for i, row in enumerate(rows, start=1):
        for j, val in enumerate(row):
            c = t.cell(i, j); c.text = val
            c.fill.solid(); c.fill.fore_color.rgb = LIGHT if i % 2 else RGBColor(0xFF, 0xFF, 0xFF)
            c.margin_top = c.margin_bottom = Inches(0.03)
            p = c.text_frame.paragraphs[0]; p.font.size = Pt(size); p.font.color.rgb = DGRAY
            if j == 0:
                p.font.bold = True; p.font.color.rgb = BLACK
    return s


def notes(s, text):
    NOTES[N[0]] = text


# ═════════════════════════════ TITLE ═════════════════════════════
N[0] += 1
TITLES[N[0]] = "Title"
s = prs.slides.add_slide(prs.slide_layouts[6])
_rect(s, 0, 0, SW, 0.07, GOLD)
_text(s, "Memory-Aware Fair Scheduling for LLM Serving", 1, 1.6, 11.3, 1.0, 40, BLACK, bold=True, align=PP_ALIGN.CENTER)
_text(s, "What happens to VTC when memory, not tokens, is the scarce thing", 1, 2.6, 11.3, 0.7, 22, DGRAY, align=PP_ALIGN.CENTER)
_rect(s, 5.5, 3.5, 2.3, 0.04, GOLD)
_text(s, "Builds on: Sheng et al., Fairness in Serving Large Language Models, OSDI 2024", 1, 3.8, 11.3, 0.4, 16, GRAY, align=PP_ALIGN.CENTER)
_text(s, f"Costs measured with Ollama on a laptop. Scheduler simulated: 30-minute runs, {NS} seeds per configuration.", 1, 4.25, 11.3, 0.4, 16, BLUE, align=PP_ALIGN.CENTER)
_text(s, "Mohammad Zakout  ·  Xiyao Wang  ·  CS 854, University of Waterloo  ·  December 8, 2026", 1, 5.4, 11.3, 0.4, 14, GOLD, align=PP_ALIGN.CENTER)
notes(s, (
    "Title. One sentence of context: this is the project from the proposal on November 3, the one that asked what a fair scheduler "
    "should charge for KV memory, and when preempting a running request is worth it.\n\n"
    "What changed since the proposal: we did not get the ECE GPUs in time, so the costs come from Ollama running Llama 3.1 8B on a "
    "laptop, and the scheduler runs in a simulator we wrote. I will say exactly what is measured and what is simulated, and there is a "
    "slide near the end on which results to believe and how much.\n\n"
    f"The one-line result: a GPU-time counter gives each client its share; preemption with swap moves first tokens around but helps "
    f"nobody finish sooner; the memory charge we proposed is a policy knob that works, under three conditions. Every result is a "
    f"mean over {NS} seeds of random request lengths."
))

# ═════════════════════════════ 1. THE PROBLEM ═════════════════════════════
s = divider("1.  The Problem", "Three slides of recap: what VTC counts, what it cannot see, and the five configurations we compared.")
notes(s, "Section 1 is a recap for anyone who missed the proposal talk. The counter, the gap, the five configurations. Three minutes.")

s = fig_slide("VTC: Seat the Client With the Smallest Counter", os.path.join(BRIEF, "vtc_counter.png"), [
    ("One counter per client.", "Every served token adds to it. The next free seat goes to the smallest counter."),
    ("The paper charges tokens:", "1 per prompt token, 2 per output token. Appendix B.2 says you may charge profiled GPU time instead."),
], h=4.0, caption="Sheng et al., OSDI 2024")
notes(s, (
    "VTC in one picture. Each client has a counter. When a request is admitted, its prompt tokens are added; every output token adds two. "
    "Whenever a seat in the batch frees up, the client with the smallest counter gets it. A client that was idle gets its counter lifted "
    "when it comes back, so it cannot cash in the time it was away. Exactly when that lift applies turns out to matter a lot; there is a "
    "slide on it.\n\n"
    "Two things to remember for later. The weights, 1 and 2, are a convention, not a measured cost. And Appendix B.2: the paper itself "
    "says the counter can charge a profiled cost function instead of flat tokens. Our B.2 configuration is exactly that, fitted on our "
    "machine."
))

s = fig_slide("What the Counter Cannot See: Memory Held Over Time", os.path.join(BRIEF, "memory_gap.png"), [
    ("VTC wants B next. B cannot enter.", "A was charged for its compute and nothing for holding 95 pages for 60 iterations."),
    ("Appendix C.3 names this", "and suggests preempting the big request when the gap is large. Not built, not measured."),
], h=4.0)
notes(s, (
    "The gap from the proposal. The counter charges for work done, not for memory held. Client A's request is still running, in its decode "
    "phase. Its counter took its big jump at admission, when the prompt was charged, and now grows only a little per step; but the KV cache "
    "for its whole prompt stays in the pool for every one of those steps, until the last token. A is cheap in the counter and expensive in "
    "the pool. B has the smaller counter, VTC wants to seat B, and B physically cannot enter until A finishes.\n\n"
    "The paper knows. Appendix C.3 says the fairness bound becomes loose when memory is occupied by running requests, and suggests "
    "preempting a request when the service gap is large. It is left as future work. We built both halves: a charge for memory held over "
    "time, and the preemption rule, with swap or with recompute."
))

s = fig_slide("Two Ideas, Five Configurations", os.path.join(BRIEF, "configs.png"), [
    ("Idea 1, the memory term:", "charge β × pages held × seconds held, every iteration, on top of the GPU-time cost."),
    ("Idea 2, preemption:", "when the gap exceeds T and a big request blocks the next client, swap it out (or drop and recompute)."),
    ("Compare 2 with 3, 2 with 4, 4 with 5.", "On the result slides each configuration has one colour, introduced before the results."),
], h=3.6)
notes(s, (
    "The experiment design is the one from the proposal and it did not change. Five configurations so that each effect is isolated. "
    "One: flat tokens, the paper as published. Two: the B.2 profiled cost, which on our machine is GPU seconds. Three: B.2 plus preemption. "
    "Four: B.2 plus the memory term. Five: both.\n\n"
    "Compare two against three to see what preemption alone does. Two against four for the memory term alone. Four against five for "
    "whether preemption still helps once memory is charged. The colours in this diagram are the proposal's; the result slides use "
    "grey, blue, green, gold and red for the five, in this order, and there is a legend slide just before the results."
))

# ═════════════════════════════ 2. SETUP ═════════════════════════════
s = divider("2.  Setup", "Where the numbers come from: two measurements, the simulator, the workload, the pool, the knobs, and how to read the results.")
notes(s, (
    "Section 2, how we did it. The honest framing up front: costs are measured on a real model, one request at a time; the scheduler, "
    "the pool, the counters, and the preemption are simulated. If anyone wants to challenge a result, this is the section to challenge."
))

s = fig_slide("Measurement 1: What a Prompt Token and an Output Token Cost", os.path.join(RES, "fig_cost.png"), [
    (f"One request alone, {V['prof_n']} calls on the M1 Max laptop, November 26.", f"7 prompt lengths × 3 repeats; the calls produced {V['prof_tok_lo']} to {V['prof_tok_hi']} output tokens each. The simulator is calibrated on this."),
    ("Prefill:", f"{V['pf_b']} ms per prompt token; an 8,192-token prompt takes {V['T_ref']} s. Decode: {V['dc_d']} ms per interval + {V['dc_e']} ms per 1K tokens held."),
    ("Grey circles: the same profile on an M4 Pro, November 28, 64 tokens per call.", f"Not used by the simulator, and close: {V['m4_pf_b']} ms per token, {V['m4_d']} ms + {V['m4_e']} ms per 1K."),
], h=3.2, size=16)
notes(s, (
    f"Measurement one. Ollama reports, for every call, how many prompt tokens it processed and how long, and how many output tokens and "
    f"how long. {V['prof_n']} calls on the M1 Max laptop on November 26: prompt lengths from 128 to 8K, three repeats each, a fresh random "
    f"prompt every time because Ollama caches the KV of the previous prompt. Those calls asked for 64 output tokens but the model "
    f"stopped after {V['prof_tok_lo']} to {V['prof_tok_hi']}, because they were sent with an instruction; that is the profile the simulator "
    f"still uses.\n\n"
    f"Left: prefill, the one-time cost of reading the prompt. {V['pf_b']} milliseconds per token plus a small quadratic term. An 8,192-token "
    f"prompt takes {V['T_ref']} seconds. Remember that number: it is T_ref, the unit of the preemption threshold later.\n\n"
    f"Right: decode. The fit was redone on November 28 per decode interval, because Ollama's decode time covers one interval fewer "
    f"than the tokens it reports, the first token comes out of the prompt pass. {V['dc_d']} milliseconds per interval, plus "
    f"{V['dc_e']} milliseconds for every thousand tokens held in the KV cache. That slope is the physical meaning of memory held over time. "
    f"Mean fit errors {V['err_p']} and {V['err_d']} percent, in sample.\n\n"
    f"The grey circles are the same profile run on an M4 Pro on November 28 with a new script in raw completion mode, so every call ran "
    f"to its 64 tokens. {V['m4_pf_b']} milliseconds per prompt token, {V['m4_d']} plus {V['m4_e']} per thousand held: close to the M1 Max "
    f"fit. The simulator does not use these.\n\n"
    f"Memory: {V['kv_kb']} KB per token for this model, 2 MB per 16-token page. Computed from the model's layer count and head sizes.\n\n"
    f"What is not here: any measurement of how cost changes with several sequences in a batch. Every call ran alone. The next slide is "
    f"the only batch measurement we have."
))

s = fig_slide("Measurement 2: What a Short Request Pays for a Neighbour", os.path.join(RES, "fig_interference.png"), [
    (f"Control run, M4 Pro, November 28, {V['m4_tokens']} tokens per request:", f"decode interval {V['m4_alone']} ms alone, {V['m4_short']} ms next to a short neighbour, {V['m4_long']} ms next to a long one (medians of {V['m4_alone_n']}, {V['m4_short_n']}, {V['m4_long_n']})."),
    (f"{V['m4_second_pct']}% of the slowdown is a second sequence, whatever it holds;", f"the long neighbour's KV adds {V['m4_mem']} ms. Per page that is {V['beta_memonly']}, near the decode fit's {V['beta_fit']}."),
    (f"β = {V['beta']} is a reference price, not a measurement:", f"the median of the bimodal November 26 run (right), about {V['beta_ratio']}× the hardware-implied price. Swept 0 to 4×."),
], h=3.4, size=16)
notes(s, (
    f"Measurement two, the one the proposal called memory pressure, and the one that changed most.\n\n"
    f"Left, the control run on November 28, on a second machine, an M4 Pro. Ollama with parallel slots, so it batches. A short client "
    f"sends a 256-token prompt and reads {V['m4_tokens']} tokens, ten times in a row, three ways: alone; while another short request is "
    f"always decoding next to it; while an 8K request is always running next to it. Each request ran to its cap, and the script records "
    f"what the neighbour was doing. Medians of the decode interval, counting only requests whose neighbour was decoding: {V['m4_alone']} "
    f"milliseconds alone, {V['m4_short']} next to a short neighbour, {V['m4_long']} next to a long one. So most of the slowdown, "
    f"{V['m4_second']} of the {fx(b_ms - a_ms, 1)} milliseconds, {V['m4_second_pct']} percent, comes from having a second sequence in the "
    f"batch at all, whatever it holds. The long neighbour's memory adds {V['m4_mem']} milliseconds, {V['m4_mem_pct']} percent of the "
    f"time alone. Turned into a price per page-second, that is {V['beta_memonly']}; the decode fit's slope implies {V['beta_m4fit']} on that "
    f"machine and {V['beta_fit']} on the M1 Max. Also from this run: two sequences cost {V['m4_two_vs_one']} times one, between the "
    f"simulator's shared step and fully additive batching; and a short request that overlapped the long prefill saw gaps of about "
    f"{V['m4_gap_s']} seconds, one prefill chunk, not a full stall, because the server interleaves. The simulator stalls everyone for a "
    f"whole prefill. One run, one machine, seven to ten requests per cell.\n\n"
    f"Right, the November 26 run on the M1 Max, which is what beta was first calibrated on. Ten short requests alone, ten next to a long "
    f"one. {V['old_stalled']} of the {V['old_n']} landed behind the long prefill and decoded at about a second per token, forty times slower; the other six did not. "
    f"The median of that bimodal sample, divided by the 520 pages the long request holds, gives {V['beta']} per page-second. It mixes a "
    f"stall, a second sequence and memory, and it is about {V['beta_ratio']} times what holding memory costs by the decode fit.\n\n"
    f"So beta is a policy knob: how much a client should pay for holding the pool. {V['beta']} is our reference price, the one every "
    f"earlier result used, and the sweep runs from zero to four times it, including one eighth, which is about the hardware-implied value. "
    f"Do not call it measured."
))

s = fig_slide("The Simulator, Seen From Its Own Log", os.path.join(RES, "fig_gantt.png"), [
    ("Every bar is one request:", "hatched from admission to its first token, which leaves at the end of the prefill; solid while it decodes."),
    ("Never runs the model.", "Each iteration lasts what Measurement 1 says; a prefill iteration stalls every running decode. 59 sanity checks."),
], h=3.7, lead="The first 75 seconds of the main workload under the B.2 counter, seed 0, drawn from the simulator's log.")
notes(s, (
    "This is what the simulator does, drawn from its own log rather than described. First 75 seconds of the main workload, B.2 counter, "
    "seed 0.\n\n"
    "Top: every request is a bar. Hatched from admission until its first output token, which leaves at the end of its prefill; solid "
    "while it decodes. At time zero the first long request and one request from each short client are admitted together. They are "
    "prefilled in one iteration of about 23 seconds, because a prefill iteration runs all the prompts admitted in it, and every first "
    "token leaves at its end. The short requests then decode for a couple of seconds and finish. When the long request finishes, the "
    "second long request and the next short requests are admitted, and the same thing happens again; after that the short clients "
    "cycle quickly while the long request decodes.\n\n"
    "Bottom: two counters in GPU seconds. The long client's jumps by its whole prefill the moment its request is admitted, because the "
    "prefill is charged at admission, then grows slowly during decode. The short client's barely moves. That admission jump, at most "
    f"{V['T_ref']} GPU-seconds, is what the preemption threshold T is measured against.\n\n"
    "Facts to have ready: Python, four classes, Request, Client, GPU, Sim. It never runs the model. Each iteration lasts what "
    "Measurement 1 says, and a prefill iteration does not advance running decodes, as in vLLM without chunked prefill. 59 sanity checks "
    "run before the experiments: identical clients get identical service in all five modes; a closed-loop client is never lifted and a "
    "genuinely idle one is; T set to infinity reproduces the non-preempt modes; a preempted request still produces exactly its tokens; "
    "pages never exceed the pool; two runs with the same seed give identical results."
))

s = fig_slide("One Iteration of the Scheduler", os.path.join(DIAG, "iteration.png"), [
    ("Smallest counter first, its head request, while it fits.", "If it does not fit, nobody else enters either: VTC's Algorithm 2."),
    ("The first token leaves at the end of the prefill;", "the decode steps follow. The charge is the only thing the five configurations change."),
], h=3.95)
notes(s, (
    "One iteration, in the order the simulator runs it, the strip at the top. New arrivals first. Then, in the preempt modes only, the "
    "preemption check. Then admission. Then the iteration's work, a prefill or a decode step. Then the tokens leave, at the iteration's "
    "end. Then the memory charge, in the memory modes. Then finished requests retire, and a closed-loop client resubmits at once.\n\n"
    "Step one: take the client with the smallest counter that has a request waiting. A client coming back from idle is lifted to the "
    "smallest active counter first; a closed-loop client resubmitting the instant its request finished is not, which is our rule and "
    "has its own slide later.\n\n"
    "Step two: does its head request fit in the free pages? Yes: admit it and prefill. No: stop, nobody enters this iteration, which is "
    "what VTC's Algorithm 2 does. In the preempt modes, before admitting: if that request does not fit and the largest counter is more "
    "than T ahead, swap out that client's biggest running request.\n\n"
    "Step three: charge the counter. The prefill at admission; the first output token comes out of that prefill, so TTFT is stamped at "
    "the end of the prefill iteration. Then every decode step: the request's share of the step in GPU time, plus beta times pages times "
    "seconds if the memory term is on. The paper charges tokens instead, 1 and 2.\n\n"
    "Because a request can now be parked right after its first token, TTFT alone can look good while the request sits still. So every "
    "result also reports end-to-end time and each request's largest gap between two tokens."
))

s = fig_slide("The Workload: Random Lengths, 20 Seeds, Paired", os.path.join(DIAG, "workload.png"), [
    ("Every request draws its lengths from these ranges;", "each client has its own seeded generator, so one seed gives all five configurations the same requests."),
    (f"{NS} seeds per configuration:", "mean ± sd, percentiles pooled over all requests, and same-seed paired differences ('lower in 20 of 20 seeds')."),
    ("Closed loop:", "a client resubmits the moment a request finishes, so every client is always backlogged, the paper's overloaded setting."),
], h=3.4, size=16)
notes(s, (
    "The main workload, called mixed. Six short clients, each keeping two requests in flight; two long clients, one each. A short "
    "request has a 128 to 384 token prompt and 32 to 96 output tokens; a long one 6,144 to 8,192 and 128 to 384. Each length is drawn "
    "uniformly, per client, from a generator seeded with the seed and the client's number, at the moment the request is created. So "
    "under the same seed every client sends the same sequence of requests whatever the scheduler does, and two configurations can be "
    "compared seed by seed. Runs are 30 simulated minutes.\n\n"
    f"Why random lengths: the first version used identical lengths and one run per configuration. Then all twelve short requests moved "
    f"in lockstep, a single extra preemption could halve a latency, and the preemption threshold sat exactly on one long prefill charge. "
    f"Results depended on phase accidents. Now every configuration runs {NS} seeds; I report the mean and standard deviation over seeds, "
    f"percentiles pooled over every request of every seed, and paired differences: in how many of the {NS} seeds the difference went "
    f"each way. The fixed-length runs are kept only as a labelled legacy file and are not quoted.\n\n"
    "Three other workloads exist: uniform short, the sanity case where all five configurations tie; uniform long; and bursty mixed, "
    "where the long clients are on for 40 seconds out of every 400, the one workload where they go idle and come back. They come up in "
    "finding 2."
))

s = fig_slide("The Pool: Room for One Long Request, Not Two", os.path.join(DIAG, "pool.png"), [
    ("640 pages = 10K tokens = 1.25 GB.", "One long request and a handful of short ones fill it; the second long request always waits."),
    ("This is deliberate.", "With a pool that holds both long requests nothing is scarce and the configurations agree (control slide)."),
], h=3.8)
notes(s, (
    "The pool, to scale. 640 pages of 16 tokens, 10K tokens, 1.25 GB of KV for this model. A request reserves pages for its prompt plus "
    "its whole output limit when it is admitted. A long request takes 392 to 536 pages, so one long request plus a handful of short ones "
    "fill the pool, and two long requests never fit together.\n\n"
    "This is deliberate. With a pool that holds both long requests at once there is no memory pressure and the configurations agree. "
    "That is the control slide at the end of the results. Everything in between is about the regime where a long request does not fit "
    "next to the rest, which is the regime Appendix C.3 is about."
))

s = table_slide("The Knobs, and Where Each Value Came From", ["Knob", "Value", "Where from"], [
    ["Pool", "640 pages = 10K tokens = 1.25 GB", "Chosen: one long request fits, two do not. Swept 560 to 1,536."],
    ["Runs", f"1,800 simulated s × {NS} seeds", "Same seed, same requests in every configuration."],
    ["β, memory price", f"{V['beta']} GPU-s per page-second", f"Reference price from the Nov 26 run; hardware implies about ⅛ of it. Swept 0 to 4×."],
    ["T, gap threshold", f"T_ref = {V['T_ref']} GPU-s", "Prefill of an 8,192-token prompt. Swept ¼ to 8× in both preemptive modes."],
    ["M, victim size", "64 pages", "Only requests above M are preempted; short ones never are."],
    ["Swap cost", f"KV held at 25 GB/s, ≤ {V['swap_ms']} ms", f"Computed, not measured. Laptop copy {V['copy_gbps']} GB/s; swept 1 to 25 GB/s."],
    ["Recompute cost", "a prefill of the context again", "From Measurement 1."],
    ["Who pays a preemption", "the preempted client", "Also run: the admitted client, nobody."],
    ["Counter lift", "closed loop (ours)", "Also run: the letter of Algorithm 2."],
    ["Batching, prefill", "shared step, laptop speed", "Also run: additive step, 10× faster prefill."],
    ["Token weights (flat)", "1 per prompt, 2 per output", "The paper's defaults."],
], [2.6, 3.7, 5.6], size=13)
notes(s, (
    "Every knob on one slide, with where the value came from, so that nobody has to ask. Read down the third column: the costs are "
    "measured; the pool, T and M are chosen and swept; the swap cost is computed and not measured; beta is a price; the lift rule, the "
    "batching model and the prefill speed are modelling decisions, and each was also run the other way.\n\n"
    f"T_ref is the prefill of the largest prompt, {V['T_ref']} GPU-seconds: the largest single jump a counter can take at admission in "
    f"the B.2 modes. With random prompt lengths the admission charge almost never equals T exactly, which removes the knife edge the "
    f"fixed-length runs had.\n\n"
    f"The swap cost: a long request's KV is at most about a gigabyte; at PCIe speed that is {V['swap_ms']} milliseconds. On the laptop a "
    f"plain memory copy ran at {V['copy_gbps']} GB per second, so a real swap there would take about a second. The bandwidth sweep covers "
    f"1, 5 and 25 GB per second, and even at 1 the swapping adds up to {V['bw1_swap']} seconds per half hour."
))

s = fig_slide("How to Read the Result Slides", os.path.join(RES, "fig_legend.png"), [
    ("Five configurations, always these colours in this order.", "The bullet under each chart says which bars to compare."),
    (f"Every bar is a mean over {NS} seeds with ± 1 sd.", f"A pooled p95 (hatched) has no error bar. Under a panel: in how many of the {NS} seeds the paired difference went each way."),
    ("TTFT:", "submission to first token, which leaves at the end of the prefill. End-to-end: submission to last token. Largest gap: the longest pause between two tokens of one request."),
    ("Shares and Jain's index:", "GPU time (or memory-time, page-seconds) received per client. Jain 1.0 = all equal."),
], h=1.1, size=17)
notes(s, (
    "Before the results, how to read them. Grey is the paper as published, blue is B.2 GPU time, green adds preemption, gold adds the "
    "memory term, red has both.\n\n"
    f"Every bar is a mean over {NS} seeds with an error bar of one standard deviation across seeds. A pooled 95th percentile is computed "
    f"over every finished request of every seed, so it has no error bar; it is hatched. When two configurations are compared, the panel "
    f"says in how many of the {NS} seeds the same-seed difference went down and in how many it went up. '20 of 20' means it never went "
    f"the other way.\n\n"
    "Four latency numbers. TTFT, time to first token, from the moment the client could send the request to the first output token, which "
    "leaves at the end of the prefill. End-to-end, to the last token: when the client has its whole answer. The largest gap between two "
    "consecutive tokens of one request, averaged over requests: this is where a request that was parked after its first token shows up. "
    "And time suspended, swapped out or dropped. Then shares: the fraction of GPU time the long clients received, and Jain's index over "
    "the eight clients, 1.0 when all got the same. Jain on memory-time uses page-seconds instead of GPU seconds."
))

# ═════════════════════════════ 3. RESULTS ═════════════════════════════
s = divider("3.  Results", f"Five findings and one control, mixed workload, {NS} seeds. One is robust, one is mostly negative, one is a knob with conditions.")
notes(s, (
    f"Section 3. Five findings and one control. Every number from here on is a mean over {NS} seeds of a 30-minute simulated run on the "
    "mixed workload unless I say otherwise. Finding 1 is the robust one. Finding 2 is mostly negative and I will present it that way. "
    "Finding 3 is the proposal's own prediction, and it holds, under conditions."
))

s = fig_slide("Finding 1: A GPU-Time Counter Gives Each Client Its Share", os.path.join(RES, "fig_f1.png"), [
    ("Compare grey and blue:", f"the two long clients get {V['share_flat']} of the GPU under tokens and {V['share_b2']} under B.2. Two clients of eight is 0.25."),
    (f"Here B.2 also cuts short TTFT, {V['ttftS_flat']} → {V['ttftS_b2']} s (lower in {V['f1_ttftS_n']} seeds),", f"and the long clients wait longer: end-to-end {V['e2eL_flat']} → {V['e2eL_b2']} s."),
], h=3.6, lead="First the paper as published (tokens) against its own Appendix B.2 idea (fitted GPU time).")
notes(s, (
    f"Finding one. Grey is the paper as published, flat tokens. Blue is B.2, the counter charges fitted GPU seconds. Left: the share of "
    f"all GPU time that went to the two long clients. Under tokens they get {V['share_flat']}; under B.2 {V['share_b2']}, which is "
    f"their fair quarter, two clients of eight. Jain's index on GPU time goes from {V['jg_flat']} to {V['jg_b2']}.\n\n"
    f"Why: a long request's prefill dominates its cost, and tokens price it below what it costs the GPU under this cost model. With "
    f"tokens the long clients' counters grow too slowly and they are admitted too often.\n\n"
    f"Right: in this configuration the short clients' mean time to first token drops from {V['ttftS_flat']} to {V['ttftS_b2']} seconds, "
    f"lower in {V['f1_ttftS_n']} seeds. The long clients pay: their end-to-end time goes from {V['e2eL_flat']} to {V['e2eL_b2']} seconds "
    f"and they finish {V['finL_b2']} instead of {V['finL_flat']} requests in half an hour, because they now wait their turn like everyone "
    f"else. The next slide says which of these two panels survives a change of hardware model. Only the left one does."
))

s = fig_slide("Finding 1, Continued: Shares Hold, Latencies Depend on Hardware", os.path.join(RES, "fig_hardware.png"), [
    ("B.2 gives the long clients", f"{V['hw_b2_lo']} to {V['hw_b2_hi']} in all four hardware models; tokens give them anywhere from {V['hw_flat_lo']} to {V['hw_flat_hi']}."),
    ("Who waits less depends on the model:", f"with an additive step B.2 makes short TTFT worse than tokens, {HW[('prefill_x1_additive', 'flat', 'ttftS')]} → {HW[('prefill_x1_additive', 'b2', 'ttftS')]} s; with 10× prefill and a shared step there is no difference."),
], h=3.6, size=16, lead="Rerun under two assumptions we did not measure: how a decode step batches, and how fast prefill is.")
notes(s, (
    "Two assumptions in the cost model are not measured. First, batching: the simulator charges the fixed part of a decode step once per "
    "batch, shared, the way a server GPU behaves and the convention of Appendix B.2. The control run measured "
    f"{V['m4_two_vs_one']} times one sequence for "
    "two, so the truth on that machine is somewhere between shared and fully additive. Second, prefill speed: prefill is most of the "
    "simulated GPU time, at laptop speed. A server GPU prefills much faster.\n\n"
    f"So the grid was rerun four ways: laptop or ten times faster prefill, shared or additive decode step. Left panel, the long clients' "
    f"share. B.2 gives them {V['hw_b2_lo']} to {V['hw_b2_hi']} in all four. Tokens give them {HW[('prefill_x1_shared', 'flat', 'share')]} "
    f"in the main model, {HW[('prefill_x1_additive', 'flat', 'share')]} with an additive step, {HW[('prefill_x10_shared', 'flat', 'share')]} "
    f"with fast prefill and a shared step, {HW[('prefill_x10_additive', 'flat', 'share')]} with both changed. So tokens can over-serve or "
    f"under-serve the long clients depending on the hardware; a profiled GPU-time counter gives each client its share regardless.\n\n"
    f"Right panel, short clients' TTFT. Main model: {HW[('prefill_x1_shared', 'flat', 'ttftS')]} under tokens, "
    f"{HW[('prefill_x1_shared', 'b2', 'ttftS')]} under B.2. Additive step: {HW[('prefill_x1_additive', 'flat', 'ttftS')]} and "
    f"{HW[('prefill_x1_additive', 'b2', 'ttftS')]}, B.2 is worse. Fast prefill, shared step: {HW[('prefill_x10_shared', 'flat', 'ttftS')]} "
    f"and {HW[('prefill_x10_shared', 'b2', 'ttftS')]}, no difference. Fast prefill, additive: {HW[('prefill_x10_additive', 'flat', 'ttftS')]} "
    f"and {HW[('prefill_x10_additive', 'b2', 'ttftS')]}. So the robust statement is about shares, not about who waits less."
))

s = fig_slide("Finding 2: Preemption Moves the First Token, Not the Finish", os.path.join(RES, "fig_f2.png"), [
    ("Short clients: no change here.", f"TTFT {V['ttftS_b2']} vs {V['ttftS_b2_preempt']} s (lower in {V['f2_ttftS_neg']} seeds, higher in {V['f2_ttftS_pos']}). Shares unchanged ({V['share_b2_preempt']})."),
    (f"Long clients: first token {V['f2_ttftL_d']} s earlier ({V['f2_ttftL_n']}), then a pause:", f"largest gap {V['itlL_b2']} → {V['itlL_b2_preempt']} s, mean end-to-end {V['e2eL_b2']} → {V['e2eL_b2_preempt']} s, p95 {V['p95L_b2']} → {V['p95L_b2_preempt']} s."),
    ("Mixed workload only.", f"With bursty long clients it does help short clients ({V['bu_ttftS_b']} → {V['bu_ttftS_t']} s), at the long clients' expense (share {V['bu_share_b']} → {V['bu_share_t']})."),
], h=3.4, size=16, lead="Add the Appendix C.3 rule: above gap T, if the next client cannot fit, swap out a big request.")
notes(s, (
    f"Finding two, B.2 against B.2 plus the C.3 preemption rule with swap, at T equal to one long prefill. This is mostly a negative "
    f"result, so I will say what does not change first.\n\n"
    f"The short clients: mean TTFT {V['ttftS_b2']} seconds without preemption, {V['ttftS_b2_preempt']} with it; the paired difference "
    f"is {V['f2_ttftS_d']} seconds, lower in {V['f2_ttftS_neg']} seeds and higher in {V['f2_ttftS_pos']}. Their end-to-end time moves by "
    f"{V['f2_e2eS_d']} seconds. The long clients' share of the GPU is {V['share_b2']} and {V['share_b2_preempt']}, Jain's index "
    f"{V['jg_b2']} and {V['jg_b2_preempt']}. Nothing about who gets how much changes.\n\n"
    f"What changes is when the long requests get their tokens. Their first token comes {V['f2_ttftL_d']} seconds earlier on average, "
    f"{V['ttftL_b2']} to {V['ttftL_b2_preempt']}, in {V['f2_ttftL_n']} seeds. Then comes a pause: the mean of each request's largest gap "
    f"between two tokens goes from {V['itlL_b2']} to {V['itlL_b2_preempt']} seconds, worse in {V['f2_itl_n']} seeds, and the pooled 95th "
    f"percentile of that gap from {V['itlp95L_b2']} to {V['itlp95L_b2_preempt']}. Mean completion time does not move: {V['e2eL_b2']} and "
    f"{V['e2eL_b2_preempt']} seconds, a difference of {V['f2_e2eL_d']}, lower in {V['f2_e2eL_neg']} seeds and higher in "
    f"{V['f2_e2eL_pos']}. The tail gets heavier: pooled p95 of end-to-end {V['p95L_b2']} against {V['p95L_b2_preempt']} seconds.\n\n"
    f"The cost is small: {V['pre_b2_preempt']} preemptions and {V['swap_b2_preempt']} seconds of swapping per half hour.\n\n"
    f"This holds on the mixed workload. On the others it is different, from the paired file. With bursty long clients, preemption does "
    f"help the short clients: TTFT {V['bu_ttftS_b']} to {V['bu_ttftS_t']} seconds, lower in {V['bu_ttftS_n']} seeds, end-to-end "
    f"{V['bu_e2eS_d']} seconds shorter. It pays for that with the long clients' service: their GPU share goes from {V['bu_share_b']} to "
    f"{V['bu_share_t']}, lower in {V['bu_share_n']} seeds, they finish {V['bu_fin_t']} requests instead of {V['bu_fin_b']}, their "
    f"end-to-end is {V['bu_e2eL_d']} seconds longer ({V['bu_e2eL_n']}), and Jain on GPU time drops from {V['bu_jg_b']} to {V['bu_jg_t']}. "
    f"So there it is neither free nor share-neutral. With only long clients it is a pure loss in completion: first token "
    f"{V['ul_ttftL_b']} to {V['ul_ttftL_t']} seconds, but end-to-end {V['ul_e2eL_d']} seconds longer in {V['ul_e2eL_n']} seeds and "
    f"{V['ul_fin_d']} fewer requests finished.\n\n"
    "The first version of this talk claimed a first-token gain for the short clients as well. That came from the lockstep of "
    "identical lengths; with random lengths the short clients' gain on the main workload is gone."
))

s = fig_slide("Finding 2, Seen on One Seed: The Long Clients Trade Places", os.path.join(RES, "fig_timeline.png"), [
    ("Top, no preemption:", "the two long clients alternate, each request runs to its end, the short clients fill the gaps."),
    ("Bottom, with preemption:", "a long request near its end is swapped out so the other long client can start; it resumes minutes later (ticks)."),
], h=3.7, size=16, lead="Pages held over the first 10 minutes of seed 0: dark red and light red are the two long clients.")
notes(s, (
    "The mechanism on one seed, seed 0, the first ten minutes. Dark and light red are the pages held by the two long clients, green by "
    "the short clients, the dashed line is the pool. The black ticks on the lower panel are iterations that swapped a request out or "
    "back in.\n\n"
    "Top, without preemption, the two long clients alternate: one long request runs to completion, then the other, then the pool goes "
    "to the short clients until the long clients' counters are the smallest again.\n\n"
    "Bottom, with preemption. In this seed, the client the rule protects is the other long client. Its counter is far below the "
    "running long client's, its request does not fit, so the running long request, which is close to finishing, is swapped out, and "
    "the other long request is admitted. The swapped-out request comes back two to three minutes later, at the next tick, for its last "
    "few tokens. That is the 'first token earlier, then a pause' of the previous slide: one long client starts sooner, the other one "
    "waits longer for its last tokens, and the short clients see the same pool as before.\n\n"
    "Across all seeds not every preemption is of this kind; in some a short client is the one protected. But on this workload the net "
    "effect on the short clients is zero, as the paired numbers show."
))

s = fig_slide("Finding 2, Continued: The Rule Is Active Only in a Narrow Band of T", os.path.join(RES, "fig_T_sweep.png"), [
    (f"At T ≥ {V['T_never']} T_ref it never fires;", f"at T_ref it fires {V['pre_b2_preempt']} times per 30 min; below T_ref it evicts long requests right after their prefill."),
    ("Lower T: earlier first tokens, later completion.", f"At ¼ T_ref long TTFT {V['T_q_ttftL']} s and end-to-end {V['T_q_e2eL']} s, against {V['ttftL_b2']} and {V['e2eL_b2']} s without preemption."),
    ("Swap itself is cheap:", f"{V['bw1_swap']} s of copying per 30 minutes even at 1 GB/s. Recompute is not (finding 5)."),
], h=3.35, size=16)
notes(s, (
    f"T was only swept for the combined mode before; now it is swept for both preemptive modes, with swap and with recompute. This is "
    f"B.2 plus preemption. The x axis is T in units of T_ref, {V['T_ref']} GPU-seconds, the largest admission charge.\n\n"
    f"Left: how often the rule fires. From {V['T_never']} T_ref up, never, and the results are exactly those of B.2. At T_ref, "
    f"{V['pre_b2_preempt']} times in thirty minutes. At a quarter of T_ref, {V['T_q_pre']} times, and {V['T_q_early']} of those hit a long "
    f"request that had only its prefill token, because one admission charge already exceeds T.\n\n"
    f"Middle and right: the lower T, the earlier the long clients' first token and the later their last. At a quarter of T_ref their "
    f"TTFT is {V['T_q_ttftL']} seconds and their end-to-end {V['T_q_e2eL']}; below T_ref end-to-end is {V['T_low_e2e_lo']} to "
    f"{V['T_low_e2e_hi']} seconds against {V['e2eL_b2']} without preemption. So there is no setting of T at which preemption helps "
    f"completion on this workload; it only trades first tokens against completion.\n\n"
    f"With recompute, the red dashed line, low T is a collapse: the arrows are off the scale, and finding 5 is about that.\n\n"
    f"Swapping itself is cheap. The bandwidth sweep at 1 GB per second, the laptop's copy speed, adds up to {V['bw1_swap']} seconds of "
    f"copying per half hour, and long end-to-end is {V['bw1_e2eL']} seconds."
))

s = fig_slide("Finding 3: The Memory Term Is a Policy Knob", os.path.join(RES, "fig_beta.png"), [
    ("At the reference price, against B.2:", f"short TTFT {V['ttftS_b2']} → {V['ttftS_b2_mem']} s, long end-to-end {V['e2eL_b2']} → {V['e2eL_b2_mem']} s, long requests {V['finL_b2']} → {V['finL_b2_mem']} (each in {V['f3_ttftS_n']} seeds)."),
    ("Two definitions of fair pull apart:", f"Jain on memory-time {V['jm_b2']} → {V['jm_b2_mem']}, on GPU time {V['jg_b2']} → {V['jg_b2_mem']}. Monotone from 0 to 4×."),
    ("At the hardware-implied price (⅛×) the effect is smaller:", f"{V['b8_fin']} long requests, Jain on memory-time {V['b8_jm']}."),
], h=3.25, size=16, lead="Idea 1: charge β per page per second held, on top of GPU time. β swept as a multiple of the reference price.")
notes(s, (
    f"Finding three, idea one from the proposal, the memory term alone: B.2 against B.2 plus the memory charge.\n\n"
    f"At the reference price, beta {V['beta']}: the short clients' TTFT goes from {V['ttftS_b2']} to {V['ttftS_b2_mem']} seconds, lower in "
    f"{V['f3_ttftS_n']} seeds; the long clients' end-to-end from {V['e2eL_b2']} to {V['e2eL_b2_mem']}, {V['f3_e2eL_d']} seconds longer in "
    f"{V['f3_e2eL_n']} seeds; they finish {V['finL_b2_mem']} requests in half an hour instead of {V['finL_b2']}, fewer in "
    f"{V['f3_fin_n']} seeds. Their share of the GPU goes from {V['share_b2']} to {V['share_b2_mem']}.\n\n"
    f"Left panel: the two definitions of fair. Jain on memory-time, page-seconds, rises from {V['jm_b2']} to {V['jm_b2_mem']}; Jain on GPU "
    f"time falls from {V['jg_b2']} to {V['jg_b2_mem']}. At four times the price, {V['b4_jm']} and {V['b4_jg']}. Every step of the sweep moves "
    f"all three curves the same way. This is what the proposal predicted in its last sentence: which scheduler looks fair depends on what "
    f"you count as service.\n\n"
    f"Now the size. The reference price is about {V['beta_ratio']} times what holding memory costs by the decode fit. At one eighth of it, "
    f"the hardware-implied price, the long clients finish {V['b8_fin']} requests instead of {V['finL_b2']}, Jain on memory-time is "
    f"{V['b8_jm']}, and short TTFT is {V['b8_ttftS']} seconds. The direction is the same, the effect much smaller. Beta is a knob: how much "
    f"an operator wants to charge for holding the pool. The next slide gives the other two conditions."
))

s = fig_slide("Finding 3, Continued: Three Conditions", os.path.join(RES, "fig_lift.png"), [
    ("(a) The price:", f"the reference β is about {V['beta_ratio']}× what memory costs on the measured hardware; at that cost the trade is smaller."),
    ("(b) Memory pressure:", f"from 768 pages up, B.2 and B.2 + memory give the same results (control slide)."),
    ("(c) The lift rule:", f"under Algorithm 2's lift every mode gives the long clients {V['lift_lo']} to {V['lift_hi']}, and the memory term moves them only {V['lift_b2']} → {V['lift_b2_mem']}."),
], h=3.3, size=16)
notes(s, (
    "Finding three carries three conditions, and they belong in the same sentence as the result.\n\n"
    f"The price, from the last slide: our reference beta is about {V['beta_ratio']} times the hardware-implied one.\n\n"
    f"Memory pressure: the memory term only acts when the pool forces a choice. At 768 pages and above, B.2 and B.2 plus memory give the "
    f"same results; at 768 the long clients' share is {V['pool_768_share_b2']} and {V['pool_768_share_mem']}. That is the control slide.\n\n"
    f"The lift rule, this chart. VTC's Algorithm 2 lifts a client's counter whenever a request arrives and the client has nothing in the "
    f"waiting queue. A closed-loop client resubmits the instant its request finishes, so by the letter it is lifted at every "
    f"resubmission. Our simulator treats a client with a running request as backlogged and never lifts a closed-loop client; that is a "
    f"modelling decision, declared. The solid bars are our rule, the main grid: the long clients get {V['main_share_lo']} to "
    f"{V['main_share_hi']} of the GPU depending on the mode. The hatched bars are the letter of Algorithm 2: {V['lift_lo']} to "
    f"{V['lift_hi']} in every mode, and the memory term barely moves them, {V['lift_b2']} to {V['lift_b2_mem']}. So every share in this "
    f"talk depends on the lift rule, and the memory term's effect needs ours."
))

s = fig_slide("Finding 4: Memory Term Plus Preemption Parks Long Requests", os.path.join(RES, "fig_combined.png"), [
    (f"Long TTFT looks excellent, {V['ttftL_b2_mem']} → {V['ttftL_b2_mem_preempt']} s,", f"but end-to-end gets worse, {V['e2eL_b2_mem']} → {V['e2eL_b2_mem_preempt']} s (longer in {V['f4_e2eL_n']} seeds)."),
    ("First token, then swapped out:", f"largest gap {V['itlL_b2_mem_preempt']} s, {V['suspL_b2_mem_preempt']} s suspended per request; {V['early_b2_mem_preempt']} of {V['pre_b2_mem_preempt']} evictions per run hit a request with only its prefill token."),
    ("Protecting a request for its first 8 or 32 tokens does not fix it:", f"end-to-end {V['prot8_e2eL']} and {V['prot32_e2eL']} s."),
], h=3.25, size=16, lead="Configuration 5 against configuration 4: does preemption still help once memory is charged?")
notes(s, (
    f"Finding four: B.2 plus memory against both. On the first token the combined mode looks like the best configuration in the talk: "
    f"long TTFT {V['ttftL_b2_mem_preempt']} seconds against {V['ttftL_b2_mem']}, lower in {V['f4_ttftL_n']} seeds. On the last token it is "
    f"worse: end-to-end {V['e2eL_b2_mem_preempt']} against {V['e2eL_b2_mem']} seconds, {V['f4_e2eL_d']} seconds longer in "
    f"{V['f4_e2eL_n']} seeds, and the long clients finish {V['finL_b2_mem_preempt']} requests instead of {V['finL_b2_mem']}.\n\n"
    f"Why: a long request is admitted and charged its prefill plus the memory charge for the pages it holds during that prefill, a jump "
    f"well above T. The next iteration a short request does not fit, the gap exceeds T, and the long request is swapped out, often with "
    f"only its first token: {V['early_b2_mem_preempt']} of the {V['pre_b2_mem_preempt']} preemptions per run. It then sits on the CPU for "
    f"{V['suspL_b2_mem_preempt']} seconds on average; the mean largest gap between two of its tokens is {V['itlL_b2_mem_preempt']} seconds. "
    f"The short clients do not gain anything from it: their TTFT is {V['ttftS_b2_mem']} and {V['ttftS_b2_mem_preempt']} seconds.\n\n"
    f"The obvious fix, do not evict a request until it has produced some tokens, does not work: protecting the first 8 or 32 tokens gives "
    f"end-to-end {V['prot8_e2eL']} and {V['prot32_e2eL']} seconds, and the largest gap grows to {V['prot8_itl']} and {V['prot32_itl']}. The "
    f"request is simply evicted a few tokens later. The problem is the rule plus a counter that jumps by more than T at admission."
))

s = fig_slide("Finding 5: Recompute Thrashes Below the Admission Jump", os.path.join(RES, "fig_recompute.png"), [
    ("B.2 + preempt with recompute:", f"{V['rec_fin_lo']} to {V['rec_fin_hi']} long requests finish in 30 minutes at T ≤ ¾ T_ref, against {V['finL_b2']} without preemption."),
    ("B.2 + both with recompute:", f"{V['memrec_fin']} up to 2 T_ref, because there the admission jump includes the memory charge during the prefill."),
    ("Not because the victim pays:", f"charge the admitted client or nobody, and {V['chg_rec_adm']} and {V['chg_rec_none']} finish. With swap, {V['chg_swap_lo']} to {V['chg_swap_hi']} either way."),
], h=3.3, size=16)
notes(s, (
    f"Finding five. Two ways to preempt: swap the KV out to host memory, or drop it and recompute the prefill on readmission. Left: long "
    f"requests finished in thirty minutes against T, both preemptive modes, swap solid, recompute dashed.\n\n"
    f"With recompute, when T is below the admission jump, a long request is admitted, pays its prefill, its counter jumps past T, a "
    f"short client is blocked, the long request is dropped, and on readmission it pays the whole prefill again. B.2 plus preemption: "
    f"{V['rec_fin_lo']} to {V['rec_fin_hi']} long requests finish per run at T up to three quarters of T_ref; at T_ref itself, "
    f"{V['rec_fin_T1']} with a standard deviation of {V['rec_fin_T1_sd']}, some seeds collapse and some do not. The combined mode "
    f"collapses up to twice T_ref, {V['memrec_fin']} requests, because its admission jump also contains the memory charge for the pages "
    f"held during the prefill; at four times T_ref, {V['memrec_fin_T4']}.\n\n"
    f"Right: who pays for the preemption, the question from the proposal. With recompute, charging the victim, the admitted client or "
    f"nobody gives {V['chg_rec_pre']}, {V['chg_rec_adm']} and {V['chg_rec_none']} long requests: the collapse is the same, so 'the victim "
    f"pays' is not its cause. With swap the choice barely registers, {V['chg_swap_lo']} to {V['chg_swap_hi']}.\n\n"
    "The rule of thumb: with recompute, T must be above the largest single charge a counter can take at admission; with swap the "
    "threshold matters for latency, not for whether anything finishes."
))

s = fig_slide("Control: Without Memory Pressure, VTC Never Decides", os.path.join(RES, "fig_pool.png"), [
    ("From 1,296 pages", f"both long requests and the short ones fit, the swept modes agree, and the long clients take {V['pool_big_share']} of the GPU (Jain {V['pool_big_jg']})."),
    ("At 768 to 1,024 pages", f"short requests rarely wait for memory (TTFT {V['pool_mid_ttftS_lo']} to {V['pool_mid_ttftS_hi']} s) but the long ones still do; the memory term has no effect."),
], h=3.6, size=16, lead="Everything so far used a pool that holds one long request. What if the pool is bigger?")
notes(s, (
    f"The control. Sweep the pool from 560 to 1,536 pages for B.2, B.2 plus preemption and B.2 plus memory.\n\n"
    f"From 1,296 pages, two long requests and the short ones fit together. Nothing waits for memory, the counter rarely has to choose, "
    f"and the swept modes agree. Preemption still fires about {V['pool_big_pre']} times per run there, so 'agree' rather than 'identical'. "
    f"The batch itself decides who gets the GPU: the long clients take {V['pool_big_share']} of it, Jain {V['pool_big_jg']}, more than "
    f"half for two clients of eight.\n\n"
    f"Between 768 and 1,024 pages the short requests rarely wait for memory, their TTFT is {V['pool_mid_ttftS_lo']} to "
    f"{V['pool_mid_ttftS_hi']} seconds, but the two long requests still cannot run together, so the long clients' TTFT stays at "
    f"{V['pool_mid_ttftL_lo']} to {V['pool_mid_ttftL_hi']} seconds against {V['pool_big_ttftL']} at 1,296. The memory term changes nothing "
    f"there: it only acts when the pool forces a choice.\n\n"
    "So memory pressure is not only where VTC's bound gets loose, as Appendix C.3 says; it is also where VTC's counter actually operates. "
    "A work-conserving scheduler with a pool that fits everything is first come, first served."
))

# ═════════════════════════════ 4. CLOSE ═════════════════════════════
s = divider("4.  What We Learned", "Four sentences, which of them to believe, what changed on the way, and what comes next.")
notes(s, "Closing section, four slides. Leave five minutes for questions.")

s = text_slide("Summary", [
    ("1. Charge profiled GPU time, not tokens.", f"B.2 gives the two long clients {V['hw_b2_lo']} to {V['hw_b2_hi']} of the GPU under every hardware model tried; what tokens do depends on the hardware."),
    ("2. Preemption with swap does not make anyone finish sooner.", "On the main workload it moves long requests' first tokens earlier, adds a pause, and leaves short clients and shares unchanged."),
    ("3. The memory term is a policy knob.", "It moves service from long to short clients, monotone in β, under memory pressure and our lift rule; at the hardware-implied price the effect is small."),
    ("4. Do not combine it with preemption as written, and do not recompute below the admission jump.", "The first parks long requests; the second thrashes."),
], size=17, gap=12)
notes(s, (
    "Summary, four sentences. One: charge profiled GPU time; it gives each client its share under every hardware model we tried, "
    "while tokens err one way or the other depending on the hardware. Two: preemption with swap, as Appendix C.3 suggests, does not "
    "make anyone finish sooner on the main workload; it moves first tokens and adds pauses. Three: the memory term does what the proposal "
    "said, it is a knob that moves service from long clients to short ones, and it needs memory pressure and our lift rule, and its size "
    "depends on the price. Four: combined with preemption it parks long requests, and recompute with a low threshold thrashes.\n\n"
    "If I have to keep one, keep one: it is the only one that held under every variant. If I have to keep two, add three with its "
    "conditions."
))

s = table_slide("Which of These to Believe, and Why", ["Finding", "Rests on", "Confidence"], [
    ["1. GPU time gives each client its share", f"Fitted single-request costs; holds under all four hardware models ({V['hw_b2_lo']} to {V['hw_b2_hi']}).", "High for shares. Low for which way tokens err and for the latency effects: hardware-dependent."],
    ["2. Preemption moves first tokens, not completion", f"{NS} seeds, paired; mixed workload. With bursty long clients it helps short clients at the long clients' expense.", "High on the main workload. Active only near T_ref; the size of the TTFT gain depends on T."],
    ["3. The memory term is a knob", "Monotone β sweep; reference β is a price, about 8× the hardware cost.", "High for direction under memory pressure and our lift rule. Low for size; gone under Algorithm 2's lift."],
    ["4. Combined mode parks long requests", f"Longer end-to-end in {V['f4_e2eL_n']} seeds; protecting 8 or 32 tokens does not help.", "High, for the rule as written."],
    ["5. Recompute thrashes below the admission jump", "Prefill charged at admission; same collapse whoever pays.", "High."],
    ["Control and lift rule", "Pool sweep; both lift rules run.", "High. The lift rule is a modelling decision; every share depends on it."],
], [3.1, 4.9, 3.9], size=13)
notes(s, (
    "This slide is the answer to the question I would ask: which of these are real? What each finding rests on, and how much I trust it.\n\n"
    f"One: high confidence that a profiled GPU-time counter gives each client its share; it does under all four hardware models. Low "
    f"confidence in anything about which way tokens err or who waits less, because those flip between hardware models.\n\n"
    f"Two: high on the main workload, from {NS} seeds and paired differences: the short clients are unchanged, completion time is "
    f"unchanged, first tokens move. It is workload-dependent: with bursty long clients preemption does help the short clients, "
    f"{V['bu_ttftS_b']} to {V['bu_ttftS_t']} seconds, but by taking service from the long clients, share {V['bu_share_b']} to "
    f"{V['bu_share_t']}; with only long clients it only costs completion time. And the rule is active only in a narrow band of T.\n\n"
    "Three: high for the direction, under two conditions, memory pressure and our lift rule. Low for the size, because beta is a price "
    "we chose, about eight times the hardware cost, and the effect at the hardware price is much smaller. Under the letter of Algorithm 2 "
    "it mostly disappears.\n\n"
    "Four and five: high, for the rule as written; they follow from charging the prefill at admission.\n\n"
    "The control and the lift rule: high, and the lift rule is the decision every share in this talk depends on."
))

s = text_slide("What Changed Since November 26", [
    ("November 26:", "first measurements on the M1 Max and first simulated results."),
    ("November 27:", "a bookkeeping bug fixed. Closed-loop clients were resubmitted one iteration late and lifted as if idle, which hid the memory term."),
    ("November 28, audit:", "the simulator was found correct; three claims in the talk were not (a first-token stamp, a 'why' slide, a latency claim read from first tokens only)."),
    ("November 28, second review and redesign:", f"identical lengths had put the short requests in lockstep and T on a knife edge, and β had been called measured. Now: random lengths, {NS} seeds, paired comparisons, T swept for both modes, a control measurement, both lift rules, a hardware sweep."),
    ("What it changed here:", "finding 2 became mostly negative, finding 1 became a statement about shares, and finding 3 gained its conditions."),
], size=16, gap=10)
notes(s, (
    "One slide on how we got here, because the numbers in this talk are not the ones in the first draft, and anyone who saw that draft "
    "deserves to know why.\n\n"
    "November 26: the first measurements and the first results. November 27: a bookkeeping bug. Closed-loop clients were resubmitted at "
    "the start of the next iteration, so clients that finished together all looked idle for an instant and VTC's lift raised them to "
    "the busiest counter. That hid the memory term. Fixed, with a sanity check.\n\n"
    "November 28, an audit of the code, the data and the paper found the simulator correct and three statements of the talk wrong: how "
    "the first token was stamped in one configuration, a 'why' slide that blamed queue order when pool space is what binds, and a "
    "latency claim that only held for the first token.\n\n"
    "Then two more reviews the same day found deeper problems in the experiment design. Identical request lengths had put the twelve "
    "short requests in lockstep, so results depended on phase accidents; the threshold T sat exactly on one admission charge; beta had "
    "been presented as measured; the lift rule's consequences were not in the results; and the hardware model's assumptions were not "
    "tested. The redesign: random lengths with seeded generators, twenty seeds, paired comparisons, the first token at the end of the "
    "prefill, T swept for both preemptive modes, a control measurement on a second machine, both lift rules, and a hardware sweep.\n\n"
    "What it changed in this talk: finding 2 used to claim that preemption shortens waiting on both sides; it does not. Finding 1 used to be "
    "about who is over-served by tokens; now it is about shares. Finding 3 kept its direction and gained three conditions."
))

card = (
    f"Numbers card (all from results/, mixed workload, mean over {NS} seeds; order flat, B.2, B.2 + preempt, B.2 + memory, B.2 + both): "
    f"short TTFT {', '.join(V[f'ttftS_{m}'] for m in MODES)} s; "
    f"long TTFT {', '.join(V[f'ttftL_{m}'] for m in MODES)} s; "
    f"long end-to-end {', '.join(V[f'e2eL_{m}'] for m in MODES)} s, pooled p95 {', '.join(V[f'p95L_{m}'] for m in MODES)} s; "
    f"long largest gap between tokens {', '.join(V[f'itlL_{m}'] for m in MODES)} s; "
    f"long requests finished in 30 minutes {', '.join(V[f'finL_{m}'] for m in MODES)}; "
    f"long GPU share {', '.join(V[f'share_{m}'] for m in MODES)}; "
    f"Jain on GPU time {', '.join(V[f'jg_{m}'] for m in MODES)}; Jain on memory-time {', '.join(V[f'jm_{m}'] for m in MODES)}; "
    f"preemptions per run {V['pre_b2_preempt']} and {V['pre_b2_mem_preempt']}. "
    f"Costs: prefill {V['pf_b']} ms per prompt token, T_ref {V['T_ref']} GPU-s; decode {V['dc_d']} ms + {V['dc_e']} ms per 1K held; "
    f"{V['kv_kb']} KB per token; pool 640 pages. Control run: {V['m4_alone']}, {V['m4_short']}, {V['m4_long']} ms per decode interval "
    f"alone, next to a short, next to a long neighbour. β reference {V['beta']}, hardware-implied {V['beta_fit']}. "
    f"Under Algorithm 2's lift the long clients get {V['lift_lo']} to {V['lift_hi']}; at 1,296 pages {V['pool_big_share']}."
)

s = text_slide("Limits, and What Comes Next", [
    ("Simulated scheduler, single-request costs.", f"No batch calibration (the control run says two sequences cost {V['m4_two_vs_one']}× one; the main model assumes about 1×). Prefill iterations stall everyone; real servers interleave or chunk them. Swap time computed."),
    ("Modelling choices that change results:", "the closed-loop lift rule (all shares); the batching model and prefill speed (finding 1's latencies); one pool size as the main point; closed-loop clients at fixed concurrency."),
    ("β is a price, not a measurement.", "The hardware-implied value is about ⅛ of the reference."),
    "",
    ("Next:", "a batch-calibrated cost model; chunked prefill; a preemption rule that does not evict right after admission; the report (December 15)."),
], size=16, gap=11)
notes(s, (
    f"Limits first, before anyone else lists them. The scheduler is simulated. The costs are single-request measurements: nothing "
    f"calibrates how cost grows with the batch, and the one control run says two sequences cost {V['m4_two_vs_one']} times one, where the "
    f"main model assumes about one. A prefill iteration stalls every running decode for its whole length; real servers interleave or "
    f"chunk prefill, and the control run saw gaps of about {V['m4_gap_s']} seconds rather than full stalls. The swap time is computed from "
    f"bytes and bandwidth, not measured.\n\n"
    "Modelling choices that change results, each run both ways where we could: the lift rule, which decides every share; the batching "
    "model and the prefill speed, which decide finding 1's latencies; one pool size as the main operating point, with a sweep; "
    "closed-loop clients with fixed concurrency. Beta is a reference price, about eight times the hardware cost.\n\n"
    "Next: a cost model calibrated on batches; chunked prefill in the simulator; a preemption rule that does not evict a request right "
    "after admission, together with a counter that does not jump past T at admission; and the report on December 15.\n\n"
    "Then questions. " + card
))

prs.save(OUT)
print(f"Saved {N[0]} slides to {OUT}")
os.makedirs(os.path.join(HERE, "render"), exist_ok=True)
with open(os.path.join(HERE, "render", "notes.json"), "w") as f:
    json.dump(NOTES, f, indent=1)
with open(os.path.join(HERE, "notes.md"), "w") as f:
    f.write("# Project talk, speaker notes\n\nOne section per slide. Read the slide, then read this. "
            "The last paragraph of the last section is the numbers card. Every number is generated from results/ by "
            "slides/build_talk.py.\n\n")
    for n in sorted(TITLES):
        f.write(f"## Slide {n}: {TITLES[n]}\n\n{NOTES.get(n, '(no note)')}\n\n")
print(f"Speaker notes for {len(NOTES)} slide(s) -> render/notes.json and notes.md")
