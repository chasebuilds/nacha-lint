"""Parse ACH text into a file > batches > entries > addenda tree.

The parser never raises on bad content. Structural problems come back as issues
(check id, line, col, end_col, message) so the validator can report them.
"""

from dataclasses import dataclass, field

from nacha_lint.fields import FILLER, RECORD_LENGTH, Field, Layout, layout_for

FILLER_LINE = "9" * RECORD_LENGTH


@dataclass
class Record:
    line_no: int
    raw: str
    layout: Layout | None = None

    @property
    def padded(self) -> str:
        return self.raw.ljust(RECORD_LENGTH)[:RECORD_LENGTH]

    @property
    def type_code(self) -> str:
        return self.raw[:1]

    @property
    def length_ok(self) -> bool:
        return len(self.raw) == RECORD_LENGTH

    def field(self, key: str) -> Field:
        return self.layout[key]

    def get(self, key: str) -> str:
        return self.layout[key].take(self.padded)


@dataclass
class Entry:
    record: Record
    addenda: list[Record] = field(default_factory=list)


@dataclass
class Batch:
    header: Record
    entries: list[Entry] = field(default_factory=list)
    control: Record | None = None

    @property
    def sec_code(self) -> str:
        return self.header.get("sec_code").strip()


@dataclass
class AchFile:
    header: Record | None = None
    batches: list[Batch] = field(default_factory=list)
    control: Record | None = None
    filler: list[Record] = field(default_factory=list)
    records: list[Record] = field(default_factory=list)
    physical_lines: int = 0

    def record_at(self, line_no: int) -> Record | None:
        for rec in self.records:
            if rec.line_no == line_no:
                return rec
        return None


Issue = tuple[str, int, int, int, str]


def split_lines(text: str) -> list[str]:
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    return [line.removesuffix("\r") for line in lines]


def parse(text: str) -> tuple[AchFile, list[Issue]]:
    ach = AchFile()
    issues: list[Issue] = []
    current: Batch | None = None
    lines = split_lines(text)
    ach.physical_lines = len(lines)

    def close_open_batch(line_no: int) -> None:
        nonlocal current
        if current is not None and current.control is None:
            issues.append(
                (
                    "NL010",
                    current.header.line_no,
                    1,
                    1,
                    f"Batch starting on line {current.header.line_no} has no batch control (8) record before line {line_no}",
                )
            )
        current = None

    for line_no, raw in enumerate(lines, start=1):
        if raw == "":
            issues.append(("NL013", line_no, 1, 1, "Blank line inside the file"))
            continue
        tc = raw[0]
        if ach.control is not None:
            if raw == FILLER_LINE:
                rec = Record(line_no, raw, FILLER)
                ach.filler.append(rec)
                ach.records.append(rec)
            else:
                issues.append(
                    (
                        "NL013",
                        line_no,
                        1,
                        min(len(raw), RECORD_LENGTH),
                        "Content after the file control record that is not a 94-character line of 9s",
                    )
                )
                ach.records.append(Record(line_no, raw, None))
            continue
        if tc == "1":
            rec = Record(line_no, raw, layout_for("1"))
            ach.records.append(rec)
            if ach.header is not None or len(ach.records) > 1:
                issues.append(("NL010", line_no, 1, 1, "File header (1) must be the first record and appear once"))
            if ach.header is None:
                ach.header = rec
        elif tc == "5":
            rec = Record(line_no, raw, layout_for("5"))
            ach.records.append(rec)
            if ach.header is None:
                issues.append(("NL010", line_no, 1, 1, "Batch header (5) appears before any file header (1)"))
            close_open_batch(line_no)
            current = Batch(rec)
            ach.batches.append(current)
        elif tc == "6":
            sec = current.sec_code if current else ""
            rec = Record(line_no, raw, layout_for("6", sec))
            ach.records.append(rec)
            if current is None:
                issues.append(("NL010", line_no, 1, 1, "Entry detail (6) outside any batch"))
            else:
                current.entries.append(Entry(rec))
        elif tc == "7":
            rec = Record(line_no, raw, layout_for("7"))
            ach.records.append(rec)
            if current is None or not current.entries:
                issues.append(("NL010", line_no, 1, 1, "Addenda (7) without a preceding entry detail (6)"))
            else:
                current.entries[-1].addenda.append(rec)
        elif tc == "8":
            rec = Record(line_no, raw, layout_for("8"))
            ach.records.append(rec)
            if current is None:
                issues.append(("NL010", line_no, 1, 1, "Batch control (8) without an open batch header (5)"))
            else:
                current.control = rec
                current = None
        elif tc == "9":
            rec = Record(line_no, raw, layout_for("9"))
            ach.records.append(rec)
            close_open_batch(line_no)
            ach.control = rec
        else:
            ach.records.append(Record(line_no, raw, None))
            issues.append(("NL002", line_no, 1, 1, f"Unknown record type code {tc!r}"))

    last = len(lines) or 1
    if ach.header is None:
        issues.append(("NL010", 1, 1, 1, "File has no file header (1) record"))
    if current is not None and current.control is None:
        close_open_batch(last)
    if ach.control is None:
        issues.append(("NL010", last, 1, 1, "File has no file control (9) record"))
    return ach, issues
