"""item postings over accepted records.

A question names one item, so every record is filed under the item it
names.  Each bucket is ordered by standing (priority descending, then the
roll and id tie breakers), so a reader may stop as soon as the floor is
crossed or the take is filled.

The payload is one JSON document: rows are positional arrays, the repeated
council/item/member strings are filed in short vocabularies and the item
table is the only map.  The document carries no clock value, so the same
batch serializes byte for byte the same on every run.
"""

from __future__ import annotations

import json

from . import Budget

_MAGIC = 'LC1'
_FIELDS = ('id', 'day', 'council', 'item', 'member', 'rank', 'roll',
           'priority')


def bucket_of(row):
    """The item one record belongs to."""
    return row['item']


def rank_key(row):
    """Ordering key of one record: the standing first, then the tie breakers."""
    return (-row['priority'], row['roll'], row['id'])


def build(records, budget=None):
    """File every record under its item; one unit per record and per
    filing.  Buckets leave the build already standing-ordered.
    """
    budget = budget if budget is not None else Budget()
    postings = {}
    for row in records:
        budget.spend(1)
        bucket = bucket_of(row)
        budget.spend(1)
        postings.setdefault(bucket, []).append(row)
    for bucket_rows in postings.values():
        bucket_rows.sort(key=rank_key)
    return {
        "records": records,
        "postings": postings,
        "vocab": sorted(postings),
    }


def serialize(index):
    """Write the index out as deterministic, compact bytes."""
    records = index["records"]
    councils = sorted({row["council"] for row in records})
    items = sorted({row["item"] for row in records})
    members = sorted({row["member"] for row in records})
    council_code = {name: i for i, name in enumerate(councils)}
    item_code = {name: i for i, name in enumerate(items)}
    member_code = {name: i for i, name in enumerate(members)}

    # Rows are positional arrays over _FIELDS, with the three string
    # columns replaced by their vocabulary codes.
    rows = [
        [
            row["id"],
            row["day"],
            council_code[row["council"]],
            item_code[row["item"]],
            member_code[row["member"]],
            row["rank"],
            row["roll"],
            row["priority"],
        ]
        for row in records
    ]
    # Ids are the record positions, so a posting is just an id list.
    postings = {
        bucket: [row["id"] for row in bucket_rows]
        for bucket, bucket_rows in index["postings"].items()
    }
    payload = {
        "m": _MAGIC,
        "f": list(_FIELDS),
        "vc": councils,
        "vi": items,
        "vm": members,
        "r": rows,
        "p": postings,
    }
    return json.dumps(payload, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")


def deserialize(data):
    """Rebuild an index from :func:`serialize` output."""
    payload = json.loads(data.decode("utf-8"))
    if payload.get("m") != _MAGIC:
        raise ValueError("unknown index payload")
    names = list(payload["f"])
    councils = payload["vc"]
    items = payload["vi"]
    members = payload["vm"]
    string_cols = {"council": councils, "item": items, "member": members}

    records = []
    for encoded in payload["r"]:
        row = dict(zip(names, encoded))
        for col, vocab in string_cols.items():
            row[col] = vocab[row[col]]
        records.append(row)

    by_id = {row["id"]: row for row in records}
    postings = {
        bucket: [by_id[rid] for rid in rids]
        for bucket, rids in payload["p"].items()
    }
    return {
        "records": records,
        "postings": postings,
        "vocab": sorted(postings),
    }
