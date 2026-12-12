"""A few counters per family and value.

Contract
--------
``KINDS``
    The families this index counts.
``key_of(kind, record) -> str``
    The value one canonical record contributes to one family.
``TOP``
    Number of leading identifiers a key keeps.
``Index.add(record, meter=None) -> None``
    Folds one record into the counters.
``Index.examine(kind, value, meter=None) -> {"n": int, "top": [str, ...]}``
    Hit count and leading identifiers for that key.
``Index.entries() -> int`` / ``Index.keys() -> list``
    Number of stored keys and the key list.
``Index.dump() -> bytes`` / ``Index.load(data) -> Index``
    Order-independent compact encoding of the whole stored state.
"""

from __future__ import annotations

from .ingest import FACET_VALUES, FACETS, ID_FIELD, bump

KINDS = FACETS
TOP = 6
HEADER = b"WVP1"

BANDS = {
    'wvb': ('wave_no', (5, 12, 21), ('v0', 'v1', 'v2', 'v3')),
    'ucb': ('unit_cost', (4, 9, 15), ('u0', 'u1', 'u2', 'u3')),
}
CMP_EDGES = (12, 40, 90)
CMP_CODES = ('t0', 't1', 't2', 't3')
CMP_KIND = 'thrb'

# Identifier encoding markers.
_ID_FULL = 0xFF  # whole id stored as a length-prefixed string


def _band(value, edges, codes):
    for edge, code in zip(edges, codes):
        if value < edge:
            return code
    return codes[-1]


def key_of(kind, record):
    """Value a canonical record contributes to ``kind``."""
    rule = BANDS.get(kind)
    if rule is not None:
        source, edges, codes = rule
        return _band(record[source], edges, codes)
    if kind == CMP_KIND:
        return _band(record['count'] * record['unit_cost'], CMP_EDGES, CMP_CODES)
    return record[kind]


def _offer(top, rid):
    """Keep the smallest leading identifiers, capped at :data:`TOP`."""
    if rid in top:
        return
    if len(top) < TOP:
        top.append(rid)
        top.sort()
    elif rid < top[-1]:
        top[-1] = rid
        top.sort()


def _encode_varint(number):
    """Unsigned LEB128."""
    out = bytearray()
    while number >= 0x80:
        out.append((number & 0x7F) | 0x80)
        number >>= 7
    out.append(number)
    return bytes(out)


def _decode_varint(data, pos):
    result = 0
    shift = 0
    while True:
        byte = data[pos]
        pos += 1
        result |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return result, pos
        shift += 7


def _split_identifier(rid):
    """Split ``sp00123`` into its alphabetic prefix, numeric value and width."""
    split = 0
    while split < len(rid) and not rid[split].isdigit():
        split += 1
    prefix, tail = rid[:split], rid[split:]
    if tail and tail.isdigit():
        return prefix, int(tail), len(tail)
    return None, None, 0


def _cell_prefix(top):
    """Common alphabetic prefix shared by every numeric id in a cell."""
    prefixes = set()
    widths = set()
    for rid in top:
        prefix, number, width = _split_identifier(rid)
        if prefix is None:
            return None, 0
        prefixes.add(prefix)
        widths.add(width)
    if len(prefixes) == 1 and len(widths) == 1:
        return next(iter(prefixes)), next(iter(widths))
    return None, 0


def _encode_cell(top, prefix, width):
    """Encode a sorted id list with one shared prefix and delta suffixes."""
    out = bytearray()
    out.append(len(prefix) if prefix is not None else _ID_FULL)
    if prefix is not None:
        out += prefix.encode("utf-8")
        out.append(width)
    out.append(len(top))
    previous = 0
    for rid in top:
        parsed, number, _width = _split_identifier(rid)
        if prefix is not None and parsed == prefix:
            out += _encode_varint(number - previous)
            previous = number
        else:
            out.append(_ID_FULL)
            raw = rid.encode("utf-8")
            out += _encode_varint(len(raw))
            out += raw
    return bytes(out)


def _decode_cell(data, pos):
    marker = data[pos]
    pos += 1
    if marker == _ID_FULL:
        prefix, width = None, 0
    else:
        prefix = data[pos:pos + marker].decode("utf-8")
        pos += marker
        width = data[pos]
        pos += 1
    top_len = data[pos]
    pos += 1
    top = []
    previous = 0
    for _ in range(top_len):
        if data[pos] == _ID_FULL:
            pos += 1
            length, pos = _decode_varint(data, pos)
            top.append(data[pos:pos + length].decode("utf-8"))
            pos += length
            continue
        delta, pos = _decode_varint(data, pos)
        previous += delta
        top.append(prefix + str(previous).zfill(width))
    return top, pos


class Index:
    """Counters keyed by ``(family, value)``."""

    def __init__(self):
        # cell -> [n, [leading ids]]
        self._stats = {}

    def add(self, record, meter=None):
        for kind in KINDS:
            bump(meter, "index_ops")
            value = key_of(kind, record)
            cell = self._stats.get((kind, value))
            if cell is None:
                bump(meter, "index_ops")
                cell = [0, []]
                self._stats[(kind, value)] = cell
            cell[0] += 1
            _offer(cell[1], record[ID_FIELD])

    def examine(self, kind, value, meter=None):
        bump(meter, "index_reads")
        cell = self._stats.get((kind, value))
        if cell is None:
            return {"n": 0, "top": []}
        return {"n": cell[0], "top": list(cell[1])}

    def entries(self):
        return len(self._stats)

    def keys(self):
        return list(self._stats)

    def dump(self, meter=None):
        """Compact, order-independent encoding of every counter cell."""
        out = bytearray(HEADER)
        out.append(len(KINDS))
        for kind in KINDS:
            pool = FACET_VALUES[kind]
            present = 0
            cells = []
            for value_index, value in enumerate(pool):
                cell = self._stats.get((kind, value))
                if cell is None:
                    continue
                present |= 1 << value_index
                cells.append(cell)
            out.append(present)
            out += _encode_varint(len(cells))
            for cell in cells:
                out += _encode_varint(cell[0])
                prefix, width = _cell_prefix(cell[1])
                out += _encode_cell(cell[1], prefix, width)
        return bytes(out)

    @classmethod
    def load(cls, data):
        if not data.startswith(HEADER):
            raise ValueError("bad index header")
        pos = len(HEADER)
        kind_count = data[pos]
        pos += 1
        instance = cls()
        for kind_index in range(kind_count):
            kind = KINDS[kind_index]
            pool = FACET_VALUES[kind]
            present = data[pos]
            pos += 1
            cell_count, pos = _decode_varint(data, pos)
            seen = 0
            for value_index in range(len(pool)):
                if not present & (1 << value_index):
                    continue
                n, pos = _decode_varint(data, pos)
                top, pos = _decode_cell(data, pos)
                instance._stats[(kind, pool[value_index])] = [n, top]
                seen += 1
            if seen != cell_count:
                raise ValueError("bad index cell count")
        if pos != len(data):
            raise ValueError("trailing index bytes")
        return instance
