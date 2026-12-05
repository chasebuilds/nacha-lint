"""Command line: nacha-lint check | explain | build | demo."""

import argparse
import datetime as dt
import sys
from pathlib import Path

from nacha_lint import __version__
from nacha_lint.builder import BuildError, FileSettings, build_ach, read_payments_csv
from nacha_lint.checks import validate
from nacha_lint.config import SAME_DAY_MODES, Config, ConfigError, load_config
from nacha_lint.demo import write_demo
from nacha_lint.explain import explain
from nacha_lint.html_report import render_html
from nacha_lint.money import MoneyError, parse_dollars
from nacha_lint.report import render_json, render_text


def read_ach(path: str) -> str:
    # latin-1 maps one byte to one character, so columns stay exact and non-ASCII bytes get flagged.
    return Path(path).read_bytes().decode("latin-1")


def _config(args) -> Config:
    cfg = load_config(args.config) if args.config else Config()
    if getattr(args, "same_day_limit", None):
        cfg.same_day_limit_cents = parse_dollars(args.same_day_limit)
    if getattr(args, "same_day", None):
        cfg.same_day = args.same_day
    return cfg


def _date(text: str) -> dt.date:
    try:
        return dt.date.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected YYYY-MM-DD, got {text!r}") from None


def cmd_check(args) -> int:
    cfg = _config(args)
    report = validate(read_ach(args.file), cfg, name=args.file)
    if args.format == "json":
        output = render_json(report)
    elif args.format == "html":
        output = render_html(report)
    else:
        output = render_text(report, snippets=not args.no_snippet, totals=not args.no_totals)
    if args.output:
        Path(args.output).write_text(output, encoding="utf-8", newline="\n")
        print(f"wrote {args.output} ({'PASS' if report.ok else 'FAIL'}: {report.errors} errors, {report.warnings} warnings)")
    else:
        sys.stdout.write(output)
    if report.errors or (args.fail_on == "warning" and report.warnings):
        return 1
    return 0


def cmd_explain(args) -> int:
    cfg = _config(args)
    report = validate(read_ach(args.file), cfg, name=args.file)
    sys.stdout.write(explain(report, args.line, cfg))
    return 0


def cmd_build(args) -> int:
    payments = read_payments_csv(Path(args.csv).read_text(encoding="utf-8-sig"))
    created = args.creation_date or dt.date.today()
    settings = FileSettings(
        destination_routing=args.destination_routing or args.odfi_routing,
        origin_routing=args.origin_routing or args.odfi_routing,
        odfi=args.odfi_routing[:8],
        company_name=args.company_name,
        company_id=args.company_id,
        creation_date=created,
        creation_time=args.creation_time,
        effective_date=args.effective_date or created + dt.timedelta(days=1),
        destination_name=args.destination_name,
        origin_name=args.origin_name,
        file_id_modifier=args.file_id_modifier,
        sec_code=args.sec.upper(),
        entry_description=args.description,
    )
    text = build_ach(payments, settings)
    Path(args.output).write_text(text, encoding="ascii", newline="\n")
    report = validate(text, name=args.output)
    print(
        f"wrote {args.output}: {report.stats['entries']} entries in {report.stats['batches']} batch(es), {report.errors} errors"
    )
    return 1 if report.errors else 0


def cmd_demo(args) -> int:
    for path in write_demo(args.out):
        print(f"wrote {path.as_posix()}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="nacha-lint", description="Validate ACH files in the 94-character fixed-width layout.")
    p.add_argument("--version", action="version", version=f"nacha-lint {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    def common(sp):
        sp.add_argument("--config", help="TOML config file")
        sp.add_argument("--same-day-limit", help="per-entry same-day limit in dollars (overrides config)")
        sp.add_argument("--same-day", choices=SAME_DAY_MODES, help="treat batches as same-day: auto, always, never")

    c = sub.add_parser("check", help="validate an ACH file (exit 1 on any error)")
    c.add_argument("file")
    c.add_argument("--format", choices=("text", "json", "html"), default="text")
    c.add_argument("-o", "--output", help="write the report to this file")
    c.add_argument("--no-snippet", action="store_true", help="text format: omit the record and caret lines")
    c.add_argument("--no-totals", action="store_true", help="text format: omit the totals table")
    c.add_argument("--fail-on", choices=("error", "warning"), default="error")
    common(c)
    c.set_defaults(func=cmd_check)

    e = sub.add_parser("explain", help="field-by-field breakdown of one record")
    e.add_argument("file")
    e.add_argument("--line", type=int, required=True)
    common(e)
    e.set_defaults(func=cmd_explain)

    b = sub.add_parser("build", help="build an ACH file from a CSV of payments")
    b.add_argument("csv")
    b.add_argument("-o", "--output", required=True)
    b.add_argument("--odfi-routing", required=True, help="9-digit routing number of the originating bank")
    b.add_argument("--company-name", required=True)
    b.add_argument("--company-id", required=True)
    b.add_argument("--destination-routing")
    b.add_argument("--origin-routing")
    b.add_argument("--destination-name", default="")
    b.add_argument("--origin-name", default="")
    b.add_argument("--creation-date", type=_date, help="YYYY-MM-DD (default today)")
    b.add_argument("--creation-time", default="0000", help="HHMM")
    b.add_argument("--effective-date", type=_date, help="YYYY-MM-DD (default creation date + 1 day)")
    b.add_argument("--file-id-modifier", default="A")
    b.add_argument("--sec", default="PPD", help="SEC code for rows without a sec column")
    b.add_argument("--description", default="PAYROLL", help="company entry description")
    b.set_defaults(func=cmd_build)

    d = sub.add_parser("demo", help="write the synthetic demo files and reports")
    d.add_argument("--out", default="nacha-lint-demo")
    d.set_defaults(func=cmd_demo)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (BuildError, ConfigError, MoneyError, ValueError, OSError) as exc:
        print(f"nacha-lint: error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
