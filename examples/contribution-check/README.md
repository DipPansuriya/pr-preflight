# Catch contribution-policy omissions before opening a PR

A first-time contributor fixes an empty-input bug in a fictional CSV reader.
Their initial contribution has no AI disclosure, nonconforming title/commit
messages, no test file, and an incomplete PR description.

## Run

From the pr-preflight checkout, with Python 3.10+:

```sh
python -X utf8 examples/contribution-check/run.py
```

No installation, GitHub login, network, LLM, or paid service is required. The
script reads the checked-in policy and contribution fixtures without modifying
your repository, creating commits, or posting a PR.

## Expected outcome

| Phase | Blocking checks | Template | CLA |
|---|---:|---|---|
| Before | 4 | Warning | Manual |
| After | 0 | Pass | **Still manual** |

The script runs the real policy extractor, check functions and renderer, showing
each finding's file, line and policy quote. It asserts the expected outcomes,
prints `PASS: 4 blockers and the template warning resolved; CLA remains a human check.`,
and exits nonzero if they change unexpectedly.

Inspect `contributions.json` to see the before/after PR metadata and
`policy/CONTRIBUTING.md` for the rules. These are **fictional fixtures**, not claims
about any upstream repository or a real contributor's AI use.

## Applying it to your work

This offline example uses the Python checking API with supplied contribution
metadata. It does **not** exercise GitHub fetching or infer a real branch's diff.
For your real feature branch, after installing pr-preflight:

```sh
pr-preflight check --title "fix: handle empty CSV input" --body-file pr.md --ai
```

That command reads GitHub policy files and your branch's actual commits/files.
Use `--ai` only when AI helped, and describe the actual assistance in `pr.md`.
Address the findings before opening the PR and read the quoted policies yourself.
The tool only checks that a test-looking file changed, not that tests pass or
cover the bug; run the project's checks separately. A zero-blocker report neither
confirms CLA signing nor guarantees maintainer acceptance.
