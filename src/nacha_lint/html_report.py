"""Self-contained HTML report: frosted-glass panels over a warm painted backdrop.

No CDN, no web fonts, no external assets. Works without JavaScript (all sections shown);
with JavaScript the pill nav switches tabs. ?tab=findings and ?theme=dark are honored.
"""

import re
from html import escape

from nacha_lint import __version__
from nacha_lint.checks import Report
from nacha_lint.findings import CATEGORY_TITLES, CHECKS
from nacha_lint.money import format_cents
from nacha_lint.report import batch_tree, ruler

LIGHT = """
  --ink:#2a1d14; --muted:#6e5646; --glass:rgba(255,250,244,.50); --glass-strong:rgba(255,250,244,.74);
  --edge:rgba(255,255,255,.70); --shadow:0 12px 32px rgba(110,60,25,.18); --base:#f3e2d1;
  --p1:#f6ad74; --p2:#e7846f; --p3:#f2d27b; --p4:#d7a2c6; --p5:#9fc7b7;
  --err:#b42318; --err-bg:rgba(180,35,24,.12); --warn:#93570a; --warn-bg:rgba(201,120,10,.15);
  --ok:#1f7a3a; --ok-bg:rgba(31,122,58,.13); --info:#1d5fa8; --info-bg:rgba(29,95,168,.12);
  --accent:#b8430f; --code:rgba(255,255,255,.58); --mark:rgba(234,88,12,.30); --dot:rgba(110,86,70,.35);
"""
DARK = """
  --ink:#f6ebe1; --muted:#cbb4a3; --glass:rgba(40,27,21,.55); --glass-strong:rgba(40,27,21,.78);
  --edge:rgba(255,255,255,.13); --shadow:0 12px 32px rgba(0,0,0,.45); --base:#1a110d;
  --p1:#8a4421; --p2:#7a2f3a; --p3:#76591f; --p4:#54305a; --p5:#24524a;
  --err:#ff8b7e; --err-bg:rgba(255,120,100,.16); --warn:#f5c26b; --warn-bg:rgba(245,194,107,.15);
  --ok:#7fd69a; --ok-bg:rgba(127,214,154,.14); --info:#8ab8f5; --info-bg:rgba(138,184,245,.15);
  --accent:#ffb07a; --code:rgba(0,0,0,.30); --mark:rgba(255,140,70,.38); --dot:rgba(203,180,163,.30);
"""

CSS = (
    ":root{" + LIGHT + "color-scheme:light}\n"
    '@media (prefers-color-scheme: dark){:root:not([data-theme="light"]){' + DARK + "color-scheme:dark}}\n"
    ':root[data-theme="dark"]{' + DARK + "color-scheme:dark}\n"
    """
*{box-sizing:border-box}
html,body{margin:0}
body{background:var(--base);color:var(--ink);font:15px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;min-height:100vh}
.backdrop{position:fixed;inset:0;z-index:-1;background:
  radial-gradient(40% 50% at 12% 18%,var(--p1) 0,transparent 70%),
  radial-gradient(35% 45% at 88% 12%,var(--p3) 0,transparent 70%),
  radial-gradient(45% 50% at 78% 82%,var(--p2) 0,transparent 70%),
  radial-gradient(35% 40% at 20% 88%,var(--p4) 0,transparent 70%),
  radial-gradient(30% 35% at 52% 48%,var(--p5) 0,transparent 75%),var(--base);filter:saturate(115%)}
.wrap{max-width:1120px;margin:0 auto;padding:20px 16px 40px}
.glass{background:var(--glass);border:1px solid var(--edge);border-radius:22px;box-shadow:var(--shadow);
  -webkit-backdrop-filter:blur(18px) saturate(150%);backdrop-filter:blur(18px) saturate(150%)}
header.top{display:flex;flex-wrap:wrap;align-items:center;gap:14px 18px;padding:16px 20px;margin-bottom:18px}
.brand{display:flex;align-items:center;gap:12px;min-width:0;flex:1 1 280px}
.logo{display:grid;place-items:center;width:42px;height:42px;border-radius:14px;background:var(--accent);color:#fff;font-weight:800;letter-spacing:.5px;flex:none}
h1{font-size:19px;margin:0;overflow-wrap:anywhere}
h2{font-size:16px;margin:0 0 12px}
.sub{margin:0;color:var(--muted);font-size:13px}
.pill{display:inline-block;border-radius:999px;padding:6px 14px;font-weight:600;font-size:13px;border:1px solid var(--edge);background:var(--glass-strong);color:var(--ink);text-decoration:none;cursor:pointer;font-family:inherit}
.status.fail{background:var(--err-bg);color:var(--err)}
.status.pass{background:var(--ok-bg);color:var(--ok)}
nav.pills{display:flex;flex-wrap:wrap;gap:6px;padding:5px;border-radius:999px;background:var(--glass);border:1px solid var(--edge)}
nav.pills a{border:0;background:transparent}
nav.pills a.active{background:var(--accent);color:#fff}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(128px,1fr));gap:12px;margin-bottom:18px}
.tile{padding:14px 16px}
.tile .k{font-size:12px;color:var(--muted);text-transform:uppercase;letter-spacing:.6px}
.tile .v{font-size:22px;font-weight:700;margin-top:2px;font-variant-numeric:tabular-nums}
.tile.bad .v{color:var(--err)} .tile.warnish .v{color:var(--warn)} .tile.good .v{color:var(--ok)}
.panel{padding:18px 20px;margin-bottom:18px}
.scroll{overflow-x:auto;-webkit-overflow-scrolling:touch}
table{border-collapse:collapse;width:100%;font-size:14px}
th,td{text-align:left;padding:7px 10px;border-bottom:1px solid var(--edge);white-space:nowrap}
th{font-size:12px;text-transform:uppercase;letter-spacing:.5px;color:var(--muted)}
td.num{text-align:right;font-variant-numeric:tabular-nums}
tr.bad td{background:var(--err-bg)}
.tag{display:inline-block;border-radius:999px;padding:1px 9px;font-size:12px;font-weight:700}
.tag.ok{background:var(--ok-bg);color:var(--ok)} .tag.bad{background:var(--err-bg);color:var(--err)}
.tag.error{background:var(--err-bg);color:var(--err)} .tag.warning{background:var(--warn-bg);color:var(--warn)} .tag.info{background:var(--info-bg);color:var(--info)}
details{border:1px solid var(--edge);border-radius:16px;padding:8px 12px;margin:8px 0;background:var(--glass-strong)}
details details{background:transparent}
summary{cursor:pointer;font-weight:600;overflow-wrap:anywhere}
summary .meta{font-weight:400;color:var(--muted);font-size:13px;margin-left:6px}
.finding{border:1px solid var(--edge);border-radius:18px;padding:12px 14px;margin:12px 0;background:var(--glass-strong)}
.finding.sev-error{border-left:5px solid var(--err)} .finding.sev-warning{border-left:5px solid var(--warn)} .finding.sev-info{border-left:5px solid var(--info)}
.fhead{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.fhead code{font-weight:700}
.loc{font-variant-numeric:tabular-nums;color:var(--muted);font-size:13px}
.msg{margin:8px 0}
pre.rec{margin:0;padding:10px 12px;border-radius:12px;background:var(--code);overflow-x:auto;font:12.5px/1.45 ui-monospace,"Cascadia Mono",Consolas,Menlo,monospace}
pre.rec .ruler{color:var(--muted)}
pre.rec .sp{color:var(--dot)}
pre.rec mark{background:var(--mark);color:inherit;border-radius:3px}
pre.rec .caret{color:var(--accent);font-weight:700}
.empty{color:var(--muted)}
footer{color:var(--muted);font-size:12.5px;text-align:center;margin-top:8px}
.js .tab[hidden]{display:none}
@media (max-width:600px){header.top{padding:14px}.tile .v{font-size:19px}th,td{padding:6px 8px}}
"""
)

JS = """
(function(){
  var root=document.documentElement; root.classList.add('js');
  var q=new URLSearchParams(location.search);
  var t=q.get('theme'); if(t==='dark'||t==='light'){root.setAttribute('data-theme',t);}
  var tabs=[].slice.call(document.querySelectorAll('section.tab'));
  var links=[].slice.call(document.querySelectorAll('nav.pills a'));
  function show(id){
    tabs.forEach(function(s){s.hidden=s.id!==id;});
    links.forEach(function(a){a.classList.toggle('active',a.getAttribute('data-tab')===id);});
  }
  var start=q.get('tab')||location.hash.slice(1)||'overview';
  if(!document.getElementById(start)||tabs.map(function(s){return s.id;}).indexOf(start)<0){start='overview';}
  show(start);
  links.forEach(function(a){a.addEventListener('click',function(e){
    e.preventDefault(); var id=a.getAttribute('data-tab'); show(id);
    try{history.replaceState(null,'','#'+id);}catch(err){}
  });});
  [].slice.call(document.querySelectorAll('a[data-goto]')).forEach(function(a){a.addEventListener('click',function(e){
    e.preventDefault(); show('findings');
    var el=document.getElementById(a.getAttribute('data-goto')); if(el){el.scrollIntoView({block:'center'});}
  });});
  var btn=document.getElementById('theme');
  btn.addEventListener('click',function(){
    var cur=root.getAttribute('data-theme')||(matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light');
    root.setAttribute('data-theme',cur==='dark'?'light':'dark');
  });
})();
"""

_SPACES = re.compile(r" +")


def _dots(text: str) -> str:
    return _SPACES.sub(lambda m: '<span class="sp">' + "·" * len(m.group()) + "</span>", escape(text))


def record_view(raw: str, col: int, end_col: int) -> str:
    shown = raw.ljust(end_col)
    before, span, after = shown[: col - 1], shown[col - 1 : end_col], shown[end_col:]
    caret = " " * (col - 1) + "^" * (end_col - col + 1)
    return (
        '<pre class="rec"><span class="ruler">'
        + escape(ruler())
        + "</span>\n"
        + _dots(before)
        + "<mark>"
        + _dots(span)
        + "</mark>"
        + _dots(after)
        + '\n<span class="caret">'
        + caret
        + "</span></pre>"
    )


def _tile(label: str, value: str, cls: str = "") -> str:
    return f'<div class="glass tile {cls}"><div class="k">{escape(label)}</div><div class="v">{escape(value)}</div></div>'


def _overview(report: Report) -> str:
    s = report.stats
    tiles = [
        _tile("Batches", str(s["batches"])),
        _tile("Entries", str(s["entries"])),
        _tile("Addenda", str(s["addenda"])),
        _tile("Total debits", format_cents(s["total_debit_cents"])),
        _tile("Total credits", format_cents(s["total_credit_cents"])),
        _tile("Errors", str(report.errors), "bad" if report.errors else "good"),
        _tile("Warnings", str(report.warnings), "warnish" if report.warnings else "good"),
    ]
    rows = []
    for r in report.totals:
        tag = '<span class="tag ok">match</span>' if r.ok else '<span class="tag bad">mismatch</span>'
        rows.append(
            f'<tr class="{"" if r.ok else "bad"}"><td>{escape(r.scope)}</td><td>{escape(r.label)}</td>'
            f'<td class="num">{escape(r.stated)}</td><td class="num">{escape(r.computed)}</td>'
            f'<td>{tag}</td><td class="num">{r.line}:{r.col}</td><td><code>{r.check_id}</code></td></tr>'
        )
    table = (
        '<div class="scroll"><table><thead><tr><th>Scope</th><th>Field</th><th>Stated</th><th>Computed</th>'
        "<th>Status</th><th>Line:col</th><th>Check</th></tr></thead><tbody>" + "".join(rows) + "</tbody></table></div>"
        if rows
        else '<p class="empty">No control records to reconcile.</p>'
    )
    by_cat: dict[str, int] = {}
    for f in report.findings:
        cat = CHECKS[f.check_id].category
        by_cat[cat] = by_cat.get(cat, 0) + 1
    cats = "".join(
        f'<tr><td>{escape(title)}</td><td class="num">{by_cat.get(key, 0)}</td></tr>' for key, title in CATEGORY_TITLES.items()
    )
    return (
        '<section id="overview" class="tab"><div class="tiles">'
        + "".join(tiles)
        + '</div><div class="glass panel"><h2>Totals reconciliation: stated vs computed</h2>'
        + table
        + '</div><div class="glass panel"><h2>Findings by category</h2><div class="scroll"><table>'
        "<thead><tr><th>Category</th><th>Findings</th></tr></thead><tbody>" + cats + "</tbody></table></div></div></section>"
    )


def _tree(report: Report, first_finding: dict[int, str]) -> str:
    def goto(line: int) -> str:
        fid = first_finding.get(line)
        return f'<a class="tag error" href="#{fid}" data-goto="{fid}">issue</a>' if fid else ""

    header_line = report.ach.header.line_no if report.ach.header else None
    head = report.ach.header
    hmeta = ""
    if head is not None:
        hmeta = (
            f"line {head.line_no}; created {escape(head.get('file_creation_date'))}; "
            f"destination {escape(head.get('immediate_destination').strip())}; "
            f"origin {escape(head.get('immediate_origin').strip())}"
        )
    parts = [
        '<section id="tree" class="tab"><div class="glass panel"><h2>File tree</h2>',
        f"<details open><summary>File {escape(report.name)} {goto(header_line) if header_line else ''}"
        f'<span class="meta">{hmeta}</span></summary>',
    ]
    for b in batch_tree(report):
        meta = (
            f"line {b['line']}; SEC {escape(b['sec_code'])}; service class {escape(b['service_class'])}; "
            f"{escape(b['company_name'])}, {escape(b['entry_description'])}; effective {escape(b['effective_date'])}"
        )
        flagged = any(
            ln in first_finding
            for ln in [b["line"], b["control_line"]]
            + [e["line"] for e in b["entries"]]
            + [a for e in b["entries"] for a in e["addenda_lines"]]
            if ln
        )
        parts.append(
            f"<details{' open' if flagged or b['number'] == 1 else ''}><summary>Batch {b['number']} "
            f"({len(b['entries'])} entries) {goto(b['line'])}{goto(b['control_line']) if b['control_line'] else ''}"
            f'<span class="meta">{meta}</span></summary><div class="scroll"><table><thead><tr>'
            "<th>Line</th><th>Code</th><th>Meaning</th><th>RDFI routing</th><th>Account</th><th>Name</th>"
            "<th>Amount</th><th>Addenda</th><th>Trace</th><th></th></tr></thead><tbody>"
        )
        for e in b["entries"]:
            lines = [e["line"], *e["addenda_lines"]]
            issue = next((goto(ln) for ln in lines if ln in first_finding), "")
            amount = format_cents(e["amount_cents"]) if e["amount_cents"] is not None else "?"
            parts.append(
                f'<tr class="{"bad" if issue else ""}"><td class="num">{e["line"]}</td><td><code>{escape(e["transaction_code"])}</code></td>'
                f"<td>{escape(e['meaning'])}</td><td><code>{escape(e['rdfi_routing'])}</code></td>"
                f"<td>...{escape(e['account_last4'])}</td><td>{escape(e['name'])}</td>"
                f'<td class="num">{amount}</td><td class="num">{e["addenda"]}</td><td><code>{escape(e["trace"])}</code></td>'
                f"<td>{issue}</td></tr>"
            )
        parts.append("</tbody></table></div></details>")
    parts.append("</details></div></section>")
    return "".join(parts)


def _findings(report: Report, ids: list[str]) -> str:
    if not report.findings:
        body = '<p class="empty">No findings. Every check passed.</p>'
    else:
        cards = []
        for fid, f in zip(ids, report.findings, strict=True):
            raw = report.lines[f.line - 1] if 0 < f.line <= len(report.lines) else ""
            field = f' <span class="loc">{escape(f.field)}</span>' if f.field else ""
            cards.append(
                f'<article class="finding sev-{f.severity}" id="{fid}"><div class="fhead">'
                f'<span class="tag {f.severity}">{f.severity}</span><code>{f.check_id}</code>'
                f"<strong>{escape(f.title)}</strong>"
                f'<span class="loc">line {f.line}, col {f.col}'
                f"{'-' + str(f.end_col) if f.end_col != f.col else ''}</span>{field}</div>"
                f'<p class="msg">{escape(f.message)}</p>{record_view(raw, f.col, f.end_col)}</article>'
            )
        body = "".join(cards)
    return (
        f'<section id="findings" class="tab"><div class="glass panel"><h2>Findings ({len(report.findings)})</h2>'
        + body
        + "</div></section>"
    )


def render_html(report: Report) -> str:
    ids = [f"f{i}" for i in range(1, len(report.findings) + 1)]
    first_finding: dict[int, str] = {}
    for fid, f in zip(ids, report.findings, strict=True):
        first_finding.setdefault(f.line, fid)
    status = "pass" if report.ok else "fail"
    counts = f"{report.errors} errors, {report.warnings} warnings, {report.infos} info"
    return (
        '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>nacha-lint report</title>\n<style>{CSS}</style>\n</head>\n<body>\n"
        '<div class="backdrop" aria-hidden="true"></div>\n<div class="wrap">\n'
        '<header class="top glass"><div class="brand"><span class="logo">NL</span><div>'
        f'<h1>{escape(report.name)}</h1><p class="sub">nacha-lint {__version__} report; {counts}</p></div></div>'
        f'<span class="pill status {status}">{status.upper()}</span>'
        '<nav class="pills" aria-label="Sections">'
        '<a class="pill active" href="#overview" data-tab="overview">Overview</a>'
        '<a class="pill" href="#tree" data-tab="tree">File tree</a>'
        f'<a class="pill" href="#findings" data-tab="findings">Findings ({len(report.findings)})</a></nav>'
        '<button class="pill" id="theme" type="button">Theme</button></header>\n<main>\n'
        + _overview(report)
        + "\n"
        + _tree(report, first_finding)
        + "\n"
        + _findings(report, ids)
        + "\n</main>\n<footer>Generated by nacha-lint. Format checks only; not a substitute for your bank's or ODFI's "
        "file validation, and not legal or compliance advice.</footer>\n</div>\n"
        f"<script>{JS}</script>\n</body>\n</html>\n"
    )
