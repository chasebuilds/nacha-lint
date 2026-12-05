"""The validator: runs every check over a parsed ACH file and returns a Report."""

import datetime as dt
from dataclasses import dataclass, field

from nacha_lint.aba import check_digit, is_digits, is_valid_routing
from nacha_lint.config import Config
from nacha_lint.fields import FILLER, RECORD_LENGTH, Field
from nacha_lint.findings import Finding
from nacha_lint.model import AchFile, Batch, Record, parse, split_lines
from nacha_lint.money import format_cents

HASH_MODULUS = 10**10
SERVICE_CLASSES = {"200": "mixed debits and credits", "220": "credits only", "225": "debits only"}
PRINTABLE = frozenset(chr(c) for c in range(0x20, 0x7F))
UPPER_ALNUM = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789")
HEADER_CONSTANTS = {
    "priority_code": ("01", "NL011"),
    "record_size": ("094", "NL006"),
    "blocking_factor": ("10", "NL007"),
    "format_code": ("1", "NL008"),
}
DATE_CHECKS = {"effective_date": "NL080", "file_creation_date": "NL081"}


@dataclass(frozen=True)
class TotalRow:
    scope: str
    label: str
    stated: str
    computed: str
    ok: bool
    line: int
    col: int
    check_id: str

    def to_dict(self) -> dict:
        return dict(self.__dict__)


@dataclass
class Report:
    name: str
    ach: AchFile
    lines: list[str]
    findings: list[Finding] = field(default_factory=list)
    totals: list[TotalRow] = field(default_factory=list)
    stats: dict = field(default_factory=dict)

    def count(self, severity: str) -> int:
        return sum(1 for f in self.findings if f.severity == severity)

    @property
    def errors(self) -> int:
        return self.count("error")

    @property
    def warnings(self) -> int:
        return self.count("warning")

    @property
    def infos(self) -> int:
        return self.count("info")

    @property
    def ok(self) -> bool:
        return self.errors == 0

    def ids(self) -> set[str]:
        return {f.check_id for f in self.findings}

    def by_id(self, check_id: str) -> list[Finding]:
        return [f for f in self.findings if f.check_id == check_id]


def to_int(text: str) -> int | None:
    return int(text) if is_digits(text) else None


def parse_yymmdd(text: str) -> dt.date | None:
    if len(text) != 6 or not is_digits(text):
        return None
    try:
        return dt.date(2000 + int(text[:2]), int(text[2:4]), int(text[4:]))
    except ValueError:
        return None


def valid_hhmm(text: str) -> bool:
    return len(text) == 4 and is_digits(text) and int(text[:2]) < 24 and int(text[2:]) < 60


def direction_fallback(code: str) -> str | None:
    """For codes outside the known table, read the second digit (0-4 credit, 5-9 debit)."""
    if len(code) != 2 or not is_digits(code):
        return None
    return "credit" if int(code[1]) <= 4 else "debit"


class _Validator:
    def __init__(self, config: Config):
        self.cfg = config
        self.findings: list[Finding] = []
        self.totals: list[TotalRow] = []

    def emit(self, check_id: str, line: int, col: int, end_col: int, message: str, field_name: str = "") -> None:
        severity = self.cfg.severity_for(check_id)
        if severity == "off":
            return
        self.findings.append(Finding(check_id, severity, line, col, max(col, end_col), message, field_name))

    def emit_field(self, check_id: str, rec: Record, f: Field, message: str, col: int | None = None) -> None:
        start = col or f.start
        end = col or f.end
        self.emit(check_id, rec.line_no, start, end, message, f.name)

    # ---- record layout -------------------------------------------------------
    def check_length(self, rec: Record) -> None:
        n = len(rec.raw)
        if n > RECORD_LENGTH:
            self.emit("NL001", rec.line_no, RECORD_LENGTH + 1, n, f"Record is {n} characters; expected 94")
        elif n < RECORD_LENGTH:
            self.emit("NL001", rec.line_no, n + 1, RECORD_LENGTH, f"Record is {n} characters; expected 94")

    def check_fields(self, rec: Record) -> None:
        is_header = rec.type_code == "1"
        for f in rec.layout:
            if f.key == "record_type" or f.end > len(rec.raw):
                continue
            val = f.take(rec.raw)
            if is_header and f.key in HEADER_CONSTANTS:
                expected, cid = HEADER_CONSTANTS[f.key]
                if val != expected:
                    self.emit_field(cid, rec, f, f"{f.name} is {val!r}; expected {expected!r}")
                continue
            if f.kind == "B":
                if val.strip(" "):
                    self.emit_field("NL012", rec, f, f"{f.name} should be blank; found {val!r}")
                continue
            if not val.strip(" "):
                if f.required:
                    self.emit_field("NL005", rec, f, f"{f.name} is blank")
                continue
            if f.kind in ("N", "N?"):
                bad = next((i for i, c in enumerate(val) if c not in "0123456789"), None)
                if bad is not None:
                    self.emit_field("NL003", rec, f, f"{f.name} must be digits; found {val[bad]!r} in {val!r}", f.start + bad)
            elif f.kind == "A":
                bad = next((i for i, c in enumerate(val) if c not in PRINTABLE), None)
                if bad is not None:
                    self.emit_field(
                        "NL004",
                        rec,
                        f,
                        f"{f.name} holds character U+{ord(val[bad]):04X}; only printable ASCII is allowed",
                        f.start + bad,
                    )
            elif f.kind == "UA":
                if val not in UPPER_ALNUM:
                    self.emit_field("NL004", rec, f, f"{f.name} must be A-Z or 0-9; found {val!r}")
            elif f.kind == "RT":
                if not ((val[0] == " " and is_digits(val[1:])) or is_digits(val)):
                    self.emit_field("NL003", rec, f, f"{f.name} must be a blank plus 9 digits, or 10 digits; found {val!r}")
            elif f.kind == "DATE":
                if parse_yymmdd(val) is None:
                    self.emit_field(DATE_CHECKS[f.key], rec, f, f"{f.name} {val!r} is not a valid YYMMDD date")
            elif f.kind == "TIME?":
                if not valid_hhmm(val):
                    self.emit_field("NL082", rec, f, f"{f.name} {val!r} is not a valid HHMM time")

    def check_header_routing(self, header: Record) -> None:
        for key, cid in (("immediate_destination", "NL041"), ("immediate_origin", "NL042")):
            f = header.field(key)
            if f.end > len(header.raw):
                continue
            val = f.take(header.raw)
            if val[0] == " " and is_digits(val[1:]) and not is_valid_routing(val[1:]):
                expected = check_digit(val[1:9])
                self.emit(
                    cid,
                    header.line_no,
                    f.end,
                    f.end,
                    f"{f.name} {val[1:]} fails the routing check digit; digit 9 should be {expected}",
                    f.name,
                )

    # ---- totals --------------------------------------------------------------
    def compare(self, scope: str, rec: Record, key: str, computed: int, cid: str, kind: str) -> None:
        f = rec.field(key)
        raw = f.take(rec.padded)
        stated = to_int(raw)

        def show(value: int) -> str:
            if kind == "money":
                return format_cents(value)
            if kind == "hash":
                return f"{value:010d}"
            return str(value)

        ok = stated == computed
        self.totals.append(
            TotalRow(scope, f.name, show(stated) if stated is not None else raw, show(computed), ok, rec.line_no, f.start, cid)
        )
        if stated is not None and not ok:
            self.emit(
                cid, rec.line_no, f.start, f.end, f"{scope}: {f.name} states {show(stated)}; computed {show(computed)}", f.name
            )


@dataclass
class _FileTotals:
    entries_addenda: int = 0
    hash_sum: int = 0
    debit: int = 0
    credit: int = 0
    entries: int = 0
    addenda: int = 0


def _same_day(cfg: Config, effective: dt.date | None, created: dt.date | None) -> bool:
    if cfg.same_day == "always":
        return True
    if cfg.same_day == "never":
        return False
    return effective is not None and effective == created


def _check_batch(v: _Validator, index: int, batch: Batch, created, totals: _FileTotals, traces, dups) -> None:
    cfg = v.cfg
    h = batch.header
    scope = f"Batch {index}"
    sc = h.get("service_class")
    sec = batch.sec_code
    odfi = h.get("odfi")
    rule = cfg.sec_rules.get(sec)
    if is_digits(sc) and sc not in SERVICE_CLASSES:
        v.emit_field("NL033", h, h.field("service_class"), f"Service class code {sc} is not 200, 220 or 225")
    if rule is None and sec:
        v.emit_field("NL060", h, h.field("sec_code"), f"SEC code {sec!r} has no configured rules; SEC-specific checks skipped")
    same_day = _same_day(cfg, parse_yymmdd(h.get("effective_date")), created)

    count = hash_sum = debit = credit = 0
    prev_trace: int | None = None
    for entry in batch.entries:
        r = entry.record
        count += 1 + len(entry.addenda)
        totals.entries += 1
        totals.addenda += len(entry.addenda)
        rdfi, cd = r.get("rdfi"), r.get("check_digit")
        if is_digits(rdfi):
            hash_sum += int(rdfi)
            if is_digits(cd) and check_digit(rdfi) != int(cd):
                v.emit_field(
                    "NL040",
                    r,
                    r.field("check_digit"),
                    f"RDFI routing {rdfi}{cd} fails the check digit; digit 9 should be {check_digit(rdfi)}",
                )
        code = r.get("transaction_code")
        amount = to_int(r.get("amount"))
        tx = cfg.tx_code(code)
        if tx is None and is_digits(code):
            v.emit_field("NL050", r, r.field("transaction_code"), f"Transaction code {code} is not recognized")
        direction = tx.direction if tx else direction_fallback(code)
        if amount is not None and direction == "debit":
            debit += amount
        elif amount is not None and direction == "credit":
            credit += amount
        if tx is not None and amount is not None:
            if tx.kind == "prenote" and amount:
                v.emit_field(
                    "NL051", r, r.field("amount"), f"Prenote code {code} carries {format_cents(amount)}; prenotes are zero-dollar"
                )
            if tx.kind == "zero":
                if amount:
                    v.emit_field("NL052", r, r.field("amount"), f"Zero-dollar code {code} carries {format_cents(amount)}")
                if sec not in cfg.zero_dollar_secs:
                    v.emit_field(
                        "NL052",
                        r,
                        r.field("transaction_code"),
                        f"Zero-dollar code {code} used in a {sec or 'blank'} batch; "
                        f"configured for {', '.join(cfg.zero_dollar_secs)}",
                    )
            if tx.kind == "live" and amount == 0:
                v.emit_field("NL053", r, r.field("amount"), f"Live code {code} with a zero amount")
        if direction == "debit" and sc == "220":
            v.emit_field("NL024", r, r.field("transaction_code"), f"Debit code {code} in a credits-only (220) batch")
        if direction == "credit" and sc == "225":
            v.emit_field("NL024", r, r.field("transaction_code"), f"Credit code {code} in a debits-only (225) batch")
        if same_day and amount is not None and amount > cfg.same_day_limit_cents:
            v.emit_field(
                "NL083",
                r,
                r.field("amount"),
                f"Same-day entry of {format_cents(amount)} is over the configured limit of "
                f"{format_cents(cfg.same_day_limit_cents)}",
            )

        # addenda
        trace = r.get("trace")
        ind = r.get("addenda_indicator")
        n = len(entry.addenda)
        ind_f = r.field("addenda_indicator")
        if ind == "1" and n == 0:
            v.emit_field("NL061", r, ind_f, "Addenda indicator is 1 but no addenda record follows")
        elif ind == "0" and n > 0:
            v.emit_field("NL061", r, ind_f, f"Addenda indicator is 0 but {n} addenda record(s) follow")
        elif is_digits(ind) and ind not in ("0", "1"):
            v.emit_field("NL061", r, ind_f, f"Addenda indicator must be 0 or 1; found {ind}")
        if rule is not None:
            if n > rule.max_addenda:
                extra = entry.addenda[rule.max_addenda]
                v.emit(
                    "NL062",
                    extra.line_no,
                    1,
                    1,
                    f"{sec} entry on line {r.line_no} has {n} addenda; configured limit is {rule.max_addenda}",
                )
            if rule.addenda_count_field and "addenda_count" in r.layout.by_key:
                stated = to_int(r.get("addenda_count"))
                if stated is not None and stated != n:
                    v.emit_field("NL063", r, r.field("addenda_count"), f"Number of addenda field says {stated}; {n} follow")
            for a in entry.addenda:
                at = a.get("addenda_type")
                if is_digits(at) and at != rule.addenda_type:
                    v.emit_field(
                        "NL064", a, a.field("addenda_type"), f"Addenda type {at}; expected {rule.addenda_type} for {sec}"
                    )
        for k, a in enumerate(entry.addenda, start=1):
            seq = to_int(a.get("addenda_seq"))
            if seq is not None and seq != k:
                v.emit_field("NL065", a, a.field("addenda_seq"), f"Addenda sequence {seq}; expected {k}")
            es = a.get("entry_seq")
            if is_digits(trace) and is_digits(es) and es != trace[-7:]:
                v.emit_field(
                    "NL066", a, a.field("entry_seq"), f"Entry detail sequence {es}; the entry's trace ends in {trace[-7:]}"
                )

        # trace numbers
        trace_f = r.field("trace")
        if is_digits(trace):
            t = int(trace)
            if prev_trace is not None and t <= prev_trace:
                v.emit_field("NL070", r, trace_f, f"Trace {trace} is not greater than the previous trace {prev_trace:015d}")
            prev_trace = t
            if is_digits(odfi) and trace[:8] != odfi:
                v.emit(
                    "NL071",
                    r.line_no,
                    80,
                    87,
                    f"Trace prefix {trace[:8]} does not match batch ODFI {odfi}",
                    trace_f.name,
                )
            if trace in traces:
                v.emit_field("NL072", r, trace_f, f"Trace {trace} already used on line {traces[trace]}")
            else:
                traces[trace] = r.line_no

        key = (rdfi + cd, r.get("account").strip(), amount, r.get("id_number").strip())
        if amount is not None and key[1]:
            if key in dups:
                v.emit(
                    "NL090",
                    r.line_no,
                    4,
                    39,
                    f"Same routing, account, amount and identification number as line {dups[key]}",
                )
            else:
                dups[key] = r.line_no

    totals.entries_addenda += count
    totals.hash_sum += hash_sum
    totals.debit += debit
    totals.credit += credit

    c = batch.control
    if c is None:
        return
    v.compare(scope, c, "entry_addenda_count", count, "NL020", "count")
    v.compare(scope, c, "entry_hash", hash_sum % HASH_MODULUS, "NL021", "hash")
    v.compare(scope, c, "total_debit", debit, "NL022", "money")
    v.compare(scope, c, "total_credit", credit, "NL023", "money")
    for key in ("service_class", "company_id", "odfi", "batch_number"):
        hv, cv = h.get(key), c.get(key)
        if hv != cv:
            v.emit_field(
                "NL025", c, c.field(key), f"{c.field(key).name} is {cv!r} here but {hv!r} in the batch header on line {h.line_no}"
            )


def validate(text: str, config: Config | None = None, name: str = "<input>") -> Report:
    cfg = config or Config()
    v = _Validator(cfg)
    ach, issues = parse(text)
    for cid, line, col, end, msg in issues:
        v.emit(cid, line, col, end, msg)
    for rec in ach.records:
        if rec.layout is None:
            continue
        v.check_length(rec)
        if rec.layout is not FILLER:
            v.check_fields(rec)

    created = None
    if ach.header is not None:
        v.check_header_routing(ach.header)
        created = parse_yymmdd(ach.header.get("file_creation_date"))

    totals = _FileTotals()
    traces: dict[str, int] = {}
    dups: dict[tuple, int] = {}
    prev_number: int | None = None
    for index, batch in enumerate(ach.batches, start=1):
        number = to_int(batch.header.get("batch_number"))
        if number is not None:
            if prev_number is not None and number <= prev_number:
                v.emit_field(
                    "NL026",
                    batch.header,
                    batch.header.field("batch_number"),
                    f"Batch number {number} is not greater than the previous batch number {prev_number}",
                )
            prev_number = number
        _check_batch(v, index, batch, created, totals, traces, dups)

    blocks = -(-ach.physical_lines // 10)
    if ach.control is not None:
        fc = ach.control
        v.compare("File", fc, "batch_count", len(ach.batches), "NL027", "count")
        v.compare("File", fc, "block_count", blocks, "NL028", "count")
        v.compare("File", fc, "entry_addenda_count", totals.entries_addenda, "NL029", "count")
        v.compare("File", fc, "entry_hash", totals.hash_sum % HASH_MODULUS, "NL030", "hash")
        v.compare("File", fc, "total_debit", totals.debit, "NL031", "money")
        v.compare("File", fc, "total_credit", totals.credit, "NL032", "money")
        n = ach.physical_lines
        if n % 10:
            need = 10 - n % 10
            v.emit("NL009", n, 1, 1, f"File has {n} lines; add {need} filler line(s) of 9s to reach {n + need}")
        elif len(ach.filler) >= 10:
            v.emit(
                "NL009",
                ach.filler[9].line_no,
                1,
                1,
                f"File has {len(ach.filler)} filler lines; a full block of filler is not needed",
            )

    v.findings.sort(key=Finding.sort_key)
    stats = {
        "lines": ach.physical_lines,
        "blocks": blocks,
        "batches": len(ach.batches),
        "entries": totals.entries,
        "addenda": totals.addenda,
        "total_debit_cents": totals.debit,
        "total_credit_cents": totals.credit,
        "entry_hash": totals.hash_sum % HASH_MODULUS,
    }
    return Report(name, ach, split_lines(text), v.findings, v.totals, stats)
