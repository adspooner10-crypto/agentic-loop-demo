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
    """The README header: the landing page in miniature. It plays once, then holds its last frame."""
    c = dict(bg="#2A2826", hi="#3B3835", lo="#151413", ink="#F4F1EC", soft="#BDB6AD", blue="#8DB0FF", fill="#2F66E0", err="#FFA878") if dark else \
        dict(bg="#EEEAE4", hi="#FFFFFF", lo="#C9C3BA", ink="#1B1917", soft="#5C554D", blue="#1F55CC", fill="#1F55CC", err="#9A3A0C")
    says = [e for e in run if e["k"] == "say"]
    error = next(e for e in run if e["k"] == "tool" and e["err"])
    column = re.search(r"no such column: \w+", error["out"]).group(0)
    share = re.search(r"which is ([\d.]+%) of the (\$[\d,.]+\d)", says[-1]["text"])
    query = "Querying revenue by customer."
    assert query in says[2]["text"]
    fix = says[3]["text"].split(". ")[0] + "."
    answer = f"The top 3 made {share.group(1)} of {share.group(2)}"
    cost = lambda step: f"${sum(e['cost'] for e in says[:step]):.4f}"

    def text(x, y, size, weight, color, words, anchor="start"):
        return f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" fill="{color}" text-anchor="{anchor}">{escape(words)}</text>'

    def raised(x, y, w, h, r):
        return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{c["bg"]}" filter="url(#up)"/>'

    def pressed(x, y, w, h, r, name):
        box = f'x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}"'
        edge = lambda d, color: (f'<rect x="{x - 4 + d}" y="{y - 4 + d}" width="{w + 8}" height="{h + 8}" rx="{r + 4}" fill="none" '
                                 f'stroke="{color}" stroke-width="8" filter="url(#soft)"/>')
        return (f'<clipPath id="{name}"><rect {box}/></clipPath><rect {box} fill="{c["bg"]}"/>'
                f'<g clip-path="url(#{name})">{edge(3, c["lo"])}{edge(-3, c["hi"])}</g>')

    def at(seconds, body, cls="r"):
        return f'<g class="{cls}" style="animation-delay:{seconds}s">{body}</g>'

    font = "Inter,-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif"
    title = "Watch an agent catch its own mistake"
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 600" role="img" aria-labelledby="t d" font-family="{font}">',
        f'<title id="t">{title}</title>',
        f'<desc id="d">{escape(f"Claude: {query} Database error: {column}. Claude: {fix} {answer}.")}</desc>',
        f"""<style>
.r{{animation:in .5s cubic-bezier(.2,.7,.2,1) both}}
@keyframes in{{from{{opacity:0;transform:translateY(12px)}}}}
.k{{opacity:0;animation:lit 1.5s both}}
@keyframes lit{{0%,100%{{opacity:0}}20%,75%{{opacity:1}}}}
.z{{animation-name:stay}}
@keyframes stay{{0%{{opacity:0}}20%,100%{{opacity:1}}}}
.n{{animation:in .3s both}}.o{{animation:out .01s both}}
@keyframes out{{to{{opacity:0}}}}
@media (prefers-reduced-motion:reduce){{.r,.k,.n{{animation:none}}.z{{opacity:1}}.o{{animation:none;opacity:0}}}}
</style>""",
        '<defs><filter id="up" x="-20%" y="-60%" width="140%" height="220%" color-interpolation-filters="sRGB">'
        f'<feDropShadow dx="-5" dy="-5" stdDeviation="6" flood-color="{c["hi"]}" flood-opacity=".95"/>'
        f'<feDropShadow dx="6" dy="6" stdDeviation="7" flood-color="{c["lo"]}" flood-opacity=".95"/></filter>'
        '<filter id="soft" x="-10%" y="-10%" width="120%" height="120%"><feGaussianBlur stdDeviation="3.5"/></filter></defs>',
        f'<rect width="960" height="600" rx="28" fill="{c["bg"]}"/>',
        f'<text x="40" y="80" font-size="47" font-weight="800" textLength="850" lengthAdjust="spacingAndGlyphs" letter-spacing="-1.7" fill="{c["ink"]}">{title}</text>',
        pressed(40, 116, 604, 444, 26, "well"),
        raised(672, 116, 248, 444, 26),
    ]
    # The panel: five keys that light up, then the step and cost.
    keys = ["Guard", "Reason", "Decide", "Act", "Observe"]
    top = lambda i: 136 + i * 64
    for i, name in enumerate(keys):
        parts.append(raised(692, top(i), 208, 50, 14) + text(712, top(i) + 33, 22, 650, c["soft"], name))
    lit = [(1, .8), (3, 2.2), (4, 3.6), (1, 5.0), (3, 6.5), (4, 7.9), (2, 9.4)]
    for n, (i, when) in enumerate(lit):
        body = pressed(692, top(i), 208, 50, 14, f"k{n}") + text(712, top(i) + 33, 22, 700, c["blue"], keys[i])
        # A flat patch first, so the raised key's shadow doesn't show around the pressed one.
        patch = f'<rect x="688" y="{top(i) - 3}" width="217" height="58" rx="16" fill="{c["bg"]}" filter="url(#soft)"/>'
        parts.append(at(when, patch + body, "k z" if n == len(lit) - 1 else "k"))
    parts += [text(692, 492, 19, 400, c["soft"], "Step"), text(692, 528, 19, 400, c["soft"], "Cost")]
    counts = [(3, .8), (4, 5.0), (len(says), 9.4)]
    for n, (step, when) in enumerate(counts):
        body = text(900, 492, 22, 700, c["ink"], str(step), "end") + text(900, 528, 22, 700, c["ink"], cost(step), "end")
        body = at(when, body, "n")
        parts.append(at(counts[n + 1][1], body, "o") if n + 1 < len(counts) else body)
    # The stream.
    parts += [
        f'<path d="M206 138h394a20 20 0 0 1 20 20v44a6 6 0 0 1-6 6H206a20 20 0 0 1-20-20v-30a20 20 0 0 1 20-20z" fill="{c["fill"]}"/>',
        text(208, 167, 20, 500, "#fff", "Which 3 customers brought in the most"),
        text(208, 193, 20, 500, "#fff", "revenue in Q3 2026?"),
        at(1.0, text(66, 254, 23, 500, c["ink"], query)),
        at(2.4, raised(66, 278, 530, 96, 20) + text(88, 313, 21, 700, c["ink"], "Queries the data")
           + at(3.4, text(88, 349, 22, 650, c["err"], f"Error: {column}"))),
        at(5.2, text(66, 420, 23, 500, c["ink"], fix)),
        at(9.6, text(66, 476, 25, 750, c["ink"], f"The top 3 made {share.group(1)}") + text(66, 510, 25, 750, c["ink"], f"of {share.group(2)}")),
    ]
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
