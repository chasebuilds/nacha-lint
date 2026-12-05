"""Build ACH files from a CSV of payments, so the validator has something real to read."""

import csv
import datetime as dt
import io
from dataclasses import dataclass, field

from nacha_lint.aba import is_digits, is_valid_routing
from nacha_lint.checks import HASH_MODULUS, PRINTABLE, direction_fallback, to_int
from nacha_lint.config import Config
from nacha_lint.model import FILLER_LINE, parse, split_lines
from nacha_lint.money import MoneyError, parse_dollars

ACCOUNT_BASE = {"checking": 20, "savings": 30}
CSV_REQUIRED = ("name", "routing", "account", "account_type", "direction", "amount")
CSV_OPTIONAL = ("id_number", "prenote", "addenda", "batch", "sec", "description")
TRUE_WORDS = {"1", "true", "yes", "y"}


class BuildError(ValueError):
    pass


@dataclass(frozen=True)
class Payment:
    name: str
    routing: str
    account: str
    account_type: str
    direction: str
    amount_cents: int
    id_number: str = ""
    prenote: bool = False
    addenda: tuple[str, ...] = ()
    batch: str = "1"
    sec: str = ""
    description: str = ""

    @property
    def transaction_code(self) -> str:
        base = ACCOUNT_BASE[self.account_type]
        return str(base + (2 if self.direction == "credit" else 7) + (1 if self.prenote else 0))


@dataclass(frozen=True)
class FileSettings:
    destination_routing: str
    origin_routing: str
    odfi: str
    company_name: str
    company_id: str
    creation_date: dt.date
    effective_date: dt.date
    destination_name: str = ""
    origin_name: str = ""
    creation_time: str = "0000"
    file_id_modifier: str = "A"
    reference_code: str = ""
    sec_code: str = "PPD"
    entry_description: str = "PAYROLL"
    descriptive_date: str = ""
    discretionary: str = ""


@dataclass
class _Batch:
    key: tuple[str, str]
    sec: str
    description: str
    payments: list[Payment] = field(default_factory=list)


def an(value: str, length: int) -> str:
    """Alphanumeric: left-justified, blank-filled, truncated to the field."""
    if any(c not in PRINTABLE for c in value):
        raise BuildError(f"non-printable or non-ASCII character in {value!r}")
    return value[:length].ljust(length)


def num(value: int, length: int) -> str:
    text = str(value)
    if value < 0 or len(text) > length:
        raise BuildError(f"{value} does not fit in {length} digits")
    return text.zfill(length)


def yymmdd(day: dt.date) -> str:
    return day.strftime("%y%m%d")


def _routing_field(value: str) -> str:
    if len(value) == 9 and is_digits(value):
        return " " + value
    if len(value) == 10 and is_digits(value):
        return value
    raise BuildError(f"routing field must be 9 digits (or 10 digits): {value!r}")


def read_payments_csv(text: str) -> list[Payment]:
    reader = csv.DictReader(io.StringIO(text))
    missing = [c for c in CSV_REQUIRED if c not in (reader.fieldnames or [])]
    if missing:
        raise BuildError(f"CSV is missing column(s): {', '.join(missing)}")
    payments = []
    for row_no, row in enumerate(reader, start=2):

        def cell(name: str, row=row) -> str:
            return (row.get(name) or "").strip()

        try:
            amount = parse_dollars(cell("amount"))
        except MoneyError as exc:
            raise BuildError(f"row {row_no}: {exc}") from None
        account_type = cell("account_type").lower()
        direction = cell("direction").lower()
        if account_type not in ACCOUNT_BASE:
            raise BuildError(f"row {row_no}: account_type must be checking or savings")
        if direction not in ("credit", "debit"):
            raise BuildError(f"row {row_no}: direction must be credit or debit")
        routing = cell("routing")
        if not is_valid_routing(routing):
            raise BuildError(f"row {row_no}: routing {routing!r} is not 9 digits with a valid check digit")
        prenote = cell("prenote").lower() in TRUE_WORDS
        if prenote and amount:
            raise BuildError(f"row {row_no}: a prenote must have a zero amount")
        if not cell("account"):
            raise BuildError(f"row {row_no}: account is blank")
        addenda = tuple(a.strip() for a in cell("addenda").split("|") if a.strip())
        payments.append(
            Payment(
                name=cell("name"),
                routing=routing,
                account=cell("account"),
                account_type=account_type,
                direction=direction,
                amount_cents=amount,
                id_number=cell("id_number"),
                prenote=prenote,
                addenda=addenda,
                batch=cell("batch") or "1",
                sec=cell("sec").upper(),
                description=cell("description"),
            )
        )
    if not payments:
        raise BuildError("CSV has no payment rows")
    return payments


def file_header(s: FileSettings) -> str:
    return (
        "1"
        + "01"
        + _routing_field(s.destination_routing)
        + _routing_field(s.origin_routing)
        + yymmdd(s.creation_date)
        + an(s.creation_time, 4)
        + an(s.file_id_modifier, 1)
        + "094"
        + "10"
        + "1"
        + an(s.destination_name, 23)
        + an(s.origin_name, 23)
        + an(s.reference_code, 8)
    )


def batch_control(sc: str, count: int, entry_hash: int, debit: int, credit: int, company_id: str, odfi: str, number: int) -> str:
    return (
        "8"
        + sc
        + num(count, 6)
        + num(entry_hash % HASH_MODULUS, 10)
        + num(debit, 12)
        + num(credit, 12)
        + an(company_id, 10)
        + " " * 19
        + " " * 6
        + odfi
        + num(number, 7)
    )


def file_control(batches: int, lines_before_padding: int, count: int, entry_hash: int, debit: int, credit: int) -> str:
    blocks = -(-(lines_before_padding) // 10)
    return (
        "9"
        + num(batches, 6)
        + num(blocks, 6)
        + num(count, 8)
        + num(entry_hash % HASH_MODULUS, 10)
        + num(debit, 12)
        + num(credit, 12)
        + " " * 39
    )


def pad_lines(lines: list[str]) -> list[str]:
    return lines + [FILLER_LINE] * (-len(lines) % 10)


def _group(payments: list[Payment], settings: FileSettings) -> list[_Batch]:
    batches: dict[tuple[str, str], _Batch] = {}
    for p in payments:
        sec = p.sec or settings.sec_code
        key = (p.batch, sec)
        if key not in batches:
            batches[key] = _Batch(key, sec, p.description or settings.entry_description)
        batches[key].payments.append(p)
    return list(batches.values())


def build_ach(payments: list[Payment], settings: FileSettings) -> str:
    if len(settings.odfi) != 8 or not is_digits(settings.odfi):
        raise BuildError("odfi must be the first 8 digits of the originating routing number")
    lines = [file_header(settings)]
    trace_seq = 0
    f_count = f_hash = f_debit = f_credit = 0
    groups = _group(payments, settings)
    for number, group in enumerate(groups, start=1):
        directions = {p.direction for p in group.payments}
        sc = "200" if len(directions) > 1 else ("220" if directions == {"credit"} else "225")
        lines.append(
            "5"
            + sc
            + an(settings.company_name, 16)
            + an(settings.discretionary, 20)
            + an(settings.company_id, 10)
            + an(group.sec, 3)
            + an(group.description, 10)
            + an(settings.descriptive_date, 6)
            + yymmdd(settings.effective_date)
            + "   "
            + "1"
            + settings.odfi
            + num(number, 7)
        )
        count = b_hash = debit = credit = 0
        for p in group.payments:
            if group.sec == "TEL" and p.addenda:
                raise BuildError("TEL entries carry no addenda")
            trace_seq += 1
            trace = settings.odfi + num(trace_seq, 7)
            indicator = "1" if p.addenda else "0"
            head = "6" + p.transaction_code + p.routing[:8] + p.routing[8] + an(p.account, 17) + num(p.amount_cents, 10)
            if group.sec == "CTX":
                body = an(p.id_number, 15) + num(len(p.addenda), 4) + an(p.name, 16) + "  " + "  "
            else:
                if len(p.addenda) > 1:
                    raise BuildError(f"{group.sec} entries take at most one addenda record")
                body = an(p.id_number, 15) + an(p.name, 22) + "  "
            lines.append(head + body + indicator + trace)
            for seq, info in enumerate(p.addenda, start=1):
                lines.append("7" + "05" + an(info, 80) + num(seq, 4) + trace[-7:])
            count += 1 + len(p.addenda)
            b_hash += int(p.routing[:8])
            if p.direction == "debit":
                debit += p.amount_cents
            else:
                credit += p.amount_cents
        lines.append(batch_control(sc, count, b_hash, debit, credit, settings.company_id, settings.odfi, number))
        f_count += count
        f_hash += b_hash
        f_debit += debit
        f_credit += credit
    lines.append(file_control(len(groups), len(lines) + 1, f_count, f_hash, f_debit, f_credit))
    return "\n".join(pad_lines(lines)) + "\n"


def rebalance(text: str) -> str:
    """Recompute every batch control and the file control from the entries, and re-pad.

    Used to plant entry-level mistakes while keeping the totals consistent.
    """
    ach, _ = parse(text)
    lines = split_lines(text)
    cfg = Config()
    f_count = f_hash = f_debit = f_credit = 0
    for batch in ach.batches:
        count = b_hash = debit = credit = 0
        for entry in batch.entries:
            r = entry.record
            count += 1 + len(entry.addenda)
            rdfi = to_int(r.get("rdfi")) or 0
            b_hash += rdfi
            amount = to_int(r.get("amount")) or 0
            code = r.get("transaction_code")
            tx = cfg.tx_code(code)
            direction = tx.direction if tx else direction_fallback(code)
            if direction == "debit":
                debit += amount
            elif direction == "credit":
                credit += amount
        h = batch.header
        if batch.control is not None:
            lines[batch.control.line_no - 1] = batch_control(
                h.get("service_class"),
                count,
                b_hash,
                debit,
                credit,
                h.get("company_id"),
                h.get("odfi"),
                to_int(h.get("batch_number")) or 0,
            )
        f_count += count
        f_hash += b_hash
        f_debit += debit
        f_credit += credit
    body = [line for line in lines if line != FILLER_LINE]
    if ach.control is not None:
        idx = ach.control.line_no - 1 - sum(1 for line in lines[: ach.control.line_no - 1] if line == FILLER_LINE)
        body[idx] = file_control(len(ach.batches), len(body), f_count, f_hash, f_debit, f_credit)
    return "\n".join(pad_lines(body)) + "\n"
