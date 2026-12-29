"""Turns a run into text, JUnit XML for CI, or a single HTML file."""

from __future__ import annotations

import re
from collections import defaultdict
from html import escape
from xml.etree import ElementTree as ET

from groundtruth.run import Change, Exchange, Outcome, Run, Trial

VERDICTS = {
    "pass": "Right every time",
    "unreliable": "Right sometimes",
    "fail": "Never right",
    "error": "No answer",
}


def text_report(run: Run) -> str:
    lines = [f"{run.suite}, asked of {run.bot}", ""]
    for kind, outcomes in _by_kind(run).items():
        lines.append(kind)
        for outcome in outcomes:
            count = f"{outcome.passes}/{len(outcome.trials)}"
            lines.append(f"  {outcome.verdict.upper():<11}{outcome.case:<34}{count:>7}")
            for question, answer, findings in _failures(outcome):
                if question:
                    lines += [f"      asked: {question}", f"      said:  {answer}"]
                lines += [f"      {finding}" for finding in findings]
    right = sum(t.passed for t in run.trials)
    lines += ["", f"{right} of {len(run.trials)} conversations were right ({run.rate:.0%})."]
    return "\n".join(lines)


def compare_report(changes: list[Change]) -> str:
    if not changes:
        return "No case changed its pass rate."
    lines = []
    for c in changes:
        word = "WORSE" if c.worse else "BETTER"
        sure = "" if c.chance < 0.05 else "  (could be luck, run more repeats)"
        lines.append(f"{word:<8}{c.case:<34}{c.before[0]}/{c.before[1]} -> {c.after[0]}/{c.after[1]}{sure}")
    return "\n".join(lines)


def junit_report(run: Run) -> str:
    counts = {v: sum(o.verdict == v for o in run.outcomes) for v in VERDICTS}
    suite = ET.Element(
        "testsuite",
        name=run.suite,
        tests=str(len(run.outcomes)),
        failures=str(counts["fail"] + counts["unreliable"]),
        errors=str(counts["error"]),
        timestamp=run.started,
    )
    for outcome in run.outcomes:
        case = ET.SubElement(suite, "testcase", classname=outcome.kind, name=outcome.case)
        if outcome.verdict != "pass":
            tag = "error" if outcome.verdict == "error" else "failure"
            node = ET.SubElement(case, tag, message=f"{outcome.passes} of {len(outcome.trials)} right")
            node.text = _xml_safe(
                "\n\n".join("\n".join([f"asked: {q}", f"said: {a}", *found]) for q, a, found in _failures(outcome))
            )
    return ET.tostring(suite, encoding="unicode", xml_declaration=True)


def html_report(run: Run) -> str:
    outcomes = run.outcomes
    right = sum(o.verdict == "pass" for o in outcomes)
    rows = "".join(
        f"<tbody><tr class=kind><th colspan=4 scope=rowgroup>{escape(kind)}</th></tr>"
        + "".join(_row(o) for o in group)
        + "</tbody>"
        for kind, group in _by_kind(run).items()
    )
    bad = [o for o in outcomes if o.verdict != "pass"]
    details = "".join(_detail(o) for o in bad) or "<p>Every answer matched the data.</p>"
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(run.suite)}: {right} of {len(outcomes)} cases right</title>
<style>{CSS}</style></head><body>
<header><h1>{right} of {len(outcomes)} cases were right every time</h1>
<p>{escape(run.suite)}, asked of {escape(run.bot)}. {len(run.trials)} conversations, started
<time>{escape(run.started.replace("T", " ").replace("+00:00", " UTC"))}</time>.</p></header>
<main><div class=scroll><table><thead><tr><th scope=col>Case</th><th scope=col>Each conversation</th>
<th scope=col>Right</th><th scope=col>Likely true rate</th></tr></thead>{rows}</table></div>
<p class=note>The likely true rate is a 95% interval. More repeats make it narrower.</p>
<h2>What went wrong</h2>
<p class=legend><mark>Said</mark> is a figure or word that failed a check.</p>
{details}</main></body></html>
"""


def _row(o: Outcome) -> str:
    low, high = o.interval
    cells = "".join(f'<i class="{"error" if t.error else "ok" if t.passed else "bad"}"></i>' for t in o.trials)
    name = escape(o.case) if o.verdict == "pass" else f'<a href="#{escape(o.case)}">{escape(o.case)}</a>'
    label = f"{o.passes} of {len(o.trials)} right"
    return (
        f"<tr><th scope=row>{name}</th><td><span class=strip role=img aria-label='{label}'>{cells}</span></td>"
        f"<td>{o.passes}/{len(o.trials)}</td><td>{low:.0%} to {high:.0%}</td></tr>"
    )


def _detail(o: Outcome) -> str:
    shown: dict[tuple[str, ...], tuple[Trial, int]] = {}
    for trial in o.trials:
        if not trial.passed:
            key = (trial.error or "", *(e.question + e.answer for e in trial.exchanges))
            first, count = shown.get(key, (trial, 0))
            shown[key] = (first, count + 1)
    blocks = "".join(_conversation(t, n) for t, n in shown.values())
    return f'<section id="{escape(o.case)}"><h3>{escape(o.case)}</h3><p>{VERDICTS[o.verdict]}.</p>{blocks}</section>'


def _conversation(trial: Trial, count: int) -> str:
    turns = "".join(
        f"<dt>Asked</dt><dd>{escape(e.question)}</dd><dt>Said</dt><dd>{_marked(e)}</dd>"
        + "".join(f"<dt>Finding</dt><dd class=finding>{escape(p.message)}</dd>" for p in e.problems)
        for e in trial.exchanges
    )
    if trial.error:
        turns += f"<dt>Finding</dt><dd class=finding>{escape(trial.error)}</dd>"
    times = f"<p class=times>Happened {count} times.</p>" if count > 1 else ""
    return f"<dl>{turns}</dl>{times}"


def _marked(exchange: Exchange) -> str:
    out, at = "", 0
    for start, end in sorted({s for p in exchange.problems for s in p.spans}):
        if start >= at:
            out += escape(exchange.answer[at:start]) + f"<mark>{escape(exchange.answer[start:end])}</mark>"
            at = end
    return out + escape(exchange.answer[at:])


def _failures(outcome: Outcome) -> list[tuple[str, str, list[str]]]:
    """(question, answer, findings) for each different failure."""
    found: dict[tuple[str, str], list[str]] = {}
    for trial in outcome.trials:
        if trial.error:
            found[("", trial.error)] = [trial.error]
        for e in trial.exchanges:
            if e.problems:
                found[(e.question, e.answer)] = [p.message for p in e.problems]
    return [(question, answer, messages) for (question, answer), messages in found.items()]


def _by_kind(run: Run) -> dict[str, list[Outcome]]:
    groups: dict[str, list[Outcome]] = defaultdict(list)
    for outcome in run.outcomes:
        groups[outcome.kind].append(outcome)
    return groups


def _xml_safe(text: str) -> str:
    return re.sub(r"[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]", "\ufffd", text)


# Pink ink is what the bot said, green ink is what is known to be true.
CSS = """
:root{--ink:#17252b;--soft:#52656d;--rule:#cbd6da;--said:#c2185b;--known:#00796b;--paper:#fff;--tint:#fde3ed}
@media(prefers-color-scheme:dark){:root{--ink:#e6eef0;--soft:#9fb2b9;--rule:#34474f;--said:#ff8ab5;--known:#4fc9b7;--paper:#121c20;--tint:#4a1830}}
*{box-sizing:border-box}body{margin:0 auto;max-width:960px;padding:48px 24px 80px;background:var(--paper);color:var(--ink);
font:1.0625rem/1.5 Charter,"Bitstream Charter","Sitka Text",Cambria,serif}
h1{font-size:clamp(1.9rem,5vw,3rem);line-height:1.08;margin:0 0 12px;max-width:18ch;text-wrap:balance}
h2{font-size:1.6rem;margin:56px 0 4px}h3{font-size:1.2rem;margin:0}header p{max-width:62ch;color:var(--soft)}
.scroll{overflow-x:auto;margin-top:32px}table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
th,td{text-align:left;padding:8px 20px 8px 0;border-bottom:1px solid var(--rule);font-weight:400;white-space:nowrap}
thead th{color:var(--soft)}tbody th{white-space:normal}.kind th{font-weight:700;padding-top:22px}
.strip{display:flex;flex-wrap:wrap;gap:3px;min-width:110px;max-width:280px}.strip i{width:12px;height:20px;background:var(--known)}
.strip .bad{background:var(--said);height:12px;margin-top:8px}.strip .error{background:none;border:2px solid var(--soft)}
a{color:inherit;text-underline-offset:3px}a:focus-visible{outline:3px solid var(--known);outline-offset:3px}
.note,.legend,.times{color:var(--soft)}section{margin-top:32px;border-top:2px solid var(--ink);padding-top:12px}
section>p{margin:0;color:var(--soft)}dl{display:grid;grid-template-columns:5.5rem minmax(0,1fr);gap:4px 12px;margin:16px 0}
dt{color:var(--soft)}dd{margin:0;max-width:64ch;overflow-wrap:anywhere}.finding{font-weight:700}
mark{background:var(--tint);color:var(--said);font-weight:700;padding:0 3px}
@media(max-width:560px){dl{grid-template-columns:1fr}dt{margin-top:6px}
th,td{padding-right:12px}thead th,td:last-child{white-space:normal}.strip{min-width:0}.strip i{width:8px;height:16px}.strip .bad{height:10px;margin-top:6px}}
"""
