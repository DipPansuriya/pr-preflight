"""Locate and load a repository's contribution policy documents."""

from __future__ import annotations

import base64
import json
import os
import re
import subprocess
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

POLICY_DIRS = ("", ".github", "docs", ".gitlab", "doc")
POLICY_NAME = re.compile(
    r"^((contributing|ai[_-]?policy|ai[_-]?usage|pull_request_template)"
    r"(\.(md|mdx|rst|txt|adoc))?"
    r"|(agents|claude|gemini|copilot-instructions)\.md)$",
    re.IGNORECASE,
)
TEMPLATE_DIRS = (".github/PULL_REQUEST_TEMPLATE", "PULL_REQUEST_TEMPLATE")
MAX_BYTES = 200_000


@dataclass(frozen=True)
class Document:
    path: str
    text: str

    @property
    def kind(self) -> str:
        name = self.path.rsplit("/", 1)[-1].lower()
        if "pull_request_template" in self.path.lower():
            return "pr_template"
        if name.startswith(("agents", "claude", "copilot-instructions", "gemini")):
            return "agents"
        if name.startswith("ai"):
            return "ai_policy"
        return "contributing"


def _wanted(name: str) -> bool:
    return bool(POLICY_NAME.match(name))


def github_token() -> str | None:
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if token:
        return token
    try:
        out = subprocess.run(
            ["gh", "auth", "token"], capture_output=True, text=True, timeout=10
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip() or None


class GitHub:
    def __init__(self, token: str | None = None, api: str = "https://api.github.com"):
        self.token = token if token is not None else github_token()
        self.api = api.rstrip("/")

    def get(self, path: str):
        req = urllib.request.Request(f"{self.api}/{path.lstrip('/')}")
        req.add_header("Accept", "application/vnd.github+json")
        req.add_header("User-Agent", "pr-preflight")
        if self.token:
            req.add_header("Authorization", f"Bearer {self.token}")
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.load(resp)
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return None
            raise

    def default_branch(self, repo: str) -> str:
        info = self.get(f"repos/{repo}")
        if info is None:
            raise LookupError(f"repository not found: {repo}")
        return info["default_branch"]

    def _list(self, repo: str, directory: str, ref: str) -> list[dict]:
        path = f"repos/{repo}/contents/{directory}?ref={ref}"
        items = self.get(path)
        return items if isinstance(items, list) else []

    def _read(self, repo: str, path: str, ref: str) -> str | None:
        item = self.get(f"repos/{repo}/contents/{path}?ref={ref}")
        if not item or item.get("type") != "file" or item.get("size", 0) > MAX_BYTES:
            return None
        if item.get("encoding") != "base64":
            return None
        return base64.b64decode(item["content"]).decode("utf-8", "replace")

    def documents(self, repo: str, ref: str | None = None) -> list[Document]:
        ref = ref or self.default_branch(repo)
        paths: list[str] = []
        for directory in POLICY_DIRS:
            for item in self._list(repo, directory, ref):
                if item["type"] == "file" and _wanted(item["name"]):
                    paths.append(item["path"])
                elif item["type"] == "dir" and item["path"] in TEMPLATE_DIRS:
                    paths += [
                        sub["path"]
                        for sub in self._list(repo, item["path"], ref)
                        if sub["type"] == "file"
                    ]
        docs = []
        for path in dict.fromkeys(paths):
            text = self._read(repo, path, ref)
            if text:
                docs.append(Document(path, text))
        return docs


def local_documents(root: Path) -> list[Document]:
    docs = []
    for directory in POLICY_DIRS:
        base = root / directory
        if not base.is_dir():
            continue
        for item in sorted(base.iterdir()):
            rel = item.relative_to(root).as_posix()
            if item.is_file() and _wanted(item.name):
                docs.append(Document(rel, item.read_text("utf-8", "replace")))
            elif item.is_dir() and rel in TEMPLATE_DIRS:
                for sub in sorted(item.iterdir()):
                    if sub.is_file():
                        docs.append(
                            Document(
                                sub.relative_to(root).as_posix(),
                                sub.read_text("utf-8", "replace"),
                            )
                        )
    return docs
