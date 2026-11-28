"""Download the corpus policy documents into .cache/corpus.

Documents are read at the commits pinned in corpus/snapshot.json so the
hand-made labels stay valid. `--update` re-pins every repo to its current
default branch (labels must then be reviewed).
"""

import json
import sys
from pathlib import Path

from pr_preflight.sources import GitHub

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / ".cache" / "corpus"
SNAPSHOT = ROOT / "corpus" / "snapshot.json"


def main() -> int:
    gh = GitHub()
    update = "--update" in sys.argv
    snapshot = (
        {} if update or not SNAPSHOT.exists() else json.loads(SNAPSHOT.read_text())
    )
    repos = (ROOT / "corpus/repos.txt").read_text().split()
    for repo in repos:
        target = CACHE / repo.replace("/", "__")
        manifest_file = target / "manifest.json"
        pinned = snapshot.get(repo)
        if manifest_file.exists() and not update:
            manifest = json.loads(manifest_file.read_text())
            if pinned is None or manifest["sha"] == pinned["sha"]:
                snapshot.setdefault(repo, manifest)
                continue
        if pinned:
            sha, files = pinned["sha"], pinned["files"]
            docs = [(p, gh._read(repo, p, sha)) for p in files]
        else:
            sha = gh.get(f"repos/{repo}/commits/{gh.default_branch(repo)}")["sha"]
            docs = [(d.path, d.text) for d in gh.documents(repo, sha)]
        target.mkdir(parents=True, exist_ok=True)
        for path, text in docs:
            out = target / path
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(text or "")
        manifest = {"repo": repo, "sha": sha, "files": [p for p, _ in docs]}
        manifest_file.write_text(json.dumps(manifest, indent=2))
        snapshot[repo] = manifest
        print(f"{repo:40} {len(docs)} docs @ {sha[:10]}")
    SNAPSHOT.write_text(json.dumps({r: snapshot[r] for r in repos}, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
