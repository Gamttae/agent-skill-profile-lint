---
name: profile-lint
description: Audit every public repo on a GitHub profile for the metadata a visitor sees first — missing description, topics, license, README, and repos created but never pushed to. Works in Claude Code, Codex, and Gemini CLI as a skill, and in ChatGPT or Gemini chat as a pasted playbook. Use before sharing a profile link, after a batch of new repos, when a profile looks sparse, or as a CI gate on repo hygiene.
---

# Profile lint

A GitHub profile is a landing page. One repo with no description
or an empty repo shell makes the whole profile look unmaintained,
and the gaps accumulate silently because GitHub never warns you
about your own metadata. This skill audits an entire profile in
one run and prints every gap as a table.

## When to use it

- Before sharing a profile link with an employer or community.
- After creating or pushing a batch of new repos.
- When a profile looks sparse and you want to know why.
- As a CI gate so repo hygiene never regresses.

## How it works

### 1. Run the linter

```bash
python scripts/profile_lint.py <github-username>
```

It reads the public GitHub API with the standard library only —
no install, no dependencies. Unauthenticated runs share GitHub's
60-requests-per-hour budget; pass a token with `--token` or
`GITHUB_TOKEN` for more. The base scan costs one API call per 100
repos plus one confirmation call per size-0 repo; `--readme` adds
one call per repo.

### 2. Read the table

One line per finding:

```
old-project     GH001  warn   no description
empty-shell     GH004  error  repository is empty (no commits)
octocat: 12 repos checked, 10 clean, 2 findings
```

The rules:

| Rule | What it catches | Severity |
| --- | --- | --- |
| GH001 | Repo has no description | warn |
| GH002 | Repo has no topics | warn |
| GH003 | Repo has no license | warn |
| GH004 | Repo has no commits at all | error |
| GH005 | Repo serves no README (with `--readme`) | warn |

GH004 is confirmed, not guessed: the repo list rounds size to
whole KB and reports a `default_branch` even for empty repos, so
neither can tell an empty repo from a tiny one. Every size-0 repo
is checked against the commits endpoint, which answers 409 only
for a truly empty repository.

Forks and archived repos are skipped by default; `--forks`
includes them. `--json` emits a summary block plus the findings.
A per-repo check that fails (network error, API hiccup) prints a
warning to stderr and the scan continues; primary and secondary
rate limits are reported with the wait time.

### 3. Fix the gaps on GitHub

For each finding, open the repo on GitHub:

- GH001/GH002: repo page, gear icon next to "About", set the
  description and topics.
- GH003: add a LICENSE file (GitHub offers a picker).
- GH004: push the prepared files, or delete the empty shell.
- GH005: add a README that says what the project does and how to
  run it.

### 4. Re-run until clean

The exit code is `1` while any finding remains and `0` when the
profile is clean, so the loop is unambiguous:

```bash
python scripts/profile_lint.py <github-username> || echo "still gaps"
```
