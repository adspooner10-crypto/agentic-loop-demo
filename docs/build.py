"""Refresh the landing page and the README header from real offline runs.

    python docs/build.py

It runs the offline demos in a temporary copy of the repo, reads the JSONL
traces they write, and puts them into docs/index.html. It also draws the
animated header for the README. Standard library only, plus what the agent needs.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"

SCENARIOS = {
    "recover": ["--offline", "--yes", "--quiet"],
    "verify": ["--verify", "--offline", "--yes", "--quiet"],
    "budget": ["--offline", "--yes", "--quiet", "--budget-usd", "0.02"],
}


def record(args: list[str]) -> list[dict]:
    """Run the agent in a clean temporary copy and return its trace events."""
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / "repo"
        shutil.copytree(ROOT, work, ignore=shutil.ignore_patterns(
            ".git", "runs", ".venv", "__pycache__", ".agent_memory.json", "q3_top_customers.md"))
        subprocess.run([sys.executable, "-m", "agent", *args], cwd=work, capture_output=True, text=True, timeout=120)
        traces = list((work / "runs").glob("*.jsonl"))
        if len(traces) != 1:
            raise SystemExit(f"expected one trace for {args}, found {len(traces)}")
        return [json.loads(line) for line in traces[0].read_text(encoding="utf-8").splitlines()]


def slim(events: list[dict]) -> list[dict]:
    """Keep only what the page shows."""
    out: list[dict] = []
    for e in events:
        kind = e["event"]
        if kind == "round_start":
            out.append({"k": "round", "round": e["round"], "role": e["role"]})
        elif kind == "model_call":
            out.append({"k": "say", "step": e["step"], "text": e["text"], "stop": e["stop_reason"], "cost": e["cost_usd"]})
        elif kind == "tool_call":
            result = e["output_preview"]
            if e["name"] == "read_file" and not e["is_error"]:  # the trace keeps 300 characters; show the whole note
                result = (ROOT / "sample_workspace" / e["input"]["path"]).read_text(encoding="utf-8")
            out.append({"k": "tool", "name": e["name"], "input": e["input"], "err": e["is_error"], "out": result})
        elif kind == "verdict":
            out.append({"k": "verdict", "round": e["round"], "passed": e["passed"], "failures": e["failures"]})
        elif kind == "run_end":
            out.append({"k": "end", "stop": e["stop_reason"], "steps": e["steps"], "cost": e["cost_usd"]})
        elif kind == "pattern_end":
            out.append({"k": "done", "stop": e["stop_reason"], "rounds": e["rounds"], "cost": e["cost_usd"]})
    return out


def header_svg(run: list[dict], dark: bool) -> str:
    """The README header: a recorded run that plays once, then holds its last frame."""
    c = dict(bg="#2A2826", hi="#3B3835", lo="#151413", ink="#F4F1EC", soft="#BDB6AD", blue="#8DB0FF", fill="#2F66E0", err="#FFA878") if dark else \
        dict(bg="#EEEAE4", hi="#FFFFFF", lo="#C9C3BA", ink="#1B1917", soft="#5C554D", blue="#1F55CC", fill="#1F55CC", err="#9A3A0C")
    says = [e for e in run if e["k"] == "say"]
    error = next(e for e in run if e["k"] == "tool" and e["err"])
    column = re.search(r"no such column: \w+", error["out"]).group(0)
    share = re.search(r"which is ([\d.]+%) of the (\$[\d,.]+\d)", says[-1]["text"])
    rows = [
        ("Claude", "Querying revenue by customer.", c["ink"]),
        ("Database", f"Error: {column}", c["err"]),
        ("Claude", says[3]["text"].split(". ")[0] + ".", c["ink"]),
        ("Database", "Three customers and the Q3 total", c["ink"]),
        ("Answer", f"The top 3 made {share.group(1)} of {share.group(2)}", c["blue"]),
    ]
    assert "Querying revenue by customer." in says[2]["text"]
    font = "Inter,-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif"
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 590" role="img" aria-labelledby="t d" font-family="{font}">',
        "<title id=\"t\">An AI agent that catches its own mistake</title>",
        f'<desc id="d">{escape(" ".join(f"{who}: {text}" for who, text, _ in rows))}</desc>',
        f"""<style>
.r{{animation:in .5s cubic-bezier(.2,.7,.2,1) both}}
@keyframes in{{from{{opacity:0;transform:translateY(14px)}}}}
.k{{opacity:0;animation:lit 1.5s both}}
@keyframes lit{{0%,100%{{opacity:0}}20%,75%{{opacity:1}}}}
.z{{animation-name:stay}}
@keyframes stay{{0%{{opacity:0}}20%,100%{{opacity:1}}}}
@media (prefers-reduced-motion:reduce){{.r,.k{{animation:none}}.z{{opacity:1}}}}
</style>""",
        '<defs><filter id="up" color-interpolation-filters="sRGB" x="-20%" y="-60%" width="140%" height="220%">'
        f'<feDropShadow dx="-5" dy="-5" stdDeviation="6" flood-color="{c["hi"]}" flood-opacity=".95"/>'
        f'<feDropShadow dx="6" dy="6" stdDeviation="7" flood-color="{c["lo"]}" flood-opacity=".95"/></filter></defs>',
        f'<rect width="960" height="590" rx="28" fill="{c["bg"]}"/>',
        f'<text x="48" y="92" font-size="49" font-weight="800" textLength="864" lengthAdjust="spacingAndGlyphs" letter-spacing="-1.8" fill="{c["ink"]}">An agent that catches its own mistake</text>',
        f'<text x="48" y="134" font-size="23" fill="{c["soft"]}">No framework. One loop you can read in a sitting.</text>',
    ]
    keys = ["Guard", "Reason", "Decide", "Act", "Observe"]
    for i, name in enumerate(keys):
        x = 48 + i * 176
        parts.append(f'<rect x="{x}" y="166" width="160" height="56" rx="16" fill="{c["bg"]}" filter="url(#up)"/>'
                     f'<text x="{x + 80}" y="202" font-size="22" font-weight="650" text-anchor="middle" fill="{c["soft"]}">{name}</text>')
    lit = [(1, .4), (3, 2.0), (4, 3.4), (1, 4.8), (3, 6.4), (4, 7.8), (1, 9.2)]
    for n, (i, at) in enumerate(lit):
        x = 48 + i * 176
        last = " z" if n == len(lit) - 1 else ""
        parts.append(f'<g class="k{last}" style="animation-delay:{at}s"><rect x="{x}" y="166" width="160" height="56" rx="16" fill="{c["fill"]}"/>'
                     f'<text x="{x + 80}" y="202" font-size="22" font-weight="700" text-anchor="middle" fill="#fff">{keys[i]}</text></g>')
    for i, ((who, text, color), at) in enumerate(zip(rows, (.6, 2.2, 5.0, 6.6, 9.4))):
        y = 252 + i * 63
        parts.append(f'<g class="r" style="animation-delay:{at}s"><rect x="48" y="{y}" width="864" height="50" rx="15" fill="{c["bg"]}" filter="url(#up)"/>'
                     f'<text x="70" y="{y + 33}" font-size="21" font-weight="700" fill="{c["soft"]}">{who}</text>'
                     f'<text x="196" y="{y + 33}" font-size="23" font-weight="600" fill="{color}">{escape(text)}</text></g>')
    return "\n".join(parts) + "\n</svg>\n"


def main() -> None:
    runs = {name: slim(record(args)) for name, args in SCENARIOS.items()}
    page = DOCS / "index.html"
    data = json.dumps(runs, ensure_ascii=False, indent=1).replace("<", "\\u003c")
    html, n = re.subn(r'(<script type="application/json" id="runs">).*?(</script>)',
                      lambda m: f"{m.group(1)}\n{data}\n{m.group(2)}", page.read_text(encoding="utf-8"), flags=re.S)
    if n != 1:
        raise SystemExit("docs/index.html has no recordings block")
    page.write_text(html, encoding="utf-8")
    for theme in ("light", "dark"):
        (DOCS / "assets" / f"header-{theme}.svg").write_text(header_svg(runs["recover"], theme == "dark"), encoding="utf-8")
    print("updated docs/index.html and docs/assets/header-*.svg")


if __name__ == "__main__":
    main()
