"""Check registry and the Finding record."""

from dataclasses import asdict, dataclass

SEVERITIES = ("error", "warning", "info")


@dataclass(frozen=True)
class Check:
    id: str
    category: str
    severity: str
    title: str


_CHECKS = (
    # Record layout
    Check("NL001", "layout", "error", "Record is not exactly 94 characters"),
    Check("NL002", "layout", "error", "Unknown record type code"),
    Check("NL003", "layout", "error", "Numeric field holds a non-digit"),
    Check("NL004", "layout", "error", "Alphanumeric field holds a disallowed character"),
    Check("NL005", "layout", "error", "Required field is blank"),
    Check("NL006", "layout", "error", "File header record size is not 094"),
    Check("NL007", "layout", "error", "File header blocking factor is not 10"),
    Check("NL008", "layout", "error", "File header format code is not 1"),
    Check("NL009", "layout", "error", "File is not padded to a multiple of 10 lines with 9-filler"),
    Check("NL010", "layout", "error", "Record out of sequence or missing"),
    Check("NL011", "layout", "warning", "File header priority code is not 01"),
    Check("NL012", "layout", "warning", "Reserved field is not blank"),
    Check("NL013", "layout", "error", "Blank line or content after the file control record"),
    # Totals
    Check("NL020", "totals", "error", "Batch entry/addenda count does not match"),
    Check("NL021", "totals", "error", "Batch entry hash does not match"),
    Check("NL022", "totals", "error", "Batch total debit amount does not match"),
    Check("NL023", "totals", "error", "Batch total credit amount does not match"),
    Check("NL024", "totals", "error", "Service class code conflicts with entry direction"),
    Check("NL025", "totals", "error", "Batch control disagrees with its batch header"),
    Check("NL026", "totals", "error", "Batch numbers are not ascending"),
    Check("NL027", "totals", "error", "File control batch count does not match"),
    Check("NL028", "totals", "error", "File control block count does not match"),
    Check("NL029", "totals", "error", "File control entry/addenda count does not match"),
    Check("NL030", "totals", "error", "File control entry hash does not match"),
    Check("NL031", "totals", "error", "File control total debit amount does not match"),
    Check("NL032", "totals", "error", "File control total credit amount does not match"),
    Check("NL033", "totals", "error", "Service class code is not 200, 220 or 225"),
    # Routing
    Check("NL040", "routing", "error", "RDFI routing check digit is wrong"),
    Check("NL041", "routing", "error", "Immediate destination routing check digit is wrong"),
    Check("NL042", "routing", "error", "Immediate origin routing check digit is wrong"),
    # Transaction codes
    Check("NL050", "transaction", "error", "Transaction code is not recognized"),
    Check("NL051", "transaction", "error", "Prenote entry has a non-zero amount"),
    Check("NL052", "transaction", "error", "Zero-dollar remittance code misused"),
    Check("NL053", "transaction", "warning", "Live entry has a zero amount"),
    # SEC code rules
    Check("NL060", "sec", "warning", "SEC code is not in the configured rule set"),
    Check("NL061", "sec", "error", "Addenda indicator does not match addenda present"),
    Check("NL062", "sec", "error", "Too many addenda for this SEC code"),
    Check("NL063", "sec", "error", "CTX number-of-addenda field does not match"),
    Check("NL064", "sec", "error", "Addenda type code is not the expected value"),
    Check("NL065", "sec", "error", "Addenda sequence numbers are not 1, 2, 3..."),
    Check("NL066", "sec", "error", "Addenda entry sequence does not match its trace number"),
    # Trace numbers
    Check("NL070", "trace", "error", "Trace numbers are not ascending within the batch"),
    Check("NL071", "trace", "error", "Trace number prefix does not match the batch ODFI"),
    Check("NL072", "trace", "error", "Trace number repeats in the file"),
    # Dates and limits
    Check("NL080", "dates", "error", "Effective entry date is not a valid YYMMDD date"),
    Check("NL081", "dates", "error", "File creation date is not a valid YYMMDD date"),
    Check("NL082", "dates", "error", "File creation time is not a valid HHMM time"),
    Check("NL083", "dates", "error", "Same-day entry exceeds the configured dollar limit"),
    # Duplicates
    Check("NL090", "duplicates", "warning", "Possible duplicate entry"),
)

CHECKS: dict[str, Check] = {c.id: c for c in _CHECKS}

CATEGORY_TITLES = {
    "layout": "Record layout",
    "totals": "Totals and controls",
    "routing": "Routing check digits",
    "transaction": "Transaction codes",
    "sec": "SEC code rules",
    "trace": "Trace numbers",
    "dates": "Dates and limits",
    "duplicates": "Duplicates",
}


@dataclass(frozen=True)
class Finding:
    check_id: str
    severity: str
    line: int
    col: int
    end_col: int
    message: str
    field: str = ""

    @property
    def title(self) -> str:
        return CHECKS[self.check_id].title

    def to_dict(self) -> dict:
        data = asdict(self)
        data["title"] = self.title
        return data

    def sort_key(self):
        return (self.line, self.col, self.check_id, self.message)
