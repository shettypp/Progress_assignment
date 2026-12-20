# Team Data Hub contributor workflow

## Before each assignment stage

- Work only on the stage the user requested. Do not start a later stage until
  the user asks.
- In Windows PowerShell 5.1, verify the workspace with `Get-Location`, then
  inspect `git status --short --branch`, `git branch --show-current`,
  `git remote -v`, and recent commit history before editing.
- Preserve existing local or remote work. Never use force-push, rewrite
  published history, or discard unrelated changes.

## Implementation and verification

- Keep changes small, explainable, independently testable, and consistent
  with the assignment's one-developer modular-monolith design.
- Run the smallest relevant tests, then review the complete staged diff and
  scan every publication-bound file for secrets and personal information.
- Verify `.env`, virtual environments, caches, temporary test output, database
  dumps, credentials, and Streamlit secrets are ignored. Never stage local
  credentials, real provider responses containing private data, or test
  database files.
- Store credentials only in environment variables or an approved cloud secret
  manager. Never request passwords, tokens, or other credentials in chat.
- Update `docs/decision-log.md` and `docs/ai-working-log.md` with actual
  decisions, evidence, mistakes, fixes, and test results. Do not fabricate
  results, timestamps, or earlier work.

## Git and GitHub

- Keep `main` as the primary branch when compatible with the remote history.
  Inspect remote refs before configuring or changing branches.
- Create meaningful, truthful commits only after reviewing the diff, tests,
  ignore rules, and secret scan. Do not backdate commits.
- Push to the configured GitHub `origin` after committing, without force.
  Verify the remote branch and commit hash after each push.
- If GitHub authentication is needed, use the configured Git Credential
  Manager or GitHub's official browser sign-in. Never ask the user to paste a
  credential into chat.
- Report the exact commit hash, tests, remaining blockers, and whether the push
  was verified. If identity or public-email privacy needs a user decision,
  ask before creating a public commit.

## Assignment scope

- Completed work includes the database foundation, provider collectors and
  processing, collection orchestration, Google OIDC identity handling, and
  database-backed tenant authorization. Do not begin Stage 6 (the full
  dashboard) or later stages until explicitly requested.
- Use PowerShell 5.1-compatible commands and Windows paths for terminal work.
