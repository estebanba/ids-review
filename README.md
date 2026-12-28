# ids-review

Claude reviews IFC models against their IDS. The deterministic checks run first; then Claude makes the judgement IDS
can't encode, such as whether five discipline models describe the same building, and writes an issue list for
each consultant. Built as an MCP server on IfcOpenShell and IfcTester.

![The review report: "Can these five models be federated? Not yet."](docs/report.png)

**Status: first draft, 18 Dec 2026.** The checks, the MCP server (13 tools) and the report work end to end on the
sample models. See [Known limits](#known-limits) and [Open items](#open-items).

## Why

An IDS (Information Delivery Specification) checks one model against a specification: does every door have a fire
rating, does every space have a name. That is necessary, and it can be automated. Two kinds of problem get through:

- **Hollow passes.** IDS checks that a value exists and has the right type, not that it means anything. In the
  sample, all 254 doors pass "has a fire rating". Every one of them has the value `"Fire Rating"`: the parameter's
  name, exported as its value.
- **Questions across files.** IDS reads one file, so it can't ask whether the HVAC model uses the architect's
  storeys, rooms and site. Those are the questions that decide whether models can be combined.

ids-review runs the IDS, profiles the values behind every pass, compares the models with each other, and hands the
evidence to Claude through MCP. Claude decides what matters, groups findings by cause and by who has to act, and
records the issues. Then a report shows the answer, the issues and the evidence on one page.

## What it found in the sample

The sample is a real two-storey medical-dental clinic (redacted), delivered as five Revit exports: architectural,
structural, HVAC, plumbing, electrical. IDS passed 95.4% of 12,206 checks. The review still answers **"Not yet"**.
These are the findings, from two reviews of the same evidence (see below):

| Finding | IDS saw it? |
|---|---|
| Plumbing and electrical name the storeys "Level 1/2"; the other three "First/Second Floor" | no (one file at a time) |
| The HVAC site is 16.3 km from the other four | no |
| Rooms 2AC1 and 2AC1-A have their names swapped in the HVAC model: the corridor is served as a void | no |
| HVAC rewrote 10 room numbers (2C01 → SC01 …) and misses 15 rooms, including the mechanical penthouse | no |
| All 254 door fire ratings are the text "Fire Rating" | passed |
| No architectural wall is load-bearing; the structural model has 18 | passed |
| Plumbing (119 of 119) and electrical (1,389 of 2,081) classification references have no code | passed |
| 461 bar joists have no material (one family) | failed, correctly |
| 102 accessories (grab bars, mirrors …) exported as flow terminals | failed, for the wrong reason: the class is wrong, not the classification |

**Who wrote the issues.** On 19 Dec a Claude Code session ran the review unattended. It was connected to this
server, had only its tools, and got one prompt. It took 91 seconds and 32 tool calls, and recorded 16 issues for
5 consultants, 4 of them blocking. The report and screenshots show that run. A scripted review the day before
reached the same core findings with different severities and groupings; it read three findings more deeply (the
terminals' wrong class, the swap, the default location) and made none of the live run's two factual slips. Both are
compared in [docs/LIVE_RUN_2026-12-19.md](docs/LIVE_RUN_2026-12-19.md).

## How it works

```
models/*.ifc ──▶ checks.py      IDS via IfcTester; the values behind each pass (hollow_passes, value_profile)
            └──▶ federation.py  storeys, units, site and true north, rooms matched by number
                       │
                       ▼
                 server.py  ──MCP (stdio)──▶  Claude: judges, groups by cause, record_issue
                       │                                        │
                       ▼                                        ▼
                 report.py  ◀──────────────────────────  out/issues.json
                 out/report.html
```

- **Tools return evidence, not models.** Every tool returns a summary, or a filtered and paged list with counts.
  No tool returns geometry or dumps a model. The largest answer is about 4,000 characters (`scripts/smoke_mcp.py`
  enforces a 20,000-character ceiling).
- **Each model is opened once per process and kept open.** IfcTester's results point into the open file.
- **A project is one set of models and one IDS** (`models.Project`): the model files, the IDS, the output folder,
  the reference discipline, a name and an issue store. Every check and tool takes one; left out, they use the
  default project, this repository's folders (or `IDS_REVIEW_HOME`). An app can review several projects in one
  process; the MCP server serves one.
- **One list of tools** (`tools.py`): plain functions the MCP server registers and an app can call directly.
- **The checks are deterministic; the issues are judgement.** The report keeps them apart: the issues first, then
  the evidence they rest on.

### MCP tools

| Tool | Returns |
|---|---|
| `list_models` | Discipline, file, authoring tool, schema, unit, counts of storeys, spaces and elements |
| `run_ids` | Per IDS specification: checked, passed, failed, a few failing examples |
| `ids_failures` | The failing elements of one specification, paged (GlobalId, class, name, reason) |
| `hollow_passes` | Passed requirements whose values are placeholders, uniform, or classification references without a code |
| `value_profile` | Distinct values of any property over a class, with counts and flags |
| `compare_storeys` | Every level (in metres), with each model's storey name at it |
| `compare_georeference` | Unit, site latitude/longitude, distance from the reference site, site origin, true north |
| `compare_spaces` | Rooms matched to the reference by number, each difference classified (renamed, renumbered, missing, extra, spelling, punctuation) |
| `record_issue`, `list_issues`, `remove_issue`, `clear_issues` | The issue list. `record_issue` takes element selectors (below) |
| `build_report` | Runs all checks and writes `out/report.html` with the issues |

The server's instructions give Claude the review order: IDS, then hollow passes, then cross-model checks, then
judgement and issues. They also carry the follow-ups of the live run: group teams by source model, ask whether an
IDS failure is a wrong IFC class, give a tighter IDS rule for each hollow pass, check facts against the tools. They
are written for both cases: a design team checking its own models before release, or a coordinator receiving them.

**Element selectors** (`elements` in `record_issue`, `src/ids_review/elements.py`): each issue can say which
elements it is about, one selector per model, in the terms the tools use: an IDS specification's failed or passed
elements (optionally one property), storeys by name, rooms by number, the rooms `compare_spaces` finds different,
GlobalIds, a class, or the whole model. Selectors are checked when the issue is recorded (a wrong one is refused
with what is wrong), kept with the issue (short, even for 2,081 elements), and shown in the report with their
counts. `elements.resolve` gives the GlobalIds to a viewer.

## Setup

Requirements: [uv](https://docs.astral.sh/uv/), Python 3.12.

```sh
uv sync
uv run python scripts/fetch_models.py   # the sample models (~120 MB) into models/, not committed
uv run python scripts/build_ids.py      # writes ids/clinic.ids (already in the repo)
```

## Use

**The checks alone (no Claude):**

```sh
uv run ids-review      # out/review.json and out/report.html, about 2 seconds
```

**With Claude Code:** open a session in this folder. `.mcp.json` registers the server (approve it once). Then ask:

> Can these five models be federated? Review them and record what each consultant has to fix.

**With Claude Desktop:** add to `claude_desktop_config.json`:

```json
{ "mcpServers": { "ids-review": { "command": "uv", "args": ["run", "--directory", "/path/to/ids-review", "ids-review-mcp"] } } }
```

**Smoke test** (starts the server over stdio and calls every read tool), and the tests:

```sh
uv run python scripts/smoke_mcp.py
uv run pytest
```

**From Python, another set of models:**

```python
from ids_review import review, report
from ids_review.models import Project
from ids_review.issues import MemoryIssues

p = Project.from_files({"Architectural": "a.ifc", "Structural": "s.ifc"}, "my.ids", "out-b", store=MemoryIssues())
r = review.run(p)
report.write(r, p, title="Release 2", issues=lambda i: i["severity"] != "minor")
```

**Viewer links.** Set `IDS_REVIEW_VIEWER` to a viewer's address for the project, and the report links each
issue's elements to it: `IDS_REVIEW_VIEWER=http://127.0.0.1:5430/#/clinic uv run ids-review`. The viewer gets
`?model=<file>&select=<GlobalId>,...`; design-build-lab's workbench takes that (it opens this repo's `models/` from
an allow-list on its side).

## Repository

| Path | What it is |
|---|---|
| `src/ids_review/models.py` | The project (models, IDS, output, reference, issue store); opens each model once, summarises it |
| `src/ids_review/checks.py` | The IDS run, failures, value profiles, hollow passes |
| `src/ids_review/federation.py` | Storeys, georeference, rooms across models |
| `src/ids_review/criteria.py` | What a review checks: the IDS as written, the checks beyond it, the method the server's instructions are written from |
| `src/ids_review/issues.py` | Recording issues (checked, with length limits) and the stores: `out/issues.json` by default, or in memory |
| `src/ids_review/review.py`, `report.py` | The whole review as JSON, and as the HTML page |
| `src/ids_review/tools.py` | The 13 tools as plain functions, each taking a project |
| `src/ids_review/server.py` | The MCP server (MCP Python SDK 2.x, `MCPServer`): registers the tools for one project |
| `src/ids_review/cli.py` | `ids-review`: checks and report without Claude |
| `scripts/build_ids.py` | Generates `ids/clinic.ids` with IfcTester (IDS 1.0, IFC2X3) |
| `scripts/fetch_models.py` | Downloads the sample models |
| `scripts/smoke_mcp.py` | Protocol-level smoke test |
| `scripts/clean_run.py` | Makes a recorded Claude Code run fit to publish: tool calls, results, text and totals only |
| `tests/` | Two projects in one process (`uv run pytest`) |
| `docs/DECISIONS.md`, `docs/HANDOFF.md` | Why it is built this way; where it stands and how to continue |
| `docs/LIVE_RUN_2026-12-19.md` | The first unattended review in Claude Code, compared with the scripted one |
| `docs/live-run-2026-12-19.jsonl` | That review's recording, cleaned; IfcClerk's sample replays it |

## Checks (18 to 23 Dec 2026)

- `uv run ids-review`: 5 models, 12,206 IDS checks (563 failed), 6 hollow passes, 4 inconsistent levels,
  6 georeference flags, 66 room differences, in 1.8 s.
- `scripts/smoke_mcp.py`: 13 tools listed, 10 read calls OK. The first call takes 1.2 s (it opens the models);
  the rest take under 0.3 s. Since 20 Dec it also records an issue with selectors in a scratch home (counts 254 and
  the whole model) and checks that a wrong selector is refused.
- Element selectors, 20 Dec 2026, in a live run started from IfcClerk (Claude Code, Opus 5.5, 138 s, 33 tool calls,
  15 issues): every issue named its elements, and named them narrowly: the storeys "Level 1", "Level 2" and
  "Roof - Mech", the 16 HVAC rooms that differ by number or name, the 102 failing terminals, the 254 doors that
  passed with a placeholder.
- The counts behind each issue were checked independently with IfcOpenShell queries: door fire ratings, wall
  flags, classification codes, beam families, storeys, units, latitudes.
- `scripts/fetch_models.py` re-downloaded a model byte-identical to the original.
- Live review, 19 Dec 2026: Claude Code 2.1.325 with `claude-opus-5-5`, only the ids-review tools allowed. 91 s,
  32 tool calls, 16 issues, report built (US$0.62).
- Projects, 22 Dec 2026 (models, checks, issues, report and server reworked around `Project`): `uv run ids-review`
  gives the same totals as before and the same `review.json` apart from its time and the new `project` key; the
  report and `out/issues.json` are byte-identical apart from the time. The 13 tools' names, descriptions and input
  schemas are identical to the old server's; the smoke test gives the same answers, character for character.
  `uv run pytest`: 5 tests, two projects (architecture and structure; HVAC and plumbing) reviewed in one process,
  each with its own issues and reference, the default issues untouched, a report with its own title and filter,
  the server bound to one project.
- Report viewed in Chrome at 1280 px light and dark, and at 390 px: no sideways scrolling; wide tables scroll in
  their own box.

- Viewer links, 23 Dec 2026: with `IDS_REVIEW_VIEWER=http://127.0.0.1:5430/#/clinic` the report links each element
  selector of up to 300 elements to design-build-lab's workbench (`?model=<file>&select=<GlobalId>,...`). Opened
  in the workbench, a link with the three `IfcStair` selected the stairs' 27 parts in the Architectural model;
  a link to one HVAC terminal opened the HVAC model with it selected. `uv run pytest`: 6 passed.

## Known limits

1. The command line and the MCP server work on one project, the repository's folders (or `IDS_REVIEW_HOME`). Other
   projects are reviewed from Python. A project without an architectural model compares with its first discipline.
2. Rooms are matched by number. A renumbering scheme like 2C01 → SC01 is reported as missing plus extra; it took
   Claude's judgement to see the pattern.
3. Hollow-pass detection is a few heuristics: the property's own name as value, common placeholders, one value for
   every element (10 or more), empty classification codes.
4. Georeference reads `IfcSite` only (IFC2X3). `IfcMapConversion` (IFC4 and later) isn't read yet.
5. No geometry: no clashes, no overlaps, no 3D view.
6. Issues live in a JSON file. There is no BCF export.
7. The tests cover projects and the issue store, not the checks. The smoke test covers the protocol, and the
   checks were verified by hand (above).
8. The report loads Archivo from Google Fonts; offline it falls back to the system font.

## Open items

1. Record an interactive run as the demo video. The headless run (19 Dec) is documented; a screen capture isn't.
   Its follow-ups are in the server instructions since 20 Dec, except one: give swapped room pairs their own kind
   in `compare_spaces` ([docs/LIVE_RUN_2026-12-19.md](docs/LIVE_RUN_2026-12-19.md)).
2. Make the repository public (private on GitHub since 19 Dec 2026: estebanba/ids-review).
3. Command-line options for a project (models folder, IDS, reference, title); Python takes them since 22 Dec.
4. Second round: tighten the IDS as issue 13 proposes, re-run, and show which findings IDS now catches by itself.
5. BCF export of the issues, with the GlobalIds as viewpoints' components.
6. A 3D view that highlights an issue's elements: IfcClerk has one, fed by the element selectors (20 Dec). The
   static report links to a viewer since 23 Dec (`IDS_REVIEW_VIEWER`, see Use); a selector of more than 300
   elements gets no link (the address would be too long).
7. Compare the models with the dataset's COBie handover spreadsheet (in the same source folder).
8. A second project, to show the review on other models.
9. A project page on the portfolio.
10. An app around this library: a review desk where Claude drafts and the coordinator decides. Started 19 Dec
    2026 in its own repository, [ifc-clerk](https://github.com/estebanba/ifc-clerk) (IfcClerk); it runs this server
    for live reviews and uses the element selectors. The changes it needed here are in since 22 Dec 2026: a
    `Project` instead of global paths, one list of tools, a pluggable issue store, the report's title and issues
    as parameters, length limits in `record_issue`.

## Sample data

Medical-Dental Clinic: BSI (2020) "Medical-Dental Test Files," buildingSMART International,
https://github.com/buildingsmart-community/Community-Sample-Test-Files. Licence: CC BY 4.0. The files are used
unchanged and are not part of this repository. The IDS (`ids/clinic.ids`) was written for this sample.

## Licence

The code is MIT ([LICENSE](LICENSE)). The sample models keep their own licence (above).
