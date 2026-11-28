#!/usr/bin/env python3
"""The four workloads. Each returns a fresh list of closed-loop Client objects.

A short client keeps 2 requests in flight, a long client 1. Every client resubmits the moment a request
finishes, so everyone is backlogged for the whole run (the VTC paper's overloaded setting). The bursty
long clients are only on for 40 s out of every 400 s, so they are idle between bursts and VTC's counter
lift applies when they return.

Request lengths. seed=None gives every request the nominal shape (SHORT or LONG); with identical lengths
the short requests move in lockstep, so this is kept for the symmetric sanity checks and as a labelled
legacy comparison. seed=<int> draws each request's prompt and output length uniformly (inclusive) from the
ranges below. Each client draws from its own generator seeded with (seed, client id), and only when it
creates a request, so with the same seed every client sends the same sequence of lengths under every
scheduler mode (paired comparisons). The short ranges and the long output range are centred on the
nominal shape; the long prompt range is capped at MAX_LONG_PROMPT because the cost fit is only valid up
to there, so its mean (7,168) is below the nominal 8,192.
"""

from sim import Client

SHORT = (256, 64)                       # nominal prompt tokens, output tokens
LONG = (8192, 256)

SHORT_PROMPT_RANGE = (128, 384)
SHORT_OUTPUT_RANGE = (32, 96)
LONG_PROMPT_RANGE = (6144, 8192)
LONG_OUTPUT_RANGE = (128, 384)
MAX_LONG_PROMPT = LONG_PROMPT_RANGE[1]  # the largest prompt any workload sends; the cost fit ends at 8,213


def short(cid, seed=None):
    return Client(cid, "short", *SHORT, concurrency=2,
                  p_range=SHORT_PROMPT_RANGE, q_range=SHORT_OUTPUT_RANGE, seed=seed)


def long(cid, seed=None, period=None, on_s=None):
    return Client(cid, "long", *LONG, concurrency=1, period=period, on_s=on_s,
                  p_range=LONG_PROMPT_RANGE, q_range=LONG_OUTPUT_RANGE, seed=seed)


def backlog(cid, kind, n_p, n_q, count):
    """One client with `count` requests of fixed length, one at a time. Used by the sanity tests."""
    return Client(cid, kind, n_p, n_q, concurrency=1, limit=count)


# The factories take the seed as a keyword only, so a stale call that passes a horizon positionally fails
# instead of silently becoming a seed.

def uniform_short(*, seed=None):
    return [short(i, seed) for i in range(8)]


def mixed(*, seed=None):
    return [short(i, seed) for i in range(6)] + [long(6, seed), long(7, seed)]


def uniform_long(*, seed=None):
    return [long(i, seed) for i in range(8)]


def bursty_mixed(*, seed=None):
    return ([short(i, seed) for i in range(6)]
            + [long(6, seed, period=400.0, on_s=40.0), long(7, seed, period=400.0, on_s=40.0)])


WORKLOADS = {
    "uniform_short": uniform_short,
    "mixed": mixed,
    "uniform_long": uniform_long,
    "bursty_mixed": bursty_mixed,
}
