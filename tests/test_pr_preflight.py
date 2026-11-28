import asyncio
import json
import sys

import pytest

from pr_preflight import llm
from pr_preflight.checks import FAIL, MANUAL, PASS, WARN, run_checks
from pr_preflight.cli import main
from pr_preflight.context import Commit, Context, Issue, issue_refs
from pr_preflight.rules import Rule, extract
from pr_preflight.sources import Document, _wanted, local_documents


def rule(rule_id, level="required", **params):
    return Rule(rule_id, level, "CONTRIBUTING.md", 1, "quote", params)


def ids(rules):
    return {r.id: r for r in rules}


def test_policy_file_names():
    assert _wanted("CONTRIBUTING.md")
    assert _wanted("AGENTS.md")
    assert _wanted("AI_POLICY.md")
    assert not _wanted("agents.qmd")
    assert not _wanted("README.md")


def test_extract_cites_file_line_and_level():
    doc = Document(
        "CONTRIBUTING.md",
        "# Contributing\n\nThanks!\n\nAll commits must include a "
        "Signed-off-by line.\n\nPlease add tests for new features.\n",
    )
    found = ids(extract([doc]))
    assert found["dco"].line == 5
    assert found["dco"].level == "required"
    assert found["tests_required"].level == "recommended"


def test_extract_ignores_code_blocks_and_comment_only_templates():
    docs = [
        Document("CONTRIBUTING.md", "```\ngit commit -s\n```\n"),
        Document(".github/pull_request_template.md", "<!-- Thanks! -->\n"),
    ]
    assert extract(docs) == []


def test_extract_skips_negated_changelog_and_keeps_agent_rules():
    doc = Document(
        "AGENTS.md",
        "Changelog entries are generated automatically.\n\n"
        "- Never open a pull request on behalf of the user.\n",
    )
    found = ids(extract([doc]))
    assert "changelog_entry" not in found
    assert "ai_banned" not in found
    assert found["agent_restrictions"].level == "required"


def test_issue_approval_label_param():
    doc = Document(
        "CONTRIBUTING.md",
        "Every PR requires a linked issue labeled `accepted` by a maintainer.\n",
    )
    assert ids(extract([doc]))["issue_approval"].params == {"label": "accepted"}


def test_issue_refs_parses_short_and_url_forms():
    body = "Fixes #12 and https://github.com/a/b/issues/7, see other/repo#3"
    assert issue_refs(body, "o/r") == [("o/r", 12), ("a/b", 7), ("other/repo", 3)]


def test_dco_and_conventional_commit_checks():
    ctx = Context(
        repo="o/r",
        commits=[
            Commit("abc1234", "fix: thing", "Signed-off-by: A <a@x.io>", 1),
            Commit("def5678", "Update stuff", "", 1),
        ],
    )
    dco, fmt = run_checks(
        [rule("dco"), rule("commit_format", style="conventional commits")], ctx
    )
    assert dco.status == FAIL and "def5678" in dco.detail
    assert fmt.status == FAIL and "Update stuff" in fmt.detail


def test_ai_disclosure_ignores_tool_names_containing_llm():
    ctx = Context(repo="o/r", body="Tested with llm-toolcall-check.", used_ai=True)
    assert run_checks([rule("ai_disclosure")], ctx)[0].status == FAIL
    ctx.body = "I used Copilot to draft the test."
    assert run_checks([rule("ai_disclosure")], ctx)[0].status == PASS


def test_issue_approval_needs_label_or_assignment():
    issue = Issue("o/r", 5, labels=["bug"], assignees=["dip"])
    ctx = Context(repo="o/r", body="Fixes #5", issues=[issue])
    assert run_checks([rule("issue_approval", label="accepted")], ctx)[0].status == FAIL
    ctx.user = "dip"
    assert run_checks([rule("issue_approval", label="accepted")], ctx)[0].status == PASS


def test_template_sections_and_unknown_body():
    template = "## Summary\n\n## Testing\n"
    ctx = Context(repo="o/r")
    assert run_checks([rule("pr_template")], ctx, template)[0].status == MANUAL
    ctx.body = "## Summary\nfix"
    result = run_checks([rule("pr_template", "recommended")], ctx, template)[0]
    assert result.status == WARN and "testing" in result.detail


def test_tests_and_agent_checks():
    ctx = Context(repo="o/r", files=["src/a.py"], agent=True)
    tests, agent = run_checks([rule("tests_required"), rule("agent_restrictions")], ctx)
    assert tests.status == FAIL
    assert agent.status == FAIL and agent.blocking
    ctx.files = ["src/a.py", "tests/test_a.py"]
    assert run_checks([rule("tests_required")], ctx)[0].status == PASS


def test_llm_extraction_uses_document_text_only(monkeypatch):
    doc = Document("CONTRIBUTING.md", "Intro.\n\nAll commits must be signed off.\n")
    reply = (
        '<think>x</think>[{"p": 1, "id": "dco", "level": "required"}, '
        '{"p": 99, "id": "cla", "level": "required"}, '
        '{"p": 1, "id": "made_up", "level": "required"}]'
    )
    monkeypatch.setattr(llm, "_complete", lambda prompt: reply)
    rules = llm.extract_llm([doc])
    assert [(r.id, r.line, r.quote) for r in rules] == [
        ("dco", 3, "All commits must be signed off.")
    ]


def test_cli_rules_on_local_path(tmp_path, capsys):
    (tmp_path / "CONTRIBUTING.md").write_text("You must sign the CLA.\n")
    assert main(["rules", str(tmp_path), "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert [r["id"] for r in data["rules"]] == ["cla"]


def test_local_documents_finds_templates(tmp_path):
    template_dir = tmp_path / ".github" / "PULL_REQUEST_TEMPLATE"
    template_dir.mkdir(parents=True)
    (template_dir / "feature.md").write_text("## Summary\n")
    (tmp_path / "AGENTS.md").write_text("x")
    paths = [d.path for d in local_documents(tmp_path)]
    assert paths == ["AGENTS.md", ".github/PULL_REQUEST_TEMPLATE/feature.md"]


def test_mcp_server_over_stdio(tmp_path):
    mcp = pytest.importorskip("mcp")
    from mcp.client.stdio import stdio_client

    (tmp_path / "CONTRIBUTING.md").write_text("You must sign the CLA.\n")

    async def session():
        params = mcp.StdioServerParameters(
            command=sys.executable, args=["-m", "pr_preflight.cli", "mcp"]
        )
        async with stdio_client(params) as (read, write):
            async with mcp.ClientSession(read, write) as client:
                await client.initialize()
                tools = {t.name for t in (await client.list_tools()).tools}
                rules = await client.call_tool("get_rules", {"repo": str(tmp_path)})
                bad = await client.call_tool("check_branch", {"path": str(tmp_path)})
                return tools, rules, bad

    tools, rules, bad = asyncio.run(session())
    assert tools == {"get_rules", "check_branch"}
    data = json.loads(rules.content[0].text)
    assert [r["id"] for r in data["rules"]] == ["cla"]
    assert getattr(bad, "is_error", None) or getattr(bad, "isError", None)
    assert "not a git repository" in bad.content[0].text
