"""Score rule extraction against hand-made labels.

Usage: python corpus/evaluate.py [dev|test|all] [--extractor pattern|llm|hybrid] [-v]
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from pr_preflight.rules import RULE_IDS, extract
from pr_preflight.sources import Document

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / ".cache" / "corpus"
LABELS = ROOT / "corpus" / "labels"


def load_docs(repo: str) -> list[Document]:
    folder = CACHE / repo.replace("/", "__")
    manifest = json.loads((folder / "manifest.json").read_text())
    return [Document(p, (folder / p).read_text()) for p in manifest["files"]]


def repos(split: str) -> list[str]:
    names = {"dev": "dev.txt", "test": "test.txt", "all": "repos.txt"}[split]
    return (ROOT / "corpus" / names).read_text().split()


def run_extractor(name: str, docs: list[Document]):
    if name == "llm":
        from pr_preflight.llm import extract_llm

        return extract_llm(docs)
    if name == "hybrid":
        from pr_preflight.cli import load_rules

        return load_rules(docs, use_llm=True)
    return extract(docs)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("split", nargs="?", default="dev", choices=["dev", "test", "all"])
    ap.add_argument(
        "--extractor", default="pattern", choices=["pattern", "llm", "hybrid"]
    )
    ap.add_argument("-v", "--verbose", action="store_true")
    ap.add_argument("--min-f1", type=float, help="Exit 1 if micro F1 is lower.")
    args = ap.parse_args()

    tp, fp, fn = Counter(), Counter(), Counter()
    level_ok = level_total = 0
    for repo in repos(args.split):
        label_file = LABELS / f"{repo.replace('/', '__')}.json"
        if not label_file.exists():
            print(f"skip {repo}: no labels")
            continue
        gold = {r["id"]: r for r in json.loads(label_file.read_text())["rules"]}
        found = {r.id: r for r in run_extractor(args.extractor, load_docs(repo))}
        for rid in RULE_IDS:
            g, f = rid in gold, rid in found
            if g and f:
                tp[rid] += 1
                level_total += 1
                level_ok += gold[rid]["level"] == found[rid].level
            elif f:
                fp[rid] += 1
                if args.verbose:
                    print(
                        f"FP {repo:36} {rid:18} {found[rid].file}:"
                        f"{found[rid].line} {found[rid].quote[:110]}"
                    )
            elif g:
                fn[rid] += 1
                if args.verbose:
                    print(
                        f"FN {repo:36} {rid:18} {gold[rid]['file']}: "
                        f"{gold[rid]['quote'][:110]}"
                    )

    def prf(t, p, n):
        prec = t / (t + p) if t + p else 1.0
        rec = t / (t + n) if t + n else 1.0
        f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
        return prec, rec, f1

    print(f"\n{'rule':20} {'tp':>3} {'fp':>3} {'fn':>3}  prec  recall  f1")
    for rid in RULE_IDS:
        p, r, f = prf(tp[rid], fp[rid], fn[rid])
        print(
            f"{rid:20} {tp[rid]:3} {fp[rid]:3} {fn[rid]:3}  {p:.2f}  {r:.2f}   {f:.2f}"
        )
    T, P, N = sum(tp.values()), sum(fp.values()), sum(fn.values())
    p, r, f = prf(T, P, N)
    print(f"{'TOTAL (micro)':20} {T:3} {P:3} {N:3}  {p:.2f}  {r:.2f}   {f:.2f}")
    if level_total:
        print(
            f"level agreement on true positives: {level_ok}/{level_total} "
            f"({level_ok / level_total:.0%})"
        )
    if args.min_f1 is not None and f < args.min_f1:
        print(f"F1 {f:.2f} is below --min-f1 {args.min_f1}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
