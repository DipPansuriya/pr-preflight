# Rule catalog

pr-preflight turns contribution documents into rules from this fixed catalog.
Every rule has a `level`:

- `required`: the text says contributors must, need to, or will be rejected/closed otherwise.
- `recommended`: the text says should, please, prefer, encouraged.

Every rule found in a document carries the exact quote it came from.

| id | Meaning | Parameters |
|---|---|---|
| `ai_banned` | AI/LLM-generated contributions are not accepted (fully, or for code). | |
| `ai_disclosure` | Contributors must say in the PR (or commit) whether/how AI tools were used. | |
| `ai_accountability` | A human must review, understand, and be able to explain any AI-assisted change. | |
| `agent_restrictions` | AI agents must not act on their own: open PRs, write PR descriptions or commit messages, post comments, or push. | `actions`: list |
| `issue_first` | Open or link an issue (or discussion) before sending a PR. | |
| `issue_approval` | The linked issue must be approved first: a label, assignment, or maintainer go-ahead. | `label`: name if given |
| `cla` | A Contributor License Agreement must be signed. | |
| `dco` | Commits must carry a `Signed-off-by:` line (Developer Certificate of Origin). | |
| `commit_format` | Commit messages must follow a format (Conventional Commits, `area: summary`, ...). | `style` |
| `pr_title_format` | PR titles must follow a format. | `style` |
| `tests_required` | Changes must include tests. | |
| `changelog_entry` | Changes must add a changelog entry or news fragment. | `path` if given |
| `docs_update` | Changes to behavior must update documentation. | |
| `pr_template` | Fill in the PR template / checklist and do not delete it. | |
| `run_checks` | Run the linters, formatters or tests locally before submitting. | `command` if given |
| `focused_pr` | One logical change per PR; don't mix unrelated changes. | |
| `target_branch` | PRs must target a branch other than the default one. | `branch` |
| `commit_hygiene` | Squash, rebase, or avoid merge commits. | |

Not rules: coding-style guidance, build instructions, and instructions meant
only for maintainers.
