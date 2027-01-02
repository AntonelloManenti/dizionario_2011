# Project Snapshot (`PROJECT_SNAPSHOT.md`)

> Generated state snapshot for **`dizionario_2011` (Mestolo 2011)**.
> The Git block below is automatically refreshed by `scripts/generate_snapshot.py` before commits/releases. For detailed feature and architecture notes, see `STATO_PROGETTO.md`.

## Git & Version State
<!-- SNAPSHOT_GIT_START -->
- **Ultimo aggiornamento:** `2027-01-02 00:37 UTC`
- **Branch attivo:** `dev`
- **Versione:** `1.0.42-beta.3 (beta, from app/__init__.py)`
- **Stato Git (`git status --short`):**
  - `M STATO_PROGETTO.md`
  - ` M app/__init__.py`
  - ` M app/main.py`
  - ` M app/streaming.py`
  - ` M app/tmdb.py`
  - ` M app/ui/app.js`
  - ` M tests/test_streaming.py`
  - ` M tests/test_tmdb.py`
- **Ultimi commit:**
  - `d8221e3 feat(ui): replace app loading indicators with reusable milk bottle loader`
  - `7f823d9 feat(modal): remove source pills, restyle ratings strip, and direct-edit Mereghetti in dictionary modal`
  - `f23ae04 refactor(search): introduce data-driven source registry, ID-first merge, and adaptive multi-source UI`
  - `57f5ab6 feat(search): align list-card Sinossi block and keep only source pills in footer`
  - `b7c0163 feat(ui): unify dictionary search bar, single-row filter strip, and free utility row`
- **Ultimi tag:** `v1.0.42-beta.2`, `v1.0.42-beta.1`, `v1.0.41`, `v1.0.41-beta.1`, `v1.0.40`
<!-- SNAPSHOT_GIT_END -->

## Governance Files
- `AGENTS.md` — single source of truth for agent operating rules.
- `docs/CONSISTENCY_GUARD.md` — two-level cross-check, prompt critique gate, and fast path.
- `docs/EXCEPTIONS.md` — approved exceptions (`EXC-001`–`EXC-005`).
- `docs/DESIGN.md` — visual tokens location and protected/approved asset inventory.
- `.agents/skills/git-release-workflow/SKILL.md` — Git/release guardrails and `committa` shortcut.
- `PROJECT_MAP.md` — repository map and database schema.
