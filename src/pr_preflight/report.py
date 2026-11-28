"""Terminal and JSON output."""

from __future__ import annotations

import json
import os
import sys
import textwrap

from .checks import FAIL, MANUAL, PASS, WARN, Result
from .rules import Rule

SYMBOLS = {PASS: "✔", FAIL: "✖", WARN: "⚠", MANUAL: "?"}
COLORS = {PASS: "32", FAIL: "31", WARN: "33", MANUAL: "36"}


def _color(enabled: bool):
    def paint(text: str, code: str) -> str:
        return f"\033[{code}m{text}\033[0m" if enabled else text

    return paint


def use_color(stream=sys.stdout) -> bool:
    return stream.isatty() and "NO_COLOR" not in os.environ


def _quote(rule: Rule, width: int = 96) -> str:
    quote = rule.quote if len(rule.quote) <= 140 else rule.quote[:137] + "…"
    lines = textwrap.wrap(f'{rule.file}:{rule.line} "{quote}"', width - 6)
    return "\n".join(
        "      " + ("└ " if i == 0 else "  ") + line for i, line in enumerate(lines)
    )


def render_rules(repo: str, rules: list[Rule], color: bool = False) -> str:
    paint = _color(color)
    if not rules:
        return f"{repo}: no contribution rules found.\n"
    out = [f"{paint(repo, '1')}: {len(rules)} contribution rules\n"]
    for rule in rules:
        level = paint(f"{rule.level:11}", "31" if rule.level == "required" else "33")
        params = ", ".join(f"{k}={v}" for k, v in rule.params.items())
        out.append(f"  {level} {rule.title}" + (f" ({params})" if params else ""))
        out.append(paint(_quote(rule), "2"))
    return "\n".join(out) + "\n"


def render_results(header: str, results: list[Result], color: bool = False) -> str:
    paint = _color(color)
    order = {FAIL: 0, WARN: 1, MANUAL: 2, PASS: 3}
    results = sorted(
        results, key=lambda r: (order[r.status], r.rule.level != "required")
    )
    out = [paint(header, "1"), ""]
    for res in results:
        symbol = paint(SYMBOLS[res.status], COLORS[res.status])
        out.append(f"  {symbol} {res.rule.title} [{res.rule.level}]")
        out.append(f"      {res.detail}")
        if res.status != PASS:
            out.append(paint(_quote(res.rule), "2"))
    blocking = sum(r.blocking for r in results)
    counts = {s: sum(r.status == s for r in results) for s in SYMBOLS}
    out += [
        "",
        f"{blocking} blocking · {counts[FAIL] - blocking + counts[WARN]} warnings · "
        f"{counts[MANUAL]} to confirm yourself · {counts[PASS]} passed",
    ]
    if not results:
        out.append("No contribution rules found for this repository.")
    return "\n".join(out) + "\n"


def to_json(repo: str, items: list[Rule] | list[Result], **extra) -> str:
    return json.dumps(
        {"repo": repo, **extra, "rules": [item.to_dict() for item in items]}, indent=2
    )
