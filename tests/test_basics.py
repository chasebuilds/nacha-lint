import pathlib
import re

import pytest

from nacha_lint.aba import check_digit, is_digits, is_valid_routing, weighted_sum, with_check_digit
from nacha_lint.fields import ALL_LAYOUTS, ENTRY, ENTRY_CTX, FILLER, RECORD_LENGTH, layout_for
from nacha_lint.money import MoneyError, format_cents, parse_dollars

# Check digit table, each worked by hand with weights 3 7 1 3 7 1 3 7.
CHECK_DIGITS = [
    ("09990001", 106, 4),
    ("07640125", 109, 1),  # the worked example on the Microsoft Learn page cited in the README
    ("00000000", 0, 0),
    ("11111111", 32, 8),
    ("12345678", 150, 0),
    ("99999999", 288, 2),
    ("09990011", 109, 1),
    ("09990023", 126, 4),
    ("09990047", 160, 0),
    ("09990052", 128, 2),
    ("09990068", 173, 7),
    ("10000000", 3, 7),
    ("01000000", 7, 3),
    ("00100000", 1, 9),
    ("00010000", 3, 7),
    ("00001000", 7, 3),
    ("00000100", 1, 9),
    ("00000010", 3, 7),
    ("00000001", 7, 3),
]


@pytest.mark.parametrize(("prefix", "total", "digit"), CHECK_DIGITS)
def test_check_digit_table(prefix, total, digit):
    assert weighted_sum(prefix) == total
    assert check_digit(prefix) == digit
    assert is_valid_routing(prefix + str(digit))


@pytest.mark.parametrize(("prefix", "total", "digit"), CHECK_DIGITS)
def test_every_other_digit_is_invalid(prefix, total, digit):
    for wrong in set(range(10)) - {digit}:
        assert not is_valid_routing(prefix + str(wrong))


@pytest.mark.parametrize("bad", ["", "1234567", "123456789", "1234567a", "１２３４５６７８", " 1234567"])
def test_check_digit_rejects_bad_prefix(bad):
    with pytest.raises(ValueError):
        check_digit(bad)


@pytest.mark.parametrize("bad", ["", "09990001", "0999000144", "09990001a", "０９９９０００１４", "abcdefghi"])
def test_is_valid_routing_rejects_wrong_shape(bad):
    assert not is_valid_routing(bad)


def test_with_check_digit():
    assert with_check_digit("09990001") == "099900014"


@pytest.mark.parametrize(
    ("text", "ok"), [("0", True), ("0123456789", True), ("", False), ("12a", False), ("²", False), (" 1", False)]
)
def test_is_digits_ascii_only(text, ok):
    assert is_digits(text) is ok


@pytest.mark.parametrize(
    ("text", "cents"),
    [
        ("0", 0),
        ("0.00", 0),
        ("1", 100),
        ("1.5", 150),
        ("1.05", 105),
        ("1,234.56", 123456),
        ("$99.99", 9999),
        (" 12.30 ", 1230),
        ("99999999.99", 9999999999),
        ("0.1", 10),
        ("0.01", 1),
    ],
)
def test_parse_dollars(text, cents):
    assert parse_dollars(text) == cents
    assert isinstance(parse_dollars(text), int)


@pytest.mark.parametrize("text", ["", "abc", "-1.00", "1.001", "0.005", "NaN", "Infinity", "1e400.5", "$"])
def test_parse_dollars_rejects(text):
    with pytest.raises(MoneyError):
        parse_dollars(text)


def test_classic_float_trap_is_exact():
    # 0.1 + 0.2 in binary floating point is not 0.3; integer cents are.
    assert parse_dollars("0.10") + parse_dollars("0.20") == parse_dollars("0.30")


@pytest.mark.parametrize(
    ("cents", "text"), [(0, "$0.00"), (5, "$0.05"), (123456, "$1,234.56"), (-250, "-$2.50"), (10**10, "$100,000,000.00")]
)
def test_format_cents(cents, text):
    assert format_cents(cents) == text


def test_no_float_in_money_paths():
    src = pathlib.Path(__file__).resolve().parents[1] / "src" / "nacha_lint"
    for path in src.glob("*.py"):
        assert not re.search(r"\bfloat\(", path.read_text(encoding="utf-8")), path.name


@pytest.mark.parametrize("layout", ALL_LAYOUTS + (FILLER,), ids=lambda lay: lay.name)
def test_layouts_cover_94_columns_without_gaps(layout):
    pos = 1
    for f in layout:
        assert f.start == pos, f"{layout.name}: {f.name} starts at {f.start}, expected {pos}"
        assert f.end >= f.start
        pos = f.end + 1
    assert pos - 1 == RECORD_LENGTH


@pytest.mark.parametrize("layout", ALL_LAYOUTS, ids=lambda lay: lay.name)
def test_layout_keys_unique_and_record_type_first(layout):
    keys = [f.key for f in layout]
    assert len(keys) == len(set(keys))
    assert keys[0] == "record_type"


@pytest.mark.parametrize(
    ("code", "name"),
    [
        ("1", "File Header"),
        ("5", "Batch Header"),
        ("6", "Entry Detail"),
        ("7", "Addenda"),
        ("8", "Batch Control"),
        ("9", "File Control"),
    ],
)
def test_layout_for(code, name):
    assert layout_for(code).name == name


def test_layout_for_ctx_and_unknown():
    assert layout_for("6", "CTX") is ENTRY_CTX
    assert layout_for("6", "PPD") is ENTRY
    assert layout_for("4") is None


def test_field_at():
    assert ENTRY.field_at(30).key == "amount"
    assert ENTRY.field_at(94).key == "trace"
    assert ENTRY.field_at(95) is None
