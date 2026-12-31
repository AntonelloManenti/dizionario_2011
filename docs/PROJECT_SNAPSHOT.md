# Project Snapshot (`PROJECT_SNAPSHOT.md`)

> Generated state snapshot for **`dizionario_2011` (Mestolo 2011)**.
> The Git block below is automatically refreshed by `scripts/generate_snapshot.py` before commits/releases. For detailed feature and architecture notes, see `STATO_PROGETTO.md`.

## Git & Version State
<!-- SNAPSHOT_GIT_START -->
- **Ultimo aggiornamento:** `2026-12-31 15:47 UTC`
- **Branch attivo:** `dev`
- **Versione:** `1.0.39-beta.1 (beta, from app/__init__.py)`
- **Stato Git (`git status --short`):**
  - `M STATO_PROGETTO.md`
  - ` M app/__init__.py`
  - ` M app/main.py`
  - ` M app/tmdb.py`
  - ` M app/ui/app.js`
  - ` M app/ui/styles.css`
  - ` M docs/PROJECT_SNAPSHOT.md`
  - ` M tests/test_tmdb.py`
- **Ultimi commit:**
  - `79d53e6 chore(release): merge dev into main and release v1.0.38`
  - `52654d1 chore(release): bump version to 1.0.38-beta.1`
  - `07ad8b7 feat: add simplified/advanced views for official free and subscription streaming settings with TMDB provider catalog`
  - `2db995a feat: move YouTube API key card exclusively to streaming settings and add eye visibility toggle to all API keys`
  - `6526291 feat: simplify streaming settings UI, 4 default free sources, and 5-min JSON auto-refresh cooldown`
- **Ultimi tag:** `v1.0.38`, `v1.0.38-beta.1`, `v1.0.37-beta.1`, `v1.0.37`, `v1.0.36`
<!-- SNAPSHOT_GIT_END -->

## Governance Files
- `AGENTS.md` — single source of truth for agent operating rules.
- `docs/CONSISTENCY_GUARD.md` — two-level cross-check, prompt critique gate, and fast path.
- `docs/EXCEPTIONS.md` — approved exceptions (`EXC-001`–`EXC-005`).
- `docs/DESIGN.md` — visual tokens location and protected/approved asset inventory.
- `.agents/skills/git-release-workflow/SKILL.md` — Git/release guardrails and `committa` shortcut.
- `PROJECT_MAP.md` — repository map and database schema.
