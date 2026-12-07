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
cp -r agent-skill-profile-lint ~/.claude/skills/profile-lint
```

Or run it directly, with no install and no dependencies:

```bash
python scripts/profile_lint.py <github-username>
```

## Usage

```bash
python scripts/profile_lint.py Gamttae
```

```
messy-repo      PF001  warn   no description
messy-repo      PF002  warn   no topics
empty-repo      PF004  error  repository is empty (no commits)
Gamttae: 57 repos checked, 55 clean, 3 findings
```

Options:

- `--json` — findings as JSON, for piping into other tools.
- `--readme` — also check that each repo serves a README (one API
  call per repo, slower).
- `--forks` — include forks (skipped by default).
- `--token` / `GITHUB_TOKEN` — a GitHub token, for private rate
  limits. Unauthenticated runs share GitHub's 60-requests-per-hour
  budget.

Exit code is `1` when any finding exists and `0` when the profile
is clean, so it works as a CI gate. Exit code `2` means the API
could not be queried.

## Rules

| Rule | What it catches | Severity |
| --- | --- | --- |
| PF001 | Repo has no description | warn |
| PF002 | Repo has no topics | warn |
| PF003 | Repo has no license | warn |
| PF004 | Repo has no commits at all | error |
| PF005 | Repo serves no README (with `--readme`) | warn |

Forks and archived repos are skipped: their metadata belongs to
the upstream project or to the past.

## License

MIT
