#!/usr/bin/env python3
"""Measurement 2: what does a short client lose when a long request runs next to it?

Needs an Ollama server that batches requests. Start one in a terminal and leave it running:
    OLLAMA_HOST=127.0.0.1:11435 OLLAMA_NUM_PARALLEL=4 OLLAMA_MAX_LOADED_MODELS=1 ollama serve
then
    OLLAMA_URL=http://127.0.0.1:11435 python measure/ollama_interference.py [model]

Run A: the short client sends SHORT_N requests back to back, alone.
Run B: the same, while a long client keeps one long request running the whole time.
Output: results/interference.csv, one row per short request, plus a summary on stdout.
"""

import csv
import os
import random
import sys
import threading
import time

import requests

HOST = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11435")
MODEL = sys.argv[1] if len(sys.argv) > 1 else "llama3.1:8b"
SHORT = (256, 64)        # prompt tokens, output tokens
LONG = (8192, 256)
SHORT_N = 10
NUM_CTX = 16384

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "results", "interference.csv")
WORDS = ("the of and to in a is that for it as with was on be by at from or an are this which "
         "one have had not but what all were when there can out other some time year day way").split()


def random_prompt(n_tokens, rng):
    return " ".join(rng.choice(WORDS) for _ in range(n_tokens)) + "\n\nRepeat the last ten words of the text above."


def call(prompt, num_predict):
    t0 = time.time()
    j = requests.post(f"{HOST}/api/generate", json={
        "model": MODEL, "prompt": prompt, "stream": False, "keep_alive": "10m",
        "options": {"num_predict": num_predict, "num_ctx": NUM_CTX, "temperature": 0, "seed": 1},
    }, timeout=900).json()
    j["wall_s"] = time.time() - t0
    return j


def short_run(label, rng, rows):
    for i in range(SHORT_N):
        j = call(random_prompt(SHORT[0], rng), SHORT[1])
        # TTFT is not reported directly; prefill time is the part of it the scheduler controls.
        # eval_tokens: how many output tokens the model actually produced. num_predict is only a cap; the prompt
        # asks for ten words, so the November 26 run produced 5 to 30 tokens per call, not 64. (Column added
        # November 28; the saved csv from November 26 does not have it.)
        rows.append(dict(run=label, i=i, prompt_tokens=j["prompt_eval_count"], eval_tokens=j["eval_count"],
                         prefill_s=round(j["prompt_eval_duration"] / 1e9, 4),
                         decode_ms_per_tok=round(1000 * j["eval_duration"] / 1e9 / j["eval_count"], 2),
                         wall_s=round(j["wall_s"], 3)))
        print(f"  {label} #{i}: prefill {rows[-1]['prefill_s']:.2f} s, {rows[-1]['eval_tokens']} tokens at "
              f"{rows[-1]['decode_ms_per_tok']:.1f} ms/tok, wall {rows[-1]['wall_s']:.1f} s")


def long_loop(stop, rng, log):
    while not stop.is_set():
        j = call(random_prompt(LONG[0], rng), LONG[1])
        log.append((j["prompt_eval_count"], j["prompt_eval_duration"] / 1e9, j["eval_duration"] / 1e9 / j["eval_count"]))


def main():
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    rng = random.Random(0)
    print(f"model {MODEL} at {HOST}; warming up")
    call(random_prompt(64, rng), 8)
    rows = []

    print("Run A: short client alone")
    short_run("A_alone", rng, rows)

    print("Run B: short client while a long request is always running")
    stop, log = threading.Event(), []
    t = threading.Thread(target=long_loop, args=(stop, random.Random(1), log), daemon=True)
    t.start()
    time.sleep(3)                   # let the long prefill start first
    short_run("B_with_long", rng, rows)
    stop.set()
    t.join()

    with open(OUT, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    def mean(run, key):
        v = [r[key] for r in rows if r["run"] == run]
        return sum(v) / len(v)
    import statistics

    def median(run, key):
        return statistics.median(r[key] for r in rows if r["run"] == run)
    print("\nsummary (short client), mean and median over the 10 requests:")
    for key, unit in (("prefill_s", "s"), ("decode_ms_per_tok", "ms/tok"), ("wall_s", "s")):
        a, b = mean("A_alone", key), mean("B_with_long", key)
        ma, mb = median("A_alone", key), median("B_with_long", key)
        print(f"  {key:18s} alone {a:7.2f} (median {ma:7.2f}) {unit:7s} with long {b:7.2f} (median {mb:7.2f}) {unit:7s}"
              f" ratio {b/a:5.2f}x (median {mb/ma:5.2f}x)")
    print("  the mean decode time is dominated by requests that stalled behind the long request's prefill")
    if log:
        print(f"  long requests completed during run B: {len(log)}; last one: {log[-1][0]} tok prefill {log[-1][1]:.1f} s, "
              f"decode {1000*log[-1][2]:.1f} ms/tok")
    print(f"wrote {os.path.relpath(OUT)}")


if __name__ == "__main__":
    main()
