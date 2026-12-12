"""Pipeline: the entry point wiring intake, counters, store, answering, summary.

Contract
--------
``Pipeline()``
    Empty model.
``Pipeline.ingest(rows) -> {"accepted": int, "rejected": int}``
    Folds one batch into the model.  Every refused row is reported with a
    reason and never reaches the counters, the answers or the snapshot.
    Ingesting more rows invalidates cached answers so stale counters can never
    be read back.
``Pipeline.query(requests) -> [answer, ...]``
    Returns one answer per accepted probe, in input order.  Malformed probes
    and duplicate ids are refused and never disturb the other answers.
``Pipeline.snapshot() -> bytes``
    One canonical byte string for the whole model state, independent of
    ingestion order.
``Pipeline.metrics() -> dict``
    Counter mapping.
``Pipeline.report(truth=None) -> dict``
    The 18-field summary over the last answers.
``run(rows, requests, truth=None)``
    One-shot helper used by the checks and by ``tools/bench.py``.
"""

from __future__ import annotations

from . import cache as cache_module
from . import index as index_module
from . import ingest, query as query_module, report as report_module

HEADER = b"WVD1"


class Pipeline:
    """Model state for one batch."""

    def __init__(self):
        self._index = index_module.Index()
        self._cache = cache_module.Cache(self._index)
        self._meter = {}
        self._answers = []
        self._state = {
            "rows_seen": 0,
            "accepted": 0,
            "rejected": 0,
            "reasons": {},
            "requests_seen": 0,
            "requests_refused": 0,
            "cells": 0,
        }

    @property
    def index(self):
        return self._index

    @property
    def cache(self):
        return self._cache

    def ingest(self, rows):
        rows = list(rows)
        batch = ingest.ingest_batch(rows, self._meter)
        for record in batch["accepted"]:
            self._index.add(record, self._meter)
        # New rows change every counter: cached answers are now stale.
        self._cache.clear()
        self._state["rows_seen"] += len(rows)
        self._state["accepted"] += len(batch["accepted"])
        self._state["rejected"] += len(batch["rejected"])
        for refusal in batch["rejected"]:
            reason = refusal["reason"]
            self._state["reasons"][reason] = self._state["reasons"].get(reason, 0) + 1
        self._state["cells"] = self._index.entries()
        return {
            "accepted": len(batch["accepted"]),
            "rejected": len(batch["rejected"]),
        }

    def query(self, requests):
        requests = list(requests)
        batch = ingest.request_batch(requests, self._meter)
        self._answers = query_module.answer_all(
            self._index, self._cache, batch["accepted"], self._meter)
        self._state["requests_seen"] += len(requests)
        self._state["requests_refused"] += len(batch["rejected"])
        return self._answers

    def metrics(self):
        return dict(self._meter)

    def snapshot(self):
        return HEADER + self._index.dump() + self._cache.dump()

    def report(self, truth=None):
        return report_module.build(
            self._answers, truth, self._meter,
            state=self._state, snapshot=self.snapshot())


def run(rows, requests, truth=None):
    """Ingest, answer and summarise one batch."""
    pipe = Pipeline()
    pipe.ingest(rows)
    answers = pipe.query(requests)
    snapshot = pipe.snapshot()
    summary = report_module.build(
        answers, truth, pipe.metrics(),
        state=pipe._state, snapshot=snapshot)
    return {"answers": answers, "report": summary, "snapshot": snapshot, "bytes": len(snapshot)}
