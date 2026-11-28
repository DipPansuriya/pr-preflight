"""Optional LLM rule extraction through any OpenAI-compatible endpoint.

The model only labels numbered paragraphs taken from the documents. Quotes and
line numbers always come from the documents, so the model cannot invent them.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import urllib.request
from pathlib import Path

from .rules import LEVELS, PATTERNS, RULE_IDS, Block, Rule, _params, blocks
from .sources import Document

DEFAULT_URL = "http://localhost:11434/v1"
CHUNK_CHARS = 9000
MAX_BLOCK_CHARS = 600

# Broad, recall-oriented filter: paragraphs without any of these words are not
# sent to the model.
CANDIDATE = re.compile(
    r"contribut|pull request|\bprs?\b|patch|commit|issue|discuss|test|"
    r"change ?log|release note|news|docs?\b|documentation|\bai\b|llm|agent|"
    r"generat|copilot|claude|chatgpt|model|sign|\bcla\b|\bdco\b|licen[cs]e|"
    r"template|checklist|branch|squash|rebase|merge|lint|format|pre-commit|"
    r"\bcheck|\bmust\b|\bshould\b|\bplease\b|\bnever\b|\bdo not\b|\bdon't\b|"
    r"\brequire|disclos|responsib|understand|title|label|approv|assign",
    re.I,
)

CATALOG = """\
ai_banned: AI-assisted or AI-generated contributions are rejected entirely.
  NOT: low-quality AI content, disclosure rules, agent rules, "follow our AI
  policy", or a checklist box saying "I did not use AI".
ai_disclosure: contributors must state whether or how AI tools were used.
ai_accountability: the human contributor must review, understand and be
  able to explain the change, and is responsible for it.
agent_restrictions: AI agents must not act on their own: open or edit PRs or
  issues, write PR descriptions or commit messages, comment, push, or credit
  themselves.
issue_first: open or link an issue or discussion before sending a PR.
issue_approval: a maintainer must approve, label or assign the issue before
  a PR is sent.
cla: a Contributor License Agreement must be signed.
dco: commits need a Signed-off-by line (Developer Certificate of Origin).
commit_format: commit messages must follow a stated format or convention.
pr_title_format: PR titles must follow a stated format or prefix
  (e.g. "feat: ...", "[area] ..."). NOT general advice to describe the change.
tests_required: changes must include or update tests.
changelog_entry: add a changelog entry, release note or news fragment.
docs_update: update documentation when behavior changes.
pr_template: fill in or keep the PR template or its checklist.
run_checks: run linters, formatters or tests locally before submitting.
focused_pr: one logical change per PR; no unrelated changes.
target_branch: PRs must target a NAMED branch other than main/master
  (e.g. develop). NOT branch naming, NOT "create your branch from main".
commit_hygiene: squash or rebase your commits; avoid merge commits.
  NOT general advice about what to commit."""

SYSTEM = f"""You extract contribution rules from a software project's documents.
You get numbered paragraphs. Report every paragraph that states a rule for
external contributors submitting changes, or for AI agents acting for them.
Ignore pure coding-style or build instructions, and instructions only for
maintainers.

Rule ids:
{CATALOG}

level is "required" for must/need/required/do not/will be closed and plain
imperatives; "recommended" for should/please/encouraged/prefer.

Answer with only a JSON array, for example:
[{{"p": 3, "id": "dco", "level": "required"}}]
Use [] when no paragraph states a rule."""


def _config() -> tuple[str, str, str | None]:
    url = os.environ.get("PR_PREFLIGHT_LLM_URL", DEFAULT_URL).rstrip("/")
    model = os.environ.get("PR_PREFLIGHT_LLM_MODEL", "qwen3:14b")
    key = os.environ.get("PR_PREFLIGHT_LLM_API_KEY")
    return url, model, key


def _cache_dir() -> Path:
    base = os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache"
    path = Path(base) / "pr-preflight" / "llm"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _complete(prompt: str) -> str:
    url, model, key = _config()
    cache = _cache_dir() / (
        hashlib.sha256(f"{model}\0{SYSTEM}\0{prompt}".encode()).hexdigest() + ".txt"
    )
    if cache.exists():
        return cache.read_text()
    body = {
        "model": model,
        "temperature": 0,
        "max_tokens": 2048,
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": prompt + "\n/no_think"},
        ],
        "chat_template_kwargs": {"enable_thinking": False},
    }
    req = urllib.request.Request(
        f"{url}/chat/completions",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    if key:
        req.add_header("Authorization", f"Bearer {key}")
    with urllib.request.urlopen(req, timeout=600) as resp:
        text = json.load(resp)["choices"][0]["message"]["content"] or ""
    cache.write_text(text)
    return text


def _parse(text: str) -> list[dict]:
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    match = re.search(r"\[.*\]", text, re.S)
    if not match:
        return []
    try:
        items = json.loads(match.group(0))
    except json.JSONDecodeError:
        return []
    return [i for i in items if isinstance(i, dict)]


def candidates(docs: list[Document]) -> list[Block]:
    out = []
    for doc in docs:
        text = doc.text
        if doc.kind == "pr_template":
            text = re.sub(r"<!--|-->", "", text)
        for block in blocks(Document(doc.path, text)):
            if len(block.text) > 15 and CANDIDATE.search(block.text):
                block.text = block.text[:MAX_BLOCK_CHARS]
                out.append(block)
    return out


def _chunks(items: list[Block]) -> list[list[tuple[int, Block]]]:
    chunks, current, size = [], [], 0
    for number, block in enumerate(items, 1):
        if current and size + len(block.text) > CHUNK_CHARS:
            chunks.append(current)
            current, size = [], 0
        current.append((number, block))
        size += len(block.text) + 10
    if current:
        chunks.append(current)
    return chunks


def _block_params(rule_id: str, text: str) -> dict:
    for pattern in PATTERNS.get(rule_id, []):
        match = pattern.search(text)
        if match:
            return _params(rule_id, text, match)
    return _params(rule_id, text, re.match("", ""))


def extract_llm(docs: list[Document]) -> list[Rule]:
    items = candidates(docs)
    best: dict[str, Rule] = {}
    for chunk in _chunks(items):
        lines = [f"[{n}] ({b.file}) {b.text}" for n, b in chunk]
        lookup = dict(chunk)
        for item in _parse(_complete("\n".join(lines))):
            rule_id, level = item.get("id"), item.get("level")
            block = lookup.get(item.get("p"))
            if rule_id not in RULE_IDS or block is None:
                continue
            level = level if level in LEVELS else "recommended"
            params = _block_params(rule_id, block.text)
            if rule_id == "target_branch" and not params.get("branch"):
                continue
            current = best.get(rule_id)
            if current and LEVELS.index(current.level) >= LEVELS.index(level):
                continue
            best[rule_id] = Rule(
                rule_id,
                level,
                block.file,
                block.line,
                block.text[:300],
                params,
                source="llm",
            )
    return [best[i] for i in RULE_IDS if i in best]
