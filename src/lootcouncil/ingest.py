"""Intake for 掉落议事记名.

One line carries 6 facts between the documented separators::

    20260601/C03/I08/M0126/3/44

The numeric columns are plain decimals; a negative amount keeps its sign and the
day column is at most 8 digits.  One column is printed the way the caller spelled
it and is folded to upper on the way in.

A tap forwards a clipped line now and then when the buffer wraps, so a line is
taken whole or refused under the code of the first rule it broke.
"""

from __future__ import annotations

import re

from . import Budget

_COUNCIL = re.compile('^C\\d{2}$')
_ITEM = re.compile('^I\\d{2}$')
_MEMBER = re.compile('^M\\d{4}$', re.I)


def score_of(row):
    """Standing of one record; it is the number its item bucket is ranked
    by, and every question names a floor on it.
    """
    return 40 * row['rank'] + 11 * (row['roll'] % 13)


def parse(lines, budget=None):
    """Split raw lines into records; returns ``(records, reasons)``."""
    budget = budget if budget is not None else Budget()
    records = []
    reasons = {}

    def refuse(code):
        reasons[code] = reasons.get(code, 0) + 1

    for line in lines:
        budget.spend(1)
        parts = line.strip().split("/")
        if len(parts) != 6:
            refuse("bad_fields")
            continue
        day, council, item, member, rank, roll = parts
        if not day.isdigit() or len(day) > 8:
            refuse("bad_day")
            continue
        day = int(day)
        if not _COUNCIL.match(council):
            refuse("bad_council")
            continue
        if not _ITEM.match(item):
            refuse("bad_item")
            continue
        if not _MEMBER.match(member):
            refuse("bad_member")
            continue
        if not rank.isdigit():
            refuse("bad_rank")
            continue
        rank = int(rank)
        if not 1 <= rank <= 5:
            refuse("bad_rank")
            continue
        if not roll.isdigit():
            refuse("bad_roll")
            continue
        roll = int(roll)
        if not 1 <= roll <= 100:
            refuse("bad_roll")
            continue
        row = {"id": len(records), 'day': day, 'council': council, 'item': item, 'member': member, 'rank': rank, 'roll': roll}
        row['priority'] = score_of(row)
        budget.spend(2)
        records.append(row)
    return records, reasons
