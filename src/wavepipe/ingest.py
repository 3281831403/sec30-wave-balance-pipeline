"""Intake for the 波次投放平衡 pipeline.

Contract
--------
``SCHEMA``
    Record fields, in order: (`spawn`, `archetype`, `lane`, `wave_no`, `unit_cost`, `count`).
``FACETS``
    The queryable families: (`archetype`, `lane`, `wvb`, `ucb`, `thrb`).
``normalize_record(raw, meter=None) -> dict``
    Copied record with the keys in :data:`SCHEMA`.
``normalize_request(raw, meter=None) -> dict``
    Copied probe with ``rid``, ``facet``, ``key`` and ``want``.
``ingest_batch(rows, meter=None)`` / ``request_batch(requests, meter=None)``
    Split one batch into the records that carry every field and the ones that
    do not, keeping the position of every refusal.

Cost model
----------
A field costs one ``ingest_ops`` unit.
"""

from __future__ import annotations

SCHEMA = ('spawn', 'archetype', 'lane', 'wave_no', 'unit_cost', 'count')
FACETS = ('archetype', 'lane', 'wvb', 'ucb', 'thrb')
MAX_HEAD = 6
MAX_ID = 18
ID_FIELD = 'spawn'
WORDS = ('archetype', 'lane')
NUMBERS = ('wave_no', 'unit_cost', 'count')



class Rejected(ValueError):
    """Raised when a raw 投放 cannot be read."""


def bump(meter, key, n=1):
    """Add ``n`` to ``meter[key]`` when a meter is supplied."""
    if meter is not None:
        meter[key] = meter.get(key, 0) + n


def normalize_record(raw, meter=None):
    """Copy one raw record, keeping its spelled fields textual."""
    if not isinstance(raw, dict):
        bump(meter, "ingest_ops", len(SCHEMA))
        raise Rejected("not-a-mapping")
    out = {}
    for name in SCHEMA:
        bump(meter, "ingest_ops")
        if name not in raw:
            raise Rejected("missing:" + name)
        value = raw[name]
        if name in WORDS and not isinstance(value, str):
            raise Rejected("bad:" + name)
        if name in NUMBERS:
            if isinstance(value, bool) or not isinstance(value, int):
                raise Rejected("bad:" + name)
        if isinstance(value, str):
            value = value.strip().lower()
        out[name] = value
    return out


def normalize_request(raw, meter=None):
    """Copy one raw probe field by field."""
    if not isinstance(raw, dict):
        raise Rejected("not-a-mapping")
    return {
        "rid": raw.get("rid"),
        "facet": raw.get("facet"),
        "key": raw.get("key"),
        "want": raw.get("want"),
    }


def ingest_batch(rows, meter=None):
    """Read a batch of records, keeping the ones that carry every field."""
    accepted = []
    rejected = []
    for position, raw in enumerate(rows):
        try:
            accepted.append(normalize_record(raw, meter))
        except Rejected as exc:
            rejected.append({"index": position, "reason": str(exc)})
    return {"accepted": accepted, "rejected": rejected}


def request_batch(requests, meter=None):
    """Read a batch of probes, keeping the ones that carry every field."""
    accepted = []
    rejected = []
    for position, raw in enumerate(requests):
        try:
            accepted.append(normalize_request(raw, meter))
        except Rejected as exc:
            rejected.append({"index": position, "reason": str(exc)})
    return {"accepted": accepted, "rejected": rejected}
