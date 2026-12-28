#!/usr/bin/env python3
"""Update the latest open-source contribution sentence in profile READMEs.

Reads the profile owner's most recent external pull request from the GitHub
Search API, derives the contribution type from the conventional-commit prefix
of the PR title (falling back to the PR's first commit), and replaces the text
between LATEST_CONTRIBUTION markers in README.md and README.pt-BR.md (when
present). Uses only the Python standard library.
"""

from __future__ import annotations

import html
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

OWNER = os.environ.get("PROFILE_OWNER", "EuFellipeLima")
TOKEN = os.environ.get("GITHUB_TOKEN", "")

START = "<!-- LATEST_CONTRIBUTION:START -->"
END = "<!-- LATEST_CONTRIBUTION:END -->"

API = "https://api.github.com"
CONVENTIONAL_RE = re.compile(
    r"^\s*(feat|fix|chore|ci|docs|refactor|test|perf|build|style|revert)"
    r"(?:\([^)]*\))?!?:\s*",
    re.IGNORECASE,
)
MAX_TITLE_LENGTH = 80

TARGETS = [
    {
        "path": Path("README.md"),
        "labels": {
            "feat": "a new feature",
            "fix": "a bug fix",
            "chore": "a maintenance chore",
            "ci": "a CI improvement",
            "docs": "a documentation update",
            "refactor": "a refactor",
            "test": "a test improvement",
            "perf": "a performance improvement",
            "build": "a build change",
            "style": "a formatting tweak",
            "revert": "a revert",
        },
        "default_label": "a change",
        "template": (
            "I contributed {label} to **[{repo_name}]({repo_url})**: "
            "[#{number} · {title}]({pr_url})."
        ),
        "fallback": (
            "Always happy to collaborate on open source. "
            "See my latest public activity below."
        ),
    },
    {
        "path": Path("README.pt-BR.md"),
        "labels": {
            "feat": "uma nova funcionalidade",
            "fix": "uma correção de bug",
            "chore": "uma tarefa de manutenção",
            "ci": "uma melhoria de CI",
            "docs": "uma atualização de documentação",
            "refactor": "uma refatoração",
            "test": "uma melhoria de testes",
            "perf": "uma melhoria de performance",
            "build": "uma mudança de build",
            "style": "um ajuste de formatação",
            "revert": "um revert",
        },
        "default_label": "uma alteração",
        "template": (
            "Contribuí com {label} no **[{repo_name}]({repo_url})**: "
            "[#{number} · {title}]({pr_url})."
        ),
        "fallback": (
            "Sempre aberto a colaborar em open source. "
            "Veja minha atividade pública mais recente abaixo."
        ),
    },
]


def api_get(url: str):
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "profile-readme-bot",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    if TOKEN:
        req.add_header("Authorization", f"Bearer {TOKEN}")
    with urllib.request.urlopen(req, timeout=30) as response:
        return json.load(response)


def split_prefix(message: str):
    first_line = message.strip().splitlines()[0].strip() if message.strip() else ""
    match = CONVENTIONAL_RE.match(first_line)
    if not match:
        return None, first_line
    return match.group(1).lower(), first_line[match.end():].strip()


def find_latest_external_pr():
    query = f"author:{OWNER} is:pr archived:false"
    url = (
        f"{API}/search/issues?q={urllib.parse.quote(query)}"
        "&sort=created&order=desc&per_page=50"
    )
    results = api_get(url).get("items", [])
    for item in results:
        login = (item.get("user") or {}).get("login", "")
        repo_full = item.get("repository_url", "").rsplit("/repos/", 1)[-1]
        if login.lower() != OWNER.lower() or not repo_full:
            continue
        if repo_full.split("/", 1)[0].lower() == OWNER.lower():
            continue  # skip PRs in the owner's own repositories
        pull = item.get("pull_request") or {}
        if item.get("state") == "closed" and not pull.get("merged_at"):
            continue  # skip PRs closed without merging
        return item, repo_full
    return None, None


def resolve_kind_and_title(item):
    title = re.sub(r"\s+", " ", item.get("title", "")).strip()
    kind, cleaned = split_prefix(title)
    if kind:
        return kind, cleaned or title

    commits_url = (item.get("pull_request") or {}).get("url")
    if commits_url:
        try:
            commits = api_get(f"{commits_url}/commits?per_page=100")
        except Exception:
            commits = []
        for commit in commits:
            kind, _ = split_prefix((commit.get("commit") or {}).get("message", ""))
            if kind:
                return kind, title
    return None, title


def escape_link_text(text: str) -> str:
    text = html.escape(re.sub(r"\s+", " ", text).strip(), quote=False)
    return text.replace("\\", "\\\\").replace("[", "\\[").replace("]", "\\]")


def shorten_title(title: str, limit: int = MAX_TITLE_LENGTH) -> str:
    if len(title) <= limit:
        return title
    return title[: limit - 1].rstrip() + "…"


def format_sentence(target: dict, item, repo_full, kind, title) -> str:
    if not item:
        return target["fallback"]

    label = target["labels"].get(kind, target["default_label"])
    repo_name = repo_full.split("/", 1)[1]
    repo_url = f"https://github.com/{repo_full}"
    pr_url = item.get("html_url") or f"{repo_url}/pull/{item.get('number')}"
    return target["template"].format(
        label=label,
        repo_name=escape_link_text(repo_name),
        repo_url=repo_url,
        number=item.get("number"),
        title=escape_link_text(shorten_title(title)),
        pr_url=pr_url,
    )


def main() -> int:
    existing = [t for t in TARGETS if t["path"].is_file()]
    if not existing:
        print("No target README files found.", file=sys.stderr)
        return 1

    pattern = re.compile(re.escape(START) + r".*?" + re.escape(END), re.DOTALL)
    for target in existing:
        text = target["path"].read_text(encoding="utf-8")
        if not pattern.search(text):
            print(f"LATEST_CONTRIBUTION markers not found in {target['path']}", file=sys.stderr)
            return 1

    item, repo_full = find_latest_external_pr()
    kind, title = resolve_kind_and_title(item) if item else (None, "")

    for target in existing:
        path = target["path"]
        text = path.read_text(encoding="utf-8")
        sentence = format_sentence(target, item, repo_full, kind, title)
        updated = pattern.sub(lambda _: f"{START}\n{sentence}\n{END}", text, count=1)
        if updated == text:
            print(f"{path}: already up to date.")
        else:
            path.write_text(updated, encoding="utf-8")
            print(f"{path}: {sentence}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
