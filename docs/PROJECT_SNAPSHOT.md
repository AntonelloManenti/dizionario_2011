# Project Snapshot (`PROJECT_SNAPSHOT.md`)

> Generated state snapshot for **`dizionario_2011` (Mestolo 2011)**.
> The Git block below is automatically refreshed by `scripts/generate_snapshot.py` before commits/releases. For detailed feature and architecture notes, see `STATO_PROGETTO.md`.

## Git & Version State
<!-- SNAPSHOT_GIT_START -->
- **Ultimo aggiornamento:** `2027-01-01 01:12 UTC`
- **Branch attivo:** `dev`
- **Versione:** `1.0.40-beta.4 (beta, from app/__init__.py)`
- **Stato Git (`git status --short`):**
  - `M STATO_PROGETTO.md`
  - ` M app/main.py`
  - ` M app/tmdb.py`
  - ` M app/ui/app.js`
  - ` M app/ui/styles.css`
  - ` M tests/test_api_routes.py`
  - ` M tests/test_tmdb.py`
- **Ultimi commit:**
  - `2a0cf1a feat(discover): simplify header, add full catalog preset, and combine filters with presets in AND`
  - `ac8c04b feat: redesign discover top bar with quick presets, similar-to popover, surprise pick, and collapsible filters (v1.0.40-beta.4)`
  - `091eda4 chore(release): bump version to 1.0.40-beta.3`
  - `dd0a584 feat: extend vertical detail modal metadata layout to discover movies`
  - `c85124b fix: scope currentItemsMap per pane and refine TV modal metadata layout`
- **Ultimi tag:** `v1.0.40-beta.4`, `v1.0.40-beta.3`, `v1.0.40-beta.2`, `v1.0.40-beta.1`, `v1.0.39`
<!-- SNAPSHOT_GIT_END -->

## Governance Files
- `AGENTS.md` — single source of truth for agent operating rules.
- `docs/CONSISTENCY_GUARD.md` — two-level cross-check, prompt critique gate, and fast path.
- `docs/EXCEPTIONS.md` — approved exceptions (`EXC-001`–`EXC-005`).
- `docs/DESIGN.md` — visual tokens location and protected/approved asset inventory.
- `.agents/skills/git-release-workflow/SKILL.md` — Git/release guardrails and `committa` shortcut.
- `PROJECT_MAP.md` — repository map and database schema.
