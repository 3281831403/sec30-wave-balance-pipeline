"""Reporting: fold answers and counters into one summary mapping.

Contract
--------
``FIELDS``
    The 18 names a summary carries, no more and no less.
``build(answers, truth=None, metrics=None, *, state=None, snapshot=b"") -> dict``
    Build the operational summary for one intake/query run.
"""

from __future__ import annotations

import hashlib

FIELDS = ('spawns', 'kept', 'dropped', 'dropped_by_reason', 'queries', 'answered', 'refused', 'matched', 'match_share', 'intake_cost', 'index_cost', 'probe_cost', 'reads', 'warm', 'cold', 'cells', 'digest', 'bytes')

SEEN = FIELDS[0]
KEPT = FIELDS[1]
DISCARDED = FIELDS[2]
REASONS = FIELDS[3]
PROBES = FIELDS[4]
ANSWERED = FIELDS[5]
REFUSED = FIELDS[6]
MATCHED = FIELDS[7]
SHARE = FIELDS[8]
INTAKE = FIELDS[9]
INDEX_COST = FIELDS[10]
PROBE_COST = FIELDS[11]
READS = FIELDS[12]
WARM = FIELDS[13]
COLD = FIELDS[14]
KEYS_FIELD = FIELDS[15]
DIGEST = FIELDS[16]
BYTES = FIELDS[17]


def build(answers, truth=None, metrics=None, *, state=None, snapshot=b""):
    """Build the 18-field summary for one run."""
    metrics = metrics or {}
    state = state or {}
    truth = truth or {}

    matched = 0
    for hit in answers:
        wanted = truth.get(hit.get("rid"))
        if wanted is None:
            continue
        if int(hit["total"]) == int(wanted[0]) and list(hit["head"]) == list(wanted[1]):
            matched += 1
    compared = sum(1 for hit in answers if truth.get(hit.get("rid")) is not None)
    share = (float(matched) / compared) if compared else 0.0

    digest = hashlib.sha256(snapshot).hexdigest()

    return {
        SEEN: int(state.get("rows_seen", 0)),
        KEPT: int(state.get("accepted", 0)),
        DISCARDED: int(state.get("rejected", 0)),
        REASONS: dict(state.get("reasons", {})),
        PROBES: int(state.get("requests_seen", 0)),
        ANSWERED: len(answers),
        REFUSED: int(state.get("requests_refused", 0)),
        MATCHED: matched,
        SHARE: share,
        INTAKE: int(metrics.get("ingest_ops", 0)),
        INDEX_COST: int(metrics.get("index_ops", 0)),
        PROBE_COST: int(metrics.get("query_ops", 0)),
        READS: int(metrics.get("index_reads", 0)),
        WARM: int(metrics.get("cache_hits", 0)),
        COLD: int(metrics.get("cache_misses", 0)),
        KEYS_FIELD: int(state.get("cells", 0)),
        DIGEST: digest,
        BYTES: len(snapshot),
    }
