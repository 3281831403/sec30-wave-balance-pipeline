"""Deterministic batch for one scene, generated from a single seed.

The checks and the bench name the same seed and the same sizes, so they see
exactly the same records and probes; the ground truth here never imports the
package under test.
"""

import random

PREFIX = 'sp'
ID_FIELD = 'spawn'
WORD_FIELD = 'archetype'
CODE_FIELD = 'lane'
N1 = 'wave_no'
N2 = 'unit_cost'
N3 = 'count'

WORDS = ('grunt', 'runner', 'brute', 'flyer', 'caster')
CODES = ('left', 'mid', 'right', 'air')
VALUES = {
    'wave_no': (1, 7, 16, 26),
    'unit_cost': (2, 6, 12, 18),
    'count': (1, 5, 12, 30),
}
RANGES = {
    'wave_no': (1, 30),
    'unit_cost': (1, 20),
    'count': (1, 40),
}

FACETS = ('archetype', 'lane', 'wvb', 'ucb', 'thrb')
FACET_POOLS = {
    'archetype': ('grunt', 'runner', 'brute', 'flyer', 'caster'),
    'lane': ('left', 'mid', 'right', 'air'),
    'wvb': ('v0', 'v1', 'v2', 'v3'),
    'ucb': ('u0', 'u1', 'u2', 'u3'),
    'thrb': ('t0', 't1', 't2', 't3'),
}

CMP_KIND = 'thrb'
CMP_EDGES = (12, 40, 90)
CMP_CODES = ('t0', 't1', 't2', 't3')
BANDS = {
    'wvb': ('wave_no', (5, 12, 21), ('v0', 'v1', 'v2', 'v3')),
    'ucb': ('unit_cost', (4, 9, 15), ('u0', 'u1', 'u2', 'u3')),
}

MAX_WANT = 6


def band(value, edges, codes):
    """Code of ``value`` in one banded family."""
    for edge, code in zip(edges, codes):
        if value < edge:
            return code
    return codes[-1]


def canonical(row):
    """Canonical form of one record, worked out without the package."""
    record = {
        ID_FIELD: row[ID_FIELD].strip(),
        WORD_FIELD: str(row[WORD_FIELD]).strip().lower(),
        CODE_FIELD: str(row[CODE_FIELD]).strip().lower(),
    }
    for name in (N1, N2, N3):
        record[name] = int(row[name])
    return record


def key_of(facet, record):
    """Value a canonical record contributes to one family."""
    rule = BANDS.get(facet)
    if rule is not None:
        source, edges, codes = rule
        return band(record[source], edges, codes)
    if facet == CMP_KIND:
        return band(record['count'] * record['unit_cost'], CMP_EDGES, CMP_CODES)
    return record[facet]


def cell_count(rows):
    """Distinct ``(family, value)`` cells a batch produces."""
    cells = set()
    for raw in rows:
        record = canonical(raw)
        for facet in FACETS:
            cells.add((facet, key_of(facet, record)))
    return len(cells)


def probe_form(request):
    """Canonical form of one probe."""
    return {
        "rid": request["rid"].strip(),
        "facet": request["facet"].strip().lower(),
        "key": request["key"].strip().lower(),
        "want": int(request["want"]),
    }


def _cells(rows):
    cells = {facet: {} for facet in FACETS}
    for raw in rows:
        record = canonical(raw)
        for facet in FACETS:
            cells[facet].setdefault(key_of(facet, record), []).append(record[ID_FIELD])
    for facet in FACETS:
        for key in cells[facet]:
            cells[facet][key].sort()
    return cells


def exact_answers(rows, requests):
    """Exact answer for every probe: ``rid -> (total, head)``."""
    cells = _cells(rows)
    out = {}
    for raw in requests:
        request = probe_form(raw)
        ids = cells[request["facet"]].get(request["key"], ())
        out[request["rid"]] = (len(ids), tuple(ids[:request["want"]]))
    return out


def quality(answers, truth):
    """Return ``(correct, accuracy)`` over the answers that carry a truth."""
    correct = 0
    seen = 0
    for answer in answers:
        wanted = truth.get(answer.get("rid"))
        if wanted is None:
            continue
        seen += 1
        if (int(answer["total"]) == int(wanted[0])
                and list(answer["head"]) == list(wanted[1])):
            correct += 1
    return correct, (float(correct) / seen if seen else 0.0)


def make_stream(seed, rows, requests, dirty=0.35, probe_dirty=0.25, focus=None):
    """Return ``(rows, probes)`` for one seed."""
    rnd = random.Random(seed)
    words = WORDS if focus is None else WORDS[:max(1, focus)]
    feed = []
    for position in range(rows):
        row = {
            ID_FIELD: "%s%05d" % (PREFIX, position),
            WORD_FIELD: words[rnd.randrange(len(words))],
            CODE_FIELD: CODES[rnd.randrange(len(CODES))],
        }
        for name in (N1, N2, N3):
            row[name] = VALUES[name][rnd.randrange(len(VALUES[name]))]
        if rnd.random() < dirty:
            shape = rnd.randrange(3)
            if shape == 0:
                row[WORD_FIELD] = row[WORD_FIELD].upper()
            elif shape == 1:
                row[WORD_FIELD] = " " + row[WORD_FIELD].upper() + " "
            else:
                row[CODE_FIELD] = row[CODE_FIELD].upper()
        feed.append(row)
    probes = []
    for position in range(requests):
        facet = FACETS[position % len(FACETS)]
        choices = FACET_POOLS[facet]
        key = choices[rnd.randrange(len(choices))]
        if rnd.random() < probe_dirty:
            key = " " + key.upper() + " "
        probes.append({
            "rid": "q%04d" % position,
            "facet": facet,
            "key": key,
            "want": 1 + position % MAX_WANT,
        })
    return feed, probes


def broken_rows(count):
    """Records a strict reader must refuse."""
    shapes = (
        lambda row: {name: value for name, value in row.items() if name != WORD_FIELD},
        lambda row: dict(row, **{WORD_FIELD: "bad word!"}),
        lambda row: dict(row, **{CODE_FIELD: "notacode"}),
        lambda row: dict(row, **{N1: RANGES[N1][1] + 1}),
        lambda row: dict(row, **{N1: RANGES[N1][0] - 1}),
        lambda row: dict(row, **{N1: str(VALUES[N1][0])}),
        lambda row: dict(row, **{ID_FIELD: "z" * 19}),
        lambda row: dict(row, **{N2: RANGES[N2][1] + 1}),
        lambda row: dict(row, **{N3: RANGES[N3][0] - 1}),
        lambda row: dict(row, **{ID_FIELD: "has space"}),
    )
    out = []
    for position in range(count):
        base = {
            ID_FIELD: "%su%05d" % (PREFIX, position),
            WORD_FIELD: WORDS[0],
            CODE_FIELD: CODES[0],
        }
        base[N1] = VALUES[N1][0]
        base[N2] = VALUES[N2][0]
        base[N3] = VALUES[N3][0]
        out.append(shapes[position % len(shapes)](base))
    return out


def broken_requests(count):
    """Probes a strict reader must refuse."""
    shapes = (
        lambda req: {name: value for name, value in req.items() if name != "facet"},
        lambda req: dict(req, facet="density"),
        lambda req: dict(req, want=0),
        lambda req: dict(req, want=MAX_WANT + 1),
        lambda req: dict(req, want="3"),
        lambda req: dict(req, key=11),
        lambda req: {name: value for name, value in req.items() if name != "rid"},
        lambda req: dict(req, facet=CMP_KIND, key="z9"),
    )
    out = []
    for position in range(count):
        facet = FACETS[position % len(FACETS)]
        base = {"rid": "j%04d" % position, "facet": facet,
                "key": FACET_POOLS[facet][position % len(FACET_POOLS[facet])],
                "want": 3}
        out.append(shapes[position % len(shapes)](base))
    return out
