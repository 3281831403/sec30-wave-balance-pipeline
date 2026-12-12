"""Intake for the 波次投放平衡 pipeline.

Contract
--------
``SCHEMA``
    Record fields, in order: (`spawn`, `archetype`, `lane`, `wave_no`, `unit_cost`, `count`).
``FACETS``
    The queryable families: (`archetype`, `lane`, `wvb`, `ucb`, `thrb`).
``FACET_VALUES``
    The legal key of every queryable family.
``RANGES``
    Inclusive legal range of every numeric record field.
``normalize_record(raw, meter=None) -> dict``
    Copied record with the keys in :data:`SCHEMA`, or raises :class:`Rejected`
    carrying a stable, countable reason.
``normalize_request(raw, meter=None) -> dict``
    Copied probe with ``rid``, ``facet``, ``key`` and ``want``, or raises
    :class:`Rejected`.
``ingest_batch(rows, meter=None)`` / ``request_batch(requests, meter=None)``
    Split one batch into the records (probes) that pass the strict reader and
    the ones that do not, keeping the position of every refusal.

Cost model
----------
Every field that is read costs one ``ingest_ops`` unit; a rejected record is
only charged for the fields inspected up to the failure.
"""

from __future__ import annotations

SCHEMA = ('spawn', 'archetype', 'lane', 'wave_no', 'unit_cost', 'count')
FACETS = ('archetype', 'lane', 'wvb', 'ucb', 'thrb')
MAX_HEAD = 6
MAX_ID = 18
ID_FIELD = 'spawn'
WORDS = ('archetype', 'lane')
NUMBERS = ('wave_no', 'unit_cost', 'count')

# Inclusive legal ranges of the numeric fields.
RANGES = {
    'wave_no': (1, 30),
    'unit_cost': (1, 20),
    'count': (1, 40),
}

# Every legal key per queryable family.
FACET_VALUES = {
    'archetype': ('grunt', 'runner', 'brute', 'flyer', 'caster'),
    'lane': ('left', 'mid', 'right', 'air'),
    'wvb': ('v0', 'v1', 'v2', 'v3'),
    'ucb': ('u0', 'u1', 'u2', 'u3'),
    'thrb': ('t0', 't1', 't2', 't3'),
}


class Rejected(ValueError):
    """Raised when a raw 投放 or probe cannot be read."""


def bump(meter, key, n=1):
    """Add ``n`` to ``meter[key]`` when a meter is supplied."""
    if meter is not None:
        meter[key] = meter.get(key, 0) + n


def _clean_word(value):
    """Canonical spelling of a textual field: trimmed and lower-cased."""
    return value.strip().lower()


def _check_identifier(value, meter):
    bump(meter, "ingest_ops")
    if not isinstance(value, str):
        raise Rejected("bad:spawn")
    text = value.strip()
    if not text or len(text) > MAX_ID or any(ch.isspace() for ch in text):
        raise Rejected("bad:spawn")
    return text


def _check_word(name, value, meter):
    bump(meter, "ingest_ops")
    if not isinstance(value, str):
        raise Rejected("bad:" + name)
    text = value.strip().lower()
    if text not in FACET_VALUES[name]:
        raise Rejected("bad:" + name)
    return text


def _check_number(name, value, meter):
    bump(meter, "ingest_ops")
    if isinstance(value, bool) or not isinstance(value, int):
        raise Rejected("bad:" + name)
    low, high = RANGES[name]
    if value < low or value > high:
        raise Rejected("bad:" + name)
    return value


def normalize_record(raw, meter=None):
    """Read one raw record strictly; return its canonical copy or refuse it."""
    if not isinstance(raw, dict):
        raise Rejected("not-a-mapping")
    out = {}
    out['spawn'] = _check_identifier(raw.get('spawn'), meter)
    if 'archetype' not in raw:
        bump(meter, "ingest_ops")
        raise Rejected("missing:archetype")
    out['archetype'] = _check_word('archetype', raw['archetype'], meter)
    if 'lane' not in raw:
        bump(meter, "ingest_ops")
        raise Rejected("missing:lane")
    out['lane'] = _check_word('lane', raw['lane'], meter)
    for name in NUMBERS:
        if name not in raw:
            bump(meter, "ingest_ops")
            raise Rejected("missing:" + name)
        out[name] = _check_number(name, raw[name], meter)
    return out


def normalize_request(raw, meter=None):
    """Read one raw probe strictly; return its canonical copy or refuse it."""
    if not isinstance(raw, dict):
        raise Rejected("not-a-mapping")

    rid = raw.get("rid")
    if not isinstance(rid, str) or not rid.strip():
        raise Rejected("bad:rid")
    rid = rid.strip()

    facet = raw.get("facet")
    if not isinstance(facet, str):
        raise Rejected("bad:facet")
    facet = facet.strip().lower()
    if facet not in FACET_VALUES:
        raise Rejected("bad:facet")

    key = raw.get("key")
    if not isinstance(key, str):
        raise Rejected("bad:key")
    key = key.strip().lower()
    if key not in FACET_VALUES[facet]:
        raise Rejected("bad:key")

    want = raw.get("want")
    if isinstance(want, bool) or not isinstance(want, int):
        raise Rejected("bad:want")
    if want < 1 or want > MAX_HEAD:
        raise Rejected("bad:want")

    return {"rid": rid, "facet": facet, "key": key, "want": want}


def ingest_batch(rows, meter=None):
    """Read a batch of records, splitting accepted rows from refusals."""
    accepted = []
    rejected = []
    for position, raw in enumerate(rows):
        try:
            accepted.append(normalize_record(raw, meter))
        except Rejected as exc:
            rejected.append({"index": position, "reason": str(exc)})
    return {"accepted": accepted, "rejected": rejected}


def request_batch(requests, meter=None):
    """Read a batch of probes, splitting accepted probes from refusals."""
    accepted = []
    rejected = []
    seen_rids = set()
    for position, raw in enumerate(requests):
        try:
            probe = normalize_request(raw, meter)
        except Rejected as exc:
            rejected.append({"index": position, "reason": str(exc)})
            continue
        if probe["rid"] in seen_rids:
            rejected.append({"index": position, "reason": "duplicate:rid"})
            continue
        seen_rids.add(probe["rid"])
        accepted.append(probe)
    return {"accepted": accepted, "rejected": rejected}
