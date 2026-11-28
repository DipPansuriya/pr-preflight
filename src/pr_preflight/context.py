"""Collect facts about the contribution being prepared: commits, diff, PR text."""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from .sources import GitHub

GITHUB_REMOTE = re.compile(r"github\.com[:/](?P<slug>[\w.-]+/[\w.-]+?)(?:\.git)?/?$")
ISSUE_REF = re.compile(
    r"(?:(?P<owner>[\w.-]+)/(?P<name>[\w.-]+))?#(?P<num>\d+)\b"
    r"|https://github\.com/(?P<o2>[\w.-]+)/(?P<n2>[\w.-]+)/issues/(?P<num2>\d+)"
)


@dataclass
class Commit:
    sha: str
    subject: str
    body: str
    parents: int

    @property
    def message(self) -> str:
        return f"{self.subject}\n\n{self.body}".strip()


@dataclass
class Issue:
    repo: str
    number: int
    title: str = ""
    state: str = ""
    labels: list[str] = field(default_factory=list)
    assignees: list[str] = field(default_factory=list)
    is_pr: bool = False
    found: bool = True


@dataclass
class Context:
    repo: str
    base: str | None = None
    commits: list[Commit] = field(default_factory=list)
    files: list[str] = field(default_factory=list)
    title: str | None = None
    body: str | None = None
    issues: list[Issue] = field(default_factory=list)
    user: str | None = None
    agent: bool = False
    used_ai: bool | None = None
    merged_prs: int | None = None
    root: Path | None = None
    notes: list[str] = field(default_factory=list)


def git(root: Path, *args: str) -> str:
    out = subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True
    )
    if out.returncode != 0:
        raise RuntimeError(out.stderr.strip() or f"git {' '.join(args)} failed")
    return out.stdout


def remote_slug(root: Path) -> tuple[str, str] | None:
    """Return (remote, owner/repo), preferring `upstream` over `origin`."""
    try:
        remotes = git(root, "remote").split()
    except RuntimeError:
        return None
    for name in ("upstream", "origin", *remotes):
        if name not in remotes:
            continue
        url = git(root, "remote", "get-url", name).strip()
        match = GITHUB_REMOTE.search(url)
        if match:
            return name, match.group("slug")
    return None


def _base_ref(root: Path, remote: str | None, branch: str) -> str | None:
    candidates = [f"{remote}/{branch}"] if remote else []
    candidates += [f"origin/{branch}", branch]
    for ref in candidates:
        try:
            git(root, "rev-parse", "--verify", "--quiet", ref)
        except RuntimeError:
            continue
        return ref
    return None


def local_changes(root: Path, base_ref: str) -> tuple[list[Commit], list[str]]:
    merge_base = git(root, "merge-base", base_ref, "HEAD").strip()
    raw = git(root, "log", "--format=%H%x1f%P%x1f%s%x1f%b%x1e", f"{merge_base}..HEAD")
    commits = []
    for entry in raw.split("\x1e"):
        entry = entry.strip("\n")
        if not entry:
            continue
        sha, parents, subject, body = (entry.split("\x1f") + ["", "", ""])[:4]
        commits.append(Commit(sha[:12], subject, body.strip(), len(parents.split())))
    files = [
        f for f in git(root, "diff", "--name-only", f"{merge_base}...HEAD").split() if f
    ]
    return commits, files


def issue_refs(text: str, repo: str) -> list[tuple[str, int]]:
    refs = []
    for m in ISSUE_REF.finditer(text or ""):
        if m.group("num"):
            owner, name = m.group("owner"), m.group("name")
            slug = f"{owner}/{name}" if owner else repo
            refs.append((slug, int(m.group("num"))))
        else:
            refs.append((f"{m.group('o2')}/{m.group('n2')}", int(m.group("num2"))))
    return list(dict.fromkeys(refs))


def fetch_issue(gh: GitHub, repo: str, number: int) -> Issue:
    data = gh.get(f"repos/{repo}/issues/{number}")
    if not data:
        return Issue(repo, number, found=False)
    return Issue(
        repo,
        number,
        data.get("title", ""),
        data.get("state", ""),
        [label["name"] for label in data.get("labels", [])],
        [a["login"] for a in data.get("assignees", [])],
        "pull_request" in data,
    )


def merged_pr_count(gh: GitHub, repo: str, user: str) -> int | None:
    from urllib.parse import quote

    query = quote(f"repo:{repo} is:pr is:merged author:{user}")
    data = gh.get(f"search/issues?q={query}&per_page=1")
    return None if data is None else data.get("total_count")


def current_user(gh: GitHub) -> str | None:
    if not gh.token:
        return None
    data = gh.get("user")
    return data.get("login") if data else None
