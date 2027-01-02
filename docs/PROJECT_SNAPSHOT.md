# Project Snapshot (`PROJECT_SNAPSHOT.md`)

> Generated state snapshot for **`dizionario_2011` (Mestolo 2011)**.
> The Git block below is automatically refreshed by `scripts/generate_snapshot.py` before commits/releases. For detailed feature and architecture notes, see `STATO_PROGETTO.md`.

## Git & Version State
<!-- SNAPSHOT_GIT_START -->
- **Ultimo aggiornamento:** `2027-01-02 02:01 UTC`
- **Branch attivo:** `dev`
- **Versione:** `1.1.0-beta.1 (beta, from app/__init__.py)`
- **Stato Git (`git status --short`):**
  - `M STATO_PROGETTO.md`
  - ` M app/exporter.py`
  - ` M app/main.py`
  - ` M app/tmdb.py`
  - ` M app/ui/app.js`
  - ` M app/ui/styles.css`
  - ` M app/wiki.py`
  - ` M tests/test_api_routes.py`
  - ` M tests/test_exporter.py`
  - ` M tests/test_wiki.py`
- **Ultimi commit:**
  - `7aba81d fix(ui,streaming): single-bottle loading, centered settings loaders, reliable badge observer, strict Archive.org matching, and release v1.1.0-beta.1`
  - `647a570 fix(ui): elevate search dropdowns above results, restyle search bar pill, and release v1.0.42-beta.4`
  - `a0cc229 fix(streaming): observe visible card containers for platform badges and harden foreign fallback`
  - `7612321 perf(streaming): throttle platform badge checks, parallelize Film/TV resolution, and release v1.0.42-beta.3`
  - `d8221e3 feat(ui): replace app loading indicators with reusable milk bottle loader`
- **Ultimi tag:** `v1.1.0-beta.1`, `v1.0.42-beta.4`, `v1.0.42-beta.3`, `v1.0.42-beta.2`, `v1.0.42-beta.1`
<!-- SNAPSHOT_GIT_END -->

## Governance Files
- `AGENTS.md` — single source of truth for agent operating rules.
- `docs/CONSISTENCY_GUARD.md` — two-level cross-check, prompt critique gate, and fast path.
- `docs/EXCEPTIONS.md` — approved exceptions (`EXC-001`–`EXC-005`).
- `docs/DESIGN.md` — visual tokens location and protected/approved asset inventory.
- `.agents/skills/git-release-workflow/SKILL.md` — Git/release guardrails and `committa` shortcut.
- `PROJECT_MAP.md` — repository map and database schema.
