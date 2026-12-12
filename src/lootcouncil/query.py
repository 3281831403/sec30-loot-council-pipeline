"""Question checking and answer assembly.

A question names one item, a floor on the standing and a take.
The check is strict: exactly the three keys, an item shaped like the ones
on the wire, a floor inside the scale and a take inside the documented
window.  A refused question is not a request and moves nothing: no counter,
no budget unit, no cache touch.

Assembly walks the item bucket, already standing-ordered, and stops at the
first record below the floor or once the take is filled.  A question whose
answer is empty scans nothing that counts, so it is charged nothing.
"""

from __future__ import annotations

import re

from . import Budget

TAKE_MAX = 32
PRIORITY_MIN = 0
PRIORITY_MAX = 400

_BUCKET = re.compile('^I\\d{2}$')
_SPEC_KEYS = frozenset(('item', 'min_priority', 'want'))


def _is_int(value):
    # bool is an int subclass; True/False are not valid numbers here.
    return isinstance(value, int) and not isinstance(value, bool)


def check(spec):
    """Return ``(ok, reason)`` for a question."""
    if not isinstance(spec, dict):
        return False, "bad_shape"
    if set(spec) != _SPEC_KEYS:
        return False, "bad_fields"
    item = spec["item"]
    if not isinstance(item, str) or not _BUCKET.match(item):
        return False, "bad_item"
    floor = spec["min_priority"]
    if not _is_int(floor) or not PRIORITY_MIN <= floor <= PRIORITY_MAX:
        return False, "bad_priority"
    want = spec["want"]
    if not _is_int(want) or not 1 <= want <= TAKE_MAX:
        return False, "bad_take"
    return True, ""


def hit_of(row):
    """The copy of a record a caller receives."""
    return {
        "id": row["id"],
        "day": row["day"],
        "council": row["council"],
        "item": row["item"],
        "member": row["member"],
        "rank": row["rank"],
        "roll": row["roll"],
        "priority": row["priority"],
    }


def run(index, cache, spec, budget=None):
    """Assemble the answer for an already checked question."""
    budget = budget if budget is not None else Budget()
    key = (spec['item'], spec['min_priority'], spec['want'])
    cached = cache.fetch(key)
    if cached is not None:
        return cached

    hits = []
    want = spec['want']
    floor = spec['min_priority']
    for row in index["postings"].get(spec['item'], ()):
        if row['priority'] < floor:
            # The bucket is standing-ordered; everything past this point is
            # below the floor too, so there is nothing left to scan.
            break
        budget.spend(1)
        hits.append(hit_of(row))
        if len(hits) == want:
            break

    if hits:
        cache.store(key, hits)
    return hits
