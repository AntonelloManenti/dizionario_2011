# Project Rules (`AGENTS.md`)

> Universal operating rules adapted for **`dizionario_2011`** (app name: **Mestolo 2011** / **Mestolo 2011 Beta**).
> Single source of truth: keep `AGENTS.md` and `.agents/` canonical; `.antigravityrules` points here instead of duplicating rules.

## 0. Primary Guard (Non-Negotiable)
Before architectural, multi-file, ambiguous, or rule-touching changes (and before running mutating commands outside trivial edits), strictly follow **`docs/CONSISTENCY_GUARD.md`** (targeted two-level cross-check, prompt critique gate, and skepticism on exceptions vs. general rule changes). A narrow **fast path** applies to obvious, localized fixes as defined there.

## 1. Mandatory Rule-Change & Exception Notice
Whenever you modify any governance file (`AGENTS.md`, `docs/CONSISTENCY_GUARD.md`, `docs/EXCEPTIONS.md`, `docs/DESIGN.md`, `.agents/skills/git-release-workflow/SKILL.md`), announce it explicitly at the **top** of your reply:
- **`[RULE UPDATED]`** `<file path>` — one-line summary of the general rule changed.
- **`[EXCEPTION RECORDED]`** `<ID in docs/EXCEPTIONS.md>` — scope, bypassed rule, and confirmation that it must never be reverted automatically.
  - Also append the **NotebookLM Reminder** for `docs/EXCEPTIONS.md` defined in Section 6 (with the clickable local file path).

## 2. Token Efficiency & Focus
- **Targeted reading:** Never scan the entire repository. Start from `PROJECT_MAP.md` (≤ 70 lines) and read only the files strictly relevant to the current task.
- **Surgical edits:** Use targeted patches/diffs instead of rewriting whole files when only a few lines change.
- **Concise output:** Report only the essential summary (modified files, what changed, any errors). Do not dump whole files or verbose logs unless explicitly asked.

## 3. Architecture, Design System & Protected Assets
- Keep presentation/UI (`app/ui/`) cleanly separated from backend modules (`app/*.py`).
- Follow **`docs/DESIGN.md`** (risograph palette, `Amatic SC` typography, radii, spacings, button styles, and protected/approved asset inventory).
- Any new panel, modal, button, or state must stay visually consistent with `app/ui/styles.css`.
- Never overwrite assets marked as **protected/approved** in `docs/DESIGN.md` without explicit user confirmation.

## 4. Language & Naming Discipline
- Write all code, comments, docstrings, technical logs, commit messages, tags, and changelog notes in **English**.
- Respond to the user in the language they used.
- Public repository name: **`dizionario_2011`** (never use `"Mereghetti"` in the repository name or public titles).
- Target platforms: desktop **Windows (x64)** and **macOS Apple Silicon (M4 / arm64)** only. No mobile targets in this phase.
- Current version source of truth: `app/__init__.py` (`__version__`) until `version.json` is introduced (see `docs/EXCEPTIONS.md` `EXC-002`).

## 5. Project-Specific Guardrails (`dizionario_2011` / Mestolo 2011)
- **Database (`data/db/mereghetti_full.db`):**
  - Frozen in the repository after the initial commit; never modify or re-push it in subsequent releases (see `EXC-004`).
  - Copy-once on the user's machine: app updates must **never** re-download or overwrite the local database (protects user `Edit` changes).
  - Original `stelle` ratings must **never** be replaced by external ratings (IMDb, TMDB, OMDb, Wikipedia, etc.).
- **AI Architecture (Lazy-Start) & Metadata Verification:**
  - Local AI must **never** start automatically on app launch (*on demand* only when the user invokes it).
  - Discovery of local models at first launch (checkbox selection) + lightweight check afterwards; multi-provider cloud/local support with configurable fallback.
  - Fast metadata verification via Wikipedia/Wikidata (always excluding `recensione` and `stelle`), manual `Edit`, and AI-assisted verification only through a reviewable diff.
- **Local Hardware & CI:** Windows CPU-only, 8 GB RAM — avoid heavy local builds and rely on GitHub Actions (`.github/workflows/build.yml`).

## 6. Mandatory State & Snapshot Sync
- Keep **`PROJECT_MAP.md`** (structure, ≤ 70 lines) in sync whenever files/folders are added, moved, or removed.
- **`docs/PROJECT_SNAPSHOT.md`** is a **generated** file: refresh it via `python3 scripts/generate_snapshot.py` (or `python` on Windows) before every `git commit`, release, or milestone, and stage it in the same commit. Do not rewrite it by hand after trivial edits.
- **`STATO_PROGETTO.md`** remains the living architecture/feature summary refreshed when running the `committa` shortcut (see `.agents/skills/git-release-workflow/SKILL.md`).
- **Mandatory NotebookLM Reminder:** **every time** you regenerate/update `docs/PROJECT_SNAPSHOT.md` (after a significant uncommitted change or during a local, beta, or stable `git commit`) **or** add/update an entry in `docs/EXCEPTIONS.md`, append a single, clearly visible final line per updated file (avoiding duplicates if multiple steps happened in the same turn), including the clickable local file path (`file:///...`):
  - **NotebookLM Reminder (`PROJECT_SNAPSHOT`):** `docs/PROJECT_SNAPSHOT.md è stato aggiornato — ricordati di sostituirlo manualmente nel NotebookLM del progetto.` (`file:///<abs-path>/docs/PROJECT_SNAPSHOT.md`)
  - **NotebookLM Reminder (`EXCEPTIONS`):** `docs/EXCEPTIONS.md è stato aggiornato — ricordati di sostituirlo manualmente nel NotebookLM del progetto.` (`file:///<abs-path>/docs/EXCEPTIONS.md`)

## 7. Status / Resume Trigger (Read-Only)
Whenever the user asks about project status, progress, open issues, or resuming work:
- Do **not** modify any file.
- Inspect `docs/PROJECT_SNAPSHOT.md`, `STATO_PROGETTO.md`, `PROJECT_MAP.md`, `app/__init__.py`, and `git status`.
- Summarize current phase, branch/commit status, open issues, and next steps.

## 8. Git & Release Workflow
Use **`.agents/skills/git-release-workflow/SKILL.md`** as the single source of truth for all Git status checks, commits, pushes, beta pre-releases, stable releases, hotfixes, post-edit commit prompts, and the `committa` shortcut.
