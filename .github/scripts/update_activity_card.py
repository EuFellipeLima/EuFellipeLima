#!/usr/bin/env python3
"""Generate the recent public activity card shown in the profile READMEs.

Reads the profile owner's public GitHub events, formats the latest relevant
entries (pull requests, issues, pushes, reviews, releases and comments) and
writes a self-contained SVG card. Supports English and Brazilian Portuguese
through --lang. Uses only the Python standard library so the GitHub Actions
workflow does not depend on external rendering actions.

Set GITHUB_TOKEN in the environment for authenticated API requests.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

OWNER = os.environ.get("PROFILE_OWNER", "EuFellipeLima")
TOKEN = os.environ.get("GITHUB_TOKEN", "")
API = "https://api.github.com"

DEFAULT_LANG = "en"
DEFAULT_OUTPUTS = {
    "en": Path("metrics.activity.svg"),
    "pt-BR": Path("metrics.activity.pt-BR.svg"),
}
DEFAULT_LIMIT = 6
MAX_EVENT_PAGES = 3
PER_PAGE = 100

MONTHS_PT = {
    1: "jan",
    2: "fev",
    3: "mar",
    4: "abr",
    5: "mai",
    6: "jun",
    7: "jul",
    8: "ago",
    9: "set",
    10: "out",
    11: "nov",
    12: "dez",
}

# Mirrors the activity filter previously configured in the workflow.
ALLOWED_KINDS = {"pr", "issue", "push", "review", "release", "comment"}

# kind -> (badge label, badge colour)
BADGES = {
    "pr": ("PR", "#1f6feb"),
    "issue": ("ISSUE", "#8957e5"),
    "push": ("PUSH", "#238636"),
    "review": ("REVIEW", "#bf8700"),
    "comment": ("COMMENT", "#6e7781"),
    "release": ("RELEASE", "#da3633"),
}

WIDTH = 640
HEADER_HEIGHT = 56
ROW_HEIGHT = 36
BOTTOM_PADDING = 12
TEXT_LIMIT = 74


def api_get(path: str):
    url = path if path.startswith("https://") else f"{API}{path}"
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "profile-readme-card-builder",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    if TOKEN:
        request.add_header("Authorization", f"Bearer {TOKEN}")
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


class ApiClient:
    def __init__(self):
        self._cache: dict[str, object] = {}

    def get(self, path: str):
        if path not in self._cache:
            self._cache[path] = api_get(path)
        return self._cache[path]

    def commit_summary(self, repo: str, sha: str) -> str:
        if not repo or not sha:
            return ""
        try:
            data = self.get(f"/repos/{repo}/commits/{sha}")
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, ValueError):
            return ""
        message = ((data.get("commit") or {}).get("message") or "").strip()
        return message.splitlines()[0].strip() if message else ""

    def pull_title(self, repo: str, number) -> str:
        if not repo or not number:
            return ""
        try:
            data = self.get(f"/repos/{repo}/pulls/{number}")
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, ValueError):
            return ""
        return str(data.get("title") or "").strip()


def fetch_events(owner: str, client: ApiClient):
    seen = set()
    events = []
    for page in range(1, MAX_EVENT_PAGES + 1):
        query = urllib.parse.urlencode({"per_page": PER_PAGE, "page": page})
        batch = client.get(f"/users/{urllib.parse.quote(owner)}/events/public?{query}")
        if not isinstance(batch, list) or not batch:
            break
        for event in batch:
            event_id = event.get("id")
            if event_id in seen:
                continue
            seen.add(event_id)
            events.append(event)
        if len(batch) < PER_PAGE:
            break
    events.sort(key=lambda item: item.get("created_at", ""), reverse=True)
    return events


def kind_for(event_type: str) -> str | None:
    return {
        "PullRequestEvent": "pr",
        "IssuesEvent": "issue",
        "PushEvent": "push",
        "PullRequestReviewEvent": "review",
        "ReleaseEvent": "release",
        "IssueCommentEvent": "comment",
        "PullRequestReviewCommentEvent": "comment",
        "CommitCommentEvent": "comment",
    }.get(event_type)


def clean_text(value) -> str:
    if value is None:
        return ""
    text = " ".join(str(value).split())
    return text.encode("utf-8", "ignore").decode("utf-8")


def truncate(text: str, limit: int) -> str:
    if limit <= 1:
        return ""
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def format_event(event: dict, client: ApiClient, lang: str):
    event_type = event.get("type", "")
    kind = kind_for(event_type)
    if kind is None:
        return None

    pt = lang == "pt-BR"
    payload = event.get("payload") or {}
    repo_full = ((event.get("repo") or {}).get("name") or "").strip()
    repo = repo_full.split("/", 1)[-1] if repo_full else "GitHub"
    detail = ""

    if event_type == "PullRequestEvent":
        number = payload.get("number") or (payload.get("pull_request") or {}).get("number")
        action = str(payload.get("action") or "updated").lower()
        pull = payload.get("pull_request") or {}
        merged = bool(pull.get("merged")) or action == "merged"
        if action == "closed" and merged:
            action = "merged"
        if pt:
            label = {
                "opened": "Abriu",
                "closed": "Fechou",
                "reopened": "Reabriu",
                "merged": "Mesclou",
            }.get(action, "Atualizou")
            detail = f"{label} o PR #{number}" if number else f"{label} um pull request"
        else:
            label = {
                "opened": "Opened",
                "closed": "Closed",
                "reopened": "Reopened",
                "merged": "Merged",
            }.get(action, "Updated")
            detail = f"{label} PR #{number}" if number else f"{label} a pull request"
        title = client.pull_title(repo_full, number)
        if not title:
            title = ((pull.get("head") or {}).get("ref") or "").strip()
        if title:
            detail = f"{detail} · {title}"

    elif event_type == "IssuesEvent":
        issue = payload.get("issue") or {}
        number = issue.get("number") or payload.get("number")
        action = str(payload.get("action") or "updated").lower()
        if pt:
            label = {"opened": "Abriu", "closed": "Fechou", "reopened": "Reabriu"}.get(
                action, "Atualizou"
            )
            detail = f"{label} a issue #{number}" if number else f"{label} uma issue"
        else:
            label = {"opened": "Opened", "closed": "Closed", "reopened": "Reopened"}.get(
                action, "Updated"
            )
            detail = f"{label} issue #{number}" if number else f"{label} an issue"
        title = clean_text(issue.get("title"))
        if title:
            detail = f"{detail} · {title}"

    elif event_type == "PushEvent":
        ref = str(payload.get("ref") or "")
        branch = ref.split("/", 2)[-1] if ref.startswith("refs/") else ref
        branch = branch or ("um branch" if pt else "a branch")
        detail = f"Push para {branch}" if pt else f"Pushed to {branch}"
        message = ""
        commits = payload.get("commits")
        if isinstance(commits, list) and commits:
            message = clean_text(((commits[-1] or {}).get("message") or "").splitlines()[0])
        else:
            head = str(payload.get("head") or "")
            message = clean_text(client.commit_summary(repo_full, head))
        if message:
            detail = f"{detail} · {message}"

    elif event_type == "PullRequestReviewEvent":
        review = payload.get("review") or {}
        number = (payload.get("pull_request") or {}).get("number") or payload.get("number")
        state = str(review.get("state") or "commented").lower()
        if pt:
            forms = {
                "approved": ("Aprovou o PR", "Aprovou um pull request"),
                "changes_requested": (
                    "Pediu mudanças no PR",
                    "Pediu mudanças em um pull request",
                ),
                "commented": ("Revisou o PR", "Revisou um pull request"),
            }
            full, generic = forms.get(state, ("Revisou o PR", "Revisou um pull request"))
        else:
            forms = {
                "approved": ("Approved PR", "Approved a pull request"),
                "changes_requested": (
                    "Requested changes on PR",
                    "Requested changes on a pull request",
                ),
                "commented": ("Reviewed PR", "Reviewed a pull request"),
            }
            full, generic = forms.get(state, ("Reviewed PR", "Reviewed a pull request"))
        detail = f"{full} #{number}" if number else generic
        title = client.pull_title(repo_full, number)
        if title:
            detail = f"{detail} · {title}"

    elif event_type == "IssueCommentEvent":
        issue = payload.get("issue") or {}
        number = issue.get("number") or payload.get("number")
        if pt:
            detail = f"Comentou na issue #{number}" if number else "Comentou em uma issue"
        else:
            detail = f"Commented on issue #{number}" if number else "Commented on an issue"
        title = clean_text(issue.get("title"))
        if title:
            detail = f"{detail} · {title}"

    elif event_type == "PullRequestReviewCommentEvent":
        number = (payload.get("pull_request") or {}).get("number") or payload.get("number")
        if pt:
            detail = (
                f"Comentou no PR #{number}" if number else "Comentou em um pull request"
            )
        else:
            detail = (
                f"Commented on PR #{number}" if number else "Commented on a pull request"
            )
        title = client.pull_title(repo_full, number)
        if title:
            detail = f"{detail} · {title}"

    elif event_type == "CommitCommentEvent":
        comment = payload.get("comment") or {}
        sha = str(comment.get("commit_id") or payload.get("sha") or "")[:7]
        if pt:
            detail = f"Comentou no commit {sha}" if sha else "Comentou em um commit"
        else:
            detail = f"Commented on commit {sha}" if sha else "Commented on a commit"

    elif event_type == "ReleaseEvent":
        release = payload.get("release") or {}
        name = clean_text(release.get("name") or release.get("tag_name"))
        if pt:
            detail = f"Publicou a release {name}" if name else "Publicou uma release"
        else:
            detail = f"Published release {name}" if name else "Published a release"

    if not detail:
        return None

    created_at = event.get("created_at") or ""
    return {
        "kind": kind,
        "repo": clean_text(repo),
        "detail": clean_text(detail),
        "created_at": created_at,
    }


def format_date(value: str, lang: str) -> str:
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return ""
    now = datetime.now(timezone.utc)
    if lang == "pt-BR":
        label = f"{moment.day} {MONTHS_PT[moment.month]}"
        if moment.year != now.year:
            label = f"{label} {moment.year}"
        return label
    label = f"{moment.strftime('%b')} {moment.day}"
    if moment.year != now.year:
        label = f"{label}, {moment.year}"
    return label


def collect_activities(events, client: ApiClient, limit: int, lang: str):
    activities = []
    seen_threads = set()
    for event in events:
        actor = ((event.get("actor") or {}).get("login") or "").lower()
        if actor and actor != OWNER.lower():
            continue
        kind = kind_for(event.get("type", ""))
        if kind is None:
            continue
        payload = event.get("payload") or {}
        repo_full = str((event.get("repo") or {}).get("name") or "")
        # Keep the latest event per PR/issue so an opened PR followed by its
        # merge does not show up twice in the card.
        if kind in ("pr", "issue"):
            number = payload.get("number") or (payload.get("pull_request") or {}).get("number")
            if kind == "issue":
                number = number or (payload.get("issue") or {}).get("number")
            if number:
                key = (kind, repo_full, number)
                if key in seen_threads:
                    continue
                seen_threads.add(key)
        activity = format_event(event, client, lang)
        if not activity:
            continue
        activities.append(activity)
        if len(activities) >= limit:
            break
    return activities


def render_card(activities, owner: str, lang: str) -> str:
    height = HEADER_HEIGHT + max(1, len(activities)) * ROW_HEIGHT + BOTTOM_PADDING
    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{height}" '
        f'viewBox="0 0 {WIDTH} {height}" role="img">',
        "  <defs>",
        f'    <clipPath id="content-clip"><rect x="88" y="0" width="474" height="{height}" /></clipPath>',
        "  </defs>",
        f'  <rect x="1" y="1" width="{WIDTH - 2}" height="{height - 2}" rx="16" '
        'fill="#161b22" stroke="#30363d" stroke-width="1.5" />',
        f'  <g font-family="-apple-system, BlinkMacSystemFont, \'Segoe UI\', Roboto, Helvetica, Arial, sans-serif">',
        '    <rect x="20" y="14" width="28" height="28" rx="8" fill="#21262d" stroke="#30363d" />',
        '    <polyline points="26,28 30,28 33,21 37,35 40,25 42,28" fill="none" '
        'stroke="#58a6ff" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" />',
        '    <text x="58" y="33.5" fill="#f0f6fc" font-size="16" font-weight="600">'
        + ("Atividade recente" if lang == "pt-BR" else "Recent activity")
        + "</text>",
        f'    <text x="{WIDTH - 20}" y="33.5" text-anchor="end" fill="#8b949e" font-size="12">@{html.escape(owner)}</text>',
        f'    <line x1="20" y1="54.5" x2="{WIDTH - 20}" y2="54.5" stroke="#21262d" stroke-width="1" />',
    ]

    if not activities:
        center_y = HEADER_HEIGHT + ROW_HEIGHT // 2 + 5
        empty_label = (
            "Nenhuma atividade pública recente"
            if lang == "pt-BR"
            else "No recent public activity"
        )
        lines.append(
            f'    <text x="{WIDTH // 2}" y="{center_y}" text-anchor="middle" '
            f'fill="#8b949e" font-size="13">{empty_label}</text>'
        )
    else:
        for index, activity in enumerate(activities):
            row_top = HEADER_HEIGHT + index * ROW_HEIGHT
            center_y = row_top + ROW_HEIGHT / 2
            badge_label, badge_color = BADGES[activity["kind"]]
            repo = truncate(activity["repo"], 28)
            detail_limit = max(12, TEXT_LIMIT - len(repo) - 3)
            detail = truncate(activity["detail"], detail_limit)
            date_label = format_date(activity["created_at"], lang)

            if index:
                lines.append(
                    f'    <line x1="20" y1="{row_top}" x2="{WIDTH - 20}" y2="{row_top}" '
                    'stroke="#21262d" stroke-width="1" />'
                )
            lines.extend(
                [
                    f'    <rect x="20" y="{center_y - 10:.1f}" width="56" height="20" rx="10" fill="{badge_color}" />',
                    f'    <text x="48" y="{center_y + 3.4:.1f}" text-anchor="middle" fill="#ffffff" '
                    f'font-size="9.5" font-weight="700" letter-spacing="0.4">{badge_label}</text>',
                    f'    <text x="88" y="{center_y + 4.5:.1f}" font-size="13" clip-path="url(#content-clip)">'
                    f'<tspan font-weight="600" fill="#f0f6fc">{html.escape(repo)}</tspan>'
                    f'<tspan fill="#8b949e"> · {html.escape(detail)}</tspan></text>',
                    f'    <text x="{WIDTH - 20}" y="{center_y + 4.2:.1f}" text-anchor="end" '
                    f'fill="#8b949e" font-size="12">{html.escape(date_label)}</text>',
                ]
            )

    lines.extend(["  </g>", "</svg>", ""])
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--lang",
        choices=tuple(DEFAULT_OUTPUTS),
        default=DEFAULT_LANG,
        help=f"card language (default: {DEFAULT_LANG})",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="output SVG path (default depends on language)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=DEFAULT_LIMIT,
        help=f"maximum events to show (default: {DEFAULT_LIMIT})",
    )
    args = parser.parse_args()
    if args.limit < 1:
        parser.error("--limit must be at least 1")

    client = ApiClient()
    try:
        events = fetch_events(OWNER, client)
        activities = collect_activities(events, client, args.limit, args.lang)
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, ValueError) as error:
        print(f"Failed to fetch GitHub activity: {error}", file=sys.stderr)
        return 1

    svg = render_card(activities, OWNER, args.lang)
    out_path = args.out or DEFAULT_OUTPUTS[args.lang]
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if out_path.is_file() and out_path.read_text(encoding="utf-8") == svg:
        print(f"{out_path}: already up to date ({len(activities)} events).")
        return 0
    out_path.write_text(svg, encoding="utf-8")
    print(f"{out_path}: wrote {len(activities)} events.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
