"""The review as one page: the answer first, then the issues by who has to act, then the evidence.

Static HTML, no scripts and nothing loaded from the web (the font is inside the file): it opens from disk, prints, and
can be sent as a file. The look follows the author's
portfolio (warm paper, ink, one red accent, Archivo, a 912 px frame, light and dark).

With a viewer configured (`viewer=` or IDS_REVIEW_VIEWER, the address of a project in a viewer that takes
`?model=<file>&select=<GlobalId>,...`, such as design-build-lab's workbench: http://127.0.0.1:5430/#/clinic),
each issue's element selectors link to their elements in 3D, when they are few enough for an address.
"""

from __future__ import annotations

import base64
import os
from collections import defaultdict
from collections.abc import Callable, Iterable
from functools import cache
from html import escape
from importlib.resources import files
from urllib.parse import quote

from . import rules
from .federation import KINDS
from .models import IDS_FILE, Project, _p


def e(v) -> str:
    return escape("" if v is None else str(v))


def num(n) -> str:
    return f"{n:,}".replace(",", " ") if isinstance(n, int) else e(n)


WORDS = {2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight", 9: "nine"}

CSS = """
:root{--bg:#f3efe6;--fg:#1a1918;--muted:#6f6a61;--line:#d9d2c4;--tile:#e8e2d5;--hi:#d0202e;--on-hi:#fff;
--font:"Archivo",ui-sans-serif,system-ui,-apple-system,"Segoe UI",sans-serif;--mono:ui-monospace,SFMono-Regular,Menlo,monospace;--page:912px}
@media (prefers-color-scheme:dark){:root{--bg:#151413;--fg:#ece6da;--muted:#948d80;--line:#302d29;--tile:#22201d;--hi:#ff4a55;--on-hi:#151413}}
*{box-sizing:border-box}html{background:var(--bg);color:var(--fg)}
body{margin:0;font-family:var(--font);font-size:16px;line-height:1.55;-webkit-font-smoothing:antialiased}
.frame{max-width:var(--page);margin:0 auto;padding:28px 16px 64px}
header.top{display:flex;justify-content:space-between;align-items:baseline;gap:16px;color:var(--muted);font-size:14px}
header.top b{color:var(--fg);font-weight:600}
.statement{margin:72px 0 8px;font-size:clamp(34px,6vw,58px);line-height:1.02;font-weight:800;font-stretch:112%;letter-spacing:-.01em}
.answer{font-size:clamp(34px,6vw,58px);line-height:1.02;font-weight:800;font-stretch:112%;color:var(--hi);margin:0 0 20px}
.lede{font-size:20px;max-width:46em;margin:0 0 8px}
.how{color:var(--muted);font-size:15px;max-width:46em;margin:0}
h2{font-size:24px;font-weight:700;font-stretch:108%;margin:72px 0 6px;padding-top:14px;border-top:2px solid var(--fg)}
h2+.sub,h3+.sub{color:var(--muted);margin:0 0 20px;font-size:15px;max-width:46em}
h3{font-size:17px;font-weight:650;margin:32px 0 8px}
table{width:100%;border-collapse:collapse;font-size:14px;font-variant-numeric:tabular-nums}
th{font-weight:500;color:var(--muted);text-align:left;padding:6px 8px 6px 0;border-bottom:1px solid var(--line);vertical-align:bottom}
td{padding:7px 8px 7px 0;border-bottom:1px solid var(--line);vertical-align:top}
td.n,th.n{text-align:right}
.bad{color:var(--hi)} .muted{color:var(--muted)}
code,.mono{font-family:var(--mono);font-size:12.5px}
.cell{display:inline-block;min-width:64px}
.ring{outline:1.5px solid var(--hi);outline-offset:2px;border-radius:2px;padding:0 3px}
.fail{background:var(--hi);color:var(--on-hi);border-radius:2px;padding:0 4px}
.legend{display:flex;gap:20px;flex-wrap:wrap;color:var(--muted);font-size:13px;margin:10px 0 0}
.consultant{margin:28px 0 0}
.consultant h3{display:flex;justify-content:space-between;align-items:baseline;margin:0 0 4px}
.consultant h3 span{color:var(--muted);font-weight:400;font-size:14px}
.issue{display:grid;grid-template-columns:22px 1fr;gap:0 10px;padding:12px 0;border-top:1px solid var(--line)}
.sev{width:12px;height:12px;margin-top:6px}
.sev.blocker{background:var(--hi)} .sev.major{border:2px solid var(--hi)} .sev.minor{border:1px solid var(--muted);border-radius:50%}
.issue .t{font-weight:650}.issue p{margin:2px 0}.issue .ev{color:var(--muted);font-size:13.5px}
.tags{color:var(--muted);font-size:13px}
.empty{border:1px dashed var(--line);padding:18px;color:var(--muted)}
.flag{margin:0 0 4px}
.scroll{overflow-x:auto;-webkit-overflow-scrolling:touch}.scroll table{min-width:560px}
.bars{display:grid;grid-template-columns:110px 1fr 64px;gap:6px 12px;align-items:center;font-size:14px}
.bar{display:flex;height:12px;background:var(--tile)}
.bar i{display:block;height:100%}
.bar .ok{background:color-mix(in srgb,var(--fg) 22%,transparent)} .bar .df{background:var(--hi)} .bar .mi{background:color-mix(in srgb,var(--hi) 45%,transparent)}
details{margin:6px 0 0}summary{cursor:pointer;color:var(--muted);font-size:14px}
footer{margin-top:80px;padding-top:14px;border-top:1px solid var(--line);color:var(--muted);font-size:13px}
footer a{color:inherit}
@media (max-width:640px){.hide-s{display:none}.bars{grid-template-columns:84px 1fr 56px}header.top{flex-direction:column;gap:2px}.statement,.answer{margin-top:40px}}
@media print{h2{break-after:avoid}.issue{break-inside:avoid}}
"""


@cache
def font() -> str:
    """Archivo (SIL Open Font License, fonts/OFL.txt), Latin, as a rule that carries the file."""
    data = base64.b64encode((files(__package__) / "fonts" / "archivo.woff2").read_bytes()).decode()
    return (
        "@font-face{font-family:Archivo;font-weight:100 900;font-stretch:62% 125%;font-display:swap;"
        f"src:url(data:font/woff2;base64,{data}) format('woff2')}}"
    )


def lede(t: dict, ids_file: str | None) -> str:
    """What the IDS says, in a sentence: a share of checks only when there were some."""
    if not ids_file:
        return "No IDS was given: only the comparison of the models has run."
    if not t["ids_checked"]:
        return "No specification of the IDS applies to anything in these models."
    pct = 100 * (t["ids_checked"] - t["ids_failed"]) / t["ids_checked"]
    return f"IDS passed {pct:.1f}% of {num(t['ids_checked'])} check{'' if t['ids_checked'] == 1 else 's'}. That covers what this IDS asks, one model at a time."


def verdict(review: dict, items: list[dict]) -> tuple[str, str]:
    federation_ok = review["storeys"]["consistent"] and review["georeference"]["consistent"]
    blockers = sum(1 for i in items if i["severity"] == "blocker")
    if items:
        if blockers or not federation_ok:
            return "Not yet.", f"{len(items)} issues for {len({i['consultant'] for i in items})} consultants, {blockers} of them blocking."
        return "Yes, with fixes.", f"{len(items)} issues for {len({i['consultant'] for i in items})} consultants, none blocking."
    if not federation_ok:
        return "Not as delivered.", "The models disagree on storeys or location. No issues have been written yet."
    return "Not reviewed yet.", "The checks have run; no issues have been written yet."


def models_table(review: dict) -> str:
    rows = []
    for m in review["models"]:
        specs = review["ids"][m["discipline"]]
        failed = sum(s["failed"] for s in specs)
        checked = sum(s["applicable"] for s in specs)
        rows.append(
            f"<tr><td><b>{e(m['discipline'])}</b><br><span class='muted mono'>{e(m['file'])}</span></td>"
            f"<td class='hide-s'>{e(m['authoring_tool'])}<br><span class='muted'>{e((m['exported'] or '')[:10])} · {e(m['schema'])}</span></td>"
            f"<td{' class=bad' if m['length_unit'] != review['models'][0]['length_unit'] else ''}>{e(m['length_unit'])}</td>"
            f"<td class='n'>{m['storeys']}</td><td class='n'>{num(m['spaces'])}</td><td class='n'>{num(m['elements'])}</td>"
            f"<td class='n'>{'<span class=fail>' + num(failed) + '</span>' if failed else '0'}<span class='muted'> / {num(checked)}</span></td></tr>"
        )
    return "<div class=scroll>" + (
        "<table><tr><th>Model</th><th class='hide-s'>Exported from</th><th>Unit</th><th class='n'>Storeys</th>"
        "<th class='n'>Spaces</th><th class='n'>Elements</th><th class='n'>IDS failed / checked</th></tr>" + "".join(rows) + "</table>"
    ) + "</div>"


LINK_MAX = 300  # GlobalIds in one viewer link (22 characters each: an address stays under about 7 kB)


def viewer_url(base: str, model_file: str, global_ids: list[str]) -> str:
    """The viewer's address for these elements of one model file."""
    return f"{base}?model={quote(model_file)}&select={','.join(quote(g, safe='$') for g in global_ids)}"


def _links(selectors: list[dict], p: Project, base: str) -> str:
    from .elements import resolve
    out = []
    for x in selectors:
        try:
            r = resolve(x, p)
        except (ValueError, KeyError):
            continue
        ids = r["global_ids"]
        if 0 < len(ids) <= LINK_MAX:
            url = viewer_url(base, p.model_path(x["discipline"]).name, ids)
            out.append(f"<a href='{e(url)}'>{e(x['discipline'])}: show {num(len(ids))} in the viewer</a>")
    return f"<p class='tags'>{' · '.join(out)}</p>" if out else ""


def issues_section(items: list[dict], p: Project | None = None, viewer: str | None = None) -> str:
    if not items:
        return (
            "<div class='empty'>No issues written yet. Connect an agent to the MCP server and ask: "
            "<i>“Can these models be federated? Review them and record what each consultant has to fix.”</i></div>"
        )
    order = {"blocker": 0, "major": 1, "minor": 2}
    by = defaultdict(list)
    for i in items:
        by[i["consultant"]].append(i)
    out = []
    for consultant, rows in sorted(by.items(), key=lambda kv: (min(order[i["severity"]] for i in kv[1]), kv[0])):
        rows.sort(key=lambda i: (order[i["severity"]], i["id"]))
        n = {s: sum(1 for i in rows if i["severity"] == s) for s in order}
        counts = ", ".join(f"{v} {k}" for k, v in n.items() if v)
        out.append(f"<div class='consultant'><h3>{e(consultant)} <span>{counts}</span></h3>")
        for i in rows:
            models = f"<p class='tags'>{e(', '.join(i['models']))}</p>" if i.get("models") else ""
            if i.get("elements"):
                picked = "; ".join(f"{x['discipline']}: {x['label']}" + (f" ({num(x['count'])})" if x.get("count") else "") for x in i["elements"])
                models = f"<p class='tags'>Elements: {e(picked)}</p>"
                if viewer and p is not None:
                    models += _links(i["elements"], p, viewer)
            out.append(
                f"<div class='issue'><span class='sev {e(i['severity'])}' title='{e(i['severity'])}'></span><div>"
                f"<p class='t'>{e(i['title'])}</p><p>{e(i['detail'])}</p><p class='ev'>Evidence: {e(i['evidence'])}</p>{models}</div></div>"
            )
        out.append("</div>")
    legend = "<div class='legend'><span><span class='sev blocker' style='display:inline-block'></span> blocks federation</span><span><span class='sev major' style='display:inline-block'></span> fix before the next exchange</span><span><span class='sev minor' style='display:inline-block'></span> clean up</span></div>"
    return "".join(out) + legend


def rules_section(p: Project) -> str:
    """The rules proposed for the next IDS and what each would have caught; nothing if there are none."""
    rows = []
    for r in map(rules.summary, rules.load(p)):
        t = r["result"]
        per = ", ".join(f"{e(m['discipline'])} {num(m['failed'])} of {num(m['checked'])}" for m in t["models"] if m["failed"]) or "nothing"
        f = t.get("findings")
        match = f"<br><span class='muted'>{num(f['caught'])} of the findings' {num(f['elements'])} elements" + (f", and {num(f['also_fails'])} more" if f["also_fails"] else "") + "</span>" if f else ""
        unused = t.get("values_in_no_model")
        confirm = f"<br><span class='muted'>In no model yet, to be confirmed: {e(', '.join(unused[:12]))}</span>" if unused else ""
        origin = f"<br><span class='muted'>From: {e('; '.join(r['findings']))}</span>" if r["findings"] else ""
        rows.append(
            f"<tr><td><b>{e(r['name'])}</b>{origin}</td><td>{e(r['applies_to'])}, {e(r['requirement'])}: {e(r['accepts'])}"
            f"<br><span class='muted'>Values: {e(r['source'])}</span>{confirm}</td><td>{per}{match}</td><td>{e(r['status'])}</td></tr>"
        )
    if not rows:
        return ""
    return (
        "<h2>Rules for the next IDS</h2><p class='sub'>Findings an IDS can check by itself from the next delivery on, each tried on these "
        "models. A person accepts them; the IDS's owner decides whether they become requirements.</p>"
        "<div class=scroll><table><tr><th>Rule</th><th>Accepts</th><th>Would have failed</th><th>Status</th></tr>" + "".join(rows) + "</table></div>"
    )


def ids_matrix(review: dict) -> str:
    ds = [m["discipline"] for m in review["models"]]
    specs: dict[str, dict] = {}
    for d in ds:
        for s in review["ids"][d]:
            specs.setdefault(s["specification"], {})[d] = s
    hollow = {(d, h["specification"]) for d in ds for h in review["hollow"][d]}
    head = "".join(f"<th class='n'>{e(d)}</th>" for d in ds)
    rows = []
    for name, per in specs.items():
        cells = []
        for d in ds:
            s = per.get(d)
            if not s:
                cells.append("<td class='n muted'>·</td>")
            elif s.get("prohibited"):
                cells.append(f"<td class='n'><span class='fail' title='{s['failed']} found, none allowed'>{num(s['failed'])} not allowed</span></td>")
            elif s["failed"]:
                cells.append(f"<td class='n'><span class='fail' title='{s['failed']} of {s['applicable']} failed'>{num(s['failed'])} failed</span></td>")
            elif (d, name) in hollow:
                cells.append(f"<td class='n'><span class='ring' title='passed, but the values look hollow'>{num(s['applicable'])}</span></td>")
            else:
                cells.append(f"<td class='n'>{num(s['applicable'])}</td>")
        rows.append(f"<tr><td>{e(name)}</td>{''.join(cells)}</tr>")
    for s in review.get("ids_missing", []):
        rows.append(
            f"<tr><td>{e(s['specification'])}<br><span class='muted'>Requires at least one: {e(s['applies_to'])}</span></td>"
            f"<td class='n' colspan='{len(ds)}'><span class='fail'>in no model</span></td></tr>"
        )
    if not rows:
        return "<p class='muted'>" + ("No specification applies to these models." if review["ids_file"] else "No IDS was given.") + "</p>"
    legend = (
        "<div class='legend'><span>123 &nbsp;all passed</span><span><span class='ring'>123</span> &nbsp;passed, but the values are hollow</span>"
        "<span><span class='fail'>12 failed</span></span><span>· &nbsp;not in this model</span></div>"
    )
    return f"<div class=scroll><table><tr><th>Specification</th>{head}</tr>{''.join(rows)}</table></div>{legend}"


def hollow_section(review: dict) -> str:
    out = []
    for d, rows in review["hollow"].items():
        for h in rows:
            values = ", ".join(f"{e(v['value'])!s} ×{num(v['count'])}" for v in (h.get("values") or h.get("codes") or [])[:4])
            flags = "".join(f"<p class='flag'>{e(f)}</p>" for f in h["flags"])
            out.append(
                f"<tr><td><b>{e(d)}</b></td><td>{e(h['requirement'])}<br><span class='muted'>{e(h['specification'])}</span></td>"
                f"<td>{flags}<span class='muted mono'>{values}</span><br><span class='muted'>The rule accepts {e(h['accepts'])}.</span></td></tr>"
            )
    if not out:
        return f"<p class='muted'>{'Nothing hollow found.' if review['totals']['ids_checked'] else 'Nothing to look behind: no IDS check ran.'}</p>"
    return "<div class=scroll><table><tr><th>Model</th><th>Requirement</th><th>What the values say</th></tr>" + "".join(out) + "</table></div>"


def storeys_table(review: dict) -> str:
    ds = [m["discipline"] for m in review["models"]]
    ref = review["reference"]
    without = review["storeys"].get("without_storeys", [])
    rows = []
    for lvl in review["storeys"]["levels"]:
        r_name = lvl["names"].get(ref)
        cells = []
        for d in ds:
            n = lvl["names"].get(d)
            if d in without:
                cells.append("<td class='muted'>no storeys</td>")
            elif n is None:
                cells.append("<td class='bad'>missing</td>")
            elif r_name is not None and n != r_name:
                cells.append(f"<td class='bad'>{e(n)}</td>")
            else:
                cells.append(f"<td>{e(n)}</td>")
        rows.append(f"<tr><td class='n'>{lvl['elevation_m']:+.2f} m</td>{''.join(cells)}</tr>")
    head = "".join(f"<th>{e(d)}</th>" for d in ds)
    return f"<div class=scroll><table><tr><th class='n'>Level</th>{head}</tr>{''.join(rows)}</table></div><p class='legend'>In red: a name that differs from the {e(ref)} model, or a level the model doesn't have.</p>"


def geo_table(review: dict) -> str:
    rows = []
    for d, r in review["georeference"]["models"].items():
        lat = f"{r['latitude']:.5f}" if r["latitude"] is not None else "—"
        lon = f"{r['longitude']:.5f}" if r["longitude"] is not None else "—"
        km = r.get("km_from_reference")
        north = f"{r['true_north_deg']:g}°" + ("" if r["true_north_set"] else " <span class='muted'>(not set)</span>")
        flagged = " ".join(r["flags"])
        rows.append(
            f"<tr><td><b>{e(d)}</b></td><td{' class=bad' if 'unit' in flagged else ''}>{e(r['length_unit'])}</td>"
            f"<td class='mono{' bad' if km and km > 0.1 else ''}'>{lat}, {lon}</td><td class='n{' bad' if km and km > 0.1 else ''}'>{'' if km is None else f'{km:g} km'}</td>"
            f"<td class='n{' bad' if 'true north' in flagged else ''}'>{north}</td></tr>"
        )
    return (
        "<div class=scroll><table><tr><th>Model</th><th>Unit</th><th>Site latitude, longitude</th><th class='n'>From reference</th><th class='n'>True north</th></tr>"
        + "".join(rows) + "</table></div>"
    )


def spaces_section(review: dict) -> str:
    bars, lists = [], []
    for d, s in review["spaces"].items():
        if s.get("skipped"):
            bars.append(f"<span>{e(d)}</span><span class='muted'>{e(s['skipped'])}</span><span></span>")
            continue
        total = max(s["reference_spaces"], 1)
        c = s["counts"]
        serious = c.get("different_name", 0) + c.get("renumbered", 0)
        missing = c.get("missing", 0) + c.get("extra", 0)
        cosmetic = c.get("spelling", 0) + c.get("punctuation", 0)
        bar = (
            f"<div class='bar' title='{s['identical']} identical'><i class='ok' style='width:{100 * s['identical'] / total:.1f}%'></i>"
            f"<i class='mi' style='width:{100 * cosmetic / total:.1f}%'></i><i class='df' style='width:{100 * (serious + missing) / total:.1f}%'></i></div>"
        )
        bars.append(f"<span>{e(d)}</span>{bar}<span class='n'>{sum(c.values())} diff.</span>")
        if s["items"]:
            rows = "".join(
                f"<tr><td>{e(KINDS[x['kind']].split(':')[0])}</td><td class='mono'>{e(x.get('reference_number') or x['number'])}"
                f"{' → ' + e(x['number']) if x.get('reference_number') else ''}</td><td>{e(x['reference'])}</td><td>{e(x['this_model'])}</td></tr>"
                for x in s["items"]
            )
            more = f"<p class='muted'>… and {s['total'] - len(s['items'])} more.</p>" if s["total"] > len(s["items"]) else ""
            lists.append(
                f"<details><summary>{e(d)}: {', '.join(f'{v} {k.replace('_', ' ')}' for k, v in c.items())}</summary>"
                f"<div class=scroll><table><tr><th>Kind</th><th>Number</th><th>{e(s['reference'])}</th><th>{e(d)}</th></tr>{rows}</table></div>{more}</details>"
            )
    legend = (
        "<div class='legend'><span><i style='display:inline-block;width:12px;height:12px;background:color-mix(in srgb,var(--fg) 22%,transparent)'></i> identical</span>"
        "<span><i style='display:inline-block;width:12px;height:12px;background:color-mix(in srgb,var(--hi) 45%,transparent)'></i> spelling or punctuation</span>"
        "<span><i style='display:inline-block;width:12px;height:12px;background:var(--hi)'></i> renamed, renumbered, missing or extra</span></div>"
    )
    return f"<div class='bars'>{''.join(bars)}</div>{legend}{''.join(lists)}"


CREDIT = """Sample data: BSI (2020) “Medical-Dental Test Files,” buildingSMART International,
<a href="https://github.com/buildingsmart-community/Community-Sample-Test-Files">github.com/buildingsmart-community/Community-Sample-Test-Files</a>, CC BY 4.0, used unchanged.
The IDS was written for this sample. """


def render(
    review: dict,
    project: Project | None = None,
    title: str | None = None,
    issues: Iterable[dict] | Callable[[dict], bool] | None = None,
    viewer: str | None = None,
) -> str:
    """The page. `title` defaults to the project's name; `issues` is a list of issues, a filter on the project's
    issues (for example only the accepted ones), or None for all of them."""
    p = _p(project)
    name = title or p.name
    viewer = viewer or os.environ.get("IDS_REVIEW_VIEWER") or None
    if issues is None or callable(issues):
        items = [i for i in p.issues.load() if issues is None or issues(i)]
    else:
        items = list(issues)
    sample = p.ids_file == IDS_FILE  # this repository's own IDS
    answer, line = verdict(review, items)
    t = review["totals"]
    one = t["models"] == 1
    count = WORDS.get(t["models"], str(t["models"]))
    question = "Can this model be federated?" if one else f"Can these {count} models be federated?"
    intro = "One discipline model" if one else f"{count.capitalize()} discipline models of one building"
    reference = "" if one else f" {e(review['reference'])} is the reference the others are compared with."
    notes = sorted({s["note"] for rows in (*review["ids"].values(), review.get("ids_missing", [])) for s in rows if s.get("note")})
    note = "".join(f"<p class='flag bad'>The IDS was {e(n)}.</p>" for n in notes)
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>ids-review: {e(name)}</title>
<style>{font()}{CSS}</style></head><body><div class="frame">
<header class="top"><span><b>ids-review</b> · {e(name)}</span><span>{e(review['ids_file'] or 'no IDS')} · {e(review['generated'][:16].replace('T', ' '))} UTC</span></header>

<p class="statement">{question}</p>
<p class="answer">{e(answer)}</p>
<p class="lede">{e(line)} {lede(t, review['ids_file'])}</p>
<p class="how">Checks are deterministic and run on the models as delivered. The issues are the reviewer's judgement on that evidence: an AI agent's, through the ids-review MCP server, or a person's.</p>

<h2>Issues, by who has to act</h2>
<p class="sub">What each consultant has to fix or decide before the models can be combined.</p>
{issues_section(items, p, viewer)}

<h2>The models</h2>
<p class="sub">{intro}{', as exported from Revit' if sample else ''}.{reference}</p>
{models_table(review)}

<h2>What IDS checked</h2>
<p class="sub">Each specification against each model it applies to: how many elements it checked, and how many failed.</p>
{note}{ids_matrix(review)}

<h3>Passed, but hollow</h3>
<p class="sub">An IDS checks what it was written to check: a loose rule lets meaningless values through. These requirements passed; their values don't hold up, or need a second look.</p>
{hollow_section(review)}

{rules_section(p)}
<h2>Do the models describe the same building?</h2>
<p class="sub">Questions across files, which an IDS can't ask: the same levels under the same names, the same units, the same place.</p>
<h3>Storeys</h3>
{storeys_table(review)}
<h3>Units and location</h3>
{geo_table(review)}
<h3>Rooms across disciplines</h3>
<p class="sub">Each model's spaces matched to the {e(review['reference'])} model by room number.</p>
{spaces_section(review)}

<footer>{CREDIT if sample else ''}Generated by ids-review.</footer>
</div></body></html>"""


def write(
    review: dict,
    project: Project | None = None,
    title: str | None = None,
    issues: Iterable[dict] | Callable[[dict], bool] | None = None,
    viewer: str | None = None,
) -> str:
    p = _p(project)
    p.out.mkdir(parents=True, exist_ok=True)
    f = p.out / "report.html"
    f.write_text(render(review, p, title, issues, viewer))
    return str(f)
