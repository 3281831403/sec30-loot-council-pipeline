'''Run summary.

The summary carries exactly the eleven documented columns: the intake
counts, the refusal breakdown, the index and question counters, the store
counters, the busiest council values and the schema version.  The text form
is the same document with sorted keys and no clock value, so two runs of the
same batch render byte for byte identically.
'''

from __future__ import annotations

import json

VERSION = "1"
_TOP_N = 3


def _top_councils(records):
    counts = {}
    for row in records:
        council = row["council"]
        counts[council] = counts.get(council, 0) + 1
    ordered = sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))
    return [
        {"council": council, "count": count}
        for council, count in ordered[:_TOP_N]
    ]


def build(state):
    """Collect the counters for a run."""
    stats = state["stats"]
    cache_stats = state["cache"].stats()
    records = state["records"]
    return {
        "accepted": int(stats.get("accepted", 0)),
        "rejected": int(stats.get("rejected", 0)),
        "reject_reasons": dict(stats.get("reject_reasons", {})),
        "entries": len(records),
        "items": len(state["index"]["vocab"]),
        "lookups": int(stats.get("requests", 0)),
        "shown": int(stats.get("hits", 0)),
        "warm_hits": int(cache_stats["hits"]),
        "warm_misses": int(cache_stats["misses"]),
        "top_councils": _top_councils(records),
        "version": VERSION,
    }


def render(report):
    """Render a summary as deterministic text."""
    return json.dumps(report, sort_keys=True, separators=(",", ":"))
