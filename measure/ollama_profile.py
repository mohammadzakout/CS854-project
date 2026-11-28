#!/usr/bin/env python3
"""Measurement 1: prefill time and decode time per token as a function of prompt length.

Usage:  python measure/ollama_profile.py [model]          (default llama3.1:8b)
Output: results/profile.csv, one row per call.

Each call sends a prompt of fresh random words (so Ollama's prompt cache never hits), asks for a fixed
number of output tokens, and reads the timings Ollama reports in its response:
    prompt_eval_count / prompt_eval_duration   -> prefill tokens and seconds
    eval_count / eval_duration                 -> decode tokens and seconds
"""

import csv
import os
import random
import sys
import time

import requests

HOST = os.environ.get("OLLAMA_URL", "http://localhost:11434")
MODEL = sys.argv[1] if len(sys.argv) > 1 else "llama3.1:8b"
LENGTHS = [128, 256, 512, 1024, 2048, 4096, 8192]   # target prompt tokens
REPEATS = 3
NUM_PREDICT = 64                                     # output tokens per call, fixed
NUM_CTX = 16384                                      # must be >= prompt + output, or Ollama truncates silently

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "results", "profile.csv")

# Common short words are one token each in the Llama tokenizer, so n words ~ n tokens.
WORDS = ("the of and to in a is that for it as with was on be by at from or an are this which "
         "one have had not but what all were when there can out other some time year day way").split()


def random_prompt(n_tokens, rng):
    body = " ".join(rng.choice(WORDS) for _ in range(n_tokens))
    return body + "\n\nRepeat the last ten words of the text above."


def call(prompt):
    r = requests.post(f"{HOST}/api/generate", json={
        "model": MODEL, "prompt": prompt, "stream": False, "keep_alive": "10m",
        "options": {"num_predict": NUM_PREDICT, "num_ctx": NUM_CTX, "temperature": 0, "seed": 1},
    }, timeout=600)
    r.raise_for_status()
    return r.json()


def main():
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    rng = random.Random(0)
    print(f"model {MODEL} at {HOST}; warming up (loads the model, not recorded)")
    call(random_prompt(64, rng))

    rows = []
    for n in LENGTHS:
        for rep in range(REPEATS):
            t0 = time.time()
            j = call(random_prompt(n, rng))
            pe, pd = j["prompt_eval_count"], j["prompt_eval_duration"] / 1e9
            ec, ed = j["eval_count"], j["eval_duration"] / 1e9
            row = dict(model=MODEL, target_tokens=n, rep=rep, prompt_tokens=pe, prefill_s=round(pd, 4),
                       prefill_tok_per_s=round(pe / pd, 1), eval_tokens=ec, decode_s=round(ed, 4),
                       decode_ms_per_tok=round(1000 * ed / ec, 2), load_s=round(j["load_duration"] / 1e9, 3),
                       wall_s=round(time.time() - t0, 2))
            rows.append(row)
            print(f"  {pe:5d} tok  prefill {pd:6.2f} s ({pe/pd:5.0f} tok/s)   decode {1000*ed/ec:5.1f} ms/tok")

    with open(OUT, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {os.path.relpath(OUT)} ({len(rows)} rows)")


if __name__ == "__main__":
    main()
