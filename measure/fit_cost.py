#!/usr/bin/env python3
"""Fit the cost model the simulator uses, from results/profile.csv.

    prefill_s(n)    = a + b*n + c*n^2          seconds to prefill n prompt tokens
    decode_ms(ctx)  = d + e*ctx                milliseconds for one decode step with ctx tokens in the KV cache

This is the same idea as Appendix B.2 of the VTC paper (a cost function fitted to measured inference
time) on our hardware. The two fitted lines go to results/cost.json; the simulator reads that file.

The decode line is the key number for the project: `e` is how much slower every decode step gets for
each extra token held in the KV cache. Holding memory is not free; `e` is its price per step.
"""

import csv
import json
import os

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "..", "results", "profile.csv")
OUT = os.path.join(HERE, "..", "results", "cost.json")

KV_BYTES_PER_TOKEN = 2 * 32 * 8 * 128 * 2   # llama3.1:8b: K and V, 32 layers, 8 KV heads, 128 dims, fp16 = 131072 B
PAGE = 16                                   # tokens per KV page (vLLM default)


def main():
    rows = list(csv.DictReader(open(SRC)))
    n = np.array([float(r["prompt_tokens"]) for r in rows])
    prefill = np.array([float(r["prefill_s"]) for r in rows])
    decode = np.array([float(r["decode_ms_per_tok"]) for r in rows])

    # least squares: prefill = a + b n + c n^2
    A = np.stack([np.ones_like(n), n, n ** 2], axis=1)
    a, b, c = np.linalg.lstsq(A, prefill, rcond=None)[0]
    # least squares: decode_ms = d + e ctx   (ctx ~ prompt tokens; the 64 generated tokens are negligible)
    B = np.stack([np.ones_like(n), n], axis=1)
    d, e = np.linalg.lstsq(B, decode, rcond=None)[0]

    fit_prefill = A @ np.array([a, b, c])
    fit_decode = B @ np.array([d, e])
    err_p = float(np.mean(np.abs(fit_prefill - prefill) / prefill))
    err_d = float(np.mean(np.abs(fit_decode - decode) / decode))

    cost = {
        "model": rows[0]["model"],
        "prefill_s": {"a": float(a), "b": float(b), "c": float(c)},
        "decode_ms": {"d": float(d), "e": float(e)},
        "mean_rel_error": {"prefill": err_p, "decode": err_d},
        "kv_bytes_per_token": KV_BYTES_PER_TOKEN,
        "page_tokens": PAGE,
        "fitted_up_to_tokens": int(n.max()),
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    json.dump(cost, open(OUT, "w"), indent=2)

    print(f"prefill_s(n) = {a:.4f} + {b:.3e} n + {c:.3e} n^2      (mean rel. error {100*err_p:.1f}%)")
    print(f"decode_ms(ctx) = {d:.2f} + {e:.5f} ctx                (mean rel. error {100*err_d:.1f}%)")
    print(f"  -> each extra 1K tokens held in the KV cache adds {1000*e:.2f} ms to every decode step")
    print(f"  -> one page ({PAGE} tokens) is {KV_BYTES_PER_TOKEN*PAGE/2**20:.1f} MB; an 8K prompt is "
          f"{KV_BYTES_PER_TOKEN*8192/2**30:.2f} GB")
    print(f"wrote {os.path.relpath(OUT)}")


if __name__ == "__main__":
    main()
