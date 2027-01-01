# ids-review

Checks the IFC models of a building before they are combined. It runs your IDS on each model, looks behind the values
that passed, and compares the models with each other: storeys, units, site, rooms. An AI agent can then judge the
results through MCP and write an issue list for each team. It works with the model and the harness you choose.

![The review report: "Can these five models be federated? Not yet."](docs/report.png)

## Why

An IDS (Information Delivery Specification) checks one model against a specification: does every door have a fire
rating, does every space have a name. That is necessary, and it can be automated. Two kinds of problem get through:

- **Hollow passes.** An IDS checks what it was written to check. It can require a list of values, a pattern or a range,
  but many rules only ask for a value. In the sample, all 254 doors pass "has a fire rating", and every one has the
  value `"Fire Rating"`: the parameter's name, exported as its value. A list of allowed ratings would have caught it.
  It would not catch a rating that is allowed but was left on every door by default.
- **Questions across files.** IDS reads one file, so it can't ask whether the HVAC model uses the architect's
  storeys, rooms and site. Those are the questions that decide whether models can be combined.

ids-review runs the IDS, profiles the values behind every pass, compares the models with each other, and hands the
evidence to an agent through MCP. The agent decides what matters, groups findings by cause and by who has to act, and
records the issues. Then a report shows the answer, the issues and the evidence on one page.

## Use it on your models

You need [uv](https://docs.astral.sh/uv/). Put the IFC files of one building in a folder, one per discipline:

```
my-building/
  Tower_Architectural.ifc     the part after the first "_" names the discipline
  Tower_Structural.ifc
  Tower_HVAC.ifc
  requirements.ids            optional
```

**The report, without any model:**

```sh
uvx --from git+https://github.com/estebanba/ids-review ids-review my-building
```

It writes `my-building/out/report.html`: one file that opens from disk and loads nothing from the web.

The first run downloads about 75 MB (IfcOpenShell and its companions); later runs start at once. Do it once before you
connect an agent, because a harness may not wait that long for a server to start.

**With an agent.** ids-review is a local MCP server (stdio) and calls no model itself. Use any harness that can start
one (a coding agent, a desktop app, your own program), with the model you prefer, hosted or local. Give it this command,
with the full path to the folder. Many harnesses take it as JSON:

```json
{ "mcpServers": { "ids-review": { "command": "uvx", "args": ["--from", "git+https://github.com/estebanba/ids-review", "ids-review-mcp", "/path/to/my-building"] } } }
```

Others have a settings page, another file format or a command, with the same command and arguments. In Claude Code, for
example:

```sh
claude mcp add ids-review -- uvx --from git+https://github.com/estebanba/ids-review ids-review-mcp /path/to/my-building
```

Then ask:

> Can these models be federated? Review them and record what each consultant has to fix.

The agent reads the results through 15 tools, records the issues, and writes them into the same report. What the tools
return (names, counts, property values, GlobalIds) goes to the model you use; ids-review doesn't send the IFC files
anywhere. With a local model, the results stay on your computer too.

**Which model?** It has to be good at calling tools over many steps: the reviews so far took 32 to 43 calls. So far
only Claude models have been tried, in Claude Code ([docs/CHECKS.md](docs/CHECKS.md)). How well another model judges the
same evidence is untested.

**Turn what it found into rules.** After a review, ask:

> Turn what you found into rules for the next IDS.

The agent proposes rules (a list of values or a pattern for a property, an attribute or a classification), and each is
tried on your models at once: what it would have failed, and whether that is what the findings were about. You decide:

```sh
uvx --from git+https://github.com/estebanba/ids-review ids-review-rules my-building                  # what is proposed
uvx --from git+https://github.com/estebanba/ids-review ids-review-rules my-building --accept 1 3     # writes out/requirements-r2.ids
uvx --from git+https://github.com/estebanba/ids-review ids-review-rules my-building --values 1 F30 F90   # other values, tried again
```

Your IDS isn't changed: the new file holds its specifications as they are, plus the accepted rules, each with the
findings it came from. Allowed values that no model uses yet are listed, because nobody has confirmed them. Check the
next delivery with `--ids`.

**Good to know**

- Without an IDS, only the comparison of the models runs.
- File names are free. If one has no "_", the part all names share is dropped: `Building-Hvac.ifc` is Hvac.
- The architect's model is the reference if there is one, otherwise the first. `--reference NAME` chooses another.
- `--ids FILE` and `--out FOLDER` point elsewhere; `--help` lists everything.
- "There must be doors" in an IDS fails only when no model has doors, because one IDS serves all disciplines.
- IFC2x3, IFC4 and IFC4.3 have been tried ([docs/CHECKS.md](docs/CHECKS.md)).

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

**Who wrote the issues.** On 19 Dec an agent (Claude Opus 5.5 in Claude Code) ran the review unattended. It was connected to this
server, had only its tools, and got one prompt. It took 91 seconds and 32 tool calls, and recorded 16 issues for
5 consultants, 4 of them blocking. The report and screenshots show that run. A scripted review the day before
reached the same core findings with different severities and groupings; it read three findings more deeply (the
terminals' wrong class, the swap, the default location) and made none of the live run's two factual slips. Both are
compared in [docs/LIVE_RUN_2026-12-19.md](docs/LIVE_RUN_2026-12-19.md).

**Try it on the sample:**

```sh
git clone https://github.com/estebanba/ids-review && cd ids-review
uv sync
uv run python scripts/fetch_models.py   # the five models, about 120 MB
uv run ids-review
```

A harness that reads `.mcp.json` (Claude Code does) finds the server in this folder.

**A second sample, with an IDS we didn't write:** a housing project by the Àrea Metropolitana de Barcelona, and the IDS
buildingSMART Spain publishes for its delivery manual.

```sh
uv run python scripts/fetch_models.py housing   # one model and its IDS, 43 MB, into samples/housing/
uv run ids-review samples/housing
```

15,008 checks, 1,903 failed. All 1,220 walls pass "has a load-bearing value", and every value is False. Two things the IDS
requires are not in the model at all: walls with a thermal transmittance, and flow segments. The repository the files
come from includes a report by another program ([IFC Lite](https://ifclite.dev)): the 1,901 failing elements are the same
in both.

## How it works

```
models/*.ifc ──▶ checks.py      IDS via IfcTester; the values behind each pass (hollow_passes, value_profile)
            └──▶ federation.py  storeys, units, site and true north, rooms matched by number
                       │
                       ▼
                 server.py  ──MCP (stdio)──▶  the agent: judges, groups by cause, record_issue
                       │                                        │
                       ▼                                        ▼
                 report.py  ◀──────────────────────────  out/issues.json
                 out/report.html
```

- **Tools return evidence, not models.** Every tool returns a summary, or a filtered and paged list with counts.
  No tool returns geometry or dumps a model. On the clinic the largest answer is about 4,000 characters; with a long
  IDS, `run_ids` and `ids_failures` shorten theirs to stay under 20,000 and say what was left out.
- **Each model is opened once per process and kept open.** IfcTester's results point into the open file.
- **A project is one set of models and one IDS** (`models.Project`): the model files, the IDS, the output folder,
  the reference discipline, a name and an issue store. Every check and tool takes one; left out, they use the
  default project (the folder given, `IDS_REVIEW_HOME`, or this repository's folders). An app can review several projects in one
  process; the MCP server serves one.
- **One list of tools** (`tools.py`): plain functions the MCP server registers and an app can call directly.
- **The checks are deterministic; the issues are judgement.** The report keeps them apart: the issues first, then
  the evidence they rest on.

### MCP tools

| Tool | Returns |
|---|---|
| `list_models` | Discipline, file, authoring tool, schema, unit, counts of storeys, spaces and elements |
| `run_ids` | Per IDS specification: checked, passed, failed, a few failing examples; and what the IDS requires to exist that no model has |
| `ids_failures` | The failing elements of one specification, paged (GlobalId, class, name, reason) |
| `hollow_passes` | Passed requirements whose values are placeholders, uniform, or classification references without a code |
| `value_profile` | Distinct values of any property over a class, with counts and flags |
| `compare_storeys` | Every level (in metres), with each model's storey name at it |
| `compare_georeference` | Unit, site latitude/longitude, distance from the reference site, site origin, true north |
| `compare_spaces` | Rooms matched to the reference by number, each difference classified (renamed, renumbered, missing, extra, spelling, punctuation) |
| `record_issue`, `list_issues`, `remove_issue`, `clear_issues` | The issue list. `record_issue` takes element selectors (below) |
| `propose_rule`, `list_rules` | A rule for the next IDS, tried on the models: what it would have failed, compared with the findings it covers. Accepting it is the person's command, not a tool |
| `build_report` | Runs all checks and writes `out/report.html` with the issues |

The server's instructions give the agent the review order: IDS, then hollow passes, then cross-model checks, then
judgement and issues. They also carry the follow-ups of the live run: group teams by source model, ask whether an
IDS failure is a wrong IFC class, give a tighter IDS rule for each hollow pass, check facts against the tools. They
are written for both cases: a design team checking its own models before release, or a coordinator receiving them.

**Element selectors** (`elements` in `record_issue`, `src/ids_review/elements.py`): each issue can say which
elements it is about, one selector per model, in the terms the tools use: an IDS specification's failed or passed
elements (optionally one property), storeys by name, rooms by number, the rooms `compare_spaces` finds different,
GlobalIds, a class, or the whole model. Selectors are checked when the issue is recorded (a wrong one is refused
with what is wrong), kept with the issue (short, even for 2,081 elements), and shown in the report with their
counts. `elements.resolve` gives the GlobalIds to a viewer.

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
`?model=<file>&select=<GlobalId>,...`, so any viewer that reads such an address will do.

## Repository

| Path | What it is |
|---|---|
| `src/ids_review/models.py` | The project (models, IDS, output, reference, issue store); opens each model once, summarises it |
| `src/ids_review/checks.py` | The IDS run, failures, value profiles, hollow passes |
| `src/ids_review/federation.py` | Storeys, georeference, rooms across models |
| `src/ids_review/criteria.py` | What a review checks: the IDS as written, the checks beyond it, the method the server's instructions are written from |
| `src/ids_review/issues.py` | Recording issues (checked, with length limits) and the stores: `out/issues.json` by default, or in memory |
| `src/ids_review/review.py`, `report.py` | The whole review as JSON, and as the HTML page |
| `src/ids_review/rules.py` | From a finding to an IDS rule: propose, try, accept, write the next IDS |
| `src/ids_review/tools.py` | The 15 tools as plain functions, each taking a project |
| `src/ids_review/server.py` | The MCP server (MCP Python SDK 2.x, `MCPServer`): registers the tools for one project |
| `src/ids_review/cli.py` | `ids-review [folder]`: checks and report without a model |
| `scripts/build_ids.py` | Generates `ids/clinic.ids` with IfcTester (IDS 1.0, IFC2X3) |
| `scripts/fetch_models.py` | Downloads the sample models: the clinic, or `housing` |
| `scripts/smoke_mcp.py` | Protocol-level smoke test |
| `scripts/clean_run.py` | Makes a recorded Claude Code run fit to publish: tool calls, results, text and totals only |
| `scripts/check_testcases.py` | Runs buildingSMART's 334 IDS test cases through the review and compares the answers with the expected ones |
| `tests/` | `uv run pytest`: any folder, IFC version or missing IDS (small models made in the test); two projects in one process (needs the sample) |
| `docs/CHECKS.md` | What was checked, how and when |
| `docs/DECISIONS.md` | Why it is built this way |
| `docs/LIVE_RUN_2026-12-19.md` | The first unattended review by an agent, compared with the scripted one |
| `docs/live-run-2026-12-19.jsonl` | That review's recording, cleaned; IfcClerk's sample replays it |

## Known limits

1. One folder at a time from the command line and the MCP server. Python can review several projects in one process.
2. Rooms are matched by number. A renumbering scheme like 2C01 → SC01 is reported as missing plus extra; it took
   the agent's judgement to see the pattern.
3. Hollow-pass detection is a few heuristics: the property's own name as value, common placeholders, one value for
   every element (10 or more), empty classification codes.
4. The location is read from `IfcSite` only. `IfcMapConversion` (IFC4 and later) isn't read yet.
5. An IDS written for another IFC version still runs, with a note in the report.
6. No geometry: no clashes, no overlaps, no 3D view.
7. Issues live in a JSON file. There is no BCF export.
8. Proposed rules cover lists of values and patterns. No ranges and no conditions ("external walls only") yet, and
   nothing can turn a level missing from a model into an IDS rule.
9. IfcTester, which runs the IDS, answers 22 of buildingSMART's 334 test cases differently from the standard. It compares
   decimal numbers too strictly, reads several patterns in one rule as "all of them", fails an optional attribute that is
   empty, accepts some whole numbers written with decimals, and stops on material properties in IFC2x3. The cases are
   listed in `scripts/check_testcases.py`.
10. Larger projects are untested: the sample's models are about 120 MB together.

## Sample data

Medical-Dental Clinic: BSI (2020) "Medical-Dental Test Files," buildingSMART International,
https://github.com/buildingsmart-community/Community-Sample-Test-Files. Licence: CC BY 4.0. The files are used
unchanged and are not part of this repository. The IDS (`ids/clinic.ids`) was written for this sample.

Housing: https://github.com/buildingSMARTSpain/ids-mei-edificacion. The IDS is by buildingSMART Spain, CC BY 4.0. The model is
by the Àrea Metropolitana de Barcelona (AMB), CC BY-ND 4.0: it may be used and shared, but not published in a changed
version. Both are downloaded unchanged and are not part of this repository.

## Licence

The code is MIT ([LICENSE](LICENSE)). The sample models keep their own licence (above).
