# Project Snapshot (`PROJECT_SNAPSHOT.md`)

> Generated state snapshot for **`dizionario_2011` (Mestolo 2011)**.
> The Git block below is automatically refreshed by `scripts/generate_snapshot.py` before commits/releases. For detailed feature and architecture notes, see `STATO_PROGETTO.md`.

## Git & Version State
<!-- SNAPSHOT_GIT_START -->
- **Ultimo aggiornamento:** `2027-01-01 21:21 UTC`
- **Branch attivo:** `dev`
- **Versione:** `1.0.42-beta.1 (beta, from app/__init__.py)`
- **Stato Git (`git status --short`):**
  - `M PROJECT_MAP.md`
  - ` M STATO_PROGETTO.md`
  - ` M app/__init__.py`
  - ` M app/main.py`
  - ` M app/ui/app.js`
  - ` M app/ui/styles.css`
  - `?? app/favorites.py`
  - `?? tests/test_favorites.py`
- **Ultimi commit:**
  - `8c8a1ed feat(ui): add anime free streaming settings, shared channels.json block, and ordered mini-report`
  - `0f13b52 feat(streaming): add dedicated anime free streaming backend with ordered exact-title resolver`
  - `ce2d446 feat(ui): complete 3-mode Film/Serie TV/Anime frontend, Tecnica filter, and TV/Anime export fix`
  - `6a3b42e feat(backend): add 3-mode movie/tv/anime domain separation and tecnica filter`
  - `da6245c refactor(discover): harden preset shuffle hash finalizer and contiguous page fetch`
- **Ultimi tag:** `v1.0.41`, `v1.0.41-beta.1`, `v1.0.40`, `v1.0.40-beta.6`, `v1.0.40-beta.5`
<!-- SNAPSHOT_GIT_END -->

## Governance Files
- `AGENTS.md` — single source of truth for agent operating rules.
- `docs/CONSISTENCY_GUARD.md` — two-level cross-check, prompt critique gate, and fast path.
- `docs/EXCEPTIONS.md` — approved exceptions (`EXC-001`–`EXC-005`).
- `docs/DESIGN.md` — visual tokens location and protected/approved asset inventory.
- `.agents/skills/git-release-workflow/SKILL.md` — Git/release guardrails and `committa` shortcut.
- `PROJECT_MAP.md` — repository map and database schema.
