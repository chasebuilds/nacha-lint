# nacha-lint

[![CI](https://github.com/chasebuilds/nacha-lint/actions/workflows/ci.yml/badge.svg)](https://github.com/chasebuilds/nacha-lint/actions/workflows/ci.yml)

A linter for ACH files in the widely used 94-character fixed-width format. It reads a file, rebuilds
the file > batch > entry tree, recomputes every control total, and reports each problem with its exact
line and column, plus a caret under the field that is wrong.

Why: an ACH file is plain text, but one wrong digit in a routing number, a control total that was not
updated after a hand edit, or an editor that trimmed trailing blanks will get the file rejected, often
late in the day. `nacha-lint` catches those before upload and shows you where they are. It also has a
small builder that turns a CSV of payments into a valid file, so you can generate test files that
round-trip through the validator.

Python 3.11+, standard library only at runtime.

## Quickstart

```text
pip install git+https://github.com/chasebuilds/nacha-lint
nacha-lint demo --out demo                        # synthetic CSV, 3 ACH files, HTML reports
nacha-lint check demo/broken-entries.ach          # exit code 1 when there is any error
nacha-lint check demo/broken-totals.ach --format html -o report.html
nacha-lint explain demo/broken-entries.ach --line 5
nacha-lint build demo/payments.csv -o out.ach --odfi-routing 099900014 --company-name "EXAMPLE PAYROLL" --company-id 9000000001
```

`check` options: `--format text|json|html`, `-o FILE`, `--config nacha-lint.toml`,
`--same-day-limit DOLLARS`, `--same-day auto|always|never`, `--fail-on error|warning`,
`--no-snippet`, `--no-totals`. Exit codes: 0 clean (warnings allowed), 1 errors found, 2 bad input or config.

## Sample output

The exact output of `nacha-lint check examples/broken-entries.ach --no-totals` (a test keeps this in sync):

<!-- sample-output:start -->
```text
nacha-lint 0.1.0  examples/broken-entries.ach
3 batches, 13 entries, 4 addenda, 30 lines; debits $1,092.77, credits $29,713.28

examples/broken-entries.ach:5:12: error NL040 RDFI routing 099900688 fails the check digit; digit 9 should be 7
     5 | 6220999006882894488586       0000420190EMP0002        EMPLOYEE 02             0099900010000002
       |            ^
examples/broken-entries.ach:6:30: error NL051 Prenote code 33 carries $1,213.28; prenotes are zero-dollar
     6 | 6330999006871346705521       0000121328EMP0003        EMPLOYEE 03             0099900010000003
       |                              ^^^^^^^^^^
examples/broken-entries.ach:8:80: error NL070 Trace 099900010000004 is not greater than the previous trace 099900010000005
     8 | 6220999005228212920593       0000479230EMP0005        EMPLOYEE 05             0099900010000004
       |                                                                                ^^^^^^^^^^^^^^^
examples/broken-entries.ach:9:79: error NL061 Addenda indicator is 1 but no addenda record follows
     9 | 6320999005226375207868       0000230218EMP0006        EMPLOYEE 06             1099900010000006
       |                                                                               ^
examples/broken-entries.ach:11:4: warning NL090 Same routing, account, amount and identification number as line 10
    11 | 6220999001116549621184       0000298464EMP0008        EMPLOYEE 08             0099900010000008
       |    ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
examples/broken-entries.ach:14:70: error NL080 Effective Entry Date '260231' is not a valid YYMMDD date
    14 | 5225EXAMPLE PAYROLL                     9000000001CCDSVC FEES        260231   1099900010000002
       |                                                                      ^^^^^^
examples/broken-entries.ach:15:2: error NL024 Credit code 22 in a debits-only (225) batch
    15 | 6220999004706856369309       0000052670CL0001         CLIENT CO 1 FICT        0099900010000010
       |  ^^
examples/broken-entries.ach:20:55: error NL063 Number of addenda field says 2; 3 follow
    20 | 6220999006879698924284       0000617715VEND0001       0002VENDOR SUPPLY       1099900010000013
       |                                                       ^^^^

Result: FAIL (7 errors, 1 warning, 0 info)
```
<!-- sample-output:end -->

Without `--no-totals` the text report also prints the reconciliation table (stated vs computed for
every batch control and the file control). `explain` prints one record field by field:

```text
Line 5: Entry Detail, 94 characters
  Pos     Len  Field                                    Value                      Note
  02-03     2  Transaction Code                         [22]                       checking credit (live)
  04-11     8  Receiving DFI Identification             [09990068]
  12-12     1  Check Digit                              [8]                        should be 7
  30-39    10  Amount                                   [0000420190]               $4,201.90
  80-94    15  Trace Number                             [099900010000002]          ODFI 09990001, sequence 2
```

(abridged; the real output lists all 11 fields and the findings on that line.)

## HTML report

`--format html` writes one self-contained file (no CDN, no fonts, no external assets): an overview
with totals reconciliation, a file > batches > entries tree, and every finding with a ruler and a
caret view of the 94-character record. The pill nav switches tabs; `?tab=findings` and `?theme=dark`
work in the URL. [docs/example-report.html](docs/example-report.html) is the report for
`examples/broken-totals.ach`.

![Overview tab, light theme](docs/overview-light.png)

![Findings tab, dark theme](docs/findings-dark.png)

## Checks

| ID | Severity | Check |
|----|----------|-------|
| NL001 | error | Record is not exactly 94 characters |
| NL002 | error | Unknown record type code |
| NL003 | error | Numeric field holds a non-digit |
| NL004 | error | Alphanumeric field holds a disallowed character |
| NL005 | error | Required field is blank |
| NL006 | error | File header record size is not 094 |
| NL007 | error | File header blocking factor is not 10 |
| NL008 | error | File header format code is not 1 |
| NL009 | error | File is not padded to a multiple of 10 lines with 9-filler |
| NL010 | error | Record out of sequence or missing |
| NL011 | warning | File header priority code is not 01 |
| NL012 | warning | Reserved field is not blank |
| NL013 | error | Blank line or content after the file control record |
| NL020 | error | Batch entry/addenda count does not match |
| NL021 | error | Batch entry hash does not match |
| NL022 | error | Batch total debit amount does not match |
| NL023 | error | Batch total credit amount does not match |
| NL024 | error | Service class code conflicts with entry direction |
| NL025 | error | Batch control disagrees with its batch header |
| NL026 | error | Batch numbers are not ascending |
| NL027 | error | File control batch count does not match |
| NL028 | error | File control block count does not match |
| NL029 | error | File control entry/addenda count does not match |
| NL030 | error | File control entry hash does not match |
| NL031 | error | File control total debit amount does not match |
| NL032 | error | File control total credit amount does not match |
| NL033 | error | Service class code is not 200, 220 or 225 |
| NL040 | error | RDFI routing check digit is wrong |
| NL041 | error | Immediate destination routing check digit is wrong |
| NL042 | error | Immediate origin routing check digit is wrong |
| NL050 | error | Transaction code is not recognized |
| NL051 | error | Prenote entry has a non-zero amount |
| NL052 | error | Zero-dollar remittance code misused |
| NL053 | warning | Live entry has a zero amount |
| NL060 | warning | SEC code is not in the configured rule set |
| NL061 | error | Addenda indicator does not match addenda present |
| NL062 | error | Too many addenda for this SEC code |
| NL063 | error | CTX number-of-addenda field does not match |
| NL064 | error | Addenda type code is not the expected value |
| NL065 | error | Addenda sequence numbers are not 1, 2, 3... |
| NL066 | error | Addenda entry sequence does not match its trace number |
| NL070 | error | Trace numbers are not ascending within the batch |
| NL071 | error | Trace number prefix does not match the batch ODFI |
| NL072 | error | Trace number repeats in the file |
| NL080 | error | Effective entry date is not a valid YYMMDD date |
| NL081 | error | File creation date is not a valid YYMMDD date |
| NL082 | error | File creation time is not a valid HHMM time |
| NL083 | error | Same-day entry exceeds the configured dollar limit |
| NL090 | warning | Possible duplicate entry |

Every severity can be changed or turned off in the config file. A test keeps this table in sync with
the code.

What some of them mean in practice:

- **Totals (NL020-NL032)** recompute everything from the entries: entry/addenda counts, the entry hash
  (sum of the 8-digit RDFI identifications, rightmost 10 digits kept), debit and credit totals, batch
  count and block count. The reconciliation table shows stated and computed side by side.
- **Service class (NL024)**: 220 is credits only, 225 is debits only, 200 is mixed.
- **Transaction codes (NL050-NL053)**: checking 22/23/24/27/28/29 and savings 32/33/34/37/38/39 are
  built in. Prenotes (23, 28, 33, 38) must carry a zero amount. 24/29/34/39 are zero-dollar entries with
  remittance data, allowed by default only in CCD and CTX batches. General ledger, loan or any other
  codes are rejected unless you add them to the config allowlist.
- **SEC rules (NL060-NL066)**: PPD, CCD and WEB allow one addenda per entry, TEL none, CTX up to 9,999
  with a number-of-addenda field that must match. All of these limits are config values.
- **Trace numbers (NL070-NL072)**: ascending within a batch, the first 8 digits equal the batch header's
  ODFI identification, and no repeats in the file.
- **Same-day (NL083)**: with `same_day.mode = "auto"` a batch counts as same-day when its effective entry
  date equals the file creation date. Entries above `same_day.limit` are flagged. The default limit is a
  placeholder setting; set it to whatever limit your ODFI gives you.
- **Duplicates (NL090)**: same routing number, account, amount and identification number twice in one
  file. A warning, because repeats can be legitimate.

## Hand-checked numbers

Each of these was worked by hand and is asserted by `tests/test_readme.py`.

1. **Routing check digit** for the demo ODFI prefix `09990001`, weights 3 7 1 3 7 1 3 7:
   0x3 + 9x7 + 9x1 + 9x3 + 0x7 + 0x1 + 0x3 + 1x7 = 0 + 63 + 9 + 27 + 0 + 0 + 0 + 7 = 106.
   The next multiple of 10 is 110, so the check digit is 110 - 106 = **4** and the routing number is
   `099900014`.
2. **Entry hash with truncation**: 1,100 entries to RDFI `09990011` sum to
   1,100 x 9,990,011 = 10,989,012,100. That is 11 digits; the hash keeps the rightmost 10, so the
   control record holds **`0989012100`**.
3. **Batch total**: batch 1 of `examples/clean.ach` credits 1,824.53 + 4,201.90 + 1,213.28 + 2,705.96
   \+ 4,792.30 + 2,302.18 + 3,069.80 + 2,984.64 + 0.00 (a prenote) = **$23,094.59**, stored as
   `000002309459` in columns 33-44 of the batch control.

All money is integer cents; amounts are parsed through `Decimal` and never touch `float`.

## Configuration

```toml
[same_day]
mode = "auto"            # auto, always or never
limit = "1000000.00"     # placeholder per-entry limit in dollars

[sec.PPD]
max_addenda = 1
[sec.CTX]
max_addenda = 9999
addenda_count_field = true

[transaction_codes]      # allowlist for codes beyond checking and savings
"42" = { account = "gl", direction = "credit", kind = "live" }

[severity]
NL090 = "error"          # error, warning, info or off
```

[examples/nacha-lint.toml](examples/nacha-lint.toml) is a commented full example.

## Demo data

Everything in `examples/` and `docs/` is synthetic and generated by `nacha-lint demo` from
`random.Random(2026)`; a test checks that the committed files equal the generator output byte for byte.

- Originator: **Example Payroll Co (fictional)**. Receivers are `EMPLOYEE 01` to `EMPLOYEE 09`,
  `CLIENT CO 1 FICT` and so on.
- Routing numbers are invented: the prefix `0999` plus four digits, with a valid check digit
  (`099900014` for the ODFI, `099900111`, `099900234`, `099900470`, `099900522`, `099900687` for
  receivers). They are illustrative only and were not looked up in any bank directory.
- Account numbers are random digits.
- `clean.ach` passes every check. `broken-totals.ach` has a wrong batch credit total, a wrong entry hash,
  a wrong file entry count, a 95-character record and a missing filler line. `broken-entries.ach` has a
  bad check digit, a prenote with money, swapped trace numbers, a false addenda indicator, a duplicate, an
  impossible date (Feb 31), a credit in a debits-only batch and a wrong CTX addenda count, with its
  controls recomputed so only the entry-level mistakes show.

## Where the layout comes from

Field positions and rules come from these public pages, each fetched while building this tool. The
official Nacha Operating Rules are a paid publication and are not quoted or used here.

- Nacha ACH Developer Guide, ACH File Details (field positions for the file header, batch header,
  entry detail, addenda, batch control and file control records; entry hash as the sum of the RDFI
  identifications; TEL allows no addenda, PPD one): <https://achdevguide.nacha.org/ach-file-details>
- Nacha ACH Developer Guide, ACH File Overview (94-character records, padding with lines of 9s to a
  multiple of 10, service class codes 200, 220 and 225, checking and savings transaction codes,
  ascending trace numbers): <https://achdevguide.nacha.org/ach-file-overview>
- Moov ACH file structure documentation (entry hash keeps the ten low-order digits, with the example
  998877665544 becoming 8877665544; prenotes are zero-dollar; codes 24/29/34/39 are zero-dollar entries
  with remittance data for CCD and CTX; the CTX entry layout and its number-of-addenda field; up to
  9,999 CTX addenda): <https://moov-io.github.io/ach/file-structure>
- Microsoft Learn, Bank_US::calcRoutingNumberCheckDigit (weights 3 7 1 3 7 1 3 7, subtract the sum
  from the next multiple of 10; worked example 07640125 gives 1):
  <https://learn.microsoft.com/en-us/previous-versions/dynamics/ax-2012/application-classes/gg737097(v=ax.60)>
- Thomson Reuters help, ACH file entry detail record (trace number positions 1-8 are the first 8
  digits of the originator's routing number, positions 9-15 ascend within the batch):
  <https://www.thomsonreuters.com/en-us/help/accounting-cs/direct-deposit/ach-structure-and-contents/ach-structure-and-content-1>

Sources disagree on one point: the Moov page calls the 9-filler padding optional, while the Nacha
overview describes padding to a multiple of 10. `nacha-lint` reports missing padding as an error by
default; set `NL009 = "warning"` or `"off"` if your bank does not require it.

## Judgment calls

- A transaction code outside the built-in table and the allowlist is reported (NL050), and for totals
  its direction is read from the second digit (0-4 credit, 5-9 debit) so the totals check still runs.
- An immediate origin or destination is checked as a routing number only when it is a blank followed by
  9 digits. A 10-digit value (often a company identifier) is accepted without a check digit test.
- Field checks on a record of the wrong length run only on fields that are fully present, so one short
  line gives one NL001 finding instead of a cascade.
- Files are read as Latin-1, one byte per character, so columns stay exact and any non-ASCII byte is
  flagged by NL004 at its real column.
- Dates are read as 20YY.

## Honest limits

- All data in this repository is synthetic. The routing numbers, account numbers, names and amounts
  are invented.
- This is a format and arithmetic linter. It is not a substitute for your bank's or ODFI's file
  validation, and passing it does not mean a bank will accept the file.
- Not affiliated with, endorsed by, or certified by Nacha or any bank. It makes no claim of Nacha
  certification or rules compliance.
- It does not implement every SEC code. PPD, CCD, WEB, TEL and CTX have configured rules; IAT and
  other SEC codes get a warning and only the generic checks. Return, NOC and other special entries are
  not modeled.
- Limits such as the same-day dollar cap, allowed addenda counts and accepted transaction codes are
  configuration values. Rules change over time; check the current values with your ODFI.
- It does not verify that a routing number belongs to a real institution, or that an account exists.
- Not legal or compliance advice.

## Related projects

- [bank-rules](https://github.com/chasebuilds/bank-rules): bank feed rule engine
- [ledger-recon](https://github.com/chasebuilds/ledger-recon): bank vs books reconciliation

## License

MIT. See [LICENSE](LICENSE).
