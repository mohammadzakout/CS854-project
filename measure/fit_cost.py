#!/usr/bin/env python3
"""Fit the cost model the simulator uses, from results/profile.csv.

    prefill_s(n)    = a + b*n + c*n^2          seconds to prefill n prompt tokens
    decode_ms(ctx)  = d + e*ctx                milliseconds for one decode interval with ctx tokens in the KV cache

This is the same idea as Appendix B.2 of the VTC paper (a cost function fitted to measured inference
time) on our hardware. The two fitted lines go to results/cost.json; the simulator reads that file.

Usage:  python measure/fit_cost.py [--src results/profile.csv] [--out results/cost.json]

How the two lines are fitted:
  * decode: the first output token comes out of the prompt pass, so Ollama's eval_duration covers
    eval_tokens - 1 decode intervals. The fitted quantity is decode_s / (eval_tokens - 1) per row; rows
    with fewer than 2 output tokens are skipped. Plain least squares.
  * prefill: least squares on relative error (every row weighted 1/measured, so the 128-token points count
    as much as the 8K ones) with a >= 0, b free, c >= 0. The constrained fit tries every subset of the three
    terms, keeps the subsets whose coefficients all come out non-negative and picks the smallest weighted
    residual (a non-negative least squares for three terms).

The decode line is the key number for the project: `e` is how much slower every decode interval gets for
each extra token held in the KV cache. Holding memory is not free; `e` is its price per interval.
"""

import argparse
import csv
import itertools
import json
import os

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "..", "results", "profile.csv")
OUT = os.path.join(HERE, "..", "results", "cost.json")

KV_BYTES_PER_TOKEN = 2 * 32 * 8 * 128 * 2   # llama3.1:8b: K and V, 32 layers, 8 KV heads, 128 dims, fp16 = 131072 B
PAGE = 16                                   # tokens per KV page (vLLM default)
NOTES = ("decode_ms is the time of one decode interval (eval_duration / (eval_tokens - 1)); the first output "
         "token comes from the prompt pass. Both fits are in-sample, on single-sequence calls: there is no "
         "batch calibration, so how the cost changes with other sequences in the batch is not in this file.")


def fit_prefill(n, t):
    """Weighted (1/t) least squares of t on [1, n, n^2] with all coefficients >= 0. Returns (a, b, c)."""
    X = np.stack([np.ones_like(n), n, n ** 2], axis=1)
    Xw, tw = X / t[:, None], np.ones_like(t)            # relative error: divide each row by the measurement
    best, best_res = None, None
    for k in (1, 2, 3):
        for cols in itertools.combinations(range(3), k):
            coef = np.linalg.lstsq(Xw[:, cols], tw, rcond=None)[0]
            if np.any(coef < 0):
                continue
            full = np.zeros(3)
            full[list(cols)] = coef
            res = float(np.sum((Xw @ full - tw) ** 2))
            if best is None or res < best_res:
                best, best_res = full, res
    return best


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--src", default=SRC, help="profile csv to fit (default results/profile.csv)")
    ap.add_argument("--out", default=OUT, help="cost json to write (default results/cost.json)")
    args = ap.parse_args()

    rows = list(csv.DictReader(open(args.src)))
    n = np.array([float(r["prompt_tokens"]) for r in rows])
    prefill = np.array([float(r["prefill_s"]) for r in rows])

    # decode: one value per row, per decode interval; rows with a single output token have no interval
    keep = np.array([int(r["eval_tokens"]) >= 2 for r in rows])
    nd = n[keep]
    decode = np.array([1000 * float(r["decode_s"]) / (int(r["eval_tokens"]) - 1)
                       for r, k in zip(rows, keep) if k])
    if len(decode) < len(rows):
        print(f"skipped {len(rows) - len(decode)} rows with fewer than 2 output tokens in the decode fit")

    a, b, c = fit_prefill(n, prefill)
    # decode_ms = d + e ctx   (ctx ~ prompt tokens; the generated tokens are negligible next to it)
    B = np.stack([np.ones_like(nd), nd], axis=1)
    d, e = np.linalg.lstsq(B, decode, rcond=None)[0]

    fit_prefill_s = a + b * n + c * n ** 2
    fit_decode = d + e * nd
    rel_p = np.abs(fit_prefill_s - prefill) / prefill
    rel_d = np.abs(fit_decode - decode) / decode
    err_p, err_d = float(rel_p.mean()), float(rel_d.mean())

    per_length = []
    for L in sorted(set(n)):
        mp, md = n == L, nd == L
        per_length.append({"prompt_tokens": int(L), "rows": int(mp.sum()),
                           "prefill_measured_s": float(prefill[mp].mean()),
                           "prefill_fit_s": float(fit_prefill_s[mp].mean()),
                           "prefill_rel_error": float(rel_p[mp].mean()),
                           "decode_measured_ms": float(decode[md].mean()) if md.any() else None,
                           "decode_fit_ms": float(fit_decode[md].mean()) if md.any() else None,
                           "decode_rel_error": float(rel_d[md].mean()) if md.any() else None})

    cost = {
        "model": rows[0]["model"],
        "prefill_s": {"a": float(a), "b": float(b), "c": float(c)},
        "decode_ms": {"d": float(d), "e": float(e)},
        "mean_rel_error": {"prefill": err_p, "decode": err_d},
        "per_length_rel_error": [{"prompt_tokens": r["prompt_tokens"], "prefill": r["prefill_rel_error"],
                                  "decode": r["decode_rel_error"]} for r in per_length],
        "kv_bytes_per_token": KV_BYTES_PER_TOKEN,
        "page_tokens": PAGE,
        "fitted_from_tokens": int(n.min()),
        "fitted_up_to_tokens": int(n.max()),
        "notes": NOTES,
    }
    if os.path.dirname(args.out):
        os.makedirs(os.path.dirname(args.out), exist_ok=True)
    json.dump(cost, open(args.out, "w"), indent=2)

    print(f"prefill_s(n) = {a:.4f} + {b:.3e} n + {c:.3e} n^2      (mean rel. error {100*err_p:.1f}%)")
    print(f"decode_ms(ctx) = {d:.2f} + {e:.5f} ctx                (mean rel. error {100*err_d:.1f}%, per decode interval)")
    print(f"  fitted on prompts of {int(n.min())} to {int(n.max())} tokens; do not extrapolate outside that range")
    print(f"  -> each extra 1K tokens held in the KV cache adds {1000*e:.2f} ms to every decode interval")
    print(f"  -> one page ({PAGE} tokens) is {KV_BYTES_PER_TOKEN*PAGE/2**20:.1f} MB; an 8K prompt is "
          f"{KV_BYTES_PER_TOKEN*8192/2**30:.2f} GB")
    print("\n  prompt   rows | prefill measured     fit    rel.err | decode measured     fit    rel.err")
    for r in per_length:
        dec = (f"{r['decode_measured_ms']:10.2f} {r['decode_fit_ms']:9.2f} {100*r['decode_rel_error']:7.1f}%"
               if r["decode_measured_ms"] is not None else "       (no rows with >= 2 tokens)")
        print(f"  {r['prompt_tokens']:6d} {r['rows']:5d} | {r['prefill_measured_s']:10.3f} s {r['prefill_fit_s']:8.3f} s "
              f"{100*r['prefill_rel_error']:6.1f}% | {dec}")
    print(f"wrote {os.path.relpath(args.out)}")


if __name__ == "__main__":
    main()
