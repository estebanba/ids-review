# Checks

What was checked, how and when.

## 31 Dec 2026: from findings to rules

On the Clinic, by script (no Claude): three findings written as rules with `propose_rule`, accepted with
`ids-review-rules`, and the same models checked again with the IDS that came out.

| Rule | Would have failed | In round two |
|---|---|---|
| Door ratings from a list | 254 of 254 doors | failed by the IDS |
| Storey names of the Architectural model | 5 of 18 storeys (HVAC 1, Plumbing 2, Electrical 2) | failed by the IDS |
| Terminals have a UniFormat code | 1,610 of 2,742: Architectural 102, Plumbing 119, Electrical 1,389 | failed by the IDS |

- Round one: 12,206 checks, 563 failed, 6 hollow passes. Round two: 15,220 checks, 2,432 failed, 3 hollow passes: the
  three left are yes/no flags with the same value everywhere, which no rule can judge.
- The new file is valid IDS, and the original specifications in it are unchanged (test).
- Not checked yet: Claude proposing the rules itself, in a live review.

## 31 Dec 2026: other people's IDS files

- buildingSMART's 12 example IDS files (`buildingSMART/IDS`, Documentation/Examples), each run on the Clinic's HVAC model
  and on the IFC4 Simple-Scene: all run to a report, no errors. This checks that they are read, not that every result is right.
- Before, an IDS that names several classes in one rule stopped the review.

## 31 Dec 2026: models without storeys

- A model without any storeys no longer counts as missing every level; the report says "no storeys". The Simple-Scene
  building, IFC4 and IFC4.3, now has no inconsistent level. A model that has storeys but lacks one is still flagged.
- The Clinic's `review.json` is unchanged.

## 31 Dec 2026: what an IDS can ask

Tried with small IFC4 models and IDS files, because the README said IDS only checks that a value exists. It can do more:

- Doors with the rating "Fire Rating" pass a rule that asks for any value; they fail a list (F30, F60, F90) or a pattern.
- A condition works through what a rule applies to: "walls with IsExternal = true must be F90" checked the two external
  walls, passed one and failed one. A wall without an `IsExternal` value was skipped, and the result doesn't say so.
- `hollow_passes` now says what each rule accepts, and leaves out rules that accept exactly one value: that value on
  every element was reported as suspicious before. The Clinic's six hollow passes are the same.

## 28 Dec 2026: other people's folders

- The Clinic sample gives the same results as before the change: tool answers, the 13 tools' schemas, the server's
  instructions, `review.json` and the report's text, compared by script.
- buildingSMART's Simple-Scene (`buildingSMART/Certification-datasets`), its four building models in IFC4 and in
  IFC4.3: a flat folder, names like `Building-Hvac.ifc`, no IDS. The report is written; the only difference
  was the landscape, which has no storeys.
  These are small scenes: they show that the versions are read, not how well a real IFC4 project is reviewed.
- With the Clinic's IDS (written for IFC2X3) on the IFC4 scene: it runs, and the report says the versions differ.
- Classification codes are read in IFC2X3, IFC4 and IFC4X3 (tests with small models). Before, IFC4 stopped the review.
- An empty folder, a broken IFC, a broken or missing IDS and an unknown reference each give a sentence, not an error trace.
- Installed with `uvx` from a copy of the repository, as a stranger would: the report on a folder and from inside it,
  and the server for another folder. What a tool refuses now reaches Claude with its reason; until today the MCP SDK
  replaced it with "Error executing tool".
- The report makes no web requests: the Archivo font is inside the file (about 120 kB).

## 18 to 23 Dec 2026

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
