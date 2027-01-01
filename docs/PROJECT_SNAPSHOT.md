# Project Snapshot (`PROJECT_SNAPSHOT.md`)

> Generated state snapshot for **`dizionario_2011` (Mestolo 2011)**.
> The Git block below is automatically refreshed by `scripts/generate_snapshot.py` before commits/releases. For detailed feature and architecture notes, see `STATO_PROGETTO.md`.

## Git & Version State
<!-- SNAPSHOT_GIT_START -->
- **Ultimo aggiornamento:** `2027-01-01 20:44 UTC`
- **Branch attivo:** `dev`
- **Versione:** `1.0.41 (stable, from app/__init__.py)`
- **Stato Git (`git status --short`):**
  - `M STATO_PROGETTO.md`
  - ` M app/main.py`
  - ` M app/ui/app.js`
  - ` M app/ui/index.html`
  - ` M app/ui/styles.css`
- **Ultimi commit:**
  - `6a3b42e feat(backend): add 3-mode movie/tv/anime domain separation and tecnica filter`
  - `da6245c refactor(discover): harden preset shuffle hash finalizer and contiguous page fetch`
  - `a2b4ebc refactor(discover): remove dead Filtra handlers/CSS and make advanced year max dynamic`
  - `64da71d feat(discover): replace Filtra button with standalone Ricerca avanzata inside Cerca modal and contextual sort bar`
  - `7ef4fed feat(discover): add per-session deterministic shuffle for initial 3 pages of presets`
- **Ultimi tag:** `v1.0.41`, `v1.0.41-beta.1`, `v1.0.40`, `v1.0.40-beta.6`, `v1.0.40-beta.5`
<!-- SNAPSHOT_GIT_END -->

## Governance Files
- `AGENTS.md` — single source of truth for agent operating rules.
- `docs/CONSISTENCY_GUARD.md` — two-level cross-check, prompt critique gate, and fast path.
- `docs/EXCEPTIONS.md` — approved exceptions (`EXC-001`–`EXC-005`).
- `docs/DESIGN.md` — visual tokens location and protected/approved asset inventory.
- `.agents/skills/git-release-workflow/SKILL.md` — Git/release guardrails and `committa` shortcut.
- `PROJECT_MAP.md` — repository map and database schema.
