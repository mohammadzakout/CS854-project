#!/usr/bin/env python3
"""The four workloads. Each returns a fresh list of closed-loop Client objects.

A short client keeps 2 requests in flight, a long client 1. Every client resubmits the moment a request
finishes, so everyone is backlogged for the whole run (the VTC paper's overloaded setting). The bursty
long clients are only on for 40 s out of every 400 s, which is where VTC's counter lift matters. (Until
November 28 the period was 100 s; a long client's queueing wait is longer than the 60 s off period, so it
was never idle, no lift ever happened, and the workload was the mixed one under another name.)
"""

from sim import Client

SHORT = (256, 64)       # prompt tokens, output tokens
LONG = (8192, 256)


def short(cid):
    return Client(cid, "short", *SHORT, concurrency=2)


def long(cid, period=None, on_s=None):
    return Client(cid, "long", *LONG, concurrency=1, period=period, on_s=on_s)


def backlog(cid, kind, n_p, n_q, count):
    """One client with `count` requests, one at a time. Used by the sanity tests."""
    return Client(cid, kind, n_p, n_q, concurrency=1, limit=count)


def uniform_short(horizon=300.0):
    return [short(i) for i in range(8)]


def mixed(horizon=300.0):
    return [short(i) for i in range(6)] + [long(6), long(7)]


def uniform_long(horizon=300.0):
    return [long(i) for i in range(8)]


def bursty_mixed(horizon=300.0):
    return [short(i) for i in range(6)] + [long(6, period=400.0, on_s=40.0), long(7, period=400.0, on_s=40.0)]


WORKLOADS = {
    "uniform_short": uniform_short,
    "mixed": mixed,
    "uniform_long": uniform_long,
    "bursty_mixed": bursty_mixed,
}
