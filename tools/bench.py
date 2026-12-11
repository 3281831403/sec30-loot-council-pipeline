"""Print the current value of every counted target next to its threshold.

Run from the repository root::

    python tools/bench.py

The batch is generated here, so the numbers move only when the implementation
moves.  Every line is one target: current value, comparison, threshold, verdict.
The last line repeats the readings in machine readable form.
"""

from __future__ import annotations

import gc
import json
import random
import re
import sys
import tracemalloc
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from lootcouncil import Budget, index, pipeline  # noqa: E402

NAME = "sec30-loot-council-pipeline"
CORPUS = 340
BAD = 14
QUERIES = 30
CAPACITY = 8

LARGE_CORPUS = 3400
LARGE_BAD = 140
LARGE_QUERIES = 300

ACC_MIN = 0.95
QOPS_MAX = 197
QOPS_ONE_MAX = 79
WARM_RATIO_MAX = 0.05
BYTES_MAX = 16294
BUILD_MAX = 1727
LARGE_QOPS_MAX = 2264
LARGE_MEM_MAX = 1921001
ACCEPTED = 326
LARGE_ACCEPTED = 3260

CAPACITIES = (0, 2, 4, 6)

COUNCILS = ('C01', 'C02', 'C03', 'C04', 'C05')
ITEMS = ('I03', 'I05', 'I08', 'I11', 'I13', 'I14')
MEMBERS = ('M0111', 'M0126', 'M0137', 'M0148', 'M0205', 'M0217', 'M0229', 'M0241')

BUCKETS = ITEMS  # the buckets a question may name
BOUNDS = (0, 120, 220, 300)
TAKE_MAX = 32

BAD_LINES = [
    'plain text line',
    '20260601/C03/I08/M0126/3/44/extra',
    '2026041/C03/I08/M0126/3/44',
    '20261340/C03/I08/M0126/3/44',
    '20260601/C3/I08/M0126/3/44',
    '20260601/K03/I08/M0126/3/44',
    '20260601/C03/I8/M0126/3/44',
    '20260601/C03/I123/M0126/3/44',
    '20260601/C03/I08/M126/3/44',
    '20260601/C03/I08/M0126Z/3/44',
    '20260601/C03/I08/M0126/0/44',
    '20260601/C03/I08/M0126/6/44',
    '20260601/C03/I08/M0126/3/0',
    '20260601/C03/I08/M0126/3/101',
]

MALFORMED = BAD_LINES * 2

FIELDS = ('id', 'day', 'council', 'item', 'member', 'rank', 'roll', 'priority',)

EXPECTED_FIELDS = {
    'accepted',
    'rejected',
    'reject_reasons',
    'entries',
    'items',
    'lookups',
    'shown',
    'warm_hits',
    'warm_misses',
    'top_councils',
    'version',
}

CODES = ('bad_fields', 'bad_day', 'bad_council', 'bad_item', 'bad_member', 'bad_rank', 'bad_roll')

BUCKET_KEY = 'item'
BOUND_KEY = 'min_priority'
BOUND_FIELD = 'priority'
SCORE = 'priority'
BUCKET_PLURAL = 'items'
TOP_KEY = 'top_councils'
ROLLUP = 'council'

def make_lines(seed, n):
    """Deterministic batch of well formed 掉落议事记名 records."""
    rng = random.Random(seed)

    def vary(text):
        return text.lower() if rng.random() < 0.10 else text

    out = []
    for _ in range(n):
        out.append("%s/%s/%s/%s/%s/%s" % (str(20260101 + rng.randint(0, 699)), rng.choice(COUNCILS), rng.choice(ITEMS), vary(rng.choice(MEMBERS)), str(rng.randint(1, 5)), str(rng.randint(1, 100))))
    return out


def bad_lines():
    """Broken lines spread over the seven refusal codes."""
    return list(BAD_LINES)


def batch_with_rejects(seed, total, broken):
    """A batch of ``total`` lines that carries ``broken`` broken ones."""
    good = make_lines(seed, total - broken)
    half = len(good) // 2
    noisy = bad_lines() * (broken // len(bad_lines()))
    return good[:half] + noisy + good[half:]


def case_variant(seed, n):
    """The batch with the folded column spelled the other way."""
    out = []
    for line in make_lines(seed, n):
        parts = line.split('/')
        parts[3] = parts[3].lower()
        out.append('/'.join(parts))
    return out


_COUNCIL = re.compile('^C\\d{2}$')
_ITEM = re.compile('^I\\d{2}$')
_MEMBER = re.compile('^M\\d{4}$', re.I)


def score_of(row):
    """Standing of one record, read straight off the printed columns."""
    return 40 * row['rank'] + 11 * (row['roll'] % 13) + (int(row['member'][1:]) % 7)


def parse_reference(lines):
    """Independent reading of a batch, used as ground truth."""
    records = []
    for line in lines:
        parts = line.strip().split('/')
        if len(parts) != 6:
            continue
        day, council, item, member, rank, roll = parts
        if not (day.isdigit() and len(day) <= 8):
            continue
        day = int(day)
        if not 20260101 <= day <= 20261231:
            continue
        if not _COUNCIL.match(council):
            continue
        if not _ITEM.match(item):
            continue
        member = member.upper()
        if not _MEMBER.match(member):
            continue
        if not rank.isdigit():
            continue
        rank = int(rank)
        if not 1 <= rank <= 5:
            continue
        if not roll.isdigit():
            continue
        roll = int(roll)
        if not 1 <= roll <= 100:
            continue
        row = {"id": len(records), 'day': day, 'council': council, 'item': item, 'member': member.upper(), 'rank': rank, 'roll': roll}
        row['priority'] = score_of(row)
        records.append(row)
    return records


def sort_key(row):
    return (-row['priority'], row['roll'], row['id'])


def reference_hits(records, spec):
    hits = [
        {name: row[name] for name in FIELDS}
        for row in records
        if row[BUCKET_KEY] == spec[BUCKET_KEY]
        and row[BOUND_FIELD] >= spec[BOUND_KEY]
    ]
    hits.sort(key=sort_key)
    return hits[: spec["want"]]


def spec_at(bucket, bound, take):
    return {BUCKET_KEY: bucket, BOUND_KEY: bound, "want": take}


def make_specs(seed, n, take=5):
    rng = random.Random(seed)
    return [spec_at(rng.choice(BUCKETS), rng.choice(BOUNDS), take)
            for _ in range(n)]


def f1(got, want):
    got_ids = {hit["id"] for hit in got}
    want_ids = {hit["id"] for hit in want}
    if not want_ids:
        return 1.0 if not got_ids else 0.0
    if not got_ids:
        return 0.0
    common = len(got_ids & want_ids)
    if not common:
        return 0.0
    precision = common / len(got_ids)
    recall = common / len(want_ids)
    return 2 * precision * recall / (precision + recall)


def ids(hits):
    return [hit["id"] for hit in hits]


BAD_SPECS = [
    "not a question",
    None,
    17,
    {},
    {BUCKET_KEY: BUCKETS[0], BOUND_KEY: BOUNDS[1]},
    {BUCKET_KEY: BUCKETS[0], BOUND_KEY: BOUNDS[1], "want": 5, "extra": 1},
    {BUCKET_KEY: "", BOUND_KEY: BOUNDS[1], "want": 5},
    {BUCKET_KEY: "nope", BOUND_KEY: BOUNDS[1], "want": 5},
    {BUCKET_KEY: BUCKETS[0], BOUND_KEY: BOUNDS[1], "want": 0},
    {BUCKET_KEY: BUCKETS[0], BOUND_KEY: BOUNDS[1], "want": TAKE_MAX + 1},
    {BUCKET_KEY: BUCKETS[0], BOUND_KEY: 0 - 1, "want": 5},
    {BUCKET_KEY: BUCKETS[0], BOUND_KEY: 400 + 1, "want": 5},
    {BUCKET_KEY: BUCKETS[0], BOUND_KEY: True, "want": 5},
    {BUCKET_KEY: BUCKETS[0], BOUND_KEY: BOUNDS[1], "want": True},
    {BUCKET_KEY: 7, BOUND_KEY: BOUNDS[1], "want": 5},
]


def warm_specs():
    return [spec_at(BUCKETS[i % 3], BOUNDS[i % 4], 5) for i in range(8)]




def rows():
    out = []
    lines = batch_with_rejects(21, CORPUS, BAD)
    reference = parse_reference(lines)

    budget = Budget()
    state = pipeline.build(lines, capacity=CAPACITY, budget=budget)
    out.append(("intake units", budget.units, "<=", BUILD_MAX))
    report = pipeline.summarize(state)
    out.append(("accepted lines", report.get("accepted", -1), "==", ACCEPTED))
    out.append(("payload bytes", len(index.serialize(state["index"])), "<=", BYTES_MAX))

    asked = pipeline.build(lines, capacity=CAPACITY)
    scores = []
    for spec in make_specs(31, QUERIES):
        scores.append(f1(pipeline.search(asked, spec)["hits"],
                         reference_hits(reference, spec)))
    out.append(("mean overlap", round(sum(scores) / len(scores), 4), ">=", ACC_MIN))
    out.append(("question units", asked["budget"].units, "<=", QOPS_MAX))

    tight = pipeline.build(lines, capacity=CAPACITY)
    for spec in make_specs(32, QUERIES, take=1):
        pipeline.search(tight, spec)
    out.append(("take1 units", tight["budget"].units, "<=", QOPS_ONE_MAX))

    warm = pipeline.build(lines, capacity=CAPACITY)
    specs = warm_specs()
    before = warm["budget"].units
    first = [pipeline.search(warm, spec)["hits"] for spec in specs]
    first_cost = warm["budget"].units - before
    before = warm["budget"].units
    second = [pipeline.search(warm, spec)["hits"] for spec in specs]
    second_cost = warm["budget"].units - before
    out.append(("warm ratio",
                round(0.0 if not first_cost else second_cost / first_cost, 3),
                "<=", WARM_RATIO_MAX))
    wrong = sum(1 for spec, hits in zip(specs, second)
                if ids(hits) != ids(reference_hits(reference, spec)))
    out.append(("warm mismatch", wrong + (0 if first == second else 1), "==", 0))

    large_lines = batch_with_rejects(71, LARGE_CORPUS, LARGE_BAD)
    large_reference = parse_reference(large_lines)
    large = pipeline.build(large_lines, capacity=CAPACITY)
    large_scores = []
    for spec in make_specs(201, LARGE_QUERIES):
        large_scores.append(f1(pipeline.search(large, spec)["hits"],
                               reference_hits(large_reference, spec)))
    out.append(("tenfold overlap",
                round(sum(large_scores) / len(large_scores), 4), ">=", ACC_MIN))
    out.append(("tenfold units", large["budget"].units, "<=", LARGE_QOPS_MAX))

    memory_lines = batch_with_rejects(72, LARGE_CORPUS, LARGE_BAD)
    gc.collect()
    tracemalloc.start()
    memory_state = pipeline.build(memory_lines, capacity=CAPACITY)
    for spec in make_specs(202, 100):
        pipeline.search(memory_state, spec)
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    out.append(("tenfold peak", peak, "<=", LARGE_MEM_MAX))

    faulty = pipeline.build(bad_lines())
    out.append(("faulty refused", pipeline.summarize(faulty).get("rejected", -1),
                "==", BAD))

    probe = pipeline.build(make_lines(22, 80), capacity=CAPACITY)
    leaked = 0
    for spec in BAD_SPECS:
        try:
            if pipeline.search(probe, spec).get("ok"):
                leaked += 1
        except Exception:
            leaked += 1
    out.append(("invalid accepted", leaked, "==", 0))

    one = pipeline.build(make_lines(23, CORPUS), capacity=CAPACITY)
    two = pipeline.build(make_lines(23, CORPUS), capacity=CAPACITY)
    out.append(("same payload",
                1 if index.serialize(one["index"]) == index.serialize(two["index"]) else 0,
                "==", 1))
    out.append(("same summary", 1 if pipeline.text(one) == pipeline.text(two) else 0,
                "==", 1))
    out.append(("summary keys", len(pipeline.summarize(one)), "==", 11))
    return out


def main():
    print("%-22s %14s   %-12s %s" % ("target", "value", "threshold", "verdict"))
    failures = 0
    try:
        measured = rows()
    except Exception as exc:  # pragma: no cover - the shipped build can raise
        print("measurement failed: %r" % (exc,))
        return 1
    metrics = {}
    for name, value, op, limit in measured:
        if op == "<=":
            ok = value <= limit
        elif op == ">=":
            ok = value >= limit
        else:
            ok = value == limit
        failures += 0 if ok else 1
        metrics[name] = value
        print("%-22s %14s   %-12s %s" % (name, value, op + " " + str(limit),
                                         "PASS" if ok else "FAIL"))
    print("\n%d/%d targets met" % (len(measured) - failures, len(measured)))
    print("METRICS " + json.dumps(metrics, sort_keys=True))
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
