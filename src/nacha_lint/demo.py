"""Deterministic synthetic demo: one clean file and two files with planted mistakes.

Everything here is invented. The originator is "Example Payroll Co (fictional)". The routing
numbers are made up from the prefix 0999 plus a valid check digit; they are illustrative and
were not looked up in any directory. Account numbers come from random.Random(2026).
"""

import csv
import datetime as dt
import io
import random
from pathlib import Path

from nacha_lint.aba import with_check_digit
from nacha_lint.builder import FileSettings, build_ach, read_payments_csv, rebalance
from nacha_lint.checks import validate
from nacha_lint.fields import Field
from nacha_lint.html_report import render_html
from nacha_lint.model import FILLER_LINE, parse, split_lines

SEED = 2026
ODFI_ROUTING = with_check_digit("09990001")
RDFI_ROUTINGS = tuple(with_check_digit(p) for p in ("09990011", "09990023", "09990047", "09990052", "09990068"))

SETTINGS = FileSettings(
    destination_routing=ODFI_ROUTING,
    origin_routing=ODFI_ROUTING,
    odfi=ODFI_ROUTING[:8],
    company_name="EXAMPLE PAYROLL",
    company_id="9000000001",
    creation_date=dt.date(2026, 3, 2),
    creation_time="0900",
    effective_date=dt.date(2026, 3, 3),
    destination_name="FICTIONAL ODFI BANK",
    origin_name="EXAMPLE PAYROLL CO FICT",
    reference_code="DEMO",
)

CONFIG_EXAMPLE = """\
# nacha-lint configuration example. Every value here is a setting, not a statement of the rules.
# Check the current limits and codes with your ODFI before relying on them.

[same_day]
# auto: a batch is treated as same-day when its effective entry date equals the file creation date.
mode = "auto"
# Placeholder per-entry limit in dollars. Set it to the limit your ODFI gives you.
limit = "1000000.00"

# SEC codes with rules. Codes not listed here get a warning (NL060) and skip SEC-specific checks.
[sec.PPD]
max_addenda = 1
[sec.CCD]
max_addenda = 1
[sec.WEB]
max_addenda = 1
[sec.TEL]
max_addenda = 0
[sec.CTX]
max_addenda = 9999
addenda_count_field = true

# Extra transaction codes (for example general ledger or loan codes) your ODFI accepts.
# Uncomment and adjust; nothing beyond checking (2x) and savings (3x) is allowed by default.
# [transaction_codes]
# "42" = { account = "gl", direction = "credit", kind = "live" }
# "47" = { account = "gl", direction = "debit", kind = "live" }

# Per-check severity: error, warning, info or off.
[severity]
NL090 = "warning"
"""


def _money(cents: int) -> str:
    return f"{cents // 100}.{cents % 100:02d}"


def payments_csv() -> str:
    rng = random.Random(SEED)
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(
        [
            "name",
            "routing",
            "account",
            "account_type",
            "direction",
            "amount",
            "id_number",
            "prenote",
            "addenda",
            "batch",
            "sec",
            "description",
        ]
    )
    for i in range(1, 10):
        prenote = i == 9
        amount = 0 if prenote else rng.randrange(120_000, 480_000)
        w.writerow(
            [
                f"EMPLOYEE {i:02d}",
                RDFI_ROUTINGS[rng.randrange(len(RDFI_ROUTINGS))],
                str(rng.randrange(10**9, 10**10)),
                "savings" if i in (3, 6) else "checking",
                "credit",
                _money(amount),
                f"EMP{i:04d}",
                "yes" if prenote else "",
                "PAY PERIOD 2026-02-16 TO 2026-03-01" if i == 1 else "",
                "1",
                "PPD",
                "PAYROLL",
            ]
        )
    for i in range(1, 4):
        w.writerow(
            [
                f"CLIENT CO {i} FICT",
                RDFI_ROUTINGS[rng.randrange(len(RDFI_ROUTINGS))],
                str(rng.randrange(10**9, 10**10)),
                "checking",
                "debit",
                _money(rng.randrange(25_000, 90_000)),
                f"CL{i:04d}",
                "",
                "",
                "2",
                "CCD",
                "SVC FEES",
            ]
        )
    w.writerow(
        [
            "VENDOR SUPPLY",
            RDFI_ROUTINGS[rng.randrange(len(RDFI_ROUTINGS))],
            str(rng.randrange(10**9, 10**10)),
            "checking",
            "credit",
            _money(rng.randrange(500_000, 900_000)),
            "VEND0001",
            "",
            "REF*IV*INV-0001~|REF*IV*INV-0002~|REF*IV*INV-0003~",
            "3",
            "CTX",
            "VENDOR PAY",
        ]
    )
    return buf.getvalue()


def clean_ach() -> str:
    return build_ach(read_payments_csv(payments_csv()), SETTINGS)


def set_field(line: str, f: Field, value: str) -> str:
    if len(value) != f.length:
        raise ValueError(f"{f.name} needs {f.length} characters, got {len(value)}")
    return line[: f.start - 1] + value + line[f.end :]


def broken_entries_ach() -> str:
    """Entry-level mistakes; controls are recomputed afterwards so totals still agree."""
    text = clean_ach()
    ach, _ = parse(text)
    lines = split_lines(text)
    b1, b2, b3 = ach.batches
    e = [x.record for x in b1.entries]

    def put(rec, key, value):
        lines[rec.line_no - 1] = set_field(lines[rec.line_no - 1], rec.field(key), value)

    put(e[1], "check_digit", str((int(e[1].get("check_digit")) + 1) % 10))
    code = e[2].get("transaction_code")
    put(e[2], "transaction_code", code[0] + "3")
    t3, t4 = e[3].get("trace"), e[4].get("trace")
    put(e[3], "trace", t4)
    put(e[4], "trace", t3)
    put(e[5], "addenda_indicator", "1")
    src = lines[e[7].line_no - 1]
    dst = lines[e[6].line_no - 1]
    lines[e[6].line_no - 1] = dst[:3] + src[3:54] + dst[54:]
    put(b2.header, "effective_date", "260231")
    put(b2.entries[0].record, "transaction_code", "22")
    put(b3.entries[0].record, "addenda_count", "0002")
    return rebalance("\n".join(lines) + "\n")


def broken_totals_ach() -> str:
    """Control-record mistakes and a padding/length problem; entries are untouched."""
    text = clean_ach()
    ach, _ = parse(text)
    lines = split_lines(text)
    b1, b2, b3 = ach.batches

    def bump(rec, key, delta):
        f = rec.field(key)
        old = f.take(lines[rec.line_no - 1])
        lines[rec.line_no - 1] = set_field(lines[rec.line_no - 1], f, str(int(old) + delta).zfill(f.length))

    bump(b1.control, "total_credit", 1000)
    bump(b2.control, "entry_hash", 1)
    bump(ach.control, "entry_addenda_count", 1)
    addenda = b3.entries[0].addenda[1]
    lines[addenda.line_no - 1] += " "
    lines.remove(FILLER_LINE)
    return "\n".join(lines) + "\n"


def generate_demo() -> dict[str, str]:
    """File name -> exact contents. examples/ in the repo must equal this."""
    return {
        "payments.csv": payments_csv(),
        "clean.ach": clean_ach(),
        "broken-totals.ach": broken_totals_ach(),
        "broken-entries.ach": broken_entries_ach(),
        "nacha-lint.toml": CONFIG_EXAMPLE,
    }


def example_report_html() -> str:
    """docs/example-report.html must equal this."""
    return render_html(validate(broken_totals_ach(), name="broken-totals.ach"))


def write_demo(out_dir: str | Path) -> list[Path]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    written = []
    files = generate_demo()
    for name, content in files.items():
        path = out / name
        path.write_text(content, encoding="utf-8", newline="\n")
        written.append(path)
    for name in ("clean.ach", "broken-totals.ach", "broken-entries.ach"):
        path = out / name.replace(".ach", ".report.html")
        path.write_text(render_html(validate(files[name], name=name)), encoding="utf-8", newline="\n")
        written.append(path)
    return written
