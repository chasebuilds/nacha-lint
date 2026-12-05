"""Shared helpers. The clean demo file has this line map:

1 file header | 2 batch 1 header (PPD, 220) | 3 entry + 4 addenda | 5-11 entries | 12 prenote
13 batch 1 control | 14 batch 2 header (CCD, 225) | 15-17 debit entries | 18 batch 2 control
19 batch 3 header (CTX, 220) | 20 CTX entry | 21-23 addenda | 24 batch 3 control
25 file control | 26-30 filler
"""

from nacha_lint.builder import rebalance
from nacha_lint.checks import validate
from nacha_lint.demo import clean_ach, set_field
from nacha_lint.model import parse, split_lines

CLEAN = clean_ach()
CLEAN_LINES = split_lines(CLEAN)


def join(lines: list[str]) -> str:
    return "\n".join(lines) + "\n"


def record(text: str, line_no: int):
    ach, _ = parse(text)
    rec = ach.record_at(line_no)
    assert rec is not None and rec.layout is not None, f"no record on line {line_no}"
    return rec


def edit(text: str, line_no: int, key: str, value: str) -> str:
    rec = record(text, line_no)
    lines = split_lines(text)
    lines[line_no - 1] = set_field(lines[line_no - 1], rec.field(key), value)
    return join(lines)


def get(text: str, line_no: int, key: str) -> str:
    return record(text, line_no).get(key)


def bump(text: str, line_no: int, key: str, delta: int) -> str:
    rec = record(text, line_no)
    f = rec.field(key)
    return edit(text, line_no, key, str(int(rec.get(key)) + delta).zfill(f.length))


def replace_line(text: str, line_no: int, new: str) -> str:
    lines = split_lines(text)
    lines[line_no - 1] = new
    return join(lines)


def insert_line(text: str, line_no: int, new: str) -> str:
    lines = split_lines(text)
    lines.insert(line_no - 1, new)
    return join(lines)


def delete_line(text: str, line_no: int) -> str:
    lines = split_lines(text)
    del lines[line_no - 1]
    return join(lines)


def run(text: str, config=None):
    return validate(text, config)


def at(report, check_id: str) -> list[tuple[int, int]]:
    return [(f.line, f.col) for f in report.findings if f.check_id == check_id]


def balanced(text: str) -> str:
    return rebalance(text)
