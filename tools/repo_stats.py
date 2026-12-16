#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Query stars, commit history, and releases for a GitHub repository.

The commit dates and count describe the repository's default branch history.
Release totals count the records returned by GitHub's Releases API (not tags).
Stdlib only; a GitHub token is optional for public repositories but increases
API rate limits.

Usage:
  uv run tools/repo_stats.py https://github.com/owner/repo
  uv run tools/repo_stats.py git@github.com:owner/repo.git --json
  uv run tools/repo_stats.py owner/repo

Auth: --token > GITHUB_TOKEN / GH_TOKEN > `gh auth token` > anonymous.
"""

from __future__ import annotations

import argparse
from datetime import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

API = "https://api.github.com"
PER_PAGE = 100
LINK_REL = re.compile(r'<([^>]+)>;\s*rel="([^"]+)"')
OWNER_REPO = re.compile(r"^([A-Za-z0-9](?:[A-Za-z0-9-]{0,37})?)/([A-Za-z0-9_.-]+)$")


class RepoStatsError(RuntimeError):
    """An invalid repository or failed GitHub API request."""


class ApiError(RepoStatsError):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


def parse_repo(value: str) -> str:
    """Normalize a GitHub HTTPS/SSH repository URL or owner/repo value."""
    value = value.strip()
    if "://" in value:
        parsed = urllib.parse.urlsplit(value)
        if parsed.scheme not in {"http", "https", "ssh"} or parsed.hostname not in {
            "github.com", "www.github.com",
        }:
            raise RepoStatsError("provide a repository URL hosted on github.com")
        path = parsed.path.strip("/")
    elif value.startswith("git@github.com:"):
        path = value.removeprefix("git@github.com:").strip("/")
    else:
        path = value.strip("/")

    parts = path.split("/")
    if len(parts) != 2:
        raise RepoStatsError("expected a GitHub repository URL like https://github.com/owner/repo")
    owner, repo = parts
    if repo.endswith(".git"):
        repo = repo[:-4]
    match = OWNER_REPO.fullmatch(f"{owner}/{repo}")
    if not match:
        raise RepoStatsError("repository URL contains an invalid owner or repository name")
    return f"{match.group(1)}/{match.group(2)}"


def resolve_token(explicit: str | None) -> str | None:
    if explicit:
        return explicit
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        return token
    gh = shutil.which("gh")
    if gh:
        try:
            result = subprocess.run(
                [gh, "auth", "token"], capture_output=True, text=True, check=True,
            )
            token = result.stdout.strip()
            if token:
                return token
        except (subprocess.CalledProcessError, OSError):
            pass
    return None


def api_get(url: str, token: str | None) -> tuple[object, dict[str, str]]:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "repo-stats-cli",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.load(response), dict(response.headers)
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", "replace")[:400]
        hint = " (check repository visibility and token access)" if error.code == 404 else ""
        if error.code == 403:
            hint = " (GitHub API rate limit or token permissions)"
        raise ApiError(error.code, f"GitHub API {error.code}{hint}: {detail}") from error
    except urllib.error.URLError as error:
        raise RepoStatsError(f"cannot reach GitHub: {error.reason}") from error
    except TimeoutError as error:
        raise RepoStatsError("GitHub API request timed out") from error


def related_links(headers: dict[str, str]) -> dict[str, str]:
    return {relation: url for url, relation in LINK_REL.findall(headers.get("Link", ""))}


def collection_edges(
    url: str, first_page: list[dict], headers: dict[str, str], token: str | None,
) -> tuple[int, list[dict]]:
    """Return the exact collection count and its oldest/last page."""
    links = related_links(headers)
    last_url = links.get("last")
    if last_url:
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(last_url).query)
        last_page = int(query.get("page", ["1"])[0])
        if last_page == 1:
            return len(first_page), first_page
        last_rows, _ = api_get(last_url, token)
        if not isinstance(last_rows, list):
            raise RepoStatsError("GitHub returned an unexpected paginated response")
        return (last_page - 1) * PER_PAGE + len(last_rows), last_rows

    next_url = links.get("next")
    if not next_url:
        return len(first_page), first_page

    # GitHub normally sends a `last` link. Follow `next` as a fallback if it does not.
    count = len(first_page)
    last_rows = first_page
    while next_url:
        rows, page_headers = api_get(next_url, token)
        if not isinstance(rows, list):
            raise RepoStatsError("GitHub returned an unexpected paginated response")
        count += len(rows)
        last_rows = rows
        next_url = related_links(page_headers).get("next")
    return count, last_rows


def commit_date(commit: dict) -> str | None:
    details = commit.get("commit", {})
    value = (details.get("committer") or {}).get("date") or (details.get("author") or {}).get("date")
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date().isoformat()
    except ValueError:
        return value


def get_repo_stats(repo: str, token: str | None) -> dict[str, object]:
    safe_repo = "/".join(urllib.parse.quote(part, safe="") for part in repo.split("/"))
    metadata, _ = api_get(f"{API}/repos/{safe_repo}", token)
    if not isinstance(metadata, dict):
        raise RepoStatsError("GitHub returned unexpected repository metadata")

    branch = metadata.get("default_branch")
    result: dict[str, object] = {
        "repository": metadata.get("full_name", repo),
        "stars": metadata.get("stargazers_count"),
        "default_branch": branch,
        "first_commit_date": None,
        "total_commits": 0,
        "latest_commit_date": None,
        "total_releases": 0,
        "latest_release_name": None,
    }

    if branch:
        query = urllib.parse.urlencode({"sha": branch, "per_page": PER_PAGE})
        commits_url = f"{API}/repos/{safe_repo}/commits?{query}"
        try:
            commits, commit_headers = api_get(commits_url, token)
        except ApiError as error:
            if error.status != 409:  # GitHub uses 409 for an empty repository.
                raise
        else:
            if not isinstance(commits, list):
                raise RepoStatsError("GitHub returned an unexpected commits response")
            count, oldest_page = collection_edges(commits_url, commits, commit_headers, token)
            result["total_commits"] = count
            if commits:
                result["latest_commit_date"] = commit_date(commits[0])
            if oldest_page:
                result["first_commit_date"] = commit_date(oldest_page[-1])

    releases_url = f"{API}/repos/{safe_repo}/releases?{urllib.parse.urlencode({'per_page': PER_PAGE})}"
    releases, release_headers = api_get(releases_url, token)
    if not isinstance(releases, list):
        raise RepoStatsError("GitHub returned an unexpected releases response")
    release_count, _ = collection_edges(releases_url, releases, release_headers, token)
    result["total_releases"] = release_count
    if releases:
        latest = releases[0]
        result["latest_release_name"] = latest.get("name") or latest.get("tag_name")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Query GitHub stars, default-branch commits, and releases for one repository.",
        epilog="Auth: --token > GITHUB_TOKEN / GH_TOKEN > `gh auth token` > anonymous.",
    )
    parser.add_argument("repo_url", help="GitHub repository URL (HTTPS or SSH), or owner/repo")
    parser.add_argument("--token", help="GitHub API token (default: env or gh CLI token)")
    parser.add_argument("--json", action="store_true", help="print machine-readable JSON")
    args = parser.parse_args()

    try:
        repo = parse_repo(args.repo_url)
        stats = get_repo_stats(repo, resolve_token(args.token))
    except RepoStatsError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1

    if args.json:
        json.dump(stats, sys.stdout, ensure_ascii=False, indent=2)
        print()
        return 0

    print(f"Repository:          {stats['repository']}")
    print(f"Stars:               {stats['stars']}")
    print(f"Default branch:      {stats['default_branch'] or 'N/A'}")
    print(f"First commit date:   {stats['first_commit_date'] or 'N/A'}")
    print(f"Total commits:       {stats['total_commits']}")
    print(f"Latest commit date:  {stats['latest_commit_date'] or 'N/A'}")
    print(f"Total releases:      {stats['total_releases']}")
    print(f"Latest release:      {stats['latest_release_name'] or 'N/A'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
