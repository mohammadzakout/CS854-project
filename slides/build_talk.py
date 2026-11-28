#!/usr/bin/env python3
"""Project talk deck, same style as the meeting brief: one picture per slide, two or three short bullets,
speaker notes written as a backup to read when the slide is forgotten.

Outputs: slides/project-talk.pptx, slides/render/notes.json (for make_keynote.py), slides/notes.md (study notes).
"""

from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE
from PIL import Image
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
BRIEF = "/Users/macbookpro/master/CS854/proposal-talk/talk-src/figures/big"   # diagrams reused from the meeting brief
RES = os.path.join(HERE, "..", "figures")                                      # result figures from sim/plot.py
DIAG = os.path.join(HERE, "figures")                                           # slides/diagrams.py
OUT = os.path.join(HERE, "project-talk.pptx")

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
_text(s, "Costs measured with Ollama on a laptop. Scheduler run in a 300-line simulator, 30-minute runs.", 1, 4.25, 11.3, 0.4, 16, BLUE, align=PP_ALIGN.CENTER)
_text(s, "Mohammad Zakout  ·  Xiyao Wang  ·  CS 854, University of Waterloo  ·  December 8, 2026", 1, 5.4, 11.3, 0.4, 14, GOLD, align=PP_ALIGN.CENTER)
notes(s, (
    "Title. One sentence of context: this is the project from the proposal on November 3, the one that asked what a fair scheduler "
    "should charge for KV memory, and when preempting a running request is worth it.\n\n"
    "What changed since the proposal: we did not get the ECE GPUs in time, so every number in this talk comes from Ollama on my laptop "
    "with Llama 3.1 8B, and the scheduler runs in a simulator we wrote. I will say exactly what is measured and what is simulated, "
    "and there is a slide at the end on which results I trust and how much.\n\n"
    "The one-line result: preemption with swap cuts everyone's waiting without changing anyone's share, and it is nearly free; "
    "the memory charge we proposed works as predicted and turns out to be a policy knob, not a fairness fix."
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
    "to the current minimum when it comes back, so it cannot cash in the time it was away.\n\n"
    "Two things to remember for later. The weights, 1 and 2: we measured what the real costs are and they are not 1 and 2. "
    "And Appendix B.2: the paper itself says the counter can charge a profiled cost function instead of flat tokens. Our B.2 "
    "configuration is exactly that, fitted on our machine."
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
    "time, and the preemption rule with a measured cost."
))

s = fig_slide("Two Ideas, Five Configurations", os.path.join(BRIEF, "configs.png"), [
    ("Idea 1, the memory term:", "charge β × pages held × seconds held, every iteration, on top of the GPU-time cost."),
    ("Idea 2, preemption:", "when the gap exceeds T and a big request blocks a small one, swap it out (or drop and recompute)."),
    ("Every result slide has these five, in these colours,", "grey, blue, green, gold, red. Compare 2 vs 3, 2 vs 4, 4 vs 5."),
], h=3.6)
notes(s, (
    "The experiment design is the one from the proposal and it did not change. Five configurations so that each effect is isolated. "
    "One: flat tokens, the paper as published. Two: the B.2 profiled cost, which on our machine is GPU seconds. Three: B.2 plus preemption. "
    "Four: B.2 plus the memory term. Five: both.\n\n"
    "Compare two against three to see what preemption alone does. Two against four for the memory term alone. Four against five for "
    "whether preemption still helps once memory is charged. The colours on this slide are the colours on every result slide: grey, blue, "
    "green, gold, red, always in this order."
))

# ═════════════════════════════ 2. SETUP ═════════════════════════════
s = divider("2.  Setup", "Where the numbers come from: the machine, two measurements, the simulator, the workload, the pool, the knobs.")
notes(s, (
    "Section 2, how we did it, in seven short slides. The honest framing up front: costs are measured on a real model; the scheduler, "
    "the pool, the counters, and the preemption are simulated. If anyone wants to challenge a result, this is the section to challenge."
))

s = fig_slide("Measurement 1: What a Prompt Token and an Output Token Cost", os.path.join(RES, "fig_cost.png"), [
    ("No clients here: one request, alone on the GPU, 21 times.", "Each dot is one call: send a prompt of N tokens, ask for 64 output tokens, read the two timings Ollama reports."),
    ("Left:", "how long until the first output token, against N. 2.5 ms per prompt token; an 8K prompt takes 21 s."),
    ("Right:", "how long each of the 64 output tokens took, against the same N, because the prompt sits in the KV cache meanwhile. 20.7 ms + 0.63 ms per 1K held."),
], h=3.4, size=16)
notes(s, (
    "Measurement one. Ollama reports, for every call, how many prompt tokens it processed and how long, and how many output tokens and "
    "how long. Twenty-one calls, prompt lengths from 128 to 8K, three repeats each, and the prompt is fresh random words every time "
    "because Ollama caches the KV of the previous prompt and a repeated prefix would make prefill look free.\n\n"
    "Left: prefill, the one-time cost of reading the prompt. 2.5 milliseconds per token, essentially a straight line; the quadratic "
    "attention term is invisible below 8K. An 8K prompt takes 21 seconds on this laptop. Remember 21 seconds, it is the unit for "
    "everything later.\n\n"
    "Right: decode, the cost of each output token. 20.7 milliseconds per step with an empty cache, plus 0.63 milliseconds for every "
    "thousand tokens held in the KV cache. That slope is the physical meaning of memory held over time: every page you hold makes every "
    "step slower, for you and for everyone sharing the step.\n\n"
    "The trap to avoid when someone asks about weights: alone, an output token looks eight times dearer than a prompt token. But in a "
    "batch the 20.7 milliseconds is one step for everyone. With six requests running, each one's output token costs about 3.5 ms plus "
    "its own KV read. So the expensive thing is the prompt. In the simulator a short request costs the GPU 0.7 seconds and a long one 28, "
    "a ratio of 40. Flat tokens price the same pair at 384 against 8,704, a ratio of 23.\n\n"
    "Memory: 128 KB per token for this model, 2 MB per 16-token page, 1 GB for an 8K request. Computed from the model's layer count "
    "and head sizes, not guessed."
))

s = fig_slide("Measurement 2: What a Short Request Pays for a Long Neighbour", os.path.join(RES, "fig_interference.png"), [
    ("Ollama restarted with 4 parallel slots,", "so it batches requests like a server. Ten short requests alone, then the same ten while an 8K request runs."),
    ("Alone 0.9 s, next to the long one 15 s.", "Decode 25 to 75 ms per token, and up to 1.2 s per token for the four requests that landed behind the long prefill."),
    ("β comes from this:", "0.0039 GPU-seconds per page-second, 8× what the decode slope alone predicted."),
], h=3.5, size=16)
notes(s, (
    "Measurement two, the one the proposal called memory pressure. Ollama restarted with four parallel slots, so it batches requests "
    "the way a server does. Run A: a short client, 256 in, 64 out, ten requests back to back, alone. Run B: the same ten requests while "
    "a long client keeps an 8K request running the whole time.\n\n"
    "Alone, a short request takes 0.9 seconds and decodes at 25 milliseconds per token. Next to the long one it takes 15 seconds. "
    "Two things are happening. Steady state: decode goes from 25 to 75 milliseconds per token, because the GPU now serves two sequences "
    "per step. And the stall: four of the ten requests landed while the long request was prefilling, and their decode averaged about a "
    "second per token, because a prefill iteration does not advance anyone else's decode. That stall is the latency mechanism from "
    "Direction 2 in the paper talk, measured on this laptop.\n\n"
    "If asked about the spread: alone, the ten requests are tight, 0.7 to 1.2 seconds. Next to the long one they range from 1.6 to 26 "
    "seconds, and that is not noise, it is where in the long request's cycle each one landed: during its 8 seconds of decode you get in "
    "at once and see 50 to 78 milliseconds per token; during its 20 seconds of prefill you wait or stall. Only the steady-state part, "
    "the median, goes into beta, and the six steady-state values put beta within a factor of two, which is why we sweep it.\n\n"
    "Beta comes from the steady-state part, the medians, not the mean. Slowdown 2.0, divided by the 520 pages the long request holds, "
    "is 0.0039 GPU-seconds per page-second, eight times what the decode slope alone predicted.\n\n"
    "One honest note for the limits slide: the simulator assumes the fixed 20.7 ms is shared across the batch, which is how a server GPU "
    "behaves. This measurement says that on the laptop two sequences cost three times one, so the laptop batches worse than the "
    "simulator assumes. The simulator is modelling a server, calibrated on a laptop."
))

s = fig_slide("The Simulator, Seen From Its Own Log", os.path.join(RES, "fig_gantt.png"), [
    ("Every bar is one request:", "hatched while its prompt is prefilled, solid while it decodes. Below, two counters, in GPU seconds."),
    ("Never runs the model.", "Each iteration lasts what Measurement 1 says. 300 lines of Python, numpy only."),
], h=4.0, lead="This is the first 45 seconds of the main workload under the B.2 counter, drawn from the simulator's log.")
notes(s, (
    "This is what the simulator does, drawn from its own log rather than described. First 45 seconds of the main workload, B.2 counter.\n\n"
    "Top: every request is a bar. Hatched while its prompt is being prefilled, solid while it decodes. At time zero the six short clients "
    "each get one request in; they prefill together for three seconds and decode for one. At time four the first long request is admitted "
    "and prefills for 21 seconds; nothing else runs, because the second long client now has the smallest counter, its request does not "
    "fit, and VTC's admission stops there. At 32 the long request finishes and the second long request plus five shorts are admitted "
    "together, and they all show as prefilling for the whole 24-second iteration.\n\n"
    "Bottom: two counters in GPU seconds. The long client's jumps by 21 the moment its request is admitted, because the prefill is "
    "charged at admission, then grows slowly during decode. The short client's barely moves. That jump of 21 is what the preemption "
    "threshold T is measured against later.\n\n"
    "Facts to have ready: about 300 lines of Python, numpy only, four classes: Request, Client, GPU, Sim. It never runs the model. "
    "Each iteration lasts what Measurement 1 says, and a prefill iteration does not advance running decodes, as in vLLM without chunked "
    "prefill. Six sanity checks run before every experiment: eight identical clients get identical service in all five modes; a client "
    "alone has a counter equal to its own service; a request bigger than the pool is never admitted; a bursty client comes back lifted; "
    "T set to infinity reproduces the non-preempt modes to the last digit; a small T actually fires."
))

s = fig_slide("One Iteration of the Scheduler", os.path.join(DIAG, "iteration.png"), [
    ("Smallest counter first, head-of-line request, while it fits.", "If the smallest-counter client's request does not fit, nobody else enters either. That is VTC's Algorithm 1."),
    ("The charge is the only thing the five configurations change:", "tokens, GPU time, or GPU time plus the memory term."),
], h=3.9)
notes(s, (
    "One iteration, in three steps. One: look at the counters and take the client with the smallest one; a client coming back from idle "
    "is lifted to the current minimum first. Two: does its head-of-line request fit in the free pages? Yes: admit it and prefill. No: "
    "stop, nobody enters this iteration, which is what VTC's Algorithm 1 does and is the head-of-line blocking you saw on the previous "
    "slide. In the preempt modes there is one more question: if the counter gap is above T and the blocking request is a long one, "
    "swap it out first. Three: charge the counter. The prefill at admission, then every decode step: the request's share of the step in "
    "GPU time, plus beta times pages times seconds if the memory term is on. The paper charges tokens instead, 1 and 2.\n\n"
    "Then the batch runs one step, finished requests leave and free their pages, and the simulator logs how much service every client "
    "has had under all three definitions: tokens, GPU seconds, page-seconds."
))

s = fig_slide("The Workload: Two Request Shapes, Drawn to Scale", os.path.join(DIAG, "workload.png"), [
    ("A long request is 32× a short one in prompt tokens", "and 40× in measured GPU time. Flat tokens price it at 23×."),
    ("Closed loop,", "the way serving benchmarks drive load: everyone is backlogged for all 30 minutes."),
], h=3.9)
notes(s, (
    "The main workload, called mixed. Two request shapes drawn to scale. A long request: 8,192 prompt tokens, 256 output tokens, "
    "528 KV pages, 21 seconds of prefill. A short request: 256 prompt, 64 output, 20 pages, 0.6 seconds of prefill. Six short clients, "
    "each keeping two requests in flight; two long clients, one in flight each. Closed loop: the next request is sent the moment one "
    "finishes, so every client is always waiting for something, which is the paper's overloaded setting. Runs are 30 simulated minutes.\n\n"
    "The ratio to say: a long request is 32 times a short one in prompt tokens, 40 times in measured GPU time, and flat tokens price it "
    "at 23 times. That gap between 23 and 40 is finding one.\n\n"
    "Three other workloads exist and are in the repo: uniform short, uniform long, and bursty mixed where the long clients are on for "
    "40 seconds out of every 100. Uniform short is the sanity case where all five configurations must tie, and they do. Bursty gives the "
    "same ranking as mixed, so I only show mixed."
))

s = fig_slide("The Pool: Room for One Long Request, Not Two", os.path.join(DIAG, "pool.png"), [
    ("640 pages = 10K tokens = 1.25 GB.", "One long request plus five short ones fill it. The second long request and one short client wait."),
    ("This is deliberate.", "With a pool that holds both long requests nothing is scarce and all five configurations tie. Shown on the last result slide."),
], h=3.8)
notes(s, (
    "The pool, to scale. 640 pages of 16 tokens, 10K tokens, 1.25 GB of KV for this model. One long request takes 528 of them. "
    "So one long plus five shorts fill the pool, the second long request waits, and the sixth short client's requests wait.\n\n"
    "This is deliberate. With a pool that holds both long requests at once there is no memory pressure and all five configurations "
    "produce the same schedule. We checked that; it is the last result slide. Everything in between is about the regime where a long "
    "request does not fit next to the rest, which is the regime Appendix C.3 is about."
))

s = table_slide("The Knobs, and Where Each Value Came From", ["Knob", "Value", "Where from"], [
    ["Pool", "640 pages = 10K tokens = 1.25 GB", "Chosen: one long request fits, two do not. Swept 560 to 1,536 pages."],
    ["Page", "16 tokens = 2 MB on llama3.1:8b", "vLLM's page size; bytes from the model's layer and head counts."],
    ["Run length", "1,800 simulated seconds (30 min)", "Long enough for each long client to get 10 or more requests."],
    ["β, memory price", "0.0039 GPU-s per page-second", "Measurement 2 (medians). Swept 0 to 4×."],
    ["T, gap threshold", "21.2 GPU-s = one long prefill", "The largest single jump a counter can take. Swept ¼ to 8×."],
    ["M, victim size", "64 pages = 10% of the pool", "Only requests above M can be preempted. Shorts (20) never are."],
    ["Swap cost", "44 ms per long request", "1.06 GB at 25 GB/s (PCIe). Laptop copy is 1 GB/s: about 1 s. Not measured."],
    ["Recompute cost", "21 s per long request", "A full prefill again, from Measurement 1."],
    ["Who pays for a preemption", "the preempted client", "Also tried: the admitted client, nobody. Barely matters with swap."],
    ["Token weights (flat mode)", "1 per prompt token, 2 per output", "The paper's defaults."],
], [3.0, 3.6, 5.3])
notes(s, (
    "Every knob on one slide, with where the value came from, so that nobody has to ask. Read down the third column: three values are "
    "measured, Measurement 1 and 2; three are chosen and swept, the pool, T, and M; one is computed and not measured, the swap cost; "
    "and the token weights are the paper's.\n\n"
    "The one to defend: the swap cost. 1.06 GB at PCIe speed is 44 milliseconds. On the laptop a plain memory copy ran at 1 GB/s, so a "
    "real swap here would take a second. Either way it is far below the 21-second recompute, and finding four shows that only the "
    "recompute case breaks."
))

s = fig_slide("How to Read the Result Slides", os.path.join(RES, "fig_legend.png"), [
    ("One metric per slide, five bars, always these five colours in this order.", "The bullet under the chart says which two bars to compare."),
    ("TTFT:", "time to first token, what a user waits before anything appears. Mean over the client's requests; a request still waiting at the end counts as waiting until the end."),
    ("Jain's index:", "1.0 means every client got the same GPU time; 0.5 means a few clients got nearly all of it."),
    ("Throughput:", "tokens processed per second, prompt and output, over all clients."),
], h=1.1, size=17)
notes(s, (
    "Before the results, how to read them. One metric per slide, five bars, always the same five configurations in the same five "
    "colours: grey is the paper as published, blue is B.2 GPU time, green adds preemption, gold adds the memory term, red has both. "
    "The bullet under each chart says which two bars to compare.\n\n"
    "Three metrics. TTFT, time to first token: what a user waits before anything appears, averaged over a client's requests, and a request still waiting when the run ends counts as having waited until the end, so starvation cannot hide. "
    "Jain's index of the GPU time each client received: 1.0 means perfectly equal, 0.5 means a few clients got nearly everything. "
    "Throughput: tokens per second over everyone. We also record the paper's own metric, the largest service gap between two busy "
    "clients, under all three service definitions; those numbers are in the repo and in the report, and they tell the same story."
))

# ═════════════════════════════ 3. RESULTS ═════════════════════════════
s = divider("3.  Results", "Four findings and one control, from 30-minute runs. Idea 1 behaves as the proposal predicted; idea 2 does something we did not predict.")
notes(s, (
    "Section 3. Four findings and one control. Every number from here on is a 30-minute simulated run, long enough for each long "
    "client to get ten or more requests. Finding two is the one worth remembering. Finding three is the proposal's own prediction, "
    "and it came true."
))

s = fig_slide("Finding 1: Tokens Give the Long Clients More Than Their Share", os.path.join(RES, "fig_f1_ttft_short.png"), [
    ("Compare grey and blue:", "short clients' TTFT 10.6 s to 8.8 s when the counter charges measured GPU time instead of tokens."),
    ("Why:", "flat tokens price a long request at 23 short ones; its GPU cost is 40. Two long clients out of eight got 38% of the GPU under tokens, 26% under B.2."),
], h=3.7, lead="First the paper as published against its own Appendix B.2 idea, with measured costs.")
notes(s, (
    "Finding one, the warm-up result. Grey is the paper as published, flat tokens. Blue is B.2, the counter charges fitted GPU seconds. "
    "Short clients' mean time to first token drops from 10.6 seconds to 8.8.\n\n"
    "The reason is the ratio from the workload slide. In measured GPU time a long request costs 40 short ones; flat tokens say 23. "
    "So under flat tokens the long client's counter grows too slowly and it is admitted too often. The two long clients, a quarter of "
    "the clients, received 38 percent of the GPU under tokens and 26 percent under B.2, which is their fair share. Jain's index on GPU "
    "time goes from 0.91 to 1.00. The long clients' own TTFT goes up, 119 to 151 seconds, because they now wait for their turn like "
    "everyone else. The paper's own Appendix B.2 fixes this, and nobody had measured by how much on real hardware."
))

s = fig_slide("Finding 1, Continued: Throughput Goes Up Too", os.path.join(RES, "fig_f1_throughput.png"), [
    ("Compare grey and blue:", "440 to 466 tokens per second. Fewer 21-second prefill iterations during which nothing else moves."),
], h=3.7)
notes(s, (
    "Same comparison, throughput. 440 to 466 tokens per second, up 6 percent, because there are fewer 21-second prefill iterations "
    "during which nothing else moves. Six long requests fewer in thirty minutes, 26 against 20. Nothing else on this chart yet; the "
    "green, gold and red bars are the next findings."
))

s = fig_slide("Finding 2: Preemption Changes When, Not How Much", os.path.join(RES, "fig_f2_ttft_long.png"), [
    ("Compare blue and green:", "the long clients' TTFT falls from 151 s to 73 s, and the short clients' from 8.8 s to 6.4 s (two slides back)."),
    ("Cost:", "13 preemptions in 30 minutes, 1.1 s of swapping in total. Throughput 466 to 463. Long requests finished 20 to 19."),
], h=3.7, lead="Now add the Appendix C.3 rule: when the gap is above T and a long request blocks a smaller client, swap it out.")
notes(s, (
    "Finding two, the one to remember. Green is B.2 plus the C.3 preemption rule with swap. Look at what did not change first: "
    "Jain's index on GPU time stays at 1.00, the long clients still get 26 percent of the GPU, they finish 19 requests instead of 20, "
    "and throughput is 463 against 466. Preemption did not move the shares at all.\n\n"
    "What changed is waiting. The long clients' mean time to first token falls from 151 seconds to 73. The short clients' from 8.8 to "
    "6.4. Both sides wait less, for the same amount of service. That is the distinction from the paper talk: VTC bounds how much each "
    "client gets, not when it gets it. Preemption fixes the when.\n\n"
    "The cost: thirteen preemptions in thirty minutes, 1.1 seconds of swapping in total. At the laptop's copy speed it would be "
    "about 30 seconds, under two percent. Still cheap."
))

s = fig_slide("Finding 2, Continued: The Shares Did Not Move", os.path.join(RES, "fig_f2_jain_gpu.png"), [
    ("Compare blue and green:", "Jain's index on GPU time 1.00 and 1.00. Long requests finished 20 and 19. Throughput 466 and 463."),
    ("So preemption is not a transfer from long clients to short ones.", "It is the same service, delivered with less waiting on both sides."),
], h=3.7)
notes(s, (
    "The same comparison on the share. Jain's index on GPU time is 1.00 with and without preemption: with the B.2 counter, VTC already "
    "gives each of the eight clients an equal share of GPU time over thirty minutes. Preemption does not take anything from the long "
    "clients, they finish 19 requests instead of 20 and that is within one request of noise. It only changes the order in which the "
    "same work is done. If someone asks why preemption is fair: because it does not change who gets how much."
))

s = fig_slide("Why: Without Preemption, Long Requests Come in Pairs", os.path.join(RES, "fig_timeline.png"), [
    ("Top, no preemption:", "the two long clients reach the smallest counter together, so two 30-second long episodes run back to back while the short clients wait."),
    ("Bottom, with preemption:", "a long request that blocks a smaller client is swapped out, the shorts run, and it comes back. Same total red, spread out."),
], h=4.2)
notes(s, (
    "The mechanism over ten minutes. Red is pages held by the long clients, green by the short clients, dashed line is the pool.\n\n"
    "Top, B.2 without preemption. The two long clients have the same counter, so they reach the minimum together and their requests "
    "run back to back: two long episodes of about thirty seconds each, every 150 seconds or so. During each pair the short clients "
    "are stuck: the second long client has the smallest counter, its request does not fit, and VTC's admission stops at the first "
    "request that does not fit. Between the pairs the shorts have the pool to themselves.\n\n"
    "Bottom, with preemption. When a short client is blocked and the gap is above T, the running long request is swapped out, the "
    "shorts run, and the long request comes back later with its KV restored in 44 milliseconds. The same amount of red, spread more "
    "evenly, which is why both sides wait less.\n\n"
    "If asked: yes, skipping the blocked request and admitting shorts anyway would help the shorts too. That is a different scheduler, "
    "not VTC; we kept VTC's rule so the comparison is to the paper. It is the first follow-up on the last slide."
))

s = fig_slide("Finding 3: The Memory Term Works, and It Is a Policy Knob", os.path.join(RES, "fig_beta_jain.png"), [
    ("As β grows,", "fairness in memory-time rises from 0.67 to 0.98 and fairness in GPU time falls from 1.00 to 0.91. The long clients go from 20 requests to 8."),
    ("Measured β makes a long request's memory cost the others about twice its own compute,", "so charging it roughly triples its price."),
], h=3.6, size=16, lead="Idea 1 from the proposal: charge β per page per second held, with β measured on this laptop.")
notes(s, (
    "Finding three, idea one from the proposal, the memory term alone. Blue is Jain's index on GPU time received, gold is Jain's "
    "index on memory-time, page-seconds. At beta zero this is plain B.2: GPU time equal, memory-time very unequal, because a long "
    "request holds 528 pages for thirty seconds and a short one 20 pages for two.\n\n"
    "As beta grows, the gold line rises and the blue line falls. At the measured beta, memory-time fairness is 0.93 and GPU-time "
    "fairness 0.94; the long clients finish 11 requests in thirty minutes instead of 20, and their share of the GPU drops from 26 to "
    "15 percent. Short clients' TTFT falls from 8.8 to 7.2 seconds; the long clients' rises from 151 to 266.\n\n"
    "This is what the proposal predicted in its last sentence: charging for memory makes the token gap worse and the memory gap "
    "better, and which scheduler looks fair depends on what you count as service. The measured beta makes a long request's memory "
    "cost the other clients about 60 GPU-seconds, twice its own 28 seconds of compute, so the charge roughly triples a long request's "
    "price. Beta is a policy knob: how much a client should pay for holding the pool. We measured one value of it; an operator would "
    "choose another."
))

s = fig_slide("Finding 3, Continued: What the Long Clients Give Up", os.path.join(RES, "fig_f3_finished_long.png"), [
    ("Compare blue and gold:", "long requests finished in 30 minutes, 20 to 11. Their mean wait for a first token, 151 s to 266 s."),
    ("With preemption as well (red):", "8 long requests, short TTFT 5.6 s, long TTFT 71 s. The most short-friendly setting, and the harshest on the long clients."),
], h=3.6, size=16)
notes(s, (
    "The price, on this chart. Blue, B.2: the long clients finish 20 requests in thirty minutes. Gold, with the memory term: 11. "
    "Their mean wait for a first token goes from 151 to 266 seconds, and that figure counts a request still waiting at the end of the "
    "run as having waited until the end, so it is not hiding anything.\n\n"
    "Red, memory term plus preemption: 8 long requests, short clients' TTFT 5.6 seconds, long clients' TTFT 71 seconds. The most "
    "short-friendly configuration of the five, and the harshest on the long clients. Whether that is what an operator wants is a "
    "policy question; the simulator just makes the trade visible."
))

s = fig_slide("Finding 4: Swap, Not Recompute, With T Above One Prefill", os.path.join(RES, "fig_T_throughput.png"), [
    ("Green, swap:", "fires at every T up to 4 prefills; throughput stays within 2% of no preemption; at T = ¼ it fires 70 times and costs 6 s of 1,800."),
    ("Red, recompute:", "at T ≤ 2 prefills the long request is dropped right after each 21 s prefill and never finishes: zero long requests, 297 s of GPU wasted."),
], h=3.7, lead="Two ways to preempt: swap the KV out (44 ms) or drop it and recompute (21 s). Sweep the threshold T.")
notes(s, (
    "Finding four, the sensitivity to the threshold T, in units of one long prefill, 21 GPU-seconds. Green is swap, red is recompute, "
    "dashed is no preemption.\n\n"
    "Swap: the rule fires at every T up to four prefills and throughput stays within two percent of the no-preemption line. "
    "At a quarter prefill it fires 70 times in thirty minutes and costs 6 seconds of swapping; at one prefill 18 times and 1.5 seconds; "
    "at eight prefills it never fires. The long clients' TTFT is 36 to 100 seconds across that range against 266 without preemption.\n\n"
    "Recompute: up to two prefills it thrashes. The long request is admitted, pays 21 seconds of prefill, its counter jumps by 21 plus "
    "the memory charge, that exceeds T, a short client is blocked, so it is dropped and has to prefill again next time. It never "
    "finishes: zero long requests in thirty minutes, 297 seconds of GPU wasted on prefills that were thrown away.\n\n"
    "Two conclusions. The preemption mechanism must be swap, which vLLM supports. And T must be above the largest single charge a "
    "counter can take, which is the same quantity Theorem 4.4's bound is built from, 2 times the max cost.\n\n"
    "Who pays for the preemption, the third question from the proposal: charging the preempted client, the admitted one, or nobody "
    "gives short TTFT 5.6, 6.1 and 5.4 seconds, long TTFT 71, 60 and 58. A swap costs 44 milliseconds against counters measured in "
    "tens of seconds, so the choice barely registers."
))

s = fig_slide("Control: With No Memory Pressure, VTC Never Decides", os.path.join(RES, "fig_pool_ttft.png"), [
    ("Right of the second line", "both long requests fit, nothing is ever queued, all configurations are identical, and the long clients take 57% of the GPU: short TTFT 16.8 s."),
    ("Left of it,", "the pool forces a choice, VTC's counter does its job, and preemption keeps the short clients at 6 to 8 s."),
], h=3.7, lead="Everything so far used a pool that holds one long request. What if the pool is bigger?")
notes(s, (
    "The control, and it surprised me. Sweep the pool from 9K to 24K tokens. Right of the second grey line both long requests fit "
    "together, so nothing is ever queued, the counter never has to choose, all configurations give the same schedule, and the batch "
    "itself decides who gets the GPU: the two long clients take 57 percent of it, Jain 0.57, and the short clients wait 16.8 seconds "
    "for a first token, worse than at any smaller pool.\n\n"
    "Left of the line the pool forces a choice, VTC's counter does its job, GPU shares are equal, and preemption keeps the short "
    "clients at 6 to 8 seconds where plain B.2 sits at 9 to 12.\n\n"
    "So memory pressure is not only where VTC's bound gets loose, as Appendix C.3 says; it is also where VTC's fairness actually "
    "operates. A work-conserving scheduler with a pool that fits everything is first-come-first-served in disguise."
))

# ═════════════════════════════ 4. CLOSE ═════════════════════════════
s = divider("4.  What We Learned", "Four sentences, then which of them to believe, then what comes next.")
notes(s, "Closing section, three slides. Leave five minutes for questions.")

s = text_slide("Summary", [
    ("1. Charge GPU time, not tokens.", "Tokens give two long clients 38% of the GPU; measured GPU time gives them their 26%. Short TTFT 10.6 to 8.8 s."),
    ("2. Preemption with swap changes when, not how much.", "Same shares, same throughput, long TTFT 151 to 73 s, short 8.8 to 6.4 s, for 1 s of swapping per 30 min."),
    ("3. The memory term is a policy knob, and it works as proposed.", "It moves GPU time from long clients to short ones; fairness in GPU time and in memory-time pull apart."),
    ("4. Swap, and keep T above the largest single charge.", "Below it, recompute throws away every long prefill. Same quantity as Theorem 4.4's bound."),
], size=18, gap=14)
notes(s, (
    "Summary, four sentences. One: charge GPU time, tokens over-serve long prompts. Two: preempt with swap; it changes when clients "
    "are served, not how much, and it is nearly free. Three: the memory term does what the proposal said; it is a knob that moves GPU "
    "time from long clients to short ones, and the two definitions of fair disagree about it. Four: swap, and keep the threshold above "
    "the largest single counter step.\n\n"
    "If I have to cut one, cut four. If I have to keep one, keep two."
))

s = table_slide("Which of These to Believe, and Why", ["Finding", "Rests on", "Confidence"], [
    ["1. GPU time beats tokens", "Measured costs, plus the assumption that a decode step is shared by the batch (true on a server GPU, less so on this laptop).", "Medium. Direction is right; the 23-vs-40 ratio would shrink on hardware that batches worse."],
    ["2. Preemption changes when, not how much", "The C.3 rule in simulation; swap cost computed from bytes and bandwidth; VTC's head-of-line admission kept.", "High. Holds at every T and pool size tried, shares never move, and the swap cost would have to be 100× larger to matter."],
    ["3. Memory term is a knob", "β measured on the laptop with medians; the trade shows at every β.", "High for the direction, medium for the size: β is a price an operator would set differently."],
    ["4. Recompute thrashes below T", "Counter charged at admission, so one prefill is one 21 s jump.", "High. Follows from how VTC charges; matches Theorem 4.4's constant."],
    ["Control: no pressure, long clients dominate", "Work-conserving admission with a pool that fits everything.", "High. It is the definition of work-conserving; worth saying out loud."],
], [3.0, 5.0, 3.9], size=14)
notes(s, (
    "This slide is the answer to the question I would ask: which of these are real? Three columns: what each finding rests on, and "
    "how much I trust it.\n\n"
    "One rests on measured costs plus one assumption, that a decode step is shared across the batch, the way a server GPU behaves. "
    "Measurement 2 showed the laptop batches worse than that. Direction right, exact ratio would shrink. Medium.\n\n"
    "Two is the one I trust most: it holds at every threshold and every pool size we tried, the shares never move, and the swap cost "
    "would have to be a hundred times larger to matter. High.\n\n"
    "Three: the direction is high, the trade appears at every beta. The size is medium, because beta is a price: we measured one "
    "value on one laptop, an operator would set it to taste.\n\n"
    "Four: high, it follows from charging the prefill at admission.\n\n"
    "And one thing to say before anyone asks: the first version of these results was wrong. A bookkeeping bug in how the simulator "
    "resubmitted requests made VTC's counter lift fire on clients that were never idle, which quietly handed the long clients extra "
    "service and hid the memory term's effect. It was found on November 27 by asking why the memory term did nothing, and every number "
    "in this talk is from after the fix. The sanity checks now include a test for it."
))

s = text_slide("Limits, and What Comes Next", [
    ("Simulated scheduler, measured costs.", "Prefill, decode, and interference are from Ollama. Swap time is bytes over bandwidth. The scheduler, pool and counters are ours."),
    ("One model, one laptop, prompts up to 8K.", "Server GPUs prefill faster and batch better, so the ratios shift. The mechanisms, counters that only act under pressure and head-of-line blocking, do not."),
    ("VTC's head-of-line rule kept on purpose.", "A scheduler that skips a blocked request is a ten-line change and the first follow-up."),
    "",
    ("Next:", "the skip-if-blocked variant, a second model, and the report (December 15)."),
], size=18, gap=12)
notes(s, (
    "Limits first, before anyone else lists them. The scheduler is simulated; prefill, decode, interference, and KV sizes are measured. "
    "Swap time is bytes over bandwidth. One model, one laptop, prompts up to 8K; on a server GPU prefill is ten times faster and "
    "batching is nearly free, so the ratios shift, but the mechanisms do not. We kept VTC's admission rule because it is the paper's "
    "algorithm; a skip-if-blocked variant is a ten-line change and the obvious next experiment.\n\n"
    "Then questions. The numbers to have ready: 2.5 ms per prompt token; 20.7 ms per output step plus 0.63 per 1K held; a long "
    "request is 40 short ones in GPU time and 23 in tokens; 128 KB per token; 528 pages per long request; 640-page pool; 44 ms swap, "
    "21 s recompute; short TTFT 10.6, 8.8, 6.4, 7.2, 5.6; long TTFT 119, 151, 73, 266, 71; long requests in 30 minutes 26, 20, 19, 11, 8; "
    "Jain on GPU time 0.91, 1.00, 1.00, 0.94, 0.93; a short request next to a long one, 0.9 to 15 seconds; beta 0.0039."
))

prs.save(OUT)
print(f"Saved {N[0]} slides to {OUT}")
os.makedirs(os.path.join(HERE, "render"), exist_ok=True)
with open(os.path.join(HERE, "render", "notes.json"), "w") as f:
    json.dump(NOTES, f, indent=1)
with open(os.path.join(HERE, "notes.md"), "w") as f:
    f.write("# Project talk, speaker notes\n\nOne section per slide. Read the slide, then read this. "
            "The last paragraph of the last section is the numbers card.\n\n")
    for n in sorted(TITLES):
        f.write(f"## Slide {n}: {TITLES[n]}\n\n{NOTES.get(n, '(no note)')}\n\n")
print(f"Speaker notes for {len(NOTES)} slide(s) -> render/notes.json and notes.md")
