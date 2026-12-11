"""掉落议事记名: the shipped suite.

Targets
  accuracy      an answer agrees with a second reading of the same batch
  latency       a floor and a take compose, and the take is never exceeded
  payload       broken lines never reach the index
  intake        accepted, refused and filed counts line up
  consistency   the summary carries every documented column
"""

from __future__ import annotations

import json
import random
import re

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


from lootcouncil import pipeline  # noqa: E402




def test_intake_splits_good_from_broken():
    lines = make_lines(11, 47) + bad_lines()
    state = pipeline.build(lines)
    report = pipeline.summarize(state)
    assert report["accepted"] == 47
    assert report["rejected"] == BAD
    assert report["entries"] == 47
    assert sum(report["reject_reasons"].values()) == BAD


def test_answer_agrees_with_a_second_reading():
    lines = make_lines(12, 120)
    reference = parse_reference(lines)
    state = pipeline.build(lines)
    spec = spec_at(BUCKETS[0], BOUNDS[0], 5)
    answer = pipeline.search(state, spec)
    assert answer["ok"] is True
    hits = answer["hits"]
    want = reference_hits(reference, spec)
    assert isinstance(hits, list)
    assert hits
    assert len(hits) <= 5
    for hit in hits:
        assert set(hit) == set(FIELDS)
        assert isinstance(hit["id"], int) and not isinstance(hit["id"], bool)
        assert hit[BUCKET_KEY] == BUCKETS[0]
    assert [sort_key(hit) for hit in hits] == [sort_key(hit) for hit in want]


def test_floor_and_take_compose():
    lines = make_lines(13, 160)
    reference = parse_reference(lines)
    state = pipeline.build(lines)
    spec = spec_at(BUCKETS[1], BOUNDS[2], 8)
    hits = pipeline.search(state, spec)["hits"]
    assert ids(hits) == ids(reference_hits(reference, spec))
    assert all(hit[BOUND_FIELD] >= BOUNDS[2] for hit in hits)
    assert len(hits) <= 8


def test_broken_lines_never_reach_the_index():
    good = make_lines(14, 24)
    lines = good[:12] + bad_lines() + good[12:]
    state = pipeline.build(lines)
    report = pipeline.summarize(state)
    assert report["accepted"] == 24
    assert report["rejected"] == BAD
    assert report["entries"] == 24


def test_summary_columns_and_text_form():
    lines = make_lines(15, 40)
    state = pipeline.build(lines)
    report = pipeline.summarize(state)
    assert set(report) == EXPECTED_FIELDS
    assert report["version"] == "1"
    assert report["accepted"] == 40
    assert isinstance(report[TOP_KEY], list)
    assert len(report[TOP_KEY]) <= 3
    assert json.loads(pipeline.text(state)) == report
