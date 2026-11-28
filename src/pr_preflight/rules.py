"""Extract contribution rules from policy documents with cited evidence."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

from .sources import Document

RULE_IDS = (
    "ai_banned",
    "ai_disclosure",
    "ai_accountability",
    "agent_restrictions",
    "issue_first",
    "issue_approval",
    "cla",
    "dco",
    "commit_format",
    "pr_title_format",
    "tests_required",
    "changelog_entry",
    "docs_update",
    "pr_template",
    "run_checks",
    "focused_pr",
    "target_branch",
    "commit_hygiene",
)

TITLES = {
    "ai_banned": "AI-generated contributions are not accepted",
    "ai_disclosure": "Disclose AI tool use",
    "ai_accountability": "Understand and review any AI-assisted change yourself",
    "agent_restrictions": "AI agents may not act on their own",
    "issue_first": "Open or link an issue first",
    "issue_approval": "The linked issue must be approved first",
    "cla": "Sign the Contributor License Agreement",
    "dco": "Sign off commits (DCO)",
    "commit_format": "Follow the commit message format",
    "pr_title_format": "Follow the PR title format",
    "tests_required": "Include tests",
    "changelog_entry": "Add a changelog entry",
    "docs_update": "Update the documentation",
    "pr_template": "Fill in the PR template",
    "run_checks": "Run the project's checks locally",
    "focused_pr": "Keep the PR to one logical change",
    "target_branch": "Target the right branch",
    "commit_hygiene": "Keep commit history clean (squash/rebase)",
}

LEVELS = ("recommended", "required")


@dataclass
class Rule:
    id: str
    level: str
    file: str
    line: int
    quote: str
    params: dict = field(default_factory=dict)
    source: str = "pattern"

    @property
    def title(self) -> str:
        return TITLES[self.id]

    def to_dict(self) -> dict:
        data = asdict(self)
        data["title"] = self.title
        return data


@dataclass
class Block:
    file: str
    line: int
    text: str
    kind: str


_FENCE = re.compile(r"^\s*(```|~~~)")
_LIST_ITEM = re.compile(r"^\s*([-*+]|\d+[.)]|\[[ xX]\])\s+")
_HEADING = re.compile(r"^\s*(#{1,6}\s|[=\-~^]{3,}\s*$)")
_RST_DIRECTIVE = re.compile(r"^\s*\.\.\s")


def blocks(doc: Document) -> list[Block]:
    """Split a document into paragraphs, list items and headings."""
    out: list[Block] = []
    buf: list[str] = []
    start = 0
    in_fence = False

    def flush() -> None:
        if buf:
            text = " ".join(s.strip() for s in buf)
            text = re.sub(r"\s+", " ", text).strip()
            if text:
                out.append(Block(doc.path, start, text, doc.kind))
            buf.clear()

    for number, raw in enumerate(doc.text.splitlines(), 1):
        if _FENCE.match(raw):
            flush()
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        if not raw.strip() or _RST_DIRECTIVE.match(raw):
            flush()
            continue
        if _HEADING.match(raw) or _LIST_ITEM.match(raw):
            flush()
            if re.fullmatch(r"\s*[=\-~^]{3,}\s*", raw):
                continue
        if not buf:
            start = number
        buf.append(raw)
    flush()
    return out


def sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z`*\[(<])", text)
    return [p.strip() for p in parts if p.strip()]


AI = (
    r"(?:\bai\b|\bllms?\b|large language model|generative|gen-?ai|chatgpt|"
    r"copilot|claude|gemini|cursor|codex|machine[- ]generated|"
    r"ai[- ](?:assisted|generated|tools?|agents?)|coding (?:agents?|assistants?))"
)
PR = r"(?:pull requests?|\bprs?\b|patch(?:es)?|merge requests?)"
STRONG = re.compile(
    r"\b(must|required?|requires|mandatory|need(?:s)? to|have to|has to|"
    r"shall|only (?:accept|merge|review)|will (?:be|get) (?:closed|rejected|"
    r"ignored|banned)|(?:is|are) not (?:accepted|allowed|permitted)|"
    r"not allowed|prohibited|forbidden|do not|don't|never|cannot|can't|"
    r"may not|without (?:exception)|at minimum)\b",
    re.IGNORECASE,
)


def _rx(*patterns: str) -> list[re.Pattern]:
    return [re.compile(p, re.IGNORECASE) for p in patterns]


PATTERNS: dict[str, list[re.Pattern]] = {
    "ai_banned": _rx(
        rf"(?:do not|don't|not|no longer|won't|will not|never)\s+(?:\w+\s+)?"
        rf"(?:accept|allow|permit|merge|review)\w*\b.{{0,40}}{AI}[- ]"
        rf"(?:generated|written|authored|assisted)\s+(?:code|contributions?|"
        rf"changes|{PR})",
        rf"{AI}[- ](?:generated|written|authored)\s+(?:code|contributions?|"
        rf"changes|{PR})\b.{{0,40}}\b(?:(?:is|are)\s+(?:strictly\s+)?"
        rf"(?:not\s+(?:accepted|allowed|permitted|welcome)|prohibited|forbidden|"
        rf"banned)|will be (?:closed|rejected))",
        rf"\b(?:prohibit|ban|forbid)\w*\b\s+(?:the\s+)?(?:use of\s+)?{AI}"
        rf"[- ]?(?:generated|tools?)?\s+(?:for\s+)?(?:code|contributions?|{PR})",
        rf"\bno\s+{AI}[- ]generated\s+(?:code|contributions?|{PR})",
    ),
    "ai_disclosure": _rx(
        rf"disclos\w*.{{0,100}}{AI}",
        rf"{AI}.{{0,100}}\bdisclos",
        rf"\b(?:state|mention|note|indicate|declare|say|tell us|let us know|"
        rf"clearly mark|mark)\w*\b.{{0,60}}\b(?:whether|if|that|which|how)\b"
        rf".{{0,50}}{AI}",
        r"\bassisted-by:",
        r"\bdisclos\w*\b.{0,60}\bagent",
        rf"\bdisclaimer\b.{{0,60}}(?:{AI}|agent)",
        r"\bco-authored-by:.{0,60}\b(?:claude|copilot|ai)\b",
        rf"\[[ xX]?\]\s*.{{0,40}}{AI}.{{0,40}}(?:used|assist|generat|help)",
    ),
    "ai_accountability": _rx(
        r"\b(?:you are|you're|humans?\b.{0,40}\bis|contributors? (?:are|is)|"
        r"authors? (?:are|is))\s+(?:always\s+)?(?:100%\s+|fully\s+|solely\s+)?"
        r"responsible\b",
        r"\b(?:fully\s+)?understand\w*\b.{0,30}\b(?:every|all|each)\s+"
        r"(?:\w+\s+)?(?:change|line|code)",
        r"\b(?:reviewed|reviewing)\s+and\s+understood\b",
        r"\bcode you (?:fully\s+)?understand\b",
        rf"{AI}.{{0,160}}\b(?:understand|review(?:ed)?|explain|responsib|"
        rf"accountab|verif)\w*",
        rf"\b(?:understand|review(?:ed)?|explain|responsib|accountab|verif)\w*"
        rf".{{0,120}}{AI}",
    ),
    "agent_restrictions": _rx(
        rf"(?:agents?|assistants?|{AI}|bots?)\b.{{0,80}}\b(?:must not|never|do not|"
        rf"don't|should not|shouldn't|may not|are not (?:allowed|permitted) to|"
        rf"cannot)\b.{{0,80}}\b(?:open|create|submit|file|post|push|write|"
        rf"generate|comment|reply|respond)\w*",
        r"\b(?:never|do not|don't|must not)\b.{0,40}\b(?:act autonomously|"
        r"perform\b.{0,30}\b(?:issue|pull[- ]request)|open, edit|comment on)",
        r"\bautomated\s+(?:pull requests?|prs?|issues?|comments?)\b.{0,30}\b"
        r"(?:must not|are not|is not|not allowed|will be closed)",
        rf"{AI}[- ]generated\s+(?:pr\s+)?descriptions?\b",
        r"\bin your own words\b.{0,20}\bno ai\b",
        rf"\b(?:never|do not|don't|must not|should not)\s+(?:\w+\s+){{0,3}}"
        rf"(?:open|create|submit|push|post|write|generate)\w*\s+(?:\w+\s+){{0,3}}"
        rf"(?:{PR}|commit messages?|comments?|descriptions?)",
    ),
    "issue_first": _rx(
        r"\b(?:open|file|create|submit|raise|start)\w*\s+(?:an?|the)\s+"
        r"(?:\w+\s+)?(?:issue|discussion|ticket|proposal)\b.{0,40}\b(?:first|"
        r"before|prior)",
        r"\bbefore\b.{0,80}\b(?:open|file|creat|discuss|search)\w*\b.{0,40}"
        r"\b(?:issue|discussion|ticket)",
        rf"\b(?:{PR})\b.{{0,60}}\b(?:without|not (?:linked|associated|tied) to|"
        rf"lacking)\s+an?\s+(?:\w+\s+)?(?:issue|ticket)",
        r"\b(?:link|reference|associate|mention|tie)\w*\b.{0,40}\b(?:to\s+)?"
        r"(?:an?|the|related|relevant|existing|corresponding)\s+(?:\w+\s+)?"
        r"(?:issue|ticket)",
        r"\b(?:fixes|closes|resolves|fix|close|resolve)[: ]+#(?:\d+|<|x+|n+|\w*\s*\(?issue)",
        r"\bdiscuss\w*\b.{0,60}\b(?:first|before)\b.{0,60}\b(?:pull request|pr|"
        r"implement|work|cod)",
    ),
    "issue_approval": _rx(
        r"\bissues?\b.{0,100}\b(?:label(?:l)?ed|tagged|marked)\b.{0,40}"
        r"[`'\"]?\w",
        r"\b(?:accepted|approved|triaged|confirmed)\b.{0,30}\b(?:issue|label|"
        r"by a maintainer|by maintainers|by the team)",
        r"\b(?:wait|until|unless|once)\b.{0,80}\b(?:maintainer|team|core "
        r"developer|reviewer)s?\b.{0,80}\b(?:approv|accept|agree|confirm|"
        r"green[- ]light|go[- ]ahead|assign)",
        r"\b(?:get|obtain|have)\b.{0,40}\b(?:approval|buy-in|agreement|go-ahead)\b"
        r".{0,60}\b(?:before|first|prior)",
        r"\bassigned to you\b",
        r"\b(?:issue|ticket)s?\b.{0,40}\bmust be\b.{0,40}\b(?:assigned|accepted|"
        r"approved|triaged)",
    ),
    "cla": _rx(
        r"\bCLAs?\b",
        r"contributor licen[cs]e agreement",
    ),
    "dco": _rx(
        r"signed-off-by",
        r"\bDCO\b",
        r"developer'?s? certificate of origin",
        r"git commit\b[^`\n]{0,20}\s(?:-s|--signoff)\b",
        r"\bsign[- ]?off\b.{0,40}\bcommits?\b",
        r"\bcommits?\b.{0,40}\bsign(?:ed)?[- ]?off\b",
    ),
    "commit_format": _rx(
        r"conventional[- ]commits?",
        r"\bcommit messages?\b.{0,60}\b(?:must|should|need|has to|have to|"
        r"follow|format|start|prefix|begin|convention|guidelines?|style|"
        r"imperative)\b",
        r"\b(?:format|style|guidelines?|conventions?) (?:for|of) (?:the |your )?"
        r"commit messages?",
        r"\b(?:add|never|do not|don't)\b.{0,40}\btrailers?\b.{0,20}\bcommit",
        r"\bsubject line\b.{0,80}\b(?:characters|imperative|prefix|"
        r"capitaliz)",
    ),
    "pr_title_format": _rx(
        rf"\b(?:{PR})\s+titles?\b.{{0,80}}\b(?:must|should|need|follow|format|"
        rf"start|prefix|begin|convention|use|be|semantic|conventional)",
        rf"\btitles?\b.{{0,40}}\b(?:of|for) (?:the |your )?(?:{PR})\b.{{0,60}}"
        rf"\b(?:must|should|follow|format|start|prefix|begin)",
        r"\btitle\b.{0,30}\b(?:must|should)\b.{0,30}\b(?:start|begin|follow|"
        r"use|be prefixed|include)\b",
    ),
    "tests_required": _rx(
        r"\b(?:add|include|write|provide|accompan|create)\w*\b"
        r"(?:\s+[\w-]+){0,4}\s+(?:unit\s+|regression\s+|new\s+)?tests?\b",
        r"\btests?\b.{0,40}\b(?:are|is)\s+(?:required|mandatory|expected|"
        r"needed)",
        r"\b(?:must|should|need to)\b.{0,30}\b(?:be\s+)?(?:covered|accompanied)"
        r"\s+by\s+(?:\w+\s+)?tests?",
        r"\[[ xX]?\]\s*.{0,40}\btests?\b",
        r"\btest coverage\b",
        r"\btests? that cover\b",
        r"\b(?:require|need)s?\s+tests\b",
        r"\bcode is \[?tested\b",
        r"\b(?:without|no)\s+tests?\b.{0,40}\b(?:will|won't|not|be)",
    ),
    "changelog_entry": _rx(
        r"\bchange[- ]?log\b.{0,60}\b(?:entry|entries|add|update|include|"
        r"write|must|should|need|section|fragment|file)",
        r"\b(?:add|update|include|write|edit)\w*\b.{0,40}\bchange[- ]?log",
        r"\bnews[- ]?(?:fragments?|entr(?:y|ies)|files?)\b",
        r"\brelease[- ]notes?\b.{0,60}\b(?:add|entry|update|include|write|"
        r"must|should|section|label)",
        r"\b(?:add|update|include|write|propose|have)\w*\b.{0,40}\b"
        r"\[?release[- ]notes?",
        r"\bchangesets?\b",
        r"\btowncrier\b",
        r"\bwhats?_?new\b",
        r"\bCHANGES(?:\.md|\.rst|/)",
        r"\bblurb\b",
    ),
    "docs_update": _rx(
        r"\b(?:update|add|include|write|provide|adjust|document)\w*\b"
        r"(?:\s+[\w-]+){0,4}\s+(?:documentation|docs|docstrings?)\b",
        r"\b(?:documentation|docs)\b.{0,40}\b(?:updated|is required|must|"
        r"should be (?:updated|added))",
        r"\[[ xX]?\]\s*.{0,40}\b(?:documentation|docs)\b",
    ),
    "pr_template": _rx(
        r"\b(?:fill|complete|use|follow|keep|don't (?:remove|delete)|do not "
        r"(?:remove|delete))\w*\b.{0,40}\b(?:pull request|pr)?\s*(?:template|"
        r"checklist)",
        r"\b(?:template|checklist)\b.{0,40}\b(?:must|should|required|"
        r"filled|completed)",
    ),
    "run_checks": _rx(
        r"\bpre-commit\b",
        r"\bprek\b",
        r"\bensure\b.{0,60}\bpass(?:es)?\b",
        r"\brun\s+`[^`]*(?:format|lint|check|test|fmt|style|clippy)[^`]*`",
        r"\bmake\s+(?:check|test|tests|lint|format|fmt|style|quality|"
        r"fixup|all)\b",
        r"\b(?:run|execute)\w*\b(?:\s+[\w`'.:/-]+){0,5}\s+(?:the\s+)?(?:\w+\s+)?"
        r"(?:tests?|test suite|linters?|lint|formatters?|checks?|type[- ]?checks?)\b",
        r"\b(?:tests?|linters?|lint|checks?|ci)\b.{0,40}\b(?:must|should|need "
        r"to)\b.{0,20}\bpass",
        r"\b(?:before|prior to)\s+(?:committing|submitting|pushing|opening|"
        r"sending)\b.{0,80}\b(?:run|format|lint|test|check)",
        r"\b(?:npm|yarn|pnpm|bun)\s+(?:run\s+)?(?:test|lint|format|check|fmt)\b",
        r"\b(?:cargo|uv run|tox|nox|ruff|black|prettier|eslint|gofmt|clang-format|"
        r"cargo fmt|cargo clippy)\b.{0,40}\b(?:before|must|should|run)",
    ),
    "focused_pr": _rx(
        rf"\b(?:one|single|a single)\s+(?:logical\s+|atomic\s+)?(?:change|"
        rf"feature|fix|bug|issue|thing|concern|topic|purpose)s?\s+(?:per|in "
        rf"(?:a|each|one))\s+(?:{PR}|commit)",
        r"\bunrelated\s+(?:changes|fixes|modifications|commits|refactor|files)",
        rf"\b(?:small|focused|atomic|minimal)\b.{{0,30}}\b(?:{PR}|changes?)\b",
        rf"\b(?:keep|make)\b.{{0,20}}\b(?:{PR}|changes?)\b.{{0,20}}\b(?:small|"
        rf"focused|atomic|minimal|scoped)",
        rf"\bsplit\w*\b.{{0,40}}\b(?:separate|multiple|smaller)\s+(?:{PR})",
        rf"\b(?:separate|multiple|smaller)\s+(?:{PR})\b",
    ),
    "target_branch": _rx(
        r"\b(?:target|against|base|onto|into|to)\s+(?:the\s+)?[`'\"]?"
        r"(?P<branch>develop|dev|next|canary|staging|unstable|v\d[\w.]*|"
        r"\d+\.\d+[\w.-]*|release[\w./-]*)[`'\"]?\s+branch",
        r"\b(?:base|target)\s+branch\b.{0,40}[`'\"](?P<branch>[\w./-]+)[`'\"]",
    ),
    "commit_hygiene": _rx(
        r"\bsquash\w*\s+(?:your\s+|the\s+|all\s+|them\s+|into\s+|"
        r"(?:\w+\s+)?commits?\b)",
        r"\b(?:avoid|no|don't|do not|without)\b.{0,20}\bmerge commits?\b",
        r"\brebase\w*\b.{0,60}\b(?:on(?:to)?|against|main|master|upstream|"
        r"before|instead)",
        r"\binteractive rebase\b",
        r"\bforce[- ]push",
        r"\bclean (?:commit )?history\b",
    ),
}

# A match must also mention one of these near it to count; keeps generic
# phrases ("review", "test") from firing on unrelated text.
CONTEXT: dict[str, re.Pattern] = {
    "target_branch": re.compile(rf"{PR}|\btarget|\bbase\b", re.I),
    "pr_template": re.compile(rf"{PR}|pull request", re.I),
    "ai_accountability": re.compile(
        r"\b(?:you|contributors?|authors?|submitters?|humans?|person|yourself|"
        r"must|responsib|accountab)\b",
        re.I,
    ),
    "issue_approval": re.compile(
        r"\b(?:issue|ticket|proposal|discussion)s?\b|\bassigned\b", re.I
    ),
}

# Phrases that indicate a sentence is not a rule for contributors.
# Per-rule phrases that mean the match is not a contributor rule.
NEGATIVE: dict[str, re.Pattern] = {
    "changelog_entry": re.compile(
        r"\bautomat\w*|\bgenerated from\b|\b(?:don't|do not|never) edit\b"
        r"|\bsquash[- ]merged\b|\blabel\b",
        re.I,
    ),
    "run_checks": re.compile(
        r"\b(?:do not|don't|never) run\b|\btargeted tests\b",
        re.I,
    ),
    "issue_approval": re.compile(r"good first issue|starting point", re.I),
    "target_branch": re.compile(r"\bbackport", re.I),
}

SKIP = re.compile(
    r"\b(?:maintainers? (?:will|can|may|should)|reviewers? (?:will|can|may|"
    r"should))\b",
    re.I,
)

BRANCH_PARAM = re.compile(r"(?P<branch>[\w./-]+)")
LABEL_PARAM = re.compile(
    r"\blabel(?:l)?ed\b\s+(?:as\s+|with\s+(?:the\s+)?)?[`'\"]([^`'\"]{2,40})[`'\"]"
    r"|[`'\"]([^`'\"]{2,40})[`'\"]\s+label",
    re.I,
)
CONVENTIONAL = re.compile(r"conventional[- ]commits?", re.I)


def _level(sentence: str) -> str:
    return "required" if STRONG.search(sentence) else "recommended"


def _params(rule_id: str, sentence: str, match: re.Match) -> dict:
    if rule_id == "target_branch" and "branch" in match.groupdict():
        return {"branch": match.group("branch")}
    if rule_id == "issue_approval":
        found = LABEL_PARAM.search(sentence)
        if found:
            return {"label": found.group(1) or found.group(2)}
    if rule_id in ("commit_format", "pr_title_format") and CONVENTIONAL.search(
        sentence
    ):
        return {"style": "conventional commits"}
    return {}


def _ai_banned_ok(sentence: str) -> bool:
    lowered = sentence.lower()
    # "we don't accept PRs that are just unreviewed AI output" restricts
    # low-effort use rather than banning AI outright.
    return not re.search(
        r"\b(?:unreviewed|low[- ]effort|low[- ]quality|without (?:review|"
        r"understanding|disclos)|you (?:do not|don't) understand|purely|"
        r"entirely|fully|wholly)\b",
        lowered,
    )


def extract(docs: list[Document]) -> list[Rule]:
    """Return one rule per id, keeping the strongest, earliest evidence."""
    best: dict[str, Rule] = {}
    for doc in docs:
        if doc.kind == "pr_template" and "pr_template" not in best:
            visible = re.sub(r"<!--.*?-->", "", doc.text, flags=re.S)
            first = next(
                (b for b in blocks(Document(doc.path, visible)) if len(b.text) > 3),
                None,
            )
            if first:
                best["pr_template"] = Rule(
                    "pr_template",
                    "recommended",
                    doc.path,
                    first.line,
                    first.text[:200],
                    source="template",
                )
        for block in blocks(doc):
            for sentence in sentences(block.text):
                if SKIP.search(sentence):
                    continue
                for rule_id, patterns in PATTERNS.items():
                    match = next(
                        (m for p in patterns if (m := p.search(sentence))), None
                    )
                    if not match:
                        continue
                    ctx = CONTEXT.get(rule_id)
                    if ctx and not ctx.search(sentence):
                        continue
                    neg = NEGATIVE.get(rule_id)
                    if neg and neg.search(sentence):
                        continue
                    if rule_id == "ai_banned" and not _ai_banned_ok(sentence):
                        continue
                    level = _level(sentence)
                    current = best.get(rule_id)
                    if current and LEVELS.index(current.level) >= LEVELS.index(level):
                        if not current.params:
                            current.params = _params(rule_id, sentence, match)
                        continue
                    best[rule_id] = Rule(
                        rule_id,
                        level,
                        doc.path,
                        block.line,
                        sentence[:300],
                        _params(rule_id, sentence, match),
                    )
    return [best[i] for i in RULE_IDS if i in best]
