# Project Snapshot (`PROJECT_SNAPSHOT.md`)

> Generated state snapshot for **`dizionario_2011` (Mestolo 2011)**.
> The Git block below is automatically refreshed by `scripts/generate_snapshot.py` before commits/releases. For detailed feature and architecture notes, see `STATO_PROGETTO.md`.

## Git & Version State
<!-- SNAPSHOT_GIT_START -->
- **Ultimo aggiornamento:** `2026-12-30 23:46 UTC`
- **Branch attivo:** `dev`
- **Versione:** `1.0.37-beta.1 (beta, from app/__init__.py)`
- **Stato Git (`git status --short`):**
  - `M .antigravityrules`
  - ` M AGENTS.md`
  - ` M PROJECT_MAP.md`
  - ` M REGOLA_OPERATIVA_ANTIGRAVITY.md`
  - ` M docs/skills/release_protocol.md`
  - `?? .agents/`
  - `?? docs/CONSISTENCY_GUARD.md`
  - `?? docs/DESIGN.md`
  - `?? docs/EXCEPTIONS.md`
  - `?? docs/PROJECT_SNAPSHOT.md`
  - `?? scripts/generate_snapshot.py`
- **Ultimi commit:**
  - `01d671f feat: independent Windows-only beta channel, teal beta icon with β, UI badge and prerelease workflow (1.0.37-beta.1)`
  - `0e4f7a3 feat: progressive TV browse loading, disk summary cache (12h TTL), and tv-summaries batch endpoint (1.0.37)`
  - `3734752 docs: add REGOLA_OPERATIVA_ANTIGRAVITY.md and enable pre-execution review rule`
  - `7bea439 feat: TV last_episode_to_air sort, async seasons badge, and detail seasons box (1.0.36)`
  - `a0d3fff feat: 3-row detail modal, streaming mini-report, hide copied banner and empty TMDB pill (1.0.35)`
- **Ultimi tag:** `v1.0.37-beta.1`, `v1.0.37`, `v1.0.36`, `v1.0.35`, `v1.0.34`
<!-- SNAPSHOT_GIT_END -->

## Governance Files
- `AGENTS.md` — single source of truth for agent operating rules.
- `docs/CONSISTENCY_GUARD.md` — two-level cross-check, prompt critique gate, and fast path.
- `docs/EXCEPTIONS.md` — approved exceptions (`EXC-001`–`EXC-005`).
- `docs/DESIGN.md` — visual tokens location and protected/approved asset inventory.
- `.agents/skills/git-release-workflow/SKILL.md` — Git/release guardrails and `committa` shortcut.
- `PROJECT_MAP.md` — repository map and database schema.
