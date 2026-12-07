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
    "default_branch": "main",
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
    "default_branch": "main",
    "fork": False,
    "archived": False,
}


def rules(findings):
    return sorted(f["rule"] for f in findings)


def http_error(code, headers=None):
    return urllib.error.HTTPError("u", code, "err", headers or {}, io.BytesIO(b""))


# --- lint_repo: one rule at a time -------------------------------------

def test_clean_repo_has_no_findings():
    assert profile_lint.lint_repo(CLEAN_REPO) == []


def test_missing_description():
    repo = dict(CLEAN_REPO, description=None)
    assert rules(profile_lint.lint_repo(repo)) == ["GH001"]


def test_blank_description_counts_as_missing():
    repo = dict(CLEAN_REPO, description="   ")
    assert rules(profile_lint.lint_repo(repo)) == ["GH001"]


def test_missing_topics():
    repo = dict(CLEAN_REPO, topics=[])
    assert rules(profile_lint.lint_repo(repo)) == ["GH002"]


def test_missing_license():
    repo = dict(CLEAN_REPO, license=None)
    assert rules(profile_lint.lint_repo(repo)) == ["GH003"]


def test_size_zero_alone_flags_nothing():
    # size is whole KB: a repo under 1 KB shows size 0 without being empty.
    assert profile_lint.lint_repo(dict(CLEAN_REPO, size=0)) == []


# --- repo_is_empty -------------------------------------------------------

def test_repo_is_empty_true_on_409():
    with mock.patch("urllib.request.urlopen", side_effect=http_error(409)):
        assert profile_lint.repo_is_empty("octo/messy") is True


def test_repo_is_empty_false_with_commits():
    with mock.patch("urllib.request.urlopen", return_value=mock.MagicMock()):
        assert profile_lint.repo_is_empty("octo/tidy") is False


def test_repo_is_empty_raises_on_other_errors():
    with mock.patch("urllib.request.urlopen", side_effect=http_error(500)):
        try:
            profile_lint.repo_is_empty("octo/x")
        except profile_lint.GitHubError as exc:
            assert "500" in str(exc)
        else:
            raise AssertionError("expected GitHubError")


# --- lint_profile: filtering and confirmations ----------------------------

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
        with mock.patch.object(profile_lint, "repo_is_empty", return_value=False):
            count, findings = profile_lint.lint_profile("octo", include_forks=True)
    assert count == 1
    assert rules(findings) == ["GH001", "GH002", "GH003"]


def test_size_zero_repo_with_commits_gets_no_gh004():
    # GitHub reports default_branch even for empty repos, so emptiness is
    # confirmed against the commits endpoint, not size or default_branch.
    repos = [dict(CLEAN_REPO, size=0)]
    with mock.patch.object(profile_lint, "iter_repos", fake_iter(repos)):
        with mock.patch.object(profile_lint, "repo_is_empty", return_value=False):
            _, findings = profile_lint.lint_profile("octo")
    assert findings == []


def test_confirmed_empty_repo_gets_gh004():
    repos = [dict(MESSY_REPO)]
    with mock.patch.object(profile_lint, "iter_repos", fake_iter(repos)):
        with mock.patch.object(profile_lint, "repo_is_empty", return_value=True):
            _, findings = profile_lint.lint_profile("octo")
    assert "GH004" in rules(findings)
    gh004 = [f for f in findings if f["rule"] == "GH004"][0]
    assert gh004["severity"] == "error"


def test_empty_check_failure_warns_and_continues(capsys):
    repos = [dict(MESSY_REPO)]
    with mock.patch.object(profile_lint, "iter_repos", fake_iter(repos)):
        with mock.patch.object(
            profile_lint, "repo_is_empty", side_effect=profile_lint.GitHubError("boom")
        ):
            _, findings = profile_lint.lint_profile("octo")
    assert "GH004" not in rules(findings)
    assert "warning" in capsys.readouterr().err


# --- has_readme ------------------------------------------------------------

def test_has_readme_true_on_200():
    with mock.patch("urllib.request.urlopen", return_value=mock.MagicMock()):
        assert profile_lint.has_readme("octo/tidy") is True


def test_has_readme_false_on_404():
    with mock.patch("urllib.request.urlopen", side_effect=http_error(404)):
        assert profile_lint.has_readme("octo/messy") is False


def test_has_readme_none_on_api_error():
    with mock.patch("urllib.request.urlopen", side_effect=http_error(500)):
        assert profile_lint.has_readme("octo/x") is None


def test_has_readme_none_on_network_error():
    with mock.patch(
        "urllib.request.urlopen",
        side_effect=urllib.error.URLError("down"),
    ):
        assert profile_lint.has_readme("octo/x") is None


def test_readme_check_adds_gh005():
    repos = [CLEAN_REPO]
    with mock.patch.object(profile_lint, "iter_repos", fake_iter(repos)):
        with mock.patch.object(profile_lint, "has_readme", return_value=False):
            _, findings = profile_lint.lint_profile("octo", check_readme=True)
    assert rules(findings) == ["GH005"]


def test_readme_check_failure_warns_and_continues(capsys):
    repos = [CLEAN_REPO]
    with mock.patch.object(profile_lint, "iter_repos", fake_iter(repos)):
        with mock.patch.object(profile_lint, "has_readme", return_value=None):
            _, findings = profile_lint.lint_profile("octo", check_readme=True)
    assert findings == []
    assert "warning" in capsys.readouterr().err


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
    with mock.patch("urllib.request.urlopen", side_effect=http_error(404)):
        try:
            profile_lint.fetch_json("https://api.github.com/users/nope/repos")
        except profile_lint.GitHubError as exc:
            assert "not found" in str(exc)
        else:
            raise AssertionError("expected GitHubError")


def test_rate_limit_message_mentions_token():
    err = http_error(403, {"X-RateLimit-Remaining": "0"})
    with mock.patch("urllib.request.urlopen", side_effect=err):
        try:
            profile_lint.fetch_json("https://api.github.com/users/octo/repos")
        except profile_lint.GitHubError as exc:
            assert "token" in str(exc)
        else:
            raise AssertionError("expected GitHubError")


def test_secondary_rate_limit_mentions_retry_after():
    err = http_error(403, {"Retry-After": "60"})
    with mock.patch("urllib.request.urlopen", side_effect=err):
        try:
            profile_lint.fetch_json("https://api.github.com/users/octo/repos")
        except profile_lint.GitHubError as exc:
            assert "60" in str(exc)
            assert "secondary" in str(exc)
        else:
            raise AssertionError("expected GitHubError")


def test_plain_403_reports_api_error():
    with mock.patch("urllib.request.urlopen", side_effect=http_error(403)):
        try:
            profile_lint.fetch_json("https://api.github.com/users/octo/repos")
        except profile_lint.GitHubError as exc:
            assert "403" in str(exc)
            assert "token" not in str(exc)
        else:
            raise AssertionError("expected GitHubError")


def test_network_failure_reports_unreachable():
    with mock.patch(
        "urllib.request.urlopen",
        side_effect=urllib.error.URLError("connection refused"),
    ):
        try:
            profile_lint.fetch_json("https://api.github.com/users/octo/repos")
        except profile_lint.GitHubError as exc:
            assert "cannot reach" in str(exc)
        else:
            raise AssertionError("expected GitHubError")


# --- output and exit codes -------------------------------------------------

def test_render_text_summary_counts_clean_repos():
    text = profile_lint.render_text("octo", 3, profile_lint.lint_repo(MESSY_REPO))
    assert "3 repos checked, 2 clean, 3 findings" in text
    assert "GH001" in text


def test_main_clean_profile_exits_zero(capsys):
    with mock.patch.object(profile_lint, "iter_repos", fake_iter([CLEAN_REPO])):
        code = profile_lint.main(["octo"])
    assert code == 0
    assert "1 repos checked, 1 clean, 0 findings" in capsys.readouterr().out


def test_main_messy_profile_exits_one(capsys):
    with mock.patch.object(profile_lint, "iter_repos", fake_iter([MESSY_REPO])):
        with mock.patch.object(profile_lint, "repo_is_empty", return_value=False):
            code = profile_lint.main(["octo"])
    assert code == 1


def test_main_json_output_has_summary_and_findings(capsys):
    with mock.patch.object(profile_lint, "iter_repos", fake_iter([MESSY_REPO])):
        with mock.patch.object(profile_lint, "repo_is_empty", return_value=False):
            profile_lint.main(["octo", "--json"])
    out = json.loads(capsys.readouterr().out)
    assert out["summary"] == {
        "user": "octo",
        "repos_checked": 1,
        "repos_clean": 0,
        "findings": 3,
        "checks_skipped": 0,
        "skipped": [],
    }
    assert {f["rule"] for f in out["findings"]} == {"GH001", "GH002", "GH003"}


def test_main_api_error_exits_two(capsys):
    def boom(user, token=None):
        raise profile_lint.GitHubError("not found")

    with mock.patch.object(profile_lint, "iter_repos", side_effect=boom):
        code = profile_lint.main(["nope"])
    assert code == 2
    assert "not found" in capsys.readouterr().err


def test_token_env_var_is_used(capsys):
    seen = {}

    def spy(user, token=None, check_readme=False, include_forks=False, **kw):
        seen["token"] = token
        return 0, []

    with mock.patch.object(profile_lint, "lint_profile", side_effect=spy):
        with mock.patch.dict("os.environ", {"GITHUB_TOKEN": "sekrit"}):
            profile_lint.main(["octo"])
    assert seen["token"] == "sekrit"


def test_main_passes_forks_and_readme_flags():
    seen = {}

    def spy(user, token=None, check_readme=False, include_forks=False, **kw):
        seen.update(check_readme=check_readme, include_forks=include_forks)
        return 0, []

    with mock.patch.object(profile_lint, "lint_profile", side_effect=spy):
        profile_lint.main(["octo", "--forks", "--readme"])
    assert seen == {"check_readme": True, "include_forks": True}


# --- v0.2.0 additions ------------------------------------------------------

def test_version_matches_pyproject_and_user_agent():
    toml = (Path(__file__).resolve().parent.parent / "pyproject.toml").read_text()
    assert 'version = "%s"' % profile_lint.VERSION in toml
    assert profile_lint.USER_AGENT.startswith("profile-lint/" + profile_lint.VERSION + " ")


def test_next_link_ignores_extra_params_and_spacing():
    class Headers(dict):
        pass

    h = Headers(Link='<https://api.github.com/x?page=2>; rel="next"; title="more", <https://api.github.com/x?page=9>; rel="last"')
    assert profile_lint.next_link(h) == "https://api.github.com/x?page=2"
    h = Headers(Link='<https://api.github.com/x?page=1>; rel="prev"')
    assert profile_lint.next_link(h) is None


def test_skipped_checks_are_reported_in_text_and_json(capsys):
    repos = [dict(MESSY_REPO, name="shaky")]
    with mock.patch.object(profile_lint, "iter_repos", fake_iter(repos)):
        with mock.patch.object(
            profile_lint, "repo_is_empty", side_effect=profile_lint.GitHubError("limit")
        ):
            profile_lint.main(["octo"])
            text = capsys.readouterr().out
            profile_lint.main(["octo", "--json"])
            data = json.loads(capsys.readouterr().out)
    assert "1 checks could not run (shaky: GH004)" in text
    assert data["summary"]["checks_skipped"] == 1
    assert data["summary"]["skipped"] == ["shaky: GH004"]


def test_no_skipped_line_when_everything_ran():
    assert "could not run" not in profile_lint.render_text("octo", 1, [])
    assert profile_lint.summary_dict("octo", 1, [])["checks_skipped"] == 0


def test_profile_repo_is_skipped_unless_asked():
    repos = [dict(MESSY_REPO, name="octo"), CLEAN_REPO]
    with mock.patch.object(profile_lint, "iter_repos", fake_iter(repos)):
        with mock.patch.object(profile_lint, "repo_is_empty", return_value=False):
            count, findings = profile_lint.lint_profile("Octo")
            count2, findings2 = profile_lint.lint_profile("octo", include_profile_repo=True)
    assert count == 1 and findings == []
    assert count2 == 2 and findings2
