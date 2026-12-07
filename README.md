# agent-skill-profile-lint

A portable agent skill for auditing a GitHub profile the way a
visitor sees it: repos with no description, no topics, no license,
no README, and repos that were created but never pushed to. It
works in Claude Code, Codex, and Gemini CLI as a skill, and in
ChatGPT or Gemini chat as a pasted playbook.

Profiles go stale one repo at a time: a side project pushed in a
hurry, a fork that never got an About line, a repo created from
the web UI that never received its first push. This skill lists
every gap in one table.

## Install

```bash
git clone https://github.com/Gamttae/agent-skill-profile-lint.git
```

Then copy the directory into your agent's skills folder (same `SKILL.md`
format works in all of them):

```bash
cp -r agent-skill-profile-lint ~/.claude/skills/profile-lint   # Claude Code
cp -r agent-skill-profile-lint ~/.codex/skills/profile-lint    # Codex
cp -r agent-skill-profile-lint ~/.gemini/skills/profile-lint   # Gemini CLI
```

Or run it directly, with no install and no dependencies:

```bash
python scripts/profile_lint.py <github-username>
```

## Usage

```bash
python scripts/profile_lint.py octocat
```

```
old-project     GH001  warn   no description
empty-shell     GH004  error  repository is empty (no commits)
octocat: 12 repos checked, 10 clean, 2 findings
```

Options:

- `--json` — findings as JSON with a summary block, for piping
  into other tools.
- `--readme` — also check that each repo serves a README. This
  costs one API call per repo, and unauthenticated runs share
  GitHub's 60-requests-per-hour budget, so on a large profile pass
  `--token` / `GITHUB_TOKEN`.
- `--forks` — include forks (skipped by default).
- `--include-profile-repo` — also lint the repo named like the user. It is skipped by default because a profile repo
  conventionally has no About text or topics.
- `--token` / `GITHUB_TOKEN` — a GitHub token, for private rate
  limits.

Exit code is `1` when any finding exists and `0` when the profile
is clean, so it works as a CI gate. Exit code `2` means the API
could not be queried. Per-repo check failures (a flaky README or
commits probe) print a warning to stderr and skip that check
instead of killing the scan; GitHub's primary and secondary rate
limits are reported with the wait time. Skipped checks are counted: the summary line lists them ("N checks could not run")
and `--json` has `checks_skipped` and `skipped` in the summary. Without a token, GitHub allows 60 requests per hour, so a
profile with more than about 60 empty-looking repos can hit the limit; pass `--token`. The exit code still follows
findings only, so a CI gate can pass while a check was skipped. Read the summary.

## Rules

| Rule | What it catches | Severity |
| --- | --- | --- |
| GH001 | Repo has no description | warn |
| GH002 | Repo has no topics | warn |
| GH003 | Repo has no license | warn |
| GH004 | Repo has no commits at all | error |
| GH005 | Repo serves no README (with `--readme`) | warn |

GH004 deserves a note: the repo list reports size in whole KB, so
a repo under 1 KB shows size 0 without being empty, and GitHub
reports a `default_branch` even for repos with no commits.
profile-lint therefore confirms every size-0 repo against the
commits endpoint, which answers 409 only for a truly empty
repository.

Forks and archived repos are skipped: their metadata belongs to
the upstream project or to the past.

## Tests

```bash
pip install pytest
python -m pytest -q   # 40 tests, no network
```

## License

MIT
