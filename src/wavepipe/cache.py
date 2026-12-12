"""Bounded LRU store in front of the counters.

Contract
--------
``Cache(index, capacity=DEFAULT_CAPACITY)``
    Store of per-key counters bound to one index.  Capacity ``0`` disables the
    store; capacity ``1`` keeps only the most recently written key.
``lookup(kind, value, meter=None) -> {"n": int, "top": [str, ...]} | None``
    The stored counters, or ``None`` when the entry is absent.  A hit refreshes
    recency.
``store(kind, value, stat, meter=None) -> None``
    Stores ``stat``, evicting the least recently used key past capacity.
``peek(kind, value) -> dict | None``
    Reads without touching counters, metrics or recency.
``clear() -> None``
``entries() -> [(kind, value, n, [rid, ...]), ...]``
    Live entries, in a canonical (family, value) order.
``dump() -> bytes``
    Order-independent encoding of :meth:`entries`.

Keys are the full ``(kind, value)`` pair, so the same value under two families
never collides.
"""

from __future__ import annotations

from collections import OrderedDict

from .index import _cell_prefix, _encode_cell
from .ingest import FACET_VALUES, FACETS, bump

DEFAULT_CAPACITY = 24
HEADER = b"WVC1"


def _varint(number):
    out = bytearray()
    while number >= 0x80:
        out.append((number & 0x7F) | 0x80)
        number >>= 7
    out.append(number)
    return bytes(out)


class Cache:
    """Front store of per-key counters with a hard capacity."""

    def __init__(self, index, capacity=DEFAULT_CAPACITY):
        self._index = index
        self._capacity = max(0, int(capacity))
        self._items = OrderedDict()

    def lookup(self, kind, value, meter=None):
        bump(meter, "query_ops")
        slot = self._items.get((kind, value))
        if slot is None:
            bump(meter, "cache_misses")
            return None
        self._items.move_to_end((kind, value))
        bump(meter, "cache_hits")
        return {"n": slot["n"], "top": list(slot["top"])}

    def store(self, kind, value, stat, meter=None):
        if self._capacity == 0:
            return
        key = (kind, value)
        self._items[key] = {"n": int(stat["n"]), "top": list(stat["top"])}
        self._items.move_to_end(key)
        while len(self._items) > self._capacity:
            self._items.popitem(last=False)

    def peek(self, kind, value):
        slot = self._items.get((kind, value))
        return None if slot is None else {"n": slot["n"], "top": list(slot["top"])}

    def clear(self):
        self._items.clear()

    def entries(self):
        def rank(item):
            kind, value = item[0]
            kind_rank = FACETS.index(kind) if kind in FACETS else len(FACETS)
            pool = FACET_VALUES.get(kind, ())
            value_rank = pool.index(value) if value in pool else len(pool)
            return (kind_rank, value_rank, str(value))

        ordered = sorted(self._items.items(), key=rank)
        return [(kind, value, slot["n"], list(slot["top"]))
                for (kind, value), slot in ordered]

    def dump(self, meter=None):
        """Canonical byte encoding; independent of insertion/recency order."""
        out = bytearray(HEADER)
        out += _varint(len(self._items))
        for kind, value, n, top in self.entries():
            kind_code = FACETS.index(kind) if kind in FACETS else 255
            out.append(kind_code)
            pool = FACET_VALUES.get(kind, ())
            out.append(pool.index(value) if value in pool else 255)
            out += _varint(n)
            prefix, width = _cell_prefix(top)
            out += _encode_cell(top, prefix, width)
        return bytes(out)
