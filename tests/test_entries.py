import pytest
from helpers import CLEAN, CLEAN_LINES, at, balanced, edit, get, insert_line, record, run

from nacha_lint.aba import check_digit
from nacha_lint.config import STANDARD_TX_CODES, Config, SecRule, TxCode, config_from_dict

ENTRY_LINES = [3, 5, 6, 7, 8, 9, 10, 11, 12, 15, 16, 17, 20]


# ---- NL040 / NL041 / NL042 routing check digits ------------------------------------
@pytest.mark.parametrize("line_no", ENTRY_LINES)
def test_nl040_wrong_rdfi_check_digit(line_no):
    cd = int(get(CLEAN, line_no, "check_digit"))
    report = run(edit(CLEAN, line_no, "check_digit", str((cd + 3) % 10)))
    assert at(report, "NL040") == [(line_no, 12)]
    assert f"should be {cd}" in report.by_id("NL040")[0].message


@pytest.mark.parametrize("line_no", ENTRY_LINES)
def test_nl040_clean(line_no):
    rdfi = get(CLEAN, line_no, "rdfi")
    assert check_digit(rdfi) == int(get(CLEAN, line_no, "check_digit"))


def test_nl040_transposed_digits_caught():
    rdfi = get(CLEAN, 3, "rdfi")
    swapped = rdfi[:6] + rdfi[7] + rdfi[6]
    assert swapped != rdfi
    report = run(edit(CLEAN, 3, "rdfi", swapped))
    assert at(report, "NL040") == [(3, 12)]


@pytest.mark.parametrize(("key", "cid", "col"), [("immediate_destination", "NL041", 13), ("immediate_origin", "NL042", 23)])
@pytest.mark.parametrize("wrong", ["0", "5", "9"])
def test_nl041_nl042_header_routing(key, cid, col, wrong):
    value = get(CLEAN, 1, key)
    if value[-1] == wrong:
        pytest.skip("same as the valid digit")
    report = run(edit(CLEAN, 1, key, value[:-1] + wrong))
    assert at(report, cid) == [(1, col)]


@pytest.mark.parametrize("cid", ["NL040", "NL041", "NL042"])
def test_routing_clean(cid):
    assert run(CLEAN).by_id(cid) == []


# ---- NL050 - NL053 transaction codes ----------------------------------------------------
@pytest.mark.parametrize("code", sorted(STANDARD_TX_CODES))
def test_standard_codes_are_known(code):
    text = edit(CLEAN, 14, "service_class", "200")
    text = edit(text, 18, "service_class", "200")
    tx = STANDARD_TX_CODES[code]
    if tx.kind != "live":
        text = edit(text, 15, "amount", "0000000000")
    text = edit(text, 15, "transaction_code", code)
    report = run(balanced(text))
    assert report.by_id("NL050") == []


@pytest.mark.parametrize(
    ("code", "account", "direction", "kind"),
    [
        ("22", "checking", "credit", "live"),
        ("23", "checking", "credit", "prenote"),
        ("24", "checking", "credit", "zero"),
        ("27", "checking", "debit", "live"),
        ("28", "checking", "debit", "prenote"),
        ("29", "checking", "debit", "zero"),
        ("32", "savings", "credit", "live"),
        ("33", "savings", "credit", "prenote"),
        ("34", "savings", "credit", "zero"),
        ("37", "savings", "debit", "live"),
        ("38", "savings", "debit", "prenote"),
        ("39", "savings", "debit", "zero"),
    ],
)
def test_code_table(code, account, direction, kind):
    assert STANDARD_TX_CODES[code] == TxCode(account, direction, kind)


@pytest.mark.parametrize("code", ["00", "21", "25", "26", "31", "35", "36", "41", "42", "47", "52", "55", "81", "99"])
def test_nl050_unrecognized_code(code):
    assert (15, 2) in at(run(edit(CLEAN, 15, "transaction_code", code)), "NL050")


def test_gl_codes_allowed_by_config_allowlist():
    cfg = config_from_dict({"transaction_codes": {"47": {"account": "gl", "direction": "debit", "kind": "live"}}})
    text = balanced(edit(CLEAN, 15, "transaction_code", "47"))
    assert run(text).by_id("NL050") != []
    assert run(text, cfg).findings == []


def test_allowlisted_code_direction_drives_totals():
    cfg = config_from_dict({"transaction_codes": {"42": {"account": "gl", "direction": "credit"}}})
    text = edit(CLEAN, 5, "transaction_code", "42")
    assert run(text, cfg).findings == []


@pytest.mark.parametrize("code", ["23", "28", "33", "38"])
def test_nl051_prenote_with_amount(code):
    text = edit(CLEAN, 14, "service_class", "200")
    text = edit(text, 18, "service_class", "200")
    text = balanced(edit(text, 15, "transaction_code", code))
    assert at(run(text), "NL051") == [(15, 30)]


def test_prenote_with_zero_is_clean():
    assert get(CLEAN, 12, "transaction_code") == "23"
    assert get(CLEAN, 12, "amount") == "0" * 10
    assert run(CLEAN).by_id("NL051") == []


@pytest.mark.parametrize("code", ["24", "29", "34", "39"])
def test_nl052_zero_dollar_code_with_amount(code):
    text = edit(CLEAN, 14, "service_class", "200")
    text = edit(text, 18, "service_class", "200")
    text = balanced(edit(text, 15, "transaction_code", code))
    assert at(run(text), "NL052") == [(15, 30)]


@pytest.mark.parametrize("code", ["24", "29", "34", "39"])
def test_zero_dollar_code_with_zero_in_ccd_is_clean(code):
    text = edit(CLEAN, 14, "service_class", "200")
    text = edit(text, 18, "service_class", "200")
    text = edit(text, 15, "amount", "0" * 10)
    text = balanced(edit(text, 15, "transaction_code", code))
    assert run(text).findings == []


def test_nl052_zero_dollar_code_in_ppd_batch():
    text = balanced(edit(edit(CLEAN, 5, "amount", "0" * 10), 5, "transaction_code", "24"))
    assert at(run(text), "NL052") == [(5, 2)]


def test_zero_dollar_secs_configurable():
    text = balanced(edit(edit(CLEAN, 5, "amount", "0" * 10), 5, "transaction_code", "24"))
    cfg = config_from_dict({"zero_dollar_secs": ["CCD", "CTX", "PPD"]})
    assert run(text, cfg).findings == []


def test_nl053_live_entry_zero_amount_is_warning():
    text = balanced(edit(CLEAN, 5, "amount", "0" * 10))
    report = run(text)
    assert at(report, "NL053") == [(5, 30)]
    assert report.by_id("NL053")[0].severity == "warning"
    assert report.ok


# ---- NL060 - NL066 SEC code rules -------------------------------------------------------
def test_nl060_unconfigured_sec():
    report = run(edit(CLEAN, 14, "sec_code", "ARC"))
    assert at(report, "NL060") == [(14, 51)]
    assert report.by_id("NL060")[0].severity == "warning"


def test_nl060_silenced_by_config():
    cfg = config_from_dict({"sec": {"ARC": {"max_addenda": 0}}})
    assert run(edit(CLEAN, 14, "sec_code", "ARC"), cfg).findings == []


@pytest.mark.parametrize("sec", ["PPD", "CCD", "WEB", "TEL", "CTX"])
def test_default_sec_rules_exist(sec):
    assert sec in Config().sec_rules


def test_nl061_indicator_one_without_addenda():
    assert at(run(edit(CLEAN, 5, "addenda_indicator", "1")), "NL061") == [(5, 79)]


def test_nl061_indicator_zero_with_addenda():
    assert at(run(edit(CLEAN, 3, "addenda_indicator", "0")), "NL061") == [(3, 79)]


@pytest.mark.parametrize("value", ["2", "9"])
def test_nl061_indicator_not_zero_or_one(value):
    assert (5, 79) in at(run(edit(CLEAN, 5, "addenda_indicator", value)), "NL061")


def _second_ppd_addenda() -> str:
    extra = CLEAN_LINES[3][:83] + "0002" + CLEAN_LINES[3][87:]
    return balanced(insert_line(CLEAN, 5, extra))


def test_nl062_too_many_ppd_addenda():
    report = run(_second_ppd_addenda())
    assert at(report, "NL062") == [(5, 1)]


def test_nl062_limit_is_configurable():
    cfg = config_from_dict({"sec": {"PPD": {"max_addenda": 2}}})
    assert run(_second_ppd_addenda(), cfg).findings == []


def test_nl062_tel_allows_no_addenda():
    text = edit(CLEAN, 2, "sec_code", "TEL")
    assert at(run(text), "NL062") == [(4, 1)]


def test_tel_without_addenda_is_clean():
    text = edit(CLEAN, 14, "sec_code", "TEL")
    assert run(text).findings == []


def test_nl062_ctx_custom_cap():
    cfg = config_from_dict({"sec": {"CTX": {"max_addenda": 2}}})
    assert at(run(CLEAN, cfg), "NL062") == [(23, 1)]


@pytest.mark.parametrize("value", ["0002", "0004", "0000"])
def test_nl063_ctx_addenda_count_field(value):
    assert at(run(edit(CLEAN, 20, "addenda_count", value)), "NL063") == [(20, 55)]


def test_nl063_clean():
    assert get(CLEAN, 20, "addenda_count") == "0003"
    assert run(CLEAN).by_id("NL063") == []


def test_nl064_wrong_addenda_type():
    assert at(run(edit(CLEAN, 4, "addenda_type", "99")), "NL064") == [(4, 2)]


def test_nl064_expected_type_configurable():
    cfg = config_from_dict({"sec": {"PPD": {"addenda_type": "99"}}})
    assert run(edit(CLEAN, 4, "addenda_type", "99"), cfg).findings == []


def test_sec_rule_defaults():
    assert SecRule(max_addenda=1).addenda_type == "05"


@pytest.mark.parametrize(("line_no", "value"), [(21, "0002"), (22, "0001"), (23, "0009")])
def test_nl065_addenda_sequence(line_no, value):
    assert (line_no, 84) in at(run(edit(CLEAN, line_no, "addenda_seq", value)), "NL065")


def test_nl066_entry_sequence_mismatch():
    assert at(run(edit(CLEAN, 21, "entry_seq", "0000001")), "NL066") == [(21, 88)]


@pytest.mark.parametrize("cid", ["NL060", "NL061", "NL062", "NL063", "NL064", "NL065", "NL066"])
def test_sec_clean(cid):
    assert run(CLEAN).by_id(cid) == []


# ---- NL070 - NL072 trace numbers ----------------------------------------------------------
def test_nl070_traces_out_of_order():
    t5, t6 = get(CLEAN, 5, "trace"), get(CLEAN, 6, "trace")
    text = edit(edit(CLEAN, 5, "trace", t6), 6, "trace", t5)
    assert at(run(text), "NL070") == [(6, 80)]


def test_nl070_and_nl072_repeated_trace():
    text = edit(CLEAN, 6, "trace", get(CLEAN, 5, "trace"))
    report = run(text)
    assert at(report, "NL070") == [(6, 80)]
    assert at(report, "NL072") == [(6, 80)]


def test_nl072_repeat_across_batches():
    text = edit(CLEAN, 15, "trace", get(CLEAN, 12, "trace"))
    report = run(text)
    assert at(report, "NL072") == [(15, 80)]
    assert report.by_id("NL070") == []


def test_nl071_trace_prefix_not_odfi():
    trace = get(CLEAN, 7, "trace")
    report = run(edit(CLEAN, 7, "trace", "12345678" + trace[8:]))
    found = report.by_id("NL071")
    assert [(f.line, f.col, f.end_col) for f in found] == [(7, 80, 87)]


def test_trace_gaps_are_fine():
    trace = get(CLEAN, 12, "trace")
    text = edit(CLEAN, 12, "trace", trace[:8] + "0000099")
    assert run(text).findings == []


@pytest.mark.parametrize("cid", ["NL070", "NL071", "NL072"])
def test_trace_clean(cid):
    assert run(CLEAN).by_id(cid) == []


# ---- NL080 - NL083 dates and same-day limit -------------------------------------------------
@pytest.mark.parametrize("value", ["260230", "261301", "260000", "260132", "250229", "2603AA", "000000"])
def test_nl080_bad_effective_date(value):
    assert at(run(edit(CLEAN, 2, "effective_date", value)), "NL080") == [(2, 70)]


@pytest.mark.parametrize("value", ["260101", "261231", "280229", "300615"])
def test_effective_date_valid(value):
    assert run(edit(CLEAN, 2, "effective_date", value)).by_id("NL080") == []


@pytest.mark.parametrize("value", ["261340", "AB0101", "260431"])
def test_nl081_bad_creation_date(value):
    assert at(run(edit(CLEAN, 1, "file_creation_date", value)), "NL081") == [(1, 24)]


@pytest.mark.parametrize("value", ["2400", "1260", "12AB", "9999"])
def test_nl082_bad_creation_time(value):
    assert at(run(edit(CLEAN, 1, "file_creation_time", value)), "NL082") == [(1, 30)]


@pytest.mark.parametrize("value", ["0000", "2359", "    ", "1200"])
def test_creation_time_valid(value):
    assert run(edit(CLEAN, 1, "file_creation_time", value)).by_id("NL082") == []


def _same_day(limit: str, mode: str = "auto", effective: str = "260302"):
    text = edit(CLEAN, 2, "effective_date", effective)
    return run(text, config_from_dict({"same_day": {"mode": mode, "limit": limit}}))


def test_nl083_same_day_over_limit():
    report = _same_day("4000.00")
    # employees 02 ($4,201.90) and 05 ($4,792.30) are over a $4,000 test limit
    assert at(report, "NL083") == [(5, 30), (8, 30)]


def test_nl083_amount_equal_to_limit_passes():
    # $4,792.30 is the largest same-day entry; a limit of exactly that amount is not exceeded.
    assert at(_same_day("4792.30"), "NL083") == []
    assert at(_same_day("4792.29"), "NL083") == [(8, 30)]


def test_nl083_not_same_day_when_dates_differ():
    assert _same_day("1.00", effective="260303").by_id("NL083") == []


def test_nl083_mode_always():
    # every batch counts as same-day, so the $6,177.15 CTX credit on line 20 is over too
    assert at(_same_day("4000.00", mode="always", effective="260303"), "NL083") == [(5, 30), (8, 30), (20, 30)]


def test_nl083_mode_never():
    assert _same_day("1.00", mode="never").by_id("NL083") == []


def test_default_limit_is_a_setting_not_hardcoded_in_checks():
    import nacha_lint.checks as checks_module

    assert "100_000_000" not in open(checks_module.__file__, encoding="utf-8").read()
    assert Config().same_day_limit_cents == 100_000_000


# ---- NL090 duplicates --------------------------------------------------------------------------
def _dup(src: int, dst: int) -> str:
    lines = CLEAN_LINES[:]
    lines[dst - 1] = lines[dst - 1][:3] + lines[src - 1][3:54] + lines[dst - 1][54:]
    return balanced("\n".join(lines) + "\n")


def test_nl090_duplicate_in_batch():
    report = run(_dup(7, 8))
    assert at(report, "NL090") == [(8, 4)]
    assert "line 7" in report.by_id("NL090")[0].message


def test_nl090_duplicate_across_batches():
    text = edit(CLEAN, 14, "service_class", "200")
    text = edit(text, 18, "service_class", "200")
    lines = text.splitlines()
    lines[14] = lines[14][:3] + lines[4][3:54] + lines[14][54:]
    report = run(balanced("\n".join(lines) + "\n"))
    assert at(report, "NL090") == [(15, 4)]


@pytest.mark.parametrize("key", ["amount", "id_number", "account"])
def test_not_duplicate_when_one_field_differs(key):
    text = _dup(7, 8)
    rec = record(text, 8)
    value = rec.get(key)
    text = balanced(edit(text, 8, key, value[:-1] + ("1" if value[-1] != "1" else "2")))
    assert run(text).by_id("NL090") == []


def test_nl090_severity_override():
    text = _dup(7, 8)
    assert run(text, config_from_dict({"severity": {"NL090": "error"}})).by_id("NL090")[0].severity == "error"
    assert run(text, config_from_dict({"severity": {"NL090": "off"}})).by_id("NL090") == []


def test_nl090_clean():
    assert run(CLEAN).by_id("NL090") == []
