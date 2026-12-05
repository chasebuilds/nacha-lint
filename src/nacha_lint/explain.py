"""Field-by-field breakdown of one record."""

from nacha_lint.aba import check_digit, is_digits
from nacha_lint.checks import SERVICE_CLASSES, Report, parse_yymmdd
from nacha_lint.config import Config
from nacha_lint.fields import FILLER, Field
from nacha_lint.money import format_cents


def _note(f: Field, value: str, record_value, cfg: Config) -> str:
    key = f.key
    if key == "transaction_code":
        tx = cfg.tx_code(value)
        return f"{tx.account} {tx.direction} ({tx.kind})" if tx else "not a recognized code"
    if key == "service_class":
        return SERVICE_CLASSES.get(value, "not 200, 220 or 225")
    if key in ("amount", "total_debit", "total_credit") and is_digits(value):
        return format_cents(int(value))
    if key == "check_digit" and is_digits(value) and is_digits(record_value("rdfi")):
        expected = check_digit(record_value("rdfi"))
        return "valid" if expected == int(value) else f"should be {expected}"
    if f.kind == "DATE":
        day = parse_yymmdd(value)
        return day.isoformat() if day else "not a valid date"
    if key == "trace" and is_digits(value):
        return f"ODFI {value[:8]}, sequence {int(value[8:])}"
    if f.kind == "RT":
        if value[:1] == " " and is_digits(value[1:]):
            return "routing number, check digit " + (
                "valid" if check_digit(value[1:9]) == int(value[9]) else f"should be {check_digit(value[1:9])}"
            )
        return "10-digit identifier (not checked as a routing number)" if is_digits(value) else ""
    if key == "addenda_indicator":
        return {"0": "no addenda", "1": "addenda follow"}.get(value, "")
    if f.kind == "B":
        return "reserved" if not value.strip() else "reserved, should be blank"
    return ""


def explain(report: Report, line_no: int, config: Config | None = None) -> str:
    cfg = config or Config()
    if not 1 <= line_no <= len(report.lines):
        raise ValueError(f"line {line_no} is outside the file (1-{len(report.lines)})")
    rec = report.ach.record_at(line_no)
    raw = report.lines[line_no - 1]
    out = []
    if rec is None or rec.layout is None:
        out.append(f"Line {line_no}: no known record layout (record type {raw[:1]!r})")
        out.append(f"  {raw!r}")
    elif rec.layout is FILLER:
        out.append(f"Line {line_no}: Filler (94 nines, pads the file to a multiple of 10 lines)")
    else:
        out.append(f"Line {line_no}: {rec.layout.name}, {len(raw)} characters")
        out.append(f"  {'Pos':<7} {'Len':>3}  {'Field':<40} {'Value':<26} Note")
        for f in rec.layout:
            value = f.take(rec.padded)
            note = _note(f, value, rec.get, cfg)
            pos = f"{f.start:02d}-{f.end:02d}"
            out.append(f"  {pos:<7} {f.length:>3}  {f.name:<40} {'[' + value + ']':<26} {note}".rstrip())
    found = [f for f in report.findings if f.line == line_no]
    out.append("")
    if found:
        out.append("Findings on this line:")
        for f in found:
            out.append(f"  {f.line}:{f.col} {f.severity} {f.check_id} {f.message}")
    else:
        out.append("No findings on this line.")
    return "\n".join(out) + "\n"
