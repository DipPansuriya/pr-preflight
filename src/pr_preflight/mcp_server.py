"""MCP server: lets AI agents read and check contribution rules.

Run with ``pr-preflight mcp`` (needs ``pip install 'pr-preflight[mcp]'``).
"""

from __future__ import annotations

from typing import Any

from .cli import PreflightError, get_rules, run_check

_ERRORS = (PreflightError, RuntimeError, LookupError, OSError)

INSTRUCTIONS = """\
pr-preflight reads a repository's CONTRIBUTING, AGENTS.md, AI policy and PR
template files and turns them into rules, each with the file, line and exact
quote it comes from.

Call get_rules before you start work on a contribution, and check_branch before
you open or update a pull request. Rules with level "required" are blocking.
Rules with id "agent_restrictions" or "ai_banned" limit what you, as an AI
agent, may do: read the quote, follow it, and tell the user when a step must be
done by a human. Results with status "manual" are facts only the user can
confirm; ask them instead of assuming."""


def rules_payload(repo: str, ref: str | None = None) -> dict[str, Any]:
    name, rules, docs = get_rules(repo, ref)
    return {
        "repo": name,
        "documents": [d.path for d in docs],
        "rules": [r.to_dict() for r in rules],
    }


def check_payload(
    path: str,
    pr: int | None = None,
    title: str | None = None,
    body: str | None = None,
    used_ai: bool = True,
    base: str | None = None,
    repo: str | None = None,
) -> dict[str, Any]:
    run = run_check(
        path,
        repo=repo,
        base=base,
        pr=pr,
        title=title,
        body=body,
        used_ai=used_ai,
        agent=True,
    )
    counts: dict[str, int] = {}
    for res in run.results:
        counts[res.status] = counts.get(res.status, 0) + 1
    return {
        "repo": run.repo,
        "branch": run.branch,
        "base": run.base,
        "commits": len(run.ctx.commits),
        "files": len(run.ctx.files),
        "blocking": run.blocking,
        "counts": counts,
        "results": [r.to_dict() for r in run.results],
    }


def build_server():
    try:
        from mcp.server.mcpserver import MCPServer as Server
        from mcp.server.mcpserver.exceptions import ToolError
    except ImportError:
        try:
            from mcp.server.fastmcp import FastMCP as Server
            from mcp.server.fastmcp.exceptions import ToolError
        except ImportError as exc:
            raise SystemExit(
                "The MCP server needs the 'mcp' package: "
                "pip install 'pr-preflight[mcp]'"
            ) from exc
    from mcp.types import ToolAnnotations

    server = Server("pr-preflight", instructions=INSTRUCTIONS)
    read_only = ToolAnnotations(readOnlyHint=True, openWorldHint=True)

    @server.tool(name="get_rules", annotations=read_only)
    def get_rules_tool(repo: str, ref: str | None = None) -> dict[str, Any]:
        """List a repository's contribution rules with cited quotes.

        repo: GitHub "owner/name", or an absolute path to a local clone.
        ref: optional branch, tag or commit (default: the default branch).
        """
        try:
            return rules_payload(repo, ref)
        except _ERRORS as exc:
            raise ToolError(str(exc).strip()) from exc

    @server.tool(annotations=read_only)
    def check_branch(
        path: str,
        pr: int | None = None,
        title: str | None = None,
        body: str | None = None,
        used_ai: bool = True,
        base: str | None = None,
        repo: str | None = None,
    ) -> dict[str, Any]:
        """Check the branch checked out in a local clone against the rules.

        path: absolute path to the local git clone.
        pr: number of an already open pull request to check.
        title, body: the planned pull request title and description.
        used_ai: whether AI helped with the change (default true).
        base: target branch (default: the PR's base or the default branch).
        repo: target "owner/name" (default: the upstream, else origin, remote).
        Each result has status pass, fail, warn or manual. "blocking" is true
        when a required rule fails.
        """
        try:
            return check_payload(path, pr, title, body, used_ai, base, repo)
        except _ERRORS as exc:
            raise ToolError(str(exc).strip()) from exc

    return server


def main() -> None:
    build_server().run()
