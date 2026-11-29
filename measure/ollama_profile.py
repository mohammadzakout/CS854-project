#!/usr/bin/env python3
"""Measurement 1: prefill time and decode time per token as a function of prompt length.

Usage:  python measure/ollama_profile.py [model] [--out PATH]          (default llama3.1:8b, results/profile.csv)
Output: results/profile.csv, one row per call.

Each call sends a prompt of fresh random words (so Ollama's prompt cache never hits) in raw mode: no chat
template is applied, the model simply continues the text, and it runs to the NUM_PREDICT cap instead of
answering briefly and stopping. (With an instruction and the chat template, llama3.1:8b stopped after 5 to
32 tokens.) The call is streamed. Two sets of timings are recorded:

  Ollama's own counters, from the final chunk of the response:
    prompt_eval_count / prompt_eval_duration   -> prompt_tokens, prefill_s
    eval_count / eval_duration                 -> eval_tokens, decode_s
    load_duration                              -> load_s
  The first output token comes out of the prompt pass, so decode_s covers eval_tokens - 1 decode intervals.
  decode_ms_per_tok = 1000 * decode_s / (eval_tokens - 1)   (empty when eval_tokens < 2)

  Client-side timings, measured here on the arrival time of each streamed chunk:
    ttft_s        request sent -> first streamed token (includes any queueing and model loading)
    mean_gap_ms   mean time between consecutive streamed tokens
    max_gap_ms    longest time between two consecutive streamed tokens

Columns: model, target_tokens, rep, prompt_tokens, prefill_s, prefill_tok_per_s, eval_tokens, decode_s,
         decode_ms_per_tok, load_s, wall_s, ttft_s, mean_gap_ms, max_gap_ms
A warning is printed for every call that produced fewer than NUM_PREDICT tokens.
"""

import argparse
import csv
import json
import os
import random
import time

import requests

HOST = os.environ.get("OLLAMA_URL", "http://localhost:11434")
LENGTHS = [128, 256, 512, 1024, 2048, 4096, 8192]   # target prompt tokens
REPEATS = 3
NUM_PREDICT = 64                                     # output token cap; a raw continuation of random words runs up to it
NUM_CTX = 16384                                      # must be >= prompt + output, or Ollama truncates silently

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "results", "profile.csv")

# Common short words are one token each in the Llama tokenizer, so n words ~ n tokens.
WORDS = ("the of and to in a is that for it as with was on be by at from or an are this which "
         "one have had not but what all were when there can out other some time year day way").split()


def random_prompt(n_tokens, rng):
    return " ".join(rng.choice(WORDS) for _ in range(n_tokens))


def call(prompt, model):
    """Stream one generation. Returns the final chunk (Ollama's counters) plus client-side timings."""
    t0 = time.time()
    stamps, final = [], None
    with requests.post(f"{HOST}/api/generate", json={
        "model": model, "prompt": prompt, "raw": True, "stream": True, "keep_alive": "10m",
        "options": {"num_predict": NUM_PREDICT, "num_ctx": NUM_CTX, "temperature": 0, "seed": 1},
    }, stream=True, timeout=600) as r:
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
    gaps = [b - a for a, b in zip(stamps, stamps[1:])]
    final["wall_s"] = time.time() - t0
    final["ttft_s"] = stamps[0] - t0 if stamps else None
    final["mean_gap_s"] = sum(gaps) / len(gaps) if gaps else None
    final["max_gap_s"] = max(gaps) if gaps else None
    return final


def ms(x, digits=2):
    return "" if x is None else round(1000 * x, digits)


def main():
    ap = argparse.ArgumentParser(description="Measure prefill and decode time against prompt length.")
    ap.add_argument("model", nargs="?", default="llama3.1:8b")
    ap.add_argument("--out", default=OUT, help="csv to write (default results/profile.csv)")
    args = ap.parse_args()
    model = args.model

    if os.path.dirname(args.out):
        os.makedirs(os.path.dirname(args.out), exist_ok=True)
    rng = random.Random(0)
    print(f"model {model} at {HOST}; warming up (loads the model, not recorded)")
    call(random_prompt(64, rng), model)

    rows, short = [], 0
    for n in LENGTHS:
        for rep in range(REPEATS):
            j = call(random_prompt(n, rng), model)
            pe, pd = j["prompt_eval_count"], j["prompt_eval_duration"] / 1e9
            ec, ed = j["eval_count"], j["eval_duration"] / 1e9
            decode_ms = round(1000 * ed / (ec - 1), 2) if ec >= 2 else ""
            row = dict(model=model, target_tokens=n, rep=rep, prompt_tokens=pe, prefill_s=round(pd, 4),
                       prefill_tok_per_s=round(pe / pd, 1) if pd > 0 else "", eval_tokens=ec, decode_s=round(ed, 4),
                       decode_ms_per_tok=decode_ms, load_s=round(j["load_duration"] / 1e9, 3),
                       wall_s=round(j["wall_s"], 2), ttft_s=round(j["ttft_s"], 4) if j["ttft_s"] is not None else "",
                       mean_gap_ms=ms(j["mean_gap_s"]), max_gap_ms=ms(j["max_gap_s"]))
            rows.append(row)
            print(f"  {pe:5d} tok  prefill {pd:6.2f} s ({row['prefill_tok_per_s']} tok/s)   "
                  f"decode {decode_ms} ms/interval over {ec} tokens   ttft {row['ttft_s']} s   max gap {row['max_gap_ms']} ms")
            if ec < NUM_PREDICT:
                short += 1
                print(f"  WARNING: only {ec} output tokens, expected {NUM_PREDICT}")

    with open(args.out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    if short:
        print(f"WARNING: {short} of {len(rows)} calls produced fewer than {NUM_PREDICT} tokens")
    print(f"wrote {os.path.relpath(args.out)} ({len(rows)} rows)")


if __name__ == "__main__":
    main()
