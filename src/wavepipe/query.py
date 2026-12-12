"""Probe answering: turn validated probes into counted answers.

Contract
--------
``answer(index, cache, request, meter=None) -> {"rid": str, "total": int,
"head": [str, ...]}``
    One answer for one probe.
``answer_all(index, cache, requests, meter=None) -> [answer, ...]``
    One answer per probe, in input order.

Cost model
----------
A cached answer costs one ``query_ops`` unit (the cache lookup).  A cold probe
pays the lookup plus three units for the counter read and answer assembly, so a
replayed batch always costs strictly less than the first pass.
"""

from __future__ import annotations

COLD_READ_OPS = 3


def answer(index, cache, request, meter=None):
    """Answer one probe through the bounded store and the counters."""
    kind = request["facet"]
    value = request["key"]
    want = request["want"]

    stat = None
    if cache is not None:
        stat = cache.lookup(kind, value, meter)
    if stat is None:
        stat = index.examine(kind, value, meter)
        if meter is not None:
            meter["query_ops"] = meter.get("query_ops", 0) + COLD_READ_OPS
        if cache is not None:
            cache.store(kind, value, stat, meter)

    return {
        "rid": request["rid"],
        "total": int(stat["n"]),
        "head": list(stat["top"][:want]),
    }


def answer_all(index, cache, requests, meter=None):
    """Answer every probe in input order."""
    return [answer(index, cache, request, meter) for request in requests]
