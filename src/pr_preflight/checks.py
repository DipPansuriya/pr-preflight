"""Check a contribution (commits, diff, PR text) against extracted rules."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .context import Context
from .rules import Rule

PASS, FAIL, WARN, MANUAL = "pass", "fail", "warn", "manual"

CONVENTIONAL = re.compile(
    r"^(feat|fix|docs|style|refactor|perf|test|tests|build|ci|chore|revert|deps)"
    r"(\([\w ./,-]+\))?!?: \S"
)
TEST_PATH = re.compile(
    r"(^|/)(tests?|testing|spec|__tests__|test_?data)(/|$)|(^|/)test_[^/]+$"
    r"|_test\.\w+$|\.test\.\w+$|\.spec\.\w+$|Tests?\.\w+$",
    re.I,
)
CHANGELOG_PATH = re.compile(
    r"change[-_]?log|(^|/)news(/|$)|newsfragments|\.changeset/|(^|/)changes?(/|\.)"
    r"|release[-_]?notes|whatsnew|unreleased",
    re.I,
)
DOCS_PATH = re.compile(r"(^|/)docs?/|\.(md|rst|mdx|qmd|adoc|txt)$", re.I)
# Tool names inside identifiers (llm-toolcall-check, openai_client) don't count.
AI_MENTION = re.compile(
    r"(?<![\w/.-])(?:ai|llms?|copilot|claude|chatgpt|gpt-?\d[\w.]*|gemini|cursor|"
    r"codex|language models?)(?![\w/.-])|\bassisted-by:",
    re.I,
)
SIGNOFF = re.compile(r"^Signed-off-by: .+ <.+@.+>\s*$", re.M)
HEADING = re.compile(r"^\s{0,3}#{1,6}\s+(.+?)\s*#*\s*$", re.M)


@dataclass
class Result:
    rule: Rule
    status: str
    detail: str

    @property
    def blocking(self) -> bool:
        return self.status == FAIL and self.rule.level == "required"

    def to_dict(self) -> dict:
        return {**self.rule.to_dict(), "status": self.status, "detail": self.detail}


def _soft(rule: Rule) -> str:
    return FAIL if rule.level == "required" else WARN


def _code_files(files: list[str]) -> list[str]:
    return [f for f in files if not DOCS_PATH.search(f)]


def check_ai_banned(rule: Rule, ctx: Context) -> Result:
    if ctx.used_ai is True or ctx.agent:
        return Result(rule, _soft(rule), "You used AI for this change.")
    if ctx.used_ai is False:
        return Result(rule, PASS, "You said no AI was used.")
    return Result(rule, MANUAL, "Pass --ai or --no-ai to check.")


def check_ai_disclosure(rule: Rule, ctx: Context) -> Result:
    if ctx.used_ai is False:
        return Result(rule, PASS, "You said no AI was used.")
    if ctx.body is None:
        return Result(
            rule, MANUAL, "Say in the PR description which AI tools you used."
        )
    if AI_MENTION.search(ctx.body):
        return Result(rule, PASS, "The PR description mentions AI use.")
    return Result(rule, _soft(rule), "The PR description doesn't mention AI use.")


def check_agent(rule: Rule, ctx: Context) -> Result:
    if ctx.agent:
        return Result(
            rule,
            FAIL if rule.level == "required" else WARN,
            "You are running as an AI agent: stop and let the human do what this "
            "rule reserves for them.",
        )
    return Result(rule, MANUAL, "Applies if an AI agent is preparing this PR.")


def check_issue_first(rule: Rule, ctx: Context) -> Result:
    if ctx.issues:
        refs = ", ".join(f"#{i.number}" for i in ctx.issues if i.found)
        if refs:
            return Result(rule, PASS, f"The PR links {refs}.")
        return Result(rule, _soft(rule), "The linked issue was not found.")
    if ctx.body is None:
        return Result(
            rule, MANUAL, "Link the issue in the PR description (Fixes #123)."
        )
    return Result(rule, _soft(rule), "The PR description doesn't link an issue.")


def check_issue_approval(rule: Rule, ctx: Context) -> Result:
    issues = [i for i in ctx.issues if i.found and not i.is_pr]
    if not issues:
        if ctx.body is None:
            return Result(rule, MANUAL, "Make sure the linked issue is approved.")
        return Result(rule, _soft(rule), "No linked issue to check.")
    label = rule.params.get("label")
    for issue in issues:
        if label and label.lower() in (x.lower() for x in issue.labels):
            return Result(rule, PASS, f"#{issue.number} is labeled '{label}'.")
        if ctx.user and ctx.user in issue.assignees:
            return Result(rule, PASS, f"#{issue.number} is assigned to you.")
    summary = "; ".join(
        f"#{i.number} labels: {', '.join(i.labels) or 'none'}" for i in issues
    )
    if label:
        return Result(rule, _soft(rule), f"Needs label '{label}' ({summary}).")
    return Result(rule, MANUAL, f"Check for maintainer approval ({summary}).")


def check_cla(rule: Rule, ctx: Context) -> Result:
    if ctx.merged_prs:
        return Result(
            rule,
            PASS,
            f"You have {ctx.merged_prs} merged PRs here, so it's likely signed.",
        )
    return Result(rule, MANUAL, "Sign it before or right after opening the PR.")


def check_dco(rule: Rule, ctx: Context) -> Result:
    if not ctx.commits:
        return Result(rule, MANUAL, "Use `git commit -s`.")
    missing = [c.sha[:7] for c in ctx.commits if not SIGNOFF.search(c.body)]
    if missing:
        return Result(
            rule,
            _soft(rule),
            f"{len(missing)} commit(s) without Signed-off-by: {', '.join(missing)}. "
            "Fix: git rebase --signoff <base>.",
        )
    return Result(rule, PASS, f"All {len(ctx.commits)} commits are signed off.")


def check_commit_format(rule: Rule, ctx: Context) -> Result:
    if rule.params.get("style") != "conventional commits" or not ctx.commits:
        return Result(
            rule, MANUAL, "Compare your commit messages with the quoted rule."
        )
    bad = [c.subject for c in ctx.commits if not CONVENTIONAL.match(c.subject)]
    if bad:
        return Result(rule, _soft(rule), f"Not Conventional Commits: {bad[0]!r}.")
    return Result(rule, PASS, "All commit subjects follow Conventional Commits.")


def check_pr_title(rule: Rule, ctx: Context) -> Result:
    if rule.params.get("style") != "conventional commits" or not ctx.title:
        return Result(rule, MANUAL, "Compare your PR title with the quoted rule.")
    if CONVENTIONAL.match(ctx.title):
        return Result(rule, PASS, "The title follows Conventional Commits.")
    return Result(
        rule, _soft(rule), f"The title is not Conventional Commits: {ctx.title!r}."
    )


def check_tests(rule: Rule, ctx: Context) -> Result:
    if not ctx.files:
        return Result(rule, MANUAL, "Add tests for your change.")
    if not _code_files(ctx.files):
        return Result(rule, PASS, "Docs-only change.")
    tests = [f for f in ctx.files if TEST_PATH.search(f)]
    if tests:
        return Result(rule, PASS, f"Touches {len(tests)} test file(s).")
    return Result(rule, _soft(rule), "No test files changed.")


def check_changelog(rule: Rule, ctx: Context) -> Result:
    if not ctx.files:
        return Result(rule, MANUAL, "Add a changelog entry or news fragment.")
    hits = [f for f in ctx.files if CHANGELOG_PATH.search(f)]
    if hits:
        return Result(rule, PASS, f"Changes {hits[0]}.")
    return Result(rule, WARN, "No changelog or news file changed.")


def check_docs(rule: Rule, ctx: Context) -> Result:
    if not ctx.files:
        return Result(rule, MANUAL, "Update docs if behavior changes.")
    if any(DOCS_PATH.search(f) for f in ctx.files):
        return Result(rule, PASS, "Touches documentation.")
    return Result(rule, MANUAL, "No docs changed; update them if behavior changes.")


def check_template(rule: Rule, ctx: Context, template: str | None) -> Result:
    if ctx.body is None:
        return Result(rule, MANUAL, f"Use the PR template ({rule.file}).")
    if not template:
        return Result(rule, MANUAL, "Fill in the PR template.")
    wanted = [h.strip().lower() for h in HEADING.findall(template)]
    body = ctx.body.lower()
    missing = [h for h in wanted if h not in body]
    if missing:
        return Result(
            rule,
            _soft(rule),
            f"Missing template sections: {', '.join(missing[:4])}"
            + ("…" if len(missing) > 4 else ""),
        )
    return Result(rule, PASS, "All template sections are present.")


def check_run(rule: Rule, ctx: Context) -> Result:
    command = rule.params.get("command") or _guess_command(ctx)
    hint = f"Run `{command}`." if command else "Run the checks named in the quote."
    return Result(rule, MANUAL, hint)


def _guess_command(ctx: Context) -> str | None:
    if ctx.root is None:
        return None
    if (ctx.root / ".pre-commit-config.yaml").exists():
        return "pre-commit run --all-files"
    makefile = ctx.root / "Makefile"
    if makefile.exists():
        targets = re.findall(r"^(check|lint|test)\s*:", makefile.read_text(), re.M)
        if targets:
            return " && ".join(f"make {t}" for t in dict.fromkeys(targets))
    return None


def check_focused(rule: Rule, ctx: Context) -> Result:
    if not ctx.files:
        return Result(rule, MANUAL, "Keep the PR to one logical change.")
    areas = {f.split("/")[0] for f in _code_files(ctx.files)}
    detail = f"{len(ctx.files)} files across {len(areas)} top-level area(s)."
    if len(ctx.files) > 30 or len(areas) > 4:
        return Result(rule, WARN, detail + " Consider splitting.")
    return Result(rule, PASS, detail)


def check_branch(rule: Rule, ctx: Context) -> Result:
    branch = rule.params.get("branch")
    if not branch or not ctx.base:
        return Result(rule, MANUAL, "Check which branch the PR should target.")
    if ctx.base.split("/")[-1] == branch:
        return Result(rule, PASS, f"Based on {branch}.")
    return Result(
        rule, _soft(rule), f"Should target '{branch}', you are on '{ctx.base}'."
    )


def check_hygiene(rule: Rule, ctx: Context) -> Result:
    merges = [c.sha[:7] for c in ctx.commits if c.parents > 1]
    if merges:
        return Result(rule, _soft(rule), f"Merge commit(s): {', '.join(merges)}.")
    if not ctx.commits:
        return Result(rule, MANUAL, "Avoid merge commits; rebase instead.")
    return Result(rule, PASS, f"{len(ctx.commits)} commit(s), no merge commits.")


def check_manual(rule: Rule, ctx: Context) -> Result:
    return Result(rule, MANUAL, "Confirm this yourself.")


CHECKS = {
    "ai_banned": check_ai_banned,
    "ai_disclosure": check_ai_disclosure,
    "ai_accountability": check_manual,
    "agent_restrictions": check_agent,
    "issue_first": check_issue_first,
    "issue_approval": check_issue_approval,
    "cla": check_cla,
    "dco": check_dco,
    "commit_format": check_commit_format,
    "pr_title_format": check_pr_title,
    "tests_required": check_tests,
    "changelog_entry": check_changelog,
    "docs_update": check_docs,
    "run_checks": check_run,
    "focused_pr": check_focused,
    "target_branch": check_branch,
    "commit_hygiene": check_hygiene,
}


def run_checks(
    rules: list[Rule], ctx: Context, template: str | None = None
) -> list[Result]:
    results = []
    for rule in rules:
        if rule.id == "pr_template":
            results.append(check_template(rule, ctx, template))
        else:
            results.append(CHECKS.get(rule.id, check_manual)(rule, ctx))
    return results
