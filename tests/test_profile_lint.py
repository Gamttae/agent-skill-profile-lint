"""Tests for profile-lint: every rule, pagination, output, exit codes."""

import io
import json
import sys
import urllib.error
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import profile_lint  # noqa: E402

CLEAN_REPO = {
    "name": "tidy",
    "full_name": "octo/tidy",
    "description": "A tidy repo",
    "topics": ["python"],
    "license": {"spdx_id": "MIT"},
    "size": 42,
    "fork": False,
    "archived": False,
}

MESSY_REPO = {
    "name": "messy",
    "full_name": "octo/messy",
    "description": "",
    "topics": [],
    "license": None,
    "size": 0,
    "fork": False,
    "archived": False,
}


def rules(findings):
    return sorted(f["rule"] for f in findings)


# --- lint_repo: one rule at a time -------------------------------------

def test_clean_repo_has_no_findings():
    assert profile_lint.lint_repo(CLEAN_REPO) == []


def test_missing_description():
    repo = dict(CLEAN_REPO, description=None)
    assert rules(profile_lint.lint_repo(repo)) == ["PL001"]


def test_blank_description_counts_as_missing():
    repo = dict(CLEAN_REPO, description="   ")
    assert rules(profile_lint.lint_repo(repo)) == ["PL001"]


def test_missing_topics():
    repo = dict(CLEAN_REPO, topics=[])
    assert rules(profile_lint.lint_repo(repo)) == ["PL002"]


def test_missing_license():
    repo = dict(CLEAN_REPO, license=None)
    assert rules(profile_lint.lint_repo(repo)) == ["PL003"]


def test_empty_repo_is_an_error():
    findings = profile_lint.lint_repo(dict(CLEAN_REPO, size=0))
    assert rules(findings) == ["PL004"]
    assert findings[0]["severity"] == "error"


def test_messy_repo_reports_every_gap():
    assert rules(profile_lint.lint_repo(MESSY_REPO)) == [
        "PL001",
        "PL002",
        "PL003",
        "PL004",
    ]


def test_readme_check_adds_pl005():
    with mock.patch.object(profile_lint, "has_readme", return_value=False):
        findings = profile_lint.lint_repo(CLEAN_REPO, check_readme=True)
    assert rules(findings) == ["PL005"]


# --- lint_profile: filtering -------------------------------------------

def fake_iter(repos):
    return lambda user, token=None: iter(repos)


def test_forks_and_archived_are_skipped():
    repos = [
        dict(MESSY_REPO, name="a-fork", fork=True),
        dict(MESSY_REPO, name="old", archived=True),
        CLEAN_REPO,
    ]
    with mock.patch.object(profile_lint, "iter_repos", fake_iter(repos)):
        count, findings = profile_lint.lint_profile("octo")
    assert count == 1
    assert findings == []


def test_forks_included_with_flag():
    repos = [dict(MESSY_REPO, name="a-fork", fork=True)]
    with mock.patch.object(profile_lint, "iter_repos", fake_iter(repos)):
        count, findings = profile_lint.lint_profile("octo", include_forks=True)
    assert count == 1
    assert len(findings) == 4


# --- pagination ----------------------------------------------------------

def test_next_link_parses_rel_next():
    class Headers(dict):
        def get(self, key, default=None):
            if key == "Link":
                return '<https://api.github.com/x?page=2>; rel="next", <https://api.github.com/x?page=5>; rel="last"'
            return default

    assert profile_lint.next_link(Headers()) == "https://api.github.com/x?page=2"


def test_next_link_absent():
    assert profile_lint.next_link({}) is None


def test_iter_repos_follows_pages():
    pages = {
        "first": ([{"name": "a"}], '<x?page=2>; rel="next"'),
        "second": ([{"name": "b"}], ""),
    }

    def fake_fetch(url, token=None):
        if "page=2" in url:
            data, link = pages["second"]
        else:
            data, link = pages["first"]
        headers = {"Link": link} if link else {}
        return data, headers

    with mock.patch.object(profile_lint, "fetch_json", side_effect=fake_fetch):
        names = [r["name"] for r in profile_lint.iter_repos("octo")]
    assert names == ["a", "b"]


# --- fetch_json errors ----------------------------------------------------

def test_fetch_json_404_raises_github_error():
    err = urllib.error.HTTPError("u", 404, "nf", {}, io.BytesIO(b""))
    with mock.patch("urllib.request.urlopen", side_effect=err):
        try:
            profile_lint.fetch_json("https://api.github.com/users/nope/repos")
        except profile_lint.GitHubError as exc:
            assert "not found" in str(exc)
        else:
            raise AssertionError("expected GitHubError")


def test_rate_limit_message_mentions_token():
    err = urllib.error.HTTPError(
        "u", 403, "forbidden", {"X-RateLimit-Remaining": "0"}, io.BytesIO(b"")
    )
    with mock.patch("urllib.request.urlopen", side_effect=err):
        try:
            profile_lint.fetch_json("https://api.github.com/users/octo/repos")
        except profile_lint.GitHubError as exc:
            assert "token" in str(exc)
        else:
            raise AssertionError("expected GitHubError")


# --- output and exit codes -------------------------------------------------

def test_render_text_summary_counts_clean_repos():
    text = profile_lint.render_text("octo", 3, profile_lint.lint_repo(MESSY_REPO))
    assert "3 repos checked, 2 clean, 4 findings" in text
    assert "PL001" in text


def test_main_clean_profile_exits_zero(capsys):
    with mock.patch.object(profile_lint, "iter_repos", fake_iter([CLEAN_REPO])):
        code = profile_lint.main(["octo"])
    assert code == 0
    assert "1 repos checked, 1 clean, 0 findings" in capsys.readouterr().out


def test_main_messy_profile_exits_one(capsys):
    with mock.patch.object(profile_lint, "iter_repos", fake_iter([MESSY_REPO])):
        code = profile_lint.main(["octo"])
    assert code == 1


def test_main_json_output(capsys):
    with mock.patch.object(profile_lint, "iter_repos", fake_iter([MESSY_REPO])):
        profile_lint.main(["octo", "--json"])
    findings = json.loads(capsys.readouterr().out)
    assert {f["rule"] for f in findings} == {"PL001", "PL002", "PL003", "PL004"}


def test_main_api_error_exits_two(capsys):
    def boom(user, token=None):
        raise profile_lint.GitHubError("not found")

    with mock.patch.object(profile_lint, "iter_repos", side_effect=boom):
        code = profile_lint.main(["nope"])
    assert code == 2
    assert "not found" in capsys.readouterr().err


def test_token_env_var_is_used(capsys):
    seen = {}

    def spy(user, token=None):
        seen["token"] = token
        return iter([])

    with mock.patch.object(profile_lint, "iter_repos", side_effect=spy):
        with mock.patch.dict("os.environ", {"GITHUB_TOKEN": "sekrit"}):
            profile_lint.main(["octo"])
    assert seen["token"] == "sekrit"
