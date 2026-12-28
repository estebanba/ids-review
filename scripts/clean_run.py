"""Make a recorded Claude Code run (`--output-format stream-json`) fit to publish.

    uv run python scripts/clean_run.py out/live-run.jsonl docs/live-run-2026-12-19.jsonl

Only the fields listed here are kept: the tool calls, their results, the agent's text, the times and the totals. The
session's set-up (folders, plugins, settings, ids), the agent's thinking and the account's limits are left out. The
repository's own folder is written as `ids-review`; the script stops if any other home folder path is left.
"""

import json
import re
import sys
from pathlib import Path

REPO = str(Path(__file__).resolve().parent.parent)
USAGE = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
RESULT = ("type", "subtype", "is_error", "duration_ms", "ttft_ms", "num_turns", "total_cost_usd")
BLOCK = {"text": ("type", "text"), "tool_use": ("type", "id", "name", "input"),
         "tool_result": ("type", "tool_use_id", "content", "is_error")}


def pick(d: dict, keys) -> dict:
    return {k: d[k] for k in keys if k in d}


def clean(x: dict) -> dict | None:
    if x.get("type") == "result":
        return pick(x, RESULT) | {"usage": pick(x.get("usage") or {}, USAGE)}
    if x.get("type") not in ("assistant", "user"):
        return None
    msg = x["message"]
    content = msg.get("content")
    if not isinstance(content, list):
        return None
    blocks = [pick(b, BLOCK[b["type"]]) for b in content if b.get("type") in BLOCK]
    if not blocks:
        return None
    return pick(x, ("type", "timestamp")) | {"message": pick(msg, ("role", "model")) | {"content": blocks}}


def main(source: str, target: str) -> None:
    kept = [c for line in Path(source).read_text().splitlines() if line.strip() and (c := clean(json.loads(line)))]
    text = "".join(json.dumps(c, ensure_ascii=False) + "\n" for c in kept).replace(REPO, "ids-review")
    if left := re.findall(r"/(?:Users|home)/[^\s\"\\]+", text):
        sys.exit(f"Not written: paths left in the run: {sorted(set(left))}")
    Path(target).write_text(text)
    print(f"{target}: {len(kept)} lines, {len(text) / 1000:.0f} kB")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
