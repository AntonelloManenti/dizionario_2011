# Project Snapshot (`PROJECT_SNAPSHOT.md`)

> Generated state snapshot for **`dizionario_2011` (Mestolo 2011)**.
> The Git block below is automatically refreshed by `scripts/generate_snapshot.py` before commits/releases. For detailed feature and architecture notes, see `STATO_PROGETTO.md`.

## Git & Version State
<!-- SNAPSHOT_GIT_START -->
- **Ultimo aggiornamento:** `2027-01-01 23:01 UTC`
- **Branch attivo:** `dev`
- **Versione:** `1.0.42-beta.2 (beta, from app/__init__.py)`
- **Stato Git (`git status --short`):**
  - `M STATO_PROGETTO.md`
  - ` M app/tmdb.py`
  - ` M app/ui/app.js`
  - ` M app/ui/index.html`
  - ` M app/ui/styles.css`
  - ` M app/unified_search.py`
  - ` M tests/test_tmdb.py`
  - ` M tests/test_unified_search.py`
- **Ultimi commit:**
  - `867c987 fix(search): strictly filter Wikipedia results to works and remove list-card yellow highlight`
  - `da0138d chore(release): bump version to 1.0.42-beta.2 and sync project state`
  - `e7793dd fix(ui): align Anime and TV Discover modals, fix Favorites modal and Back navigation, hide Cast for Anime`
  - `3731e58 feat(anime): add AnimeUnity JSON resolver, TMDB Latin title fallback, and HTTP/DNS error distinction`
  - `eb96032 feat(discover): add persistent Favorites for Film/Serie TV/Anime and release v1.0.42-beta.1`
- **Ultimi tag:** `v1.0.42-beta.2`, `v1.0.42-beta.1`, `v1.0.41`, `v1.0.41-beta.1`, `v1.0.40`
<!-- SNAPSHOT_GIT_END -->

## Governance Files
- `AGENTS.md` — single source of truth for agent operating rules.
- `docs/CONSISTENCY_GUARD.md` — two-level cross-check, prompt critique gate, and fast path.
- `docs/EXCEPTIONS.md` — approved exceptions (`EXC-001`–`EXC-005`).
- `docs/DESIGN.md` — visual tokens location and protected/approved asset inventory.
- `.agents/skills/git-release-workflow/SKILL.md` — Git/release guardrails and `committa` shortcut.
- `PROJECT_MAP.md` — repository map and database schema.
