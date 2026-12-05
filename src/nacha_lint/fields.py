"""Record layouts for the widely used 94-character ACH format.

Positions are 1-based and inclusive, matching how published file guides print them.
Kinds:
  N      numeric, ASCII digits only
  N?     numeric or entirely blank
  A      alphanumeric (printable ASCII)
  UA     uppercase letter or digit (File ID Modifier)
  B      reserved, must be blank
  RT     10 chars: blank + 9-digit routing number, or 10 digits
  DATE   YYMMDD
  TIME?  HHMM or blank
"""

from dataclasses import dataclass

RECORD_LENGTH = 94


@dataclass(frozen=True)
class Field:
    key: str
    name: str
    start: int
    end: int
    kind: str
    required: bool = False

    @property
    def length(self) -> int:
        return self.end - self.start + 1

    def take(self, record: str) -> str:
        return record[self.start - 1 : self.end]


class Layout:
    def __init__(self, name: str, fields: tuple[Field, ...]):
        self.name = name
        self.fields = fields
        self.by_key = {f.key: f for f in fields}

    def __getitem__(self, key: str) -> Field:
        return self.by_key[key]

    def __iter__(self):
        return iter(self.fields)

    def field_at(self, column: int) -> Field | None:
        for f in self.fields:
            if f.start <= column <= f.end:
                return f
        return None


def _f(key, name, start, end, kind, required=False):
    return Field(key, name, start, end, kind, required)


FILE_HEADER = Layout(
    "File Header",
    (
        _f("record_type", "Record Type Code", 1, 1, "N", True),
        _f("priority_code", "Priority Code", 2, 3, "N", True),
        _f("immediate_destination", "Immediate Destination", 4, 13, "RT", True),
        _f("immediate_origin", "Immediate Origin", 14, 23, "RT", True),
        _f("file_creation_date", "File Creation Date", 24, 29, "DATE", True),
        _f("file_creation_time", "File Creation Time", 30, 33, "TIME?"),
        _f("file_id_modifier", "File ID Modifier", 34, 34, "UA", True),
        _f("record_size", "Record Size", 35, 37, "N", True),
        _f("blocking_factor", "Blocking Factor", 38, 39, "N", True),
        _f("format_code", "Format Code", 40, 40, "N", True),
        _f("destination_name", "Immediate Destination Name", 41, 63, "A"),
        _f("origin_name", "Immediate Origin Name", 64, 86, "A"),
        _f("reference_code", "Reference Code", 87, 94, "A"),
    ),
)

BATCH_HEADER = Layout(
    "Batch Header",
    (
        _f("record_type", "Record Type Code", 1, 1, "N", True),
        _f("service_class", "Service Class Code", 2, 4, "N", True),
        _f("company_name", "Company Name", 5, 20, "A", True),
        _f("company_discretionary", "Company Discretionary Data", 21, 40, "A"),
        _f("company_id", "Company Identification", 41, 50, "A", True),
        _f("sec_code", "Standard Entry Class Code", 51, 53, "A", True),
        _f("entry_description", "Company Entry Description", 54, 63, "A", True),
        _f("descriptive_date", "Company Descriptive Date", 64, 69, "A"),
        _f("effective_date", "Effective Entry Date", 70, 75, "DATE", True),
        _f("settlement_date", "Settlement Date (Julian)", 76, 78, "N?"),
        _f("originator_status", "Originator Status Code", 79, 79, "A"),
        _f("odfi", "Originating DFI Identification", 80, 87, "N", True),
        _f("batch_number", "Batch Number", 88, 94, "N", True),
    ),
)

ENTRY = Layout(
    "Entry Detail",
    (
        _f("record_type", "Record Type Code", 1, 1, "N", True),
        _f("transaction_code", "Transaction Code", 2, 3, "N", True),
        _f("rdfi", "Receiving DFI Identification", 4, 11, "N", True),
        _f("check_digit", "Check Digit", 12, 12, "N", True),
        _f("account", "DFI Account Number", 13, 29, "A", True),
        _f("amount", "Amount", 30, 39, "N", True),
        _f("id_number", "Identification Number", 40, 54, "A"),
        _f("receiver_name", "Receiving Individual/Company Name", 55, 76, "A", True),
        _f("discretionary", "Discretionary Data", 77, 78, "A"),
        _f("addenda_indicator", "Addenda Record Indicator", 79, 79, "N", True),
        _f("trace", "Trace Number", 80, 94, "N", True),
    ),
)

ENTRY_CTX = Layout(
    "Entry Detail (CTX)",
    (
        _f("record_type", "Record Type Code", 1, 1, "N", True),
        _f("transaction_code", "Transaction Code", 2, 3, "N", True),
        _f("rdfi", "Receiving DFI Identification", 4, 11, "N", True),
        _f("check_digit", "Check Digit", 12, 12, "N", True),
        _f("account", "DFI Account Number", 13, 29, "A", True),
        _f("amount", "Amount", 30, 39, "N", True),
        _f("id_number", "Identification Number", 40, 54, "A"),
        _f("addenda_count", "Number of Addenda Records", 55, 58, "N", True),
        _f("receiver_name", "Receiving Company Name/ID Number", 59, 74, "A", True),
        _f("reserved", "Reserved", 75, 76, "B"),
        _f("discretionary", "Discretionary Data", 77, 78, "A"),
        _f("addenda_indicator", "Addenda Record Indicator", 79, 79, "N", True),
        _f("trace", "Trace Number", 80, 94, "N", True),
    ),
)

ADDENDA = Layout(
    "Addenda",
    (
        _f("record_type", "Record Type Code", 1, 1, "N", True),
        _f("addenda_type", "Addenda Type Code", 2, 3, "N", True),
        _f("payment_info", "Payment Related Information", 4, 83, "A"),
        _f("addenda_seq", "Addenda Sequence Number", 84, 87, "N", True),
        _f("entry_seq", "Entry Detail Sequence Number", 88, 94, "N", True),
    ),
)

BATCH_CONTROL = Layout(
    "Batch Control",
    (
        _f("record_type", "Record Type Code", 1, 1, "N", True),
        _f("service_class", "Service Class Code", 2, 4, "N", True),
        _f("entry_addenda_count", "Entry/Addenda Count", 5, 10, "N", True),
        _f("entry_hash", "Entry Hash", 11, 20, "N", True),
        _f("total_debit", "Total Debit Entry Dollar Amount", 21, 32, "N", True),
        _f("total_credit", "Total Credit Entry Dollar Amount", 33, 44, "N", True),
        _f("company_id", "Company Identification", 45, 54, "A", True),
        _f("mac", "Message Authentication Code", 55, 73, "N?"),
        _f("reserved", "Reserved", 74, 79, "B"),
        _f("odfi", "Originating DFI Identification", 80, 87, "N", True),
        _f("batch_number", "Batch Number", 88, 94, "N", True),
    ),
)

FILE_CONTROL = Layout(
    "File Control",
    (
        _f("record_type", "Record Type Code", 1, 1, "N", True),
        _f("batch_count", "Batch Count", 2, 7, "N", True),
        _f("block_count", "Block Count", 8, 13, "N", True),
        _f("entry_addenda_count", "Entry/Addenda Count", 14, 21, "N", True),
        _f("entry_hash", "Entry Hash", 22, 31, "N", True),
        _f("total_debit", "Total Debit Entry Dollar Amount in File", 32, 43, "N", True),
        _f("total_credit", "Total Credit Entry Dollar Amount in File", 44, 55, "N", True),
        _f("reserved", "Reserved", 56, 94, "B"),
    ),
)

FILLER = Layout("Filler", (_f("filler", "Filler (all 9s)", 1, 94, "N", True),))

ALL_LAYOUTS = (FILE_HEADER, BATCH_HEADER, ENTRY, ENTRY_CTX, ADDENDA, BATCH_CONTROL, FILE_CONTROL)


def layout_for(type_code: str, sec_code: str = "") -> Layout | None:
    if type_code == "6":
        return ENTRY_CTX if sec_code == "CTX" else ENTRY
    return {
        "1": FILE_HEADER,
        "5": BATCH_HEADER,
        "7": ADDENDA,
        "8": BATCH_CONTROL,
        "9": FILE_CONTROL,
    }.get(type_code)
