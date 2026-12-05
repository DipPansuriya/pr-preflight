"""Check fictional PR metadata against local policies, without GitHub or an LLM."""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "src"))

from pr_preflight.checks import run_checks  # noqa: E402
from pr_preflight.context import Commit, Context  # noqa: E402
from pr_preflight.report import render_results  # noqa: E402
from pr_preflight.rules import extract  # noqa: E402
from pr_preflight.sources import local_documents  # noqa: E402


def main():
    docs = local_documents(HERE / "policy")
    rules = extract(docs)
    template = next(doc.text for doc in docs if doc.kind == "pr_template")
    examples = json.loads((HERE / "contributions.json").read_text())
    results = {}
    for phase, contribution in examples.items():
        ctx = Context(
            repo="example/csv-reader",
            title=contribution["title"],
            body=contribution["body"],
            files=contribution["files"],
            commits=[Commit("fixture", contribution["commit"], "", 1)],
            used_ai=True,
        )
        results[phase] = run_checks(rules, ctx, template)
        print(
            render_results(
                f"{phase.upper()} (fictional contribution)", results[phase], False
            )
        )

    fixable = {"ai_disclosure", "commit_format", "pr_title_format", "tests_required"}
    before = {result.rule.id: result for result in results["before"]}
    after = {result.rule.id: result for result in results["after"]}
    assert {key for key, result in before.items() if result.blocking} == fixable
    assert before["pr_template"].status == "warn"
    assert not any(result.blocking for result in after.values())
    assert {
        key for key, result in after.items() if result.status == "pass"
    } == fixable | {"pr_template"}
    assert {key for key, result in after.items() if result.status == "manual"} == {
        "cla"
    }
    print(
        "PASS: 4 blockers and the template warning resolved; CLA remains a human check."
    )


if __name__ == "__main__":
    main()
