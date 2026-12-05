import datetime as dt

import pytest
from helpers import CLEAN, run

from nacha_lint.builder import (
    BuildError,
    FileSettings,
    Payment,
    an,
    build_ach,
    num,
    pad_lines,
    read_payments_csv,
    rebalance,
)
from nacha_lint.demo import ODFI_ROUTING, RDFI_ROUTINGS, SETTINGS, payments_csv
from nacha_lint.model import split_lines

HEAD = "name,routing,account,account_type,direction,amount\n"
R = RDFI_ROUTINGS[0]


def build(rows: str, **overrides) -> str:
    settings = SETTINGS if not overrides else FileSettings(**{**SETTINGS.__dict__, **overrides})
    return build_ach(read_payments_csv(HEAD + rows), settings)


def test_demo_csv_round_trips_clean():
    text = build_ach(read_payments_csv(payments_csv()), SETTINGS)
    assert text == CLEAN
    assert run(text).findings == []


@pytest.mark.parametrize("n", [1, 2, 5, 6, 7, 8, 15, 16, 25, 100])
def test_round_trip_any_size_is_clean_and_padded(n):
    rows = "".join(f"P{i},{R},{1000 + i},checking,credit,{i}.{i % 100:02d}\n" for i in range(1, n + 1))
    text = build(rows)
    lines = split_lines(text)
    assert len(lines) % 10 == 0
    assert all(len(line) == 94 for line in lines)
    assert run(text).findings == []


@pytest.mark.parametrize(
    ("account_type", "direction", "prenote", "code"),
    [
        ("checking", "credit", False, "22"),
        ("checking", "credit", True, "23"),
        ("checking", "debit", False, "27"),
        ("checking", "debit", True, "28"),
        ("savings", "credit", False, "32"),
        ("savings", "credit", True, "33"),
        ("savings", "debit", False, "37"),
        ("savings", "debit", True, "38"),
    ],
)
def test_transaction_code_from_account_and_direction(account_type, direction, prenote, code):
    p = Payment("X", R, "1", account_type, direction, 0 if prenote else 1, prenote=prenote)
    assert p.transaction_code == code
    if not prenote:
        text = build(f"X,{R},1,{account_type},{direction},1.00\n")
        assert text.splitlines()[2][1:3] == code


@pytest.mark.parametrize(("directions", "service_class"), [(["credit"], "220"), (["debit"], "225"), (["credit", "debit"], "200")])
def test_service_class_from_directions(directions, service_class):
    rows = "".join(f"P{i},{R},{i + 1},checking,{d},1.00\n" for i, d in enumerate(directions))
    text = build(rows)
    assert text.splitlines()[1][1:4] == service_class
    assert run(text).findings == []


def test_batches_grouped_by_batch_and_sec_columns():
    rows = (
        "name,routing,account,account_type,direction,amount,batch,sec\n"
        f"A,{R},1,checking,credit,1.00,1,PPD\n"
        f"B,{R},2,checking,debit,2.00,2,CCD\n"
        f"C,{R},3,checking,credit,3.00,1,PPD\n"
    )
    text = build_ach(read_payments_csv(rows), SETTINGS)
    report = run(text)
    assert report.findings == []
    assert [len(b.entries) for b in report.ach.batches] == [2, 1]
    assert [b.sec_code for b in report.ach.batches] == ["PPD", "CCD"]


def test_ctx_entry_with_many_addenda():
    rows = (
        "name,routing,account,account_type,direction,amount,sec,addenda\n"
        + f"V,{R},9,checking,credit,10.00,CTX,{'|'.join(f'REF {i}' for i in range(12))}\n"
    )
    report = run(build_ach(read_payments_csv(rows), SETTINGS))
    assert report.findings == []
    assert report.ach.batches[0].entries[0].record.get("addenda_count") == "0012"


def test_trace_numbers_use_odfi_and_ascend():
    report = run(CLEAN)
    traces = [e.record.get("trace") for b in report.ach.batches for e in b.entries]
    assert traces == sorted(traces)
    assert all(t.startswith(ODFI_ROUTING[:8]) for t in traces)


def test_whitespace_and_case_in_csv_tolerated():
    rows = f"  Name A ,{R}, 12 ,Checking,CREDIT, 5.00 \n"
    payments = read_payments_csv(HEAD + rows)
    assert payments[0].name == "Name A"
    assert payments[0].amount_cents == 500
    assert payments[0].account_type == "checking"


@pytest.mark.parametrize(
    ("rows", "message"),
    [
        (f"X,{R},1,checking,credit,abc\n", "not a number"),
        (f"X,{R},1,checking,credit,-1\n", "negative"),
        (f"X,{R},1,checking,credit,1.001\n", "decimal places"),
        (f"X,{R},1,brokerage,credit,1\n", "account_type"),
        (f"X,{R},1,checking,sideways,1\n", "direction"),
        ("X,099900010,1,checking,credit,1\n", "check digit"),
        ("X,12345,1,checking,credit,1\n", "check digit"),
        (f"X,{R},,checking,credit,1\n", "account is blank"),
        ("", "no payment rows"),
    ],
)
def test_csv_errors(rows, message):
    with pytest.raises(BuildError, match=message):
        read_payments_csv(HEAD + rows)


def test_csv_missing_column():
    with pytest.raises(BuildError, match="missing column"):
        read_payments_csv("name,routing\nA,1\n")


def test_prenote_must_be_zero():
    with pytest.raises(BuildError, match="prenote"):
        read_payments_csv("name,routing,account,account_type,direction,amount,prenote\n" + f"X,{R},1,checking,credit,5,yes\n")


def test_amount_too_large_for_field():
    with pytest.raises(BuildError, match="does not fit"):
        build(f"X,{R},1,checking,credit,100000000.00\n")


def test_largest_amount_fits():
    assert run(build(f"X,{R},1,checking,credit,99999999.99\n")).findings == []


def test_ppd_two_addenda_refused():
    rows = "name,routing,account,account_type,direction,amount,addenda\n" + f"X,{R},1,checking,credit,1,A|B\n"
    with pytest.raises(BuildError, match="at most one"):
        build_ach(read_payments_csv(rows), SETTINGS)


def test_tel_addenda_refused():
    rows = "name,routing,account,account_type,direction,amount,addenda,sec\n" + f"X,{R},1,checking,credit,1,A,TEL\n"
    with pytest.raises(BuildError, match="TEL"):
        build_ach(read_payments_csv(rows), SETTINGS)


def test_bad_odfi_refused():
    with pytest.raises(BuildError, match="odfi"):
        build(f"X,{R},1,checking,credit,1\n", odfi="0999")


def test_non_ascii_name_refused():
    with pytest.raises(BuildError, match="non-ASCII"):
        build(f"José,{R},1,checking,credit,1\n")


def test_ten_digit_origin_allowed():
    text = build(f"X,{R},1,checking,credit,1\n", origin_routing="9000000001")
    assert text[13:23] == "9000000001"
    assert run(text).findings == []


def test_bad_origin_shape_refused():
    with pytest.raises(BuildError, match="routing field"):
        build(f"X,{R},1,checking,credit,1\n", origin_routing="12AB")


@pytest.mark.parametrize(("value", "length", "out"), [("AB", 4, "AB  "), ("ABCDEF", 3, "ABC"), ("", 2, "  ")])
def test_an(value, length, out):
    assert an(value, length) == out


@pytest.mark.parametrize(("value", "length", "out"), [(5, 3, "005"), (0, 2, "00"), (123, 3, "123")])
def test_num(value, length, out):
    assert num(value, length) == out


@pytest.mark.parametrize(("value", "length"), [(1000, 3), (-1, 5)])
def test_num_rejects(value, length):
    with pytest.raises(BuildError):
        num(value, length)


@pytest.mark.parametrize(("n", "pad"), [(1, 9), (9, 1), (10, 0), (11, 9), (20, 0)])
def test_pad_lines(n, pad):
    assert len(pad_lines(["x"] * n)) == n + pad


def test_rebalance_is_identity_on_clean():
    assert rebalance(CLEAN) == CLEAN


def test_rebalance_repairs_totals_and_padding():
    lines = split_lines(CLEAN)
    lines[4] = lines[4][:29] + "0000000001" + lines[4][39:]
    broken = "\n".join(lines[:-2]) + "\n"
    assert run(broken).findings
    assert run(rebalance(broken)).findings == []


def test_effective_date_and_creation_date_written():
    text = build(f"X,{R},1,checking,credit,1\n", creation_date=dt.date(2027, 1, 31), effective_date=dt.date(2027, 2, 1))
    assert text[23:29] == "270131"
    assert text.splitlines()[1][69:75] == "270201"
