# Project Snapshot (`PROJECT_SNAPSHOT.md`)

> Generated state snapshot for **`dizionario_2011` (Mestolo 2011)**.
> The Git block below is automatically refreshed by `scripts/generate_snapshot.py` before commits/releases. For detailed feature and architecture notes, see `STATO_PROGETTO.md`.

## Git & Version State
<!-- SNAPSHOT_GIT_START -->
- **Ultimo aggiornamento:** `2027-01-01 02:40 UTC`
- **Branch attivo:** `dev`
- **Versione:** `1.0.41-beta.1 (beta, from app/__init__.py)`
- **Stato Git (`git status --short`):**
  - `M .github/workflows/build.yml`
  - ` M STATO_PROGETTO.md`
  - ` M app/__init__.py`
  - ` M app/tmdb.py`
  - ` M app/ui/app.js`
  - ` M app/unified_search.py`
  - ` M tests/test_tmdb.py`
  - ` M tests/test_unified_search.py`
- **Ultimi commit:**
  - `dc5f0dd chore(release): bump version to 1.0.40`
  - `b44dbc6 chore(release): bump version to v1.0.40-beta.6`
  - `c801051 feat(search): split search selectors into 2 centered rows and fix crimson adv toggle active state`
  - `c4c3d3c feat(search): restyle 4x3 advanced filter drawer, add TROVATO IN and IMDb sort in results panel`
  - `0f224cf feat(search): unify filter panel, 2-col cards, modal metadata, and same-director/creator filmography`
- **Ultimi tag:** `v1.0.40`, `v1.0.40-beta.6`, `v1.0.40-beta.5`, `v1.0.40-beta.4`, `v1.0.40-beta.3`
<!-- SNAPSHOT_GIT_END -->

## Governance Files
- `AGENTS.md` — single source of truth for agent operating rules.
- `docs/CONSISTENCY_GUARD.md` — two-level cross-check, prompt critique gate, and fast path.
- `docs/EXCEPTIONS.md` — approved exceptions (`EXC-001`–`EXC-005`).
- `docs/DESIGN.md` — visual tokens location and protected/approved asset inventory.
- `.agents/skills/git-release-workflow/SKILL.md` — Git/release guardrails and `committa` shortcut.
- `PROJECT_MAP.md` — repository map and database schema.
