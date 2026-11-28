#!/usr/bin/env python3
"""Measurement 2: what does a short client lose when another request runs next to it?

Needs an Ollama server that batches requests. Start one in a terminal and leave it running:
    OLLAMA_HOST=127.0.0.1:11435 OLLAMA_NUM_PARALLEL=4 OLLAMA_MAX_LOADED_MODELS=1 ollama serve
then
    OLLAMA_URL=http://127.0.0.1:11435 python measure/ollama_interference.py [model] [--out PATH]
        [--neighbours-out PATH] [--short-n N] [--head-start SECONDS]

Three runs, each with the same measured client: SHORT_N requests of SHORT prompt tokens, back to back.
    A_alone       nothing else on the server.
    B_with_long   a neighbour loop keeps one LONG request (8K-token prompt, up to 256 output tokens) running.
    C_with_short  a neighbour loop keeps one SHORT_NEIGHBOUR request (256-token prompt, up to 256 output tokens)
                  running. Same concurrency as B but almost no memory held, so B against C separates "a second
                  sequence is in the batch" from "the second sequence holds a lot of KV cache".

The measured client sends the same prompt sequence in every run (its RNG is re-seeded per run; a short
run tag at the start of each prompt keeps Ollama's prompt cache from reusing another run's prompt). The
neighbour loop has its own RNG. All requests are streamed; the prompts end by asking the model to keep
writing, so a request runs to its output cap and a decoding neighbour is really decoding.

Per measured request the csv records Ollama's counters (prefill_s, eval_tokens, decode_ms_per_tok over
eval_tokens - 1 decode intervals) and client-side timings (start, first_token, end as epoch seconds, ttft_s,
mean_gap_ms and max_gap_ms between streamed tokens), and the neighbour's phase while the request was decoding:
    prefill  only neighbour prefill overlapped the decode window
    decode   only neighbour decode overlapped it
    mixed    both did
    none     no neighbour request overlapped it (run A)
A phase counts when it covers at least PHASE_MIN_FRACTION of the decode window. The neighbour's prefill/decode
boundary is its start time plus the prefill duration it reports, so it is an estimate.

Every neighbour request is written to the neighbours csv with its own start and end times.

Nothing is written unless the neighbour thread never raised and every measured request in B and C overlapped
at least one neighbour request in time.

Output: results/interference.csv, results/interference_neighbours.csv, and a summary per run and per phase.
"""

import argparse
import csv
import json
import os
import random
import statistics
import threading
import time

import requests

HOST = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11435")
SHORT = (256, 64)               # measured client: prompt tokens, output cap
LONG = (8192, 256)              # long neighbour
SHORT_NEIGHBOUR = (256, 256)    # short neighbour of run C
SHORT_N = 10
NUM_CTX = 16384
MEASURED_SEED = 100             # same prompt sequence for the measured client in every run
PHASE_MIN_FRACTION = 0.05

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "results", "interference.csv")
WORDS = ("the of and to in a is that for it as with was on be by at from or an are this which "
         "one have had not but what all were when there can out other some time year day way").split()

COLUMNS = ["run", "i", "prompt_tokens", "eval_tokens", "prefill_s", "decode_ms_per_tok", "wall_s",
           "start", "first_token", "end", "ttft_s", "mean_gap_ms", "max_gap_ms",
           "neighbour_phase", "neighbour_overlap_s", "neighbour_prefill_frac", "neighbour_decode_frac"]
NEIGHBOUR_COLUMNS = ["run", "i", "prompt_tokens", "prefill_s", "eval_tokens", "eval_s", "start", "first_token", "end"]


def random_prompt(n_tokens, rng, tag=""):
    """`tag`, n random words, and an instruction that keeps the model writing to its cap."""
    return (tag + " ".join(rng.choice(WORDS) for _ in range(n_tokens))
            + "\n\nContinue writing the text above. Keep writing new sentences and do not stop.")


def call(model, prompt, num_predict):
    """Stream one generation. Returns Ollama's final chunk plus start / first_token / end (epoch seconds) and
    the gaps between consecutive streamed tokens."""
    start = time.time()
    stamps, final = [], None
    with requests.post(f"{HOST}/api/generate", json={
        "model": model, "prompt": prompt, "stream": True, "keep_alive": "10m",
        "options": {"num_predict": num_predict, "num_ctx": NUM_CTX, "temperature": 0, "seed": 1},
    }, stream=True, timeout=900) as r:
        r.raise_for_status()
        for line in r.iter_lines():
            if not line:
                continue
            chunk = json.loads(line)
            if "error" in chunk:
                raise RuntimeError(chunk["error"])
            if chunk.get("done"):
                final = chunk
            else:
                stamps.append(time.time())
    if final is None:
        raise RuntimeError("stream ended without a final chunk")
    final["start"], final["end"] = start, time.time()
    final["first_token"] = stamps[0] if stamps else None
    final["gaps"] = [b - a for a, b in zip(stamps, stamps[1:])]
    return final


def neighbour_loop(model, label, shape, rng, stop, started, records, errors):
    """Keep one request of the given shape running until `stop` is set. Every request is appended to `records`
    when it starts and completed when it ends. An exception is stored in `errors` for the main thread."""
    try:
        i = 0
        while not stop.is_set():
            rec = dict(run=label, i=i, start=time.time(), end=None)
            records.append(rec)
            started.set()
            j = call(model, random_prompt(shape[0], rng, tag=f"Neighbour {i}. "), shape[1])
            rec.update(prompt_tokens=j["prompt_eval_count"], prefill_s=j["prompt_eval_duration"] / 1e9,
                       eval_tokens=j["eval_count"], eval_s=j["eval_duration"] / 1e9,
                       start=j["start"], first_token=j["first_token"], end=j["end"], cap=shape[1])
            i += 1
    except Exception as exc:                                    # reported by the main thread
        errors.append(exc)
        started.set()


def overlap(a0, a1, b0, b1):
    return max(0.0, min(a1, b1) - max(a0, b0))


def annotate(row, neighbours):
    """Neighbour phase while the measured request was decoding, plus how long the request overlapped any neighbour."""
    w0 = row["first_token"] if row["first_token"] is not None else row["start"]
    w1 = row["end"]
    in_prefill = in_decode = whole = 0.0
    for nb in neighbours:
        whole += overlap(row["start"], row["end"], nb["start"], nb["end"])
        boundary = min(nb["start"] + nb["prefill_s"], nb["end"])
        in_prefill += overlap(w0, w1, nb["start"], boundary)
        in_decode += overlap(w0, w1, boundary, nb["end"])
    span = max(w1 - w0, 1e-9)
    pf, dc = in_prefill / span, in_decode / span
    has_pf, has_dc = pf >= PHASE_MIN_FRACTION, dc >= PHASE_MIN_FRACTION
    row["neighbour_phase"] = "mixed" if has_pf and has_dc else "prefill" if has_pf else "decode" if has_dc else "none"
    row["neighbour_overlap_s"] = round(whole, 3)
    row["neighbour_prefill_frac"] = round(pf, 3)
    row["neighbour_decode_frac"] = round(dc, 3)


def check_overlap(label, rows, neighbours):
    """Refuse results from a 'with neighbour' run in which a measured request never overlapped a neighbour request."""
    if not neighbours:
        raise SystemExit(f"{label}: no neighbour request completed; refusing to write results")
    bad = [r["i"] for r in rows if r["neighbour_overlap_s"] <= 0]
    if bad:
        raise SystemExit(f"{label}: measured requests {bad} did not overlap any neighbour request; refusing to write results")


def measured_run(model, label, n, neighbour, head_start):
    """One run: n measured requests, with an optional neighbour = (shape, seed). Returns (rows, neighbour_records)."""
    stop, started, records, errors = threading.Event(), threading.Event(), [], []
    thread = None
    if neighbour:
        shape, seed = neighbour
        thread = threading.Thread(target=neighbour_loop, daemon=True, args=(
            model, label, shape, random.Random(seed), stop, started, records, errors))
        thread.start()
        started.wait()
        if not errors:
            time.sleep(head_start)          # let the neighbour get into its prefill before the first measurement

    rng = random.Random(MEASURED_SEED)
    tag = f"Run {'ABC'.index(label[0])}. "  # same token count in every run, different from every other run's prefix
    rows = []
    try:
        for i in range(n):
            if errors:
                break
            j = call(model, random_prompt(SHORT[0], rng, tag=tag), SHORT[1])
            ec, ed = j["eval_count"], j["eval_duration"] / 1e9
            gaps = j["gaps"]
            rows.append(dict(
                run=label, i=i, prompt_tokens=j["prompt_eval_count"], eval_tokens=ec,
                prefill_s=round(j["prompt_eval_duration"] / 1e9, 4),
                decode_ms_per_tok=round(1000 * ed / (ec - 1), 2) if ec >= 2 else "",
                wall_s=round(j["end"] - j["start"], 3),
                start=round(j["start"], 3), first_token=round(j["first_token"], 3) if j["first_token"] else "",
                end=round(j["end"], 3),
                ttft_s=round(j["first_token"] - j["start"], 4) if j["first_token"] else "",
                mean_gap_ms=round(1000 * sum(gaps) / len(gaps), 2) if gaps else "",
                max_gap_ms=round(1000 * max(gaps), 2) if gaps else ""))
            r = rows[-1]
            print(f"  {label} #{i}: prefill {r['prefill_s']:.2f} s, ttft {r['ttft_s']} s, {ec} tokens at "
                  f"{r['decode_ms_per_tok']} ms/interval, max gap {r['max_gap_ms']} ms, wall {r['wall_s']:.1f} s")
            if ec < SHORT[1]:
                print(f"    WARNING: only {ec} output tokens, expected {SHORT[1]}")
    finally:
        stop.set()
        if thread:
            thread.join()                   # waits for the neighbour's request in flight
    if errors:
        raise RuntimeError(f"{label}: neighbour thread failed: {errors[0]!r}") from errors[0]

    for rec in records:
        if rec["end"] is None:
            raise RuntimeError(f"{label}: neighbour request {rec['i']} never completed")
        if rec["eval_tokens"] < rec["cap"]:
            print(f"    WARNING: neighbour request {rec['i']} produced only {rec['eval_tokens']} tokens, expected {rec['cap']}")
    for r in rows:
        annotate(r, records)
    if neighbour:
        check_overlap(label, rows, records)
    return rows, records


def write_csv(path, columns, rows):
    if os.path.dirname(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def med(rows, key):
    v = [r[key] for r in rows if r[key] != ""]
    return statistics.median(v) if v else float("nan")


def summarize(rows, neighbours):
    print("\nsummary of the measured short client: medians per run and per neighbour phase (n = requests)")
    print(f"  {'run':13s} {'phase':8s} {'n':>3s} {'prefill_s':>10s} {'ttft_s':>8s} {'decode ms/interval':>19s} "
          f"{'max gap ms':>11s} {'wall_s':>8s}")
    for run in ("A_alone", "B_with_long", "C_with_short"):
        for phase in ("none", "prefill", "decode", "mixed"):
            sel = [r for r in rows if r["run"] == run and r["neighbour_phase"] == phase]
            if sel:
                print(f"  {run:13s} {phase:8s} {len(sel):3d} {med(sel, 'prefill_s'):10.2f} {med(sel, 'ttft_s'):8.2f} "
                      f"{med(sel, 'decode_ms_per_tok'):19.1f} {med(sel, 'max_gap_ms'):11.1f} {med(sel, 'wall_s'):8.2f}")
    print("\nneighbour requests (what the neighbour was doing while the measurements ran):")
    for run in ("B_with_long", "C_with_short"):
        nb = [r for r in neighbours if r["run"] == run]
        if nb:
            busy = sum(r["end"] - r["start"] for r in nb)
            pf = sum(min(r["prefill_s"], r["end"] - r["start"]) for r in nb)
            print(f"  {run}: {len(nb)} requests, mean {statistics.mean(r['eval_tokens'] for r in nb):.0f} output tokens, "
                  f"{100 * pf / busy:.0f}% of their time in prefill")
    print("  a phase with few requests is a weak estimate; compare the decode rows of B and C, and each of them with A")


def main():
    ap = argparse.ArgumentParser(description="Measure what a short client loses next to another request.")
    ap.add_argument("model", nargs="?", default="llama3.1:8b")
    ap.add_argument("--out", default=OUT, help="measured-request csv (default results/interference.csv)")
    ap.add_argument("--neighbours-out", default=None, help="neighbour-request csv (default: --out with _neighbours.csv)")
    ap.add_argument("--short-n", type=int, default=SHORT_N, help="measured requests per run")
    ap.add_argument("--head-start", type=float, default=3.0, help="seconds the neighbour runs before the first measurement")
    args = ap.parse_args()
    neighbours_out = args.neighbours_out or os.path.splitext(args.out)[0] + "_neighbours.csv"

    print(f"model {args.model} at {HOST}; warming up")
    call(args.model, random_prompt(64, random.Random(0), tag="Warm-up. "), 8)

    rows, neighbours = [], []
    for label, text, neighbour in (
            ("A_alone", "short client alone", None),
            ("B_with_long", "short client while a long request is always running", (LONG, 1)),
            ("C_with_short", "short client while another short request is always running", (SHORT_NEIGHBOUR, 2))):
        print(f"Run {label[0]}: {text}")
        r, n = measured_run(args.model, label, args.short_n, neighbour, args.head_start)
        rows += r
        neighbours += n

    write_csv(args.out, COLUMNS, rows)
    write_csv(neighbours_out, NEIGHBOUR_COLUMNS,
              [{k: round(v, 4) if isinstance(v, float) else v for k, v in r.items()} for r in neighbours])
    summarize(rows, neighbours)
    print(f"wrote {os.path.relpath(args.out)} and {os.path.relpath(neighbours_out)}")


if __name__ == "__main__":
    main()
