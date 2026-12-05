import pathlib
import re

import pytest

from nacha_lint.aba import check_digit, weighted_sum, with_check_digit
from nacha_lint.checks import HASH_MODULUS, validate
from nacha_lint.cli import main
from nacha_lint.demo import ODFI_ROUTING, RDFI_ROUTINGS
from nacha_lint.findings import CHECKS
from nacha_lint.money import parse_dollars

ROOT = pathlib.Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")

# Only pages that were actually fetched while writing the README, plus the project's own GitHub.
ALLOWED_URLS = {
    "https://achdevguide.nacha.org/ach-file-details",
    "https://achdevguide.nacha.org/ach-file-overview",
    "https://moov-io.github.io/ach/file-structure",
    "https://learn.microsoft.com/en-us/previous-versions/dynamics/ax-2012/application-classes/gg737097(v=ax.60)",
    "https://www.thomsonreuters.com/en-us/help/accounting-cs/direct-deposit/ach-structure-and-contents/ach-structure-and-content-1",
}
ALLOWED_PREFIX = "https://github.com/chasebuilds/"
URL_RE = re.compile(r"https?://(?:[^\s<>()\[\]`\"']|\([^\s<>()]*\))+")


def test_readme_starts_with_title():
    assert README.splitlines()[0] == "# nacha-lint"


@pytest.mark.parametrize("heading", ["## Quickstart", "## Checks", "## Hand-checked numbers", "## Honest limits", "## License"])
def test_readme_sections(heading):
    assert heading in README.splitlines()


def test_readme_urls_are_allowlisted():
    urls = URL_RE.findall(README)
    assert urls
    for url in urls:
        assert url in ALLOWED_URLS or url.startswith(ALLOWED_PREFIX), url


def test_every_cited_source_is_used():
    for url in ALLOWED_URLS:
        assert url in README


def test_url_regex_handles_parentheses():
    assert URL_RE.findall("see <https://a.b/c(v=1)> and (https://a.b/d)") == ["https://a.b/c(v=1)", "https://a.b/d"]


def test_readme_check_table_matches_registry():
    rows = re.findall(r"^\| (NL\d{3}) \| (\w+) \| (.+?) \|$", README, flags=re.M)
    assert [(c.id, c.severity, c.title) for c in CHECKS.values()] == rows


# ---- the three hand-checked numbers ----------------------------------------------------
def test_hand_check_1_routing_check_digit():
    assert "= 106" in README and "**4**" in README and "`099900014`" in README
    assert weighted_sum("09990001") == 0 * 3 + 9 * 7 + 9 * 1 + 9 * 3 + 0 * 7 + 0 * 1 + 0 * 3 + 1 * 7 == 106
    assert check_digit("09990001") == 110 - 106 == 4
    assert ODFI_ROUTING == "099900014"


def test_hand_check_2_entry_hash_truncation():
    assert "10,989,012,100" in README and "`0989012100`" in README
    total = 1100 * 9_990_011
    assert total == 10_989_012_100
    assert len(str(total)) == 11
    assert f"{total % HASH_MODULUS:010d}" == "0989012100"
    assert int(RDFI_ROUTINGS[0][:8]) == 9_990_011


def test_hand_check_3_batch_total():
    assert "**$23,094.59**" in README and "`000002309459`" in README
    parts = ["1824.53", "4201.90", "1213.28", "2705.96", "4792.30", "2302.18", "3069.80", "2984.64", "0.00"]
    assert sum(parse_dollars(p) for p in parts) == 2_309_459
    text = (ROOT / "examples" / "clean.ach").read_text(encoding="utf-8")
    report = validate(text)
    control = report.ach.batches[0].control
    assert control.get("total_credit") == "000002309459"
    amounts = [e.record.get("amount") for e in report.ach.batches[0].entries]
    assert sorted(int(a) for a in amounts) == sorted(parse_dollars(p) for p in parts)


def test_readme_lists_demo_routing_numbers():
    for routing in (ODFI_ROUTING, *RDFI_ROUTINGS):
        assert f"`{routing}`" in README
        assert routing == with_check_digit(routing[:8])


def test_moov_example_from_sources_section():
    assert f"{998877665544 % HASH_MODULUS:010d}" == "8877665544"


def test_microsoft_example_from_sources_section():
    assert check_digit("07640125") == 1


# ---- sample output is real output ---------------------------------------------------------
def _block(start: str, end: str) -> str:
    body = README.split(start, 1)[1].split(end, 1)[0]
    return body.split("```text\n", 1)[1].rsplit("```", 1)[0]


def test_sample_output_matches_real_output(monkeypatch, capsys):
    monkeypatch.chdir(ROOT)
    assert main(["check", "examples/broken-entries.ach", "--no-totals"]) == 1
    assert capsys.readouterr().out == _block("<!-- sample-output:start -->", "<!-- sample-output:end -->")


def test_explain_excerpt_matches_real_output(monkeypatch, capsys):
    monkeypatch.chdir(ROOT)
    main(["explain", "examples/broken-entries.ach", "--line", "5"])
    real = capsys.readouterr().out.splitlines()
    excerpt = README.split("`explain` prints one record field by field:", 1)[1].split("```text\n", 1)[1].split("```", 1)[0]
    for line in excerpt.splitlines():
        assert line in real, line


@pytest.mark.parametrize("path", ["docs/overview-light.png", "docs/findings-dark.png", "docs/example-report.html", "LICENSE"])
def test_readme_linked_files_exist(path):
    assert path in README
    assert (ROOT / path).is_file()


def test_png_files_are_real_images():
    for name in ("overview-light.png", "findings-dark.png"):
        data = (ROOT / "docs" / name).read_bytes()
        assert data[:8] == b"\x89PNG\r\n\x1a\n"
        assert len(data) > 20_000
