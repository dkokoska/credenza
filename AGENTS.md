---
description: Credenza workspace rules — Option B GitHub sync approval gate and local-first safety rails
---

# Credenza Workspace Guidelines

## GitHub Sync Approval Gate (Option B)
- **Never** run `git push`, `gh pr merge`, or `gh release create` without explicit user approval in the current turn.
- Keep new work committed locally on `main`; leave `origin/main` untouched until the user asks to sync or push to GitHub.
- When the user asks to sync to GitHub, run the pre-push checklist first and present a **Pre-Push Approval Summary** containing:
  1. **Commits & changed files** since `origin/main` (`git log origin/main..HEAD --oneline` and `git diff --stat origin/main..HEAD`).
  2. **Secret & local-data audit** (`0` tracked `.db`/`.xlsx`/`.env`/`.pem`/`.adbkey`/`.run/` files and `0` API key or private-key matches).
  3. **Verification status** (`pytest -v` in `backend/` and `npm run build` in `frontend/`).
  4. **Proposed version tag** (if requested or appropriate, e.g. `v1.0.1`).
- Wait for explicit user confirmation (such as `"push it"` or `"approved"`) before executing `git push`.

## Local-First Guardrails
- Never stage or commit SQLite databases (`*.db*`), `.env*` files, Fire TV / Google TV keys or certificates (`.watchroom_adbkey*`, `.watchroom_googletv_*.pem`), personal spreadsheets (`*.xlsx`), or `.run/` artifacts.
- Ensure `.githooks/pre-push` stays enabled via `git config core.hooksPath .githooks` (setup step for new clones).
