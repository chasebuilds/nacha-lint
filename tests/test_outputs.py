import json
import pathlib
import re
import subprocess
import sys

import pytest
from helpers import CLEAN, bump, run

from nacha_lint import __version__
from nacha_lint.checks import validate
from nacha_lint.cli import main
from nacha_lint.demo import (
    broken_entries_ach,
    broken_totals_ach,
    clean_ach,
    example_report_html,
    generate_demo,
    payments_csv,
)
from nacha_lint.explain import explain
from nacha_lint.html_report import record_view, render_html
from nacha_lint.report import caret_line, render_json, render_text, ruler, to_dict

ROOT = pathlib.Path(__file__).resolve().parents[1]

BROKEN_TOTALS_EXPECTED = [
    ("NL023", 13, 33, 44),
    ("NL021", 18, 11, 20),
    ("NL001", 22, 95, 95),
    ("NL029", 25, 14, 21),
    ("NL009", 29, 1, 1),
]
BROKEN_ENTRIES_EXPECTED = [
    ("NL040", 5, 12, 12),
    ("NL051", 6, 30, 39),
    ("NL070", 8, 80, 94),
    ("NL061", 9, 79, 79),
    ("NL090", 11, 4, 39),
    ("NL080", 14, 70, 75),
    ("NL024", 15, 2, 3),
    ("NL063", 20, 55, 58),
]


# ---- demo and determinism ---------------------------------------------------------------
@pytest.mark.parametrize("name", sorted(generate_demo()))
def test_examples_equal_generator_output(name):
    on_disk = (ROOT / "examples" / name).read_bytes().decode("utf-8")
    assert on_disk == generate_demo()[name]


def test_examples_folder_has_nothing_extra():
    assert sorted(p.name for p in (ROOT / "examples").iterdir()) == sorted(generate_demo())


def test_docs_example_report_equals_generator():
    assert (ROOT / "docs" / "example-report.html").read_bytes().decode("utf-8") == example_report_html()


@pytest.mark.parametrize("fn", [payments_csv, clean_ach, broken_totals_ach, broken_entries_ach, example_report_html])
def test_generators_are_deterministic(fn):
    assert fn() == fn()


def test_generation_is_stable_across_processes():
    code = (
        "from nacha_lint.demo import generate_demo; import hashlib; "
        "print(hashlib.sha256(repr(sorted(generate_demo().items())).encode()).hexdigest())"
    )
    env = {
        "PYTHONPATH": str(ROOT / "src"),
        "PYTHONHASHSEED": "random",
        "SYSTEMROOT": __import__("os").environ.get("SYSTEMROOT", ""),
    }
    out = {
        subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, check=True).stdout for _ in range(2)
    }
    assert len(out) == 1


def test_clean_demo_passes():
    assert validate(clean_ach()).findings == []


def test_broken_totals_findings_exact():
    report = validate(broken_totals_ach())
    assert [(f.check_id, f.line, f.col, f.end_col) for f in report.findings] == BROKEN_TOTALS_EXPECTED


def test_broken_entries_findings_exact():
    report = validate(broken_entries_ach())
    assert [(f.check_id, f.line, f.col, f.end_col) for f in report.findings] == BROKEN_ENTRIES_EXPECTED


def test_demo_routing_numbers_are_fictional_prefix_and_valid():
    from nacha_lint.aba import is_valid_routing
    from nacha_lint.demo import ODFI_ROUTING, RDFI_ROUTINGS

    for routing in (ODFI_ROUTING, *RDFI_ROUTINGS):
        assert routing.startswith("0999")
        assert is_valid_routing(routing)


def test_demo_names_are_fictional():
    text = payments_csv() + clean_ach()
    assert "FICT" in text
    assert "EXAMPLE PAYROLL" in text


# ---- text report ----------------------------------------------------------------------------
def test_caret_line():
    assert caret_line(1, 1) == "^"
    assert caret_line(3, 5) == "  ^^^"


def test_ruler_columns():
    tens, ones = ruler().split("\n")
    assert len(tens) == len(ones) == 94
    assert tens[9] == "1" and tens[89] == "9"
    assert ones[0] == "1" and ones[9] == "0" and ones[93] == "4"


def test_text_report_clean():
    out = render_text(run(CLEAN))
    assert "Result: PASS (0 errors, 0 warnings, 0 info)" in out
    assert "MISMATCH" not in out


def test_text_report_gcc_style_locations():
    out = render_text(validate(broken_totals_ach(), name="x.ach"))
    assert "x.ach:13:33: error NL023" in out
    assert "MISMATCH" in out


def test_text_report_caret_under_field():
    out = render_text(validate(broken_entries_ach(), name="b.ach"), totals=False).splitlines()
    i = next(k for k, line in enumerate(out) if " NL040 " in line)
    record_line, caret = out[i + 1], out[i + 2]
    offset = record_line.index("| ") + 2
    assert caret.index("^") - offset == 11  # column 12, zero-based 11


def test_text_report_no_snippet():
    out = render_text(validate(broken_entries_ach(), name="b.ach"), snippets=False)
    assert "^" not in out


# ---- JSON ----------------------------------------------------------------------------------
def test_json_report_shape():
    data = json.loads(render_json(validate(broken_totals_ach(), name="t.ach")))
    assert data["tool"] == "nacha-lint" and data["version"] == __version__
    assert data["ok"] is False
    assert data["summary"] == {"errors": 5, "warnings": 0, "info": 0}
    assert [f["check_id"] for f in data["findings"]] == [e[0] for e in BROKEN_TOTALS_EXPECTED]
    assert data["findings"][0]["title"]
    assert len(data["batches"]) == 3
    assert data["batches"][0]["entries"][0]["amount_cents"] == 182453


def test_json_amounts_are_integers():
    data = to_dict(run(CLEAN))
    assert isinstance(data["stats"]["total_credit_cents"], int)
    for b in data["batches"]:
        for e in b["entries"]:
            assert isinstance(e["amount_cents"], int)


# ---- HTML ----------------------------------------------------------------------------------
@pytest.fixture(scope="module")
def html():
    return render_html(validate(broken_totals_ach(), name="broken-totals.ach"))


def test_html_has_no_external_assets(html):
    assert not re.search(r"""(src|href)\s*=\s*["']?(https?:)?//""", html)
    assert "@import" not in html
    assert "url(" not in html


@pytest.mark.parametrize("section", ["overview", "tree", "findings"])
def test_html_sections_and_pill_nav(html, section):
    assert f'id="{section}"' in html
    assert f'data-tab="{section}"' in html


@pytest.mark.parametrize(
    "token",
    ["backdrop-filter", "border-radius:999px", "prefers-color-scheme: dark", 'data-theme="dark"', "Totals reconciliation"],
)
def test_html_glass_style_and_theme(html, token):
    assert token in html


def test_html_lists_findings_with_line_and_col(html):
    for cid, line, col, _ in BROKEN_TOTALS_EXPECTED:
        assert f"<code>{cid}</code>" in html
        assert f"line {line}, col {col}" in html


def test_html_escapes_content():
    text = bump(CLEAN, 13, "total_credit", 1)
    text = text.replace("EMPLOYEE 01  ", "<b>&EMP01 ", 1)
    out = render_html(validate(text, name="<x>.ach"))
    assert "<b>&EMP01" not in out
    assert "&lt;b&gt;&amp;EMP01" in out
    assert "&lt;x&gt;.ach" in out


def test_html_clean_says_no_findings():
    out = render_html(run(CLEAN))
    assert "No findings" in out
    assert "PASS" in out


def test_record_view_marks_exact_span():
    view = record_view("ABCDEFGHIJ", 3, 5)
    assert "<mark>CDE</mark>" in view
    assert "  ^^^" in view


def test_record_view_short_line_marks_missing_columns():
    view = record_view("ABC", 4, 6)
    assert "<mark>" in view and "^^^" in view


# ---- explain --------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("line_no", "expect"),
    [
        (1, "File Header"),
        (2, "Batch Header"),
        (3, "Entry Detail"),
        (4, "Addenda"),
        (13, "Batch Control"),
        (20, "Entry Detail (CTX)"),
        (25, "File Control"),
        (26, "Filler"),
    ],
)
def test_explain_names_the_layout(line_no, expect):
    assert expect in explain(run(CLEAN), line_no)


def test_explain_field_notes():
    out = explain(run(CLEAN), 3)
    assert "checking credit (live)" in out
    assert "$1,824.53" in out
    assert "Check Digit" in out and "valid" in out
    assert "No findings on this line." in out


def test_explain_shows_findings():
    out = explain(validate(broken_entries_ach()), 5)
    assert "should be 7" in out
    assert "NL040" in out


def test_explain_header_notes():
    out = explain(run(CLEAN), 1)
    assert "routing number, check digit valid" in out
    assert "2026-03-02" in out


@pytest.mark.parametrize("line_no", [0, 31, -1])
def test_explain_out_of_range(line_no):
    with pytest.raises(ValueError):
        explain(run(CLEAN), line_no)


# ---- CLI end to end --------------------------------------------------------------------------
def test_cli_check_clean_exit_0(tmp_path, capsys):
    p = tmp_path / "clean.ach"
    p.write_text(CLEAN, encoding="ascii", newline="\n")
    assert main(["check", str(p)]) == 0
    assert "Result: PASS" in capsys.readouterr().out


@pytest.mark.parametrize("name", ["broken-totals.ach", "broken-entries.ach"])
def test_cli_check_broken_exit_1(name, capsys):
    assert main(["check", str(ROOT / "examples" / name)]) == 1
    assert "Result: FAIL" in capsys.readouterr().out


@pytest.mark.parametrize("fmt", ["text", "json", "html"])
def test_cli_check_formats_to_file(tmp_path, fmt, capsys):
    out = tmp_path / f"r.{fmt}"
    code = main(["check", str(ROOT / "examples" / "broken-totals.ach"), "--format", fmt, "-o", str(out)])
    assert code == 1
    body = out.read_text(encoding="utf-8")
    assert "NL023" in body
    assert "wrote" in capsys.readouterr().out


def test_cli_fail_on_warning(tmp_path, capsys):
    from helpers import balanced, edit

    p = tmp_path / "w.ach"
    p.write_text(balanced(edit(CLEAN, 5, "amount", "0" * 10)), encoding="ascii")
    assert main(["check", str(p)]) == 0
    assert main(["check", str(p), "--fail-on", "warning"]) == 1


def test_cli_same_day_limit_flag(tmp_path, capsys):
    from helpers import edit

    p = tmp_path / "sd.ach"
    p.write_text(edit(CLEAN, 2, "effective_date", "260302"), encoding="ascii")
    assert main(["check", str(p)]) == 0
    assert main(["check", str(p), "--same-day-limit", "4000"]) == 1
    assert "NL083" in capsys.readouterr().out


def test_cli_config_file(tmp_path, capsys):
    cfg = tmp_path / "c.toml"
    cfg.write_text(
        "[severity]\n" + "".join(f'{cid} = "off"\n' for cid in "NL090 NL061 NL040 NL051 NL070 NL080 NL024 NL063".split()),
        encoding="utf-8",
    )
    assert main(["check", str(ROOT / "examples" / "broken-entries.ach"), "--config", str(cfg)]) == 0


def test_cli_example_config_loads(capsys):
    assert main(["check", str(ROOT / "examples" / "clean.ach"), "--config", str(ROOT / "examples" / "nacha-lint.toml")]) == 0


@pytest.mark.parametrize(
    "toml",
    [
        '[severity]\nNL999 = "off"\n',
        '[severity]\nNL001 = "loud"\n',
        '[same_day]\nmode = "sometimes"\n',
        '[transaction_codes]\n"4" = { direction = "credit" }\n',
        "not = [valid",
    ],
)
def test_cli_bad_config_exit_2(tmp_path, toml, capsys):
    cfg = tmp_path / "bad.toml"
    cfg.write_text(toml, encoding="utf-8")
    assert main(["check", str(ROOT / "examples" / "clean.ach"), "--config", str(cfg)]) == 2
    assert "error" in capsys.readouterr().err


def test_cli_missing_file_exit_2(tmp_path, capsys):
    assert main(["check", str(tmp_path / "nope.ach")]) == 2


def test_cli_explain(capsys):
    assert main(["explain", str(ROOT / "examples" / "clean.ach"), "--line", "3"]) == 0
    assert "Trace Number" in capsys.readouterr().out


def test_cli_explain_bad_line(capsys):
    assert main(["explain", str(ROOT / "examples" / "clean.ach"), "--line", "99"]) == 2


def test_cli_build_round_trip(tmp_path, capsys):
    out = tmp_path / "out.ach"
    code = main(
        [
            "build",
            str(ROOT / "examples" / "payments.csv"),
            "-o",
            str(out),
            "--odfi-routing",
            "099900014",
            "--company-name",
            "EXAMPLE PAYROLL",
            "--company-id",
            "9000000001",
            "--destination-name",
            "FICTIONAL ODFI BANK",
            "--origin-name",
            "EXAMPLE PAYROLL CO FICT",
            "--creation-date",
            "2026-03-02",
            "--creation-time",
            "0900",
            "--effective-date",
            "2026-03-03",
        ]
    )
    assert code == 0
    text = out.read_text(encoding="ascii")
    # same as the demo except the reference code, which the CLI leaves blank
    assert text.replace("FICTDEMO    ", "FICT        ") == clean_ach().replace("FICTDEMO    ", "FICT        ")
    assert main(["check", str(out)]) == 0


def test_cli_build_bad_csv_exit_2(tmp_path, capsys):
    src = tmp_path / "p.csv"
    src.write_text("name,routing,account,account_type,direction,amount\nA,123,1,checking,credit,1\n", encoding="utf-8")
    code = main(
        [
            "build",
            str(src),
            "-o",
            str(tmp_path / "o.ach"),
            "--odfi-routing",
            "099900014",
            "--company-name",
            "X",
            "--company-id",
            "1",
        ]
    )
    assert code == 2


def test_cli_build_bad_date(tmp_path, capsys):
    with pytest.raises(SystemExit):
        main(
            [
                "build",
                "x.csv",
                "-o",
                "y.ach",
                "--odfi-routing",
                "099900014",
                "--company-name",
                "X",
                "--company-id",
                "1",
                "--creation-date",
                "03/02/2026",
            ]
        )


def test_cli_demo_writes_files(tmp_path, capsys):
    out = tmp_path / "demo"
    assert main(["demo", "--out", str(out)]) == 0
    names = sorted(p.name for p in out.iterdir())
    assert names == sorted(
        list(generate_demo()) + ["clean.report.html", "broken-totals.report.html", "broken-entries.report.html"]
    )
    for name, content in generate_demo().items():
        assert (out / name).read_text(encoding="utf-8") == content


def test_cli_version(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_cli_requires_subcommand(capsys):
    with pytest.raises(SystemExit) as exc:
        main([])
    assert exc.value.code == 2


def test_cli_module_subprocess():
    env = {"PYTHONPATH": str(ROOT / "src"), "SYSTEMROOT": __import__("os").environ.get("SYSTEMROOT", "")}
    proc = subprocess.run(
        [sys.executable, "-m", "nacha_lint.cli", "check", "examples/broken-totals.ach", "--format", "json"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        env=env,
    )
    assert proc.returncode == 1
    assert json.loads(proc.stdout)["summary"]["errors"] == 5


def test_non_ascii_byte_flagged_at_exact_column(tmp_path, capsys):
    raw = CLEAN.encode("ascii")
    i = raw.index(b"EMPLOYEE 01")
    p = tmp_path / "u.ach"
    p.write_bytes(raw[:i] + b"\xe9" + raw[i + 1 :])
    assert main(["check", str(p), "--format", "json", "-o", str(tmp_path / "u.json")]) == 1
    data = json.loads((tmp_path / "u.json").read_text(encoding="utf-8"))
    assert [(f["check_id"], f["line"], f["col"]) for f in data["findings"]] == [("NL004", 3, 55)]
