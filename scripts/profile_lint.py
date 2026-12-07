#!/usr/bin/env python3
"""profile-lint: audit every public repo on a GitHub profile.

Checks the metadata a visitor sees first: description, topics,
license, README, and repos that were created but never pushed to.

Zero dependencies. Works with the standard library only.

Usage:
    python scripts/profile_lint.py <github-username>
    python scripts/profile_lint.py <github-username> --json
    GITHUB_TOKEN=ghp_... python scripts/profile_lint.py <user> --readme
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request

API = "https://api.github.com"

RULES = {
    "GH001": ("warn", "no description"),
    "GH002": ("warn", "no topics"),
    "GH003": ("warn", "no license"),
    "GH004": ("error", "repository is empty (no commits)"),
    "GH005": ("warn", "no README"),
}

VERSION = "0.2.0"
USER_AGENT = "profile-lint/" + VERSION + " (+https://github.com/Gamttae/agent-skill-profile-lint)"


class GitHubError(Exception):
    """Raised when the GitHub API cannot be queried."""


def _check_error_headers(exc, url):
    """Translate an HTTPError into a GitHubError with a useful message."""
    if exc.code == 404:
        return GitHubError("not found: " + url)
    if exc.code == 403:
        if exc.headers.get("X-RateLimit-Remaining") == "0":
            return GitHubError(
                "GitHub rate limit hit; pass a token with --token or GITHUB_TOKEN"
            )
        if exc.headers.get("Retry-After"):
            return GitHubError(
                "GitHub secondary rate limit hit; wait %s seconds and retry"
                % exc.headers["Retry-After"]
            )
    return GitHubError("GitHub API error %s for %s" % (exc.code, url))


def fetch_json(url, token=None):
    """GET a JSON URL, returning (data, headers)."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode("utf-8")), resp.headers
    except urllib.error.HTTPError as exc:
        raise _check_error_headers(exc, url)
    except urllib.error.URLError as exc:
        raise GitHubError("cannot reach GitHub: %s" % exc.reason)


def next_link(headers):
    """Return the rel="next" URL from a Link header, or None."""
    link = headers.get("Link") or ""
    for part in link.split(","):
        section = part.split(";")
        if len(section) < 2:
            continue
        params = [x.strip().replace(" ", "") for x in section[1:]]
        if 'rel="next"' in params or "rel=next" in params:
            return section[0].strip().strip("<>")
    return None


def iter_repos(user, token=None):
    """Yield every public repo owned by the user, following pagination."""
    url = "%s/users/%s/repos?per_page=100&type=owner&sort=full_name" % (API, user)
    while url:
        data, headers = fetch_json(url, token)
        for repo in data:
            yield repo
        url = next_link(headers)


def repo_is_empty(full_name, token=None):
    """True when the repo has no commits.

    The repo list reports size in whole KB, so a repo with less than
    1 KB of content shows size 0 without being empty, and GitHub
    reports default_branch even for repos with no commits. The only
    reliable emptiness signal is the commits endpoint, which answers
    409 for an empty repository.
    """
    req = urllib.request.Request(
        "%s/repos/%s/commits?per_page=1" % (API, full_name),
        headers={"User-Agent": USER_AGENT},
    )
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=20):
            return False
    except urllib.error.HTTPError as exc:
        if exc.code == 409:
            return True
        raise _check_error_headers(exc, full_name + " commits")
    except urllib.error.URLError as exc:
        raise GitHubError("cannot reach GitHub: %s" % exc.reason)


def has_readme(full_name, token=None):
    """True when the repo serves a README on its default branch.

    Returns None when the check itself fails (API error), so the
    caller can warn and continue the scan instead of dying.
    """
    req = urllib.request.Request(
        "%s/repos/%s/readme" % (API, full_name),
        headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"},
        method="HEAD",
    )
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=20):
            return True
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return False
        return None
    except urllib.error.URLError:
        return None


def lint_repo(repo):
    """Return the findings for one repo dict from the GitHub API.

    The empty-repo rule (GH004) is not decided here: size alone
    cannot tell an empty repo from a tiny one, so lint_profile
    confirms size-0 repos against the commits endpoint.
    """
    findings = []

    def add(rule):
        severity, message = RULES[rule]
        findings.append(
            {
                "repo": repo.get("name", "?"),
                "rule": rule,
                "severity": severity,
                "message": message,
            }
        )

    if not (repo.get("description") or "").strip():
        add("GH001")
    if not repo.get("topics"):
        add("GH002")
    if not repo.get("license"):
        add("GH003")
    return findings


def lint_profile(user, token=None, check_readme=False, include_forks=False,
                 include_profile_repo=False, skipped=None):
    """Audit a whole profile. Returns (repo_count, findings).

    The user's profile repo (named like the user) is skipped unless
    include_profile_repo is set: it conventionally has no About text or
    topics. When a list is passed as `skipped`, every check that could not
    run is appended to it as "<repo>: <rule>", so the caller can tell
    "no empty repos" from "not checked".
    """
    if skipped is None:
        skipped = []
    repo_count = 0
    findings = []
    for repo in iter_repos(user, token):
        if repo.get("fork") and not include_forks:
            continue
        if repo.get("archived"):
            continue
        if not include_profile_repo and (repo.get("name") or "").lower() == user.lower():
            continue
        repo_count += 1
        findings.extend(lint_repo(repo))
        if repo.get("size", 0) == 0:
            try:
                empty = repo_is_empty(repo.get("full_name", ""), token)
            except GitHubError as exc:
                print(
                    "profile-lint: warning: could not check %s for commits: %s"
                    % (repo.get("name", "?"), exc),
                    file=sys.stderr,
                )
                empty = False
                skipped.append("%s: GH004" % repo.get("name", "?"))
            if empty:
                severity, message = RULES["GH004"]
                findings.append(
                    {
                        "repo": repo.get("name", "?"),
                        "rule": "GH004",
                        "severity": severity,
                        "message": message,
                    }
                )
        if check_readme:
            readme = has_readme(repo.get("full_name", ""), token)
            if readme is None:
                skipped.append("%s: GH005" % repo.get("name", "?"))
                print(
                    "profile-lint: warning: README check failed for %s"
                    % repo.get("name", "?"),
                    file=sys.stderr,
                )
            elif not readme:
                severity, message = RULES["GH005"]
                findings.append(
                    {
                        "repo": repo.get("name", "?"),
                        "rule": "GH005",
                        "severity": severity,
                        "message": message,
                    }
                )
    return repo_count, findings


def render_text(user, repo_count, findings, skipped=()):
    """Render findings as an aligned table plus a one-line summary."""
    lines = []
    if findings:
        width = max(len(f["repo"]) for f in findings)
        for f in findings:
            lines.append(
                "%s  %s  %s  %s"
                % (f["repo"].ljust(width), f["rule"], f["severity"].ljust(5), f["message"])
            )
    clean = repo_count - len({f["repo"] for f in findings})
    lines.append(
        "%s: %d repos checked, %d clean, %d findings"
        % (user, repo_count, clean, len(findings))
    )
    if skipped:
        lines.append(
            "%d checks could not run (%s). Absence of GH004/GH005 for these repos is unknown."
            % (len(skipped), ", ".join(skipped))
        )
    return "\n".join(lines)


def summary_dict(user, repo_count, findings, skipped=()):
    """Machine-readable summary for --json output."""
    return {
        "user": user,
        "repos_checked": repo_count,
        "repos_clean": repo_count - len({f["repo"] for f in findings}),
        "findings": len(findings),
        "checks_skipped": len(skipped),
        "skipped": list(skipped),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="profile-lint",
        description="Audit a GitHub profile's public repos for missing metadata.",
    )
    parser.add_argument("user", help="GitHub username to audit")
    parser.add_argument("--json", action="store_true", help="emit findings as JSON")
    parser.add_argument(
        "--token",
        default=os.environ.get("GITHUB_TOKEN"),
        help="GitHub token (or set GITHUB_TOKEN)",
    )
    parser.add_argument(
        "--readme",
        action="store_true",
        help="also check each repo serves a README (one API call per repo)",
    )
    parser.add_argument(
        "--forks", action="store_true", help="include forked repos (skipped by default)"
    )
    parser.add_argument(
        "--include-profile-repo",
        action="store_true",
        help="also lint the repo named like the user (skipped by default)",
    )
    args = parser.parse_args(argv)
    skipped = []

    try:
        repo_count, findings = lint_profile(
            args.user,
            token=args.token,
            check_readme=args.readme,
            include_forks=args.forks,
            include_profile_repo=args.include_profile_repo,
            skipped=skipped,
        )
    except GitHubError as exc:
        print("profile-lint: %s" % exc, file=sys.stderr)
        return 2

    if args.json:
        print(
            json.dumps(
                {
                    "summary": summary_dict(args.user, repo_count, findings, skipped),
                    "findings": findings,
                },
                indent=2,
            )
        )
    else:
        print(render_text(args.user, repo_count, findings, skipped))
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
