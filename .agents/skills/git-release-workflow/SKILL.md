---
name: git-release-workflow
description: Single source of truth for Git status checks, commits, pushes, beta pre-releases, stable releases, hotfixes, post-edit commit prompts, and the `committa` shortcut.
---

# Git & Release Workflow (`git-release-workflow`)

## 1. Branch & Release Guardrails
- **`dev` branch:** Daily work, local commits, pushes, and beta pre-releases (`vX.Y.Z-beta.N`, `prerelease: true`, `make_latest: false`, Windows x64 only per `EXC-001`).
- **`main` branch:** Stable code and official releases only (`vX.Y.Z`, `Latest`, Windows x64 + macOS arm64).
- **Never commit directly to `main`** unless performing an explicit `hotfix`.
- **Never use `--force`** (push or delete).
- **Never stage temporary files, caches, build artifacts, or `.env` files.**
- **Never modify or re-stage `data/db/mereghetti_full.db`** after the initial commit (see `EXC-004`).

## 2. Mandatory Pre-Commit Snapshot Sync
Before every `git commit` (local, beta, or stable):
1. Run `python3 scripts/generate_snapshot.py` (or `python scripts/generate_snapshot.py` on Windows).
2. Stage `docs/PROJECT_SNAPSHOT.md` in the **same commit** as the other changes.

## 3. Language & Versioning Discipline
- Write all commit messages, Git tags, and changelog entries in **English**.
- Reply to the user in the **same language the user used**.
- Version source of truth: `app/__init__.py` (`__version__`) until `version.json` is introduced (see `EXC-002`).

## 4. Interactive Decisions (Mandatory Format)
Whenever asking the user to confirm a Git action (commit, push, beta release, stable release, hotfix, or branch switch), always present exactly 3 options:
1. `Sì`
2. `No`
3. `Altro`

## 5. Post-Edit Prompt & Proactive Reminders
- After **every file modification**, prompt the user to confirm whether to create a local commit on `dev` (`Sì` / `No` / `Altro`).
- Proactively remind the user when it is appropriate to:
  - Push local commits on `dev` to `origin/dev`.
  - Cut a beta pre-release (`vX.Y.Z-beta.N`, Windows x64 only).
  - Merge `dev` into `main` and publish a stable release (`vX.Y.Z`, `Latest`).

## 6. Shortcut: `committa`
When the user explicitly writes **`committa`** (e.g., `"ok committa"`), treat it as direct approval for the standard commit-and-push flow on the active branch (`dev`; **refuse** if on `main` unless performing an explicit `hotfix`, and never use `--force`):
1. Refresh **`STATO_PROGETTO.md`** strictly from what is actually implemented in the repository (compact 5-section structure: `0. Regola di priorità`, `1. Struttura file e architettura`, `2. Interfaccia e UX attuale`, `3. Database, API e Fonti configurate`, `4. Logica Streaming e Provider`, `5. Funzionalità completate vs Bug aperti / TODO`).
2. Run `python3 scripts/generate_snapshot.py` (or `python scripts/generate_snapshot.py`) to update **`docs/PROJECT_SNAPSHOT.md`**.
3. Verify `data/db/mereghetti_full.db` is **not** modified, then stage (`git add -A`), commit with a concise English message summarizing real changes, and `git push` (without `--force`).
4. Do **not** poll GitHub Actions builds automatically after pushing.
5. End with the mandatory 3-line summary + NotebookLM Reminder below.

## 7. Mandatory 3-Line Final Summary
End every Git or release operation with this exact 3-line summary:
- **Branch & Commit:** `<branch>` @ `<short-hash>` (`<commit message or uncommitted>`)
- **Sync Status:** `<clean / dirty / ahead N / behind N>`
- **Next Step:** `<concise suggested next action>`
- If `docs/PROJECT_SNAPSHOT.md` was regenerated or updated in this workflow, append the **NotebookLM Reminder** line defined in `AGENTS.md`:
  - **NotebookLM Reminder:** `docs/PROJECT_SNAPSHOT.md è stato aggiornato — ricordati di ricaricarlo manualmente nel NotebookLM del progetto.`
