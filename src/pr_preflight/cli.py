"""Command-line interface."""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path

from . import __version__
from .checks import Result, run_checks
from .context import (
    Context,
    _base_ref,
    current_user,
    fetch_issue,
    git,
    issue_refs,
    local_changes,
    merged_pr_count,
    remote_slug,
)
from .report import render_results, render_rules, to_json, use_color
from .rules import LEVELS, RULE_IDS, Rule, extract
from .sources import Document, GitHub, local_documents


def load_rules(docs: list[Document], use_llm: bool) -> list[Rule]:
    rules = {r.id: r for r in extract(docs)}
    if use_llm:
        from .llm import extract_llm

        for rule in extract_llm(docs):
            current = rules.get(rule.id)
            if current is None or LEVELS.index(rule.level) > LEVELS.index(
                current.level
            ):
                if current and not rule.params:
                    rule.params = current.params
                rules[rule.id] = rule
    return [rules[i] for i in RULE_IDS if i in rules]


def _template(docs: list[Document]) -> str | None:
    templates = [d for d in docs if d.kind == "pr_template"]
    templates.sort(key=lambda d: "/pull_request_template/" in d.path.lower())
    return templates[0].text if templates else None


class PreflightError(Exception):
    pass


def get_rules(
    repo: str | None, ref: str | None = None, use_llm: bool = False
) -> tuple[str, list[Rule], list[Document]]:
    """Rules of a GitHub repository (owner/name) or a local path."""
    if repo and "/" in repo and not Path(repo).exists():
        docs = GitHub().documents(repo, ref)
    else:
        root = Path(repo or ".").resolve()
        repo, docs = root.name, local_documents(root)
    return repo, load_rules(docs, use_llm), docs


@dataclass
class CheckRun:
    repo: str
    branch: str
    base: str
    ctx: Context
    results: list[Result]

    @property
    def blocking(self) -> bool:
        return any(r.blocking for r in self.results)

    def header(self) -> str:
        return (
            f"pr-preflight · {self.repo} · {self.branch} → {self.base} "
            f"({len(self.ctx.commits)} commits, {len(self.ctx.files)} files)"
        )


def run_check(
    path: str | Path = ".",
    *,
    repo: str | None = None,
    base: str | None = None,
    pr: int | None = None,
    title: str | None = None,
    body: str | None = None,
    used_ai: bool | None = None,
    agent: bool = False,
    use_llm: bool = False,
) -> CheckRun:
    """Check the branch checked out at ``path`` against the target's rules."""
    gh = GitHub()
    root = Path(git(Path(path), "rev-parse", "--show-toplevel").strip())
    found = remote_slug(root)
    remote, slug = found if found else (None, None)
    repo = repo or slug
    if not repo:
        raise PreflightError("Could not find a GitHub remote; pass --repo owner/name.")

    default = gh.default_branch(repo)
    docs = gh.documents(repo, default) or local_documents(root)
    rules = load_rules(docs, use_llm)

    ctx = Context(repo=repo, root=root, agent=agent, used_ai=used_ai)
    data = gh.get(f"repos/{repo}/pulls/{pr}") if pr else None
    if data:
        ctx.title, ctx.body = data["title"], data.get("body") or ""
        ctx.base = data["base"]["ref"]
    base_ref = _base_ref(root, remote, base or ctx.base or default)
    ctx.base = base or ctx.base or default
    if base_ref:
        ctx.commits, ctx.files = local_changes(root, base_ref)
    if title:
        ctx.title = title
    if body is not None:
        ctx.body = body
    if ctx.title is None and ctx.commits:
        ctx.title = ctx.commits[-1].subject
    if ctx.body is not None:
        ctx.issues = [fetch_issue(gh, r, n) for r, n in issue_refs(ctx.body, repo)[:5]]
    if any(r.id in ("cla", "issue_approval") for r in rules):
        ctx.user = current_user(gh)
        if ctx.user and any(r.id == "cla" for r in rules):
            ctx.merged_prs = merged_pr_count(gh, repo, ctx.user)

    results = run_checks(rules, ctx, _template(docs))
    branch = git(root, "rev-parse", "--abbrev-ref", "HEAD").strip()
    return CheckRun(repo, branch, ctx.base, ctx, results)


def cmd_rules(args: argparse.Namespace) -> int:
    repo, rules, docs = get_rules(args.repo, args.ref, args.llm)
    if args.json:
        print(to_json(repo, rules, documents=[d.path for d in docs]))
    else:
        print(render_rules(repo, rules, use_color()), end="")
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    try:
        run = run_check(
            args.path,
            repo=args.repo,
            base=args.base,
            pr=args.pr,
            title=args.title,
            body=Path(args.body_file).read_text() if args.body_file else None,
            used_ai=args.ai,
            agent=args.agent,
            use_llm=args.llm,
        )
    except PreflightError as exc:
        print(exc, file=sys.stderr)
        return 2
    if args.json:
        print(to_json(run.repo, run.results, branch=run.branch, base=run.base))
    else:
        print(render_results(run.header(), run.results, use_color()), end="")
    return 1 if run.blocking else 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="pr-preflight",
        description="Check a repository's contribution rules before you open a PR.",
    )
    ap.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = ap.add_subparsers(dest="command")

    rules = sub.add_parser("rules", help="List the contribution rules of a repository.")
    rules.add_argument(
        "repo", nargs="?", help="owner/name or a local path (default: .)"
    )
    rules.add_argument("--ref", help="Branch, tag or commit to read (GitHub only).")

    sub.add_parser(
        "mcp", help="Run an MCP server for AI agents (needs pr-preflight[mcp])."
    )
    check = sub.add_parser("check", help="Check your branch against the rules.")
    check.add_argument("--path", default=".", help="Local clone (default: .)")
    check.add_argument(
        "--repo", help="Target repository owner/name (default: upstream remote)"
    )
    check.add_argument(
        "--base", help="Target branch (default: the repository's default)"
    )
    check.add_argument(
        "--pr", type=int, help="Check an existing pull request's title and body."
    )
    check.add_argument("--title", help="Planned PR title.")
    check.add_argument("--body-file", help="File with the planned PR description.")
    ai = check.add_mutually_exclusive_group()
    ai.add_argument(
        "--ai",
        dest="ai",
        action="store_true",
        default=None,
        help="AI tools helped with this change.",
    )
    ai.add_argument(
        "--no-ai", dest="ai", action="store_false", help="No AI tools were used."
    )
    check.add_argument(
        "--agent", action="store_true", help="An AI agent is running this check."
    )

    for p in (rules, check):
        p.add_argument(
            "--llm",
            action="store_true",
            help="Also extract rules with an LLM (PR_PREFLIGHT_LLM_URL, "
            "PR_PREFLIGHT_LLM_MODEL, PR_PREFLIGHT_LLM_API_KEY).",
        )
        p.add_argument("--json", action="store_true", help="Print JSON.")
    return ap


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0] not in (
        "rules",
        "check",
        "mcp",
        "-h",
        "--help",
        "--version",
    ):
        argv = ["check", *argv]
    args = build_parser().parse_args(argv)
    try:
        if args.command == "mcp":
            from .mcp_server import main as serve

            serve()
            return 0
        return {"rules": cmd_rules, "check": cmd_check}[args.command](args)
    except (RuntimeError, LookupError, OSError) as exc:
        print(f"pr-preflight: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
