import pytest
from helpers import CLEAN, CLEAN_LINES, at, delete_line, edit, get, insert_line, join, record, replace_line, run

from nacha_lint.checks import validate

STRUCTURAL_LINES = list(range(1, 26))


def test_clean_file_has_no_findings():
    report = run(CLEAN)
    assert report.findings == []
    assert report.ok


# ---- NL001 line length -------------------------------------------------------
@pytest.mark.parametrize("line_no", STRUCTURAL_LINES)
def test_nl001_long_line_reports_column_95(line_no):
    text = replace_line(CLEAN, line_no, CLEAN_LINES[line_no - 1] + "X")
    report = run(text)
    f = report.by_id("NL001")
    assert [(x.line, x.col, x.end_col) for x in f] == [(line_no, 95, 95)]


@pytest.mark.parametrize("line_no", [1, 2, 3, 4, 13, 20, 25])
def test_nl001_short_line_reports_first_missing_column(line_no):
    text = replace_line(CLEAN, line_no, CLEAN_LINES[line_no - 1][:90])
    f = run(text).by_id("NL001")
    assert [(x.line, x.col, x.end_col) for x in f] == [(line_no, 91, 94)]


def test_nl001_trailing_spaces_trimmed_by_an_editor():
    # A common real-world break: an editor strips trailing blanks from the file control record.
    text = replace_line(CLEAN, 25, CLEAN_LINES[24].rstrip())
    f = run(text).by_id("NL001")
    assert f[0].line == 25 and f[0].col == len(CLEAN_LINES[24].rstrip()) + 1


def test_overlong_filler_is_nl013_not_nl001():
    report = run(replace_line(CLEAN, 30, CLEAN_LINES[29] + "9"))
    assert at(report, "NL013") == [(30, 1)]
    assert report.by_id("NL001") == []


# ---- NL002 unknown record type -------------------------------------------------
@pytest.mark.parametrize("code", ["0", "2", "3", "4", "A", " ", "#"])
def test_nl002_unknown_record_type(code):
    text = insert_line(CLEAN, 5, code + "0" * 93)
    assert at(run(text), "NL002") == [(5, 1)]


# ---- NL003 numeric fields ------------------------------------------------------
NUMERIC = [
    (2, "service_class"),
    (2, "odfi"),
    (2, "batch_number"),
    (3, "transaction_code"),
    (3, "rdfi"),
    (3, "check_digit"),
    (3, "amount"),
    (3, "addenda_indicator"),
    (3, "trace"),
    (4, "addenda_type"),
    (4, "addenda_seq"),
    (4, "entry_seq"),
    (13, "service_class"),
    (13, "entry_addenda_count"),
    (13, "entry_hash"),
    (13, "total_debit"),
    (13, "total_credit"),
    (13, "odfi"),
    (13, "batch_number"),
    (20, "addenda_count"),
    (25, "batch_count"),
    (25, "block_count"),
    (25, "entry_addenda_count"),
    (25, "entry_hash"),
    (25, "total_debit"),
    (25, "total_credit"),
]


@pytest.mark.parametrize(("line_no", "key"), NUMERIC)
def test_nl003_letter_in_numeric_field_reports_exact_column(line_no, key):
    rec = record(CLEAN, line_no)
    f = rec.field(key)
    old = rec.get(key)
    # put the bad character in the last position of the field to prove the column is exact
    text = edit(CLEAN, line_no, key, old[:-1] + "O")
    assert (line_no, f.end) in at(run(text), "NL003")


@pytest.mark.parametrize(("line_no", "key"), [(2, "settlement_date"), (13, "mac")])
def test_nl003_optional_numeric_may_be_blank_but_not_letters(line_no, key):
    assert run(CLEAN).by_id("NL003") == []
    f = record(CLEAN, line_no).field(key)
    text = edit(CLEAN, line_no, key, "1" + "Z" + " " * (f.length - 2))
    assert (line_no, f.start + 1) in at(run(text), "NL003")


@pytest.mark.parametrize("value", [" 09990001", "0999000A14", "ABCDEFGHIJ", "  99900014"])
def test_nl003_routing_field_shape(value):
    text = edit(CLEAN, 1, "immediate_destination", value.ljust(10)[:10])
    assert (1, 4) in at(run(text), "NL003")


def test_ten_digit_origin_is_accepted_without_routing_check():
    text = edit(CLEAN, 1, "immediate_origin", "9000000001")
    report = run(text)
    assert report.findings == []


# ---- NL004 alphanumeric fields ---------------------------------------------------
ALNUM = [
    (1, "destination_name"),
    (1, "origin_name"),
    (1, "reference_code"),
    (2, "company_name"),
    (2, "company_discretionary"),
    (2, "company_id"),
    (2, "entry_description"),
    (2, "descriptive_date"),
    (3, "account"),
    (3, "id_number"),
    (3, "receiver_name"),
    (3, "discretionary"),
    (4, "payment_info"),
    (13, "company_id"),
    (20, "receiver_name"),
]


@pytest.mark.parametrize("bad", ["\x01", "\x7f", "é", "\t"])
@pytest.mark.parametrize(("line_no", "key"), ALNUM)
def test_nl004_disallowed_character(line_no, key, bad):
    rec = record(CLEAN, line_no)
    f = rec.field(key)
    old = rec.get(key)
    text = edit(CLEAN, line_no, key, old[0] + bad + old[2:])
    assert (line_no, f.start + 1) in at(run(text), "NL004")


@pytest.mark.parametrize("value", ["a", "-", " ", "*"])
def test_nl004_file_id_modifier(value):
    report = run(edit(CLEAN, 1, "file_id_modifier", value))
    ids = report.ids()
    assert ("NL004" in ids) or ("NL005" in ids)


@pytest.mark.parametrize("value", ["A", "Z", "0", "9"])
def test_file_id_modifier_ok(value):
    assert run(edit(CLEAN, 1, "file_id_modifier", value)).findings == []


def test_lowercase_and_punctuation_are_printable_ascii():
    text = edit(CLEAN, 3, "receiver_name", "o'brien-smith, j.".ljust(22))
    assert run(text).findings == []


# ---- NL005 required blanks -------------------------------------------------------
REQUIRED = [
    (1, "immediate_destination"),
    (1, "immediate_origin"),
    (1, "file_creation_date"),
    (2, "service_class"),
    (2, "company_name"),
    (2, "company_id"),
    (2, "sec_code"),
    (2, "entry_description"),
    (2, "effective_date"),
    (2, "odfi"),
    (2, "batch_number"),
    (3, "transaction_code"),
    (3, "rdfi"),
    (3, "account"),
    (3, "amount"),
    (3, "receiver_name"),
    (3, "trace"),
    (4, "addenda_type"),
    (4, "entry_seq"),
    (13, "entry_hash"),
    (13, "company_id"),
    (25, "block_count"),
]


@pytest.mark.parametrize(("line_no", "key"), REQUIRED)
def test_nl005_required_field_blank(line_no, key):
    f = record(CLEAN, line_no).field(key)
    text = edit(CLEAN, line_no, key, " " * f.length)
    assert (line_no, f.start) in at(run(text), "NL005")


@pytest.mark.parametrize(
    ("line_no", "key"), [(1, "file_creation_time"), (1, "destination_name"), (2, "descriptive_date"), (3, "id_number")]
)
def test_optional_fields_may_be_blank(line_no, key):
    f = record(CLEAN, line_no).field(key)
    assert run(edit(CLEAN, line_no, key, " " * f.length)).findings == []


# ---- NL006 / NL007 / NL008 / NL011 header constants -----------------------------
@pytest.mark.parametrize(
    ("key", "value", "cid", "col"),
    [
        ("record_size", "095", "NL006", 35),
        ("record_size", "94 ", "NL006", 35),
        ("blocking_factor", "20", "NL007", 38),
        ("blocking_factor", "01", "NL007", 38),
        ("format_code", "2", "NL008", 40),
        ("priority_code", "02", "NL011", 2),
    ],
)
def test_header_constants(key, value, cid, col):
    report = run(edit(CLEAN, 1, key, value))
    assert at(report, cid) == [(1, col)]


def test_priority_code_is_a_warning():
    report = run(edit(CLEAN, 1, "priority_code", "02"))
    assert report.by_id("NL011")[0].severity == "warning"
    assert report.ok


@pytest.mark.parametrize("key", ["record_size", "blocking_factor", "format_code", "priority_code"])
def test_header_constants_clean(key):
    assert get(CLEAN, 1, key) in ("094", "10", "1", "01")


# ---- NL009 padding ------------------------------------------------------------------
def test_nl009_missing_filler():
    text = delete_line(CLEAN, 30)
    assert at(run(text), "NL009") == [(29, 1)]


def test_nl009_message_says_how_many_lines_to_add():
    text = join(CLEAN_LINES[:27])
    f = run(text).by_id("NL009")[0]
    assert "add 3 filler" in f.message


def test_nl009_full_extra_block_of_filler():
    text = join(CLEAN_LINES + ["9" * 94] * 10)
    report = run(text)
    assert at(report, "NL009") == [(35, 1)]


def test_nl009_not_needed_when_exact_multiple():
    assert run(CLEAN).by_id("NL009") == []
    assert len(CLEAN_LINES) % 10 == 0


# ---- NL010 structure ------------------------------------------------------------------
def test_nl010_missing_file_header():
    assert (1, 1) in at(run(delete_line(CLEAN, 1)), "NL010")


def test_nl010_missing_file_control():
    text = join(CLEAN_LINES[:24])
    msgs = [f.message for f in run(text).by_id("NL010")]
    assert any("no file control" in m for m in msgs)


def test_nl010_duplicate_file_header():
    text = insert_line(CLEAN, 2, CLEAN_LINES[0])
    assert (2, 1) in at(run(text), "NL010")


def test_nl010_entry_outside_batch():
    text = insert_line(CLEAN, 2, CLEAN_LINES[4])
    assert (2, 1) in at(run(text), "NL010")


def test_nl010_addenda_without_entry():
    text = insert_line(CLEAN, 3, CLEAN_LINES[3])
    assert (3, 1) in at(run(text), "NL010")


def test_nl010_batch_control_without_header():
    text = insert_line(CLEAN, 14, CLEAN_LINES[12])
    assert (14, 1) in at(run(text), "NL010")


def test_nl010_batch_without_control():
    text = delete_line(CLEAN, 13)
    assert (2, 1) in at(run(text), "NL010")


def test_nl010_batch_header_before_file_header():
    lines = CLEAN_LINES[:]
    lines[0], lines[1] = lines[1], lines[0]
    assert (1, 1) in at(run(join(lines)), "NL010")


# ---- NL012 reserved fields ----------------------------------------------------------
@pytest.mark.parametrize(("line_no", "key"), [(13, "reserved"), (25, "reserved"), (20, "reserved")])
def test_nl012_reserved_not_blank(line_no, key):
    f = record(CLEAN, line_no).field(key)
    text = edit(CLEAN, line_no, key, "X" * f.length)
    report = run(text)
    assert at(report, "NL012") == [(line_no, f.start)]
    assert report.by_id("NL012")[0].severity == "warning"


# ---- NL013 blank lines and trailing garbage --------------------------------------------
def test_nl013_blank_line():
    text = insert_line(CLEAN, 6, "")
    assert at(run(text), "NL013") == [(6, 1)]


def test_nl013_content_after_file_control():
    text = replace_line(CLEAN, 27, "THIS IS NOT FILLER".ljust(94))
    assert at(run(text), "NL013") == [(27, 1)]


def test_nl013_short_filler_after_control():
    text = replace_line(CLEAN, 28, "9" * 93)
    assert at(run(text), "NL013") == [(28, 1)]


# ---- line endings ------------------------------------------------------------------------
def test_crlf_is_accepted():
    assert validate(CLEAN.replace("\n", "\r\n")).findings == []


def test_missing_final_newline_is_accepted():
    assert validate(CLEAN.rstrip("\n")).findings == []


def test_empty_input():
    report = validate("")
    assert "NL010" in report.ids()
    assert not report.ok
