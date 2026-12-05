import pytest
from helpers import CLEAN, at, balanced, bump, edit, get, record, run

from nacha_lint.builder import FileSettings, Payment, build_ach
from nacha_lint.checks import HASH_MODULUS
from nacha_lint.demo import RDFI_ROUTINGS, SETTINGS

BATCH_CONTROLS = [13, 18, 24]
BATCH_FIELDS = [
    ("entry_addenda_count", "NL020"),
    ("entry_hash", "NL021"),
    ("total_debit", "NL022"),
    ("total_credit", "NL023"),
]
FILE_FIELDS = [
    ("batch_count", "NL027"),
    ("block_count", "NL028"),
    ("entry_addenda_count", "NL029"),
    ("entry_hash", "NL030"),
    ("total_debit", "NL031"),
    ("total_credit", "NL032"),
]


@pytest.mark.parametrize("delta", [1, 7])
@pytest.mark.parametrize("line_no", BATCH_CONTROLS)
@pytest.mark.parametrize(("key", "cid"), BATCH_FIELDS)
def test_batch_control_mismatch(key, cid, line_no, delta):
    f = record(CLEAN, line_no).field(key)
    report = run(bump(CLEAN, line_no, key, delta))
    assert at(report, cid) == [(line_no, f.start)]
    row = next(r for r in report.totals if r.check_id == cid and r.line == line_no)
    assert not row.ok


@pytest.mark.parametrize(("key", "cid"), FILE_FIELDS)
def test_file_control_mismatch(key, cid):
    f = record(CLEAN, 25).field(key)
    report = run(bump(CLEAN, 25, key, 1))
    assert at(report, cid) == [(25, f.start)]


@pytest.mark.parametrize(("key", "cid"), BATCH_FIELDS + FILE_FIELDS)
def test_totals_clean(key, cid):
    report = run(CLEAN)
    assert report.by_id(cid) == []
    assert all(r.ok for r in report.totals)


def test_totals_rows_cover_every_control_field():
    rows = run(CLEAN).totals
    assert len(rows) == 3 * 4 + 6
    assert {r.scope for r in rows} == {"Batch 1", "Batch 2", "Batch 3", "File"}


def test_amount_change_without_control_update_is_caught_twice():
    text = bump(CLEAN, 5, "amount", 100)
    report = run(text)
    assert at(report, "NL023") == [(13, 33)]
    assert at(report, "NL032") == [(25, 44)]


def test_message_shows_stated_and_computed_dollars():
    report = run(bump(CLEAN, 13, "total_credit", 1000))
    msg = report.by_id("NL023")[0].message
    assert "$23,104.59" in msg and "$23,094.59" in msg


# ---- entry hash ----------------------------------------------------------------------
def test_entry_hash_is_sum_of_8_digit_rdfi_without_check_digit():
    rdfis = [int(get(CLEAN, n, "rdfi")) for n in (3, 5, 6, 7, 8, 9, 10, 11, 12)]
    assert get(CLEAN, 13, "entry_hash") == f"{sum(rdfis) % HASH_MODULUS:010d}"


def _many(n: int, routing: str) -> str:
    payments = [Payment(f"PAYEE {i}", routing, f"{i:08d}", "checking", "credit", 100, id_number=f"ID{i:05d}") for i in range(n)]
    return build_ach(payments, SETTINGS)


def test_entry_hash_overflow_keeps_rightmost_10_digits():
    # 1,100 entries x 09990011 = 10,989,012,100: eleven digits, so the stored hash is 0989012100.
    text = _many(1100, RDFI_ROUTINGS[0])
    assert 1100 * 9990011 == 10_989_012_100
    batch_control = next(line for line in text.splitlines() if line.startswith("8"))
    file_control = next(line for line in text.splitlines() if line.startswith("9") and line != "9" * 94)
    assert batch_control[10:20] == "0989012100"
    assert file_control[21:31] == "0989012100"
    report = run(text)
    assert report.findings == []
    assert report.stats["entry_hash"] == 989012100


def test_entry_hash_overflow_wrong_if_not_truncated_from_the_left():
    text = _many(1100, RDFI_ROUTINGS[0])
    lines = text.splitlines()
    i = next(k for k, line in enumerate(lines) if line.startswith("8"))
    # store the leftmost 10 digits instead of the rightmost: a classic bug
    lines[i] = lines[i][:10] + "1098901210" + lines[i][20:]
    report = run("\n".join(lines) + "\n")
    assert at(report, "NL021") == [(i + 1, 11)]


def test_file_hash_is_sum_of_all_entries_mod_10_digits():
    report = run(CLEAN)
    total = sum(int(e.record.get("rdfi")) for b in report.ach.batches for e in b.entries)
    assert report.stats["entry_hash"] == total % HASH_MODULUS


# ---- service class -------------------------------------------------------------------
def test_nl024_debit_in_credit_only_batch():
    text = balanced(edit(CLEAN, 5, "transaction_code", "27"))
    assert at(run(text), "NL024") == [(5, 2)]


def test_nl024_credit_in_debit_only_batch():
    text = balanced(edit(CLEAN, 15, "transaction_code", "22"))
    assert at(run(text), "NL024") == [(15, 2)]


@pytest.mark.parametrize("code", ["22", "27", "32", "37"])
def test_mixed_batch_200_accepts_both_directions(code):
    text = edit(CLEAN, 14, "service_class", "200")
    text = edit(text, 18, "service_class", "200")
    text = balanced(edit(text, 15, "transaction_code", code))
    report = run(text)
    assert report.by_id("NL024") == []
    assert report.findings == []


@pytest.mark.parametrize("sc", ["230", "000", "280", "999"])
def test_nl033_unknown_service_class(sc):
    text = edit(edit(CLEAN, 2, "service_class", sc), 13, "service_class", sc)
    assert at(run(text), "NL033") == [(2, 2)]


# ---- header vs control -----------------------------------------------------------------
@pytest.mark.parametrize(
    ("key", "value"),
    [("service_class", "200"), ("company_id", "9000000002"), ("odfi", "09990002"), ("batch_number", "0000009")],
)
def test_nl025_control_disagrees_with_header(key, value):
    f = record(CLEAN, 13).field(key)
    report = run(edit(CLEAN, 13, key, value))
    assert at(report, "NL025") == [(13, f.start)]


def test_nl025_clean():
    assert run(CLEAN).by_id("NL025") == []


# ---- batch numbers -------------------------------------------------------------------------
@pytest.mark.parametrize("number", ["0000001", "0000000"])
def test_nl026_batch_numbers_not_ascending(number):
    text = edit(edit(CLEAN, 14, "batch_number", number), 18, "batch_number", number)
    assert at(run(text), "NL026") == [(14, 88)]


def test_batch_numbers_may_skip():
    text = edit(edit(CLEAN, 19, "batch_number", "0000010"), 24, "batch_number", "0000010")
    assert run(text).findings == []


def test_block_count_counts_padded_lines():
    report = run(CLEAN)
    assert report.stats["lines"] == 30
    assert report.stats["blocks"] == 3


def test_file_settings_round_trip_dates():
    assert isinstance(SETTINGS, FileSettings)
    assert get(CLEAN, 1, "file_creation_date") == "260302"
    assert get(CLEAN, 2, "effective_date") == "260303"
