"""Text and JSON reports, plus the caret view shared with the HTML report."""

import json

from nacha_lint import __version__
from nacha_lint.checks import Report
from nacha_lint.config import STANDARD_TX_CODES
from nacha_lint.money import format_cents


def caret_line(col: int, end_col: int) -> str:
    return " " * (col - 1) + "^" * (end_col - col + 1)


def ruler() -> str:
    tens = "".join(f"{n:<10}" for n in range(0, 10))[1:95]
    ones = ("1234567890" * 10)[:94]
    return tens + "\n" + ones


def plural(n: int, word: str, many: str = "") -> str:
    return f"{n} {word}" if n == 1 else f"{n} {many or word + 's'}"


def summary_line(report: Report) -> str:
    status = "PASS" if report.ok else "FAIL"
    return f"Result: {status} ({plural(report.errors, 'error')}, {plural(report.warnings, 'warning')}, {report.infos} info)"


def render_text(report: Report, snippets: bool = True, totals: bool = True) -> str:
    s = report.stats
    out = [
        f"nacha-lint {__version__}  {report.name}",
        f"{plural(s['batches'], 'batch', 'batches')}, {plural(s['entries'], 'entry', 'entries')}, "
        f"{s['addenda']} addenda, {plural(s['lines'], 'line')}; "
        f"debits {format_cents(s['total_debit_cents'])}, credits {format_cents(s['total_credit_cents'])}",
        "",
    ]
    for f in report.findings:
        out.append(f"{report.name}:{f.line}:{f.col}: {f.severity} {f.check_id} {f.message}")
        if snippets and 0 < f.line <= len(report.lines):
            gutter = f"{f.line:>6} | "
            out.append(gutter + report.lines[f.line - 1])
            out.append(" " * (len(gutter) - 2) + "| " + caret_line(f.col, f.end_col))
    if report.findings:
        out.append("")
    if totals and report.totals:
        out.append("Totals reconciliation (stated vs computed)")
        width = max(len(r.label) for r in report.totals)
        for r in report.totals:
            mark = "ok" if r.ok else "MISMATCH"
            out.append(f"  {r.scope:<8} {r.label:<{width}}  {r.stated:>16}  {r.computed:>16}  {mark}")
        out.append("")
    out.append(summary_line(report))
    return "\n".join(out) + "\n"


def batch_tree(report: Report) -> list[dict]:
    tree = []
    for number, batch in enumerate(report.ach.batches, start=1):
        h = batch.header
        entries = []
        for e in batch.entries:
            r = e.record
            code = r.get("transaction_code")
            tx = STANDARD_TX_CODES.get(code)
            amount = r.get("amount")
            entries.append(
                {
                    "line": r.line_no,
                    "transaction_code": code,
                    "meaning": f"{tx.account} {tx.direction} ({tx.kind})" if tx else "",
                    "rdfi_routing": r.get("rdfi") + r.get("check_digit"),
                    "account_last4": r.get("account").strip()[-4:],
                    "name": r.get("receiver_name").strip(),
                    "amount_cents": int(amount) if amount.isdigit() and amount.isascii() else None,
                    "trace": r.get("trace"),
                    "addenda": len(e.addenda),
                    "addenda_lines": [a.line_no for a in e.addenda],
                }
            )
        tree.append(
            {
                "number": number,
                "line": h.line_no,
                "control_line": batch.control.line_no if batch.control else None,
                "service_class": h.get("service_class"),
                "sec_code": batch.sec_code,
                "company_name": h.get("company_name").strip(),
                "entry_description": h.get("entry_description").strip(),
                "effective_date": h.get("effective_date"),
                "entries": entries,
            }
        )
    return tree


def to_dict(report: Report) -> dict:
    return {
        "tool": "nacha-lint",
        "version": __version__,
        "file": report.name,
        "ok": report.ok,
        "summary": {"errors": report.errors, "warnings": report.warnings, "info": report.infos},
        "stats": report.stats,
        "totals": [r.to_dict() for r in report.totals],
        "findings": [f.to_dict() for f in report.findings],
        "batches": batch_tree(report),
    }


def render_json(report: Report) -> str:
    return json.dumps(to_dict(report), indent=2) + "\n"
