# Project Snapshot (`PROJECT_SNAPSHOT.md`)

> Generated state snapshot for **`dizionario_2011` (Mestolo 2011)**.
> The Git block below is automatically refreshed by `scripts/generate_snapshot.py` before commits/releases. For detailed feature and architecture notes, see `STATO_PROGETTO.md`.

## Git & Version State
<!-- SNAPSHOT_GIT_START -->
- **Ultimo aggiornamento:** `2026-12-31 13:58 UTC`
- **Branch attivo:** `dev`
- **Versione:** `1.0.37-beta.1 (beta, from app/__init__.py)`
- **Stato Git (`git status --short`):**
  - `M STATO_PROGETTO.md`
  - ` M app/config.py`
  - ` M app/main.py`
  - ` M app/streaming.py`
  - ` M app/ui/app.js`
  - ` M app/ui/styles.css`
  - ` M docs/PROJECT_SNAPSHOT.md`
  - ` M tests/test_streaming.py`
- **Ultimi commit:**
  - `7a76dae chore: align NotebookLM reminder rule in AGENTS.md`
  - `03caa9f chore: align project governance with bootstrap template`
  - `01d671f feat: independent Windows-only beta channel, teal beta icon with β, UI badge and prerelease workflow (1.0.37-beta.1)`
  - `0e4f7a3 feat: progressive TV browse loading, disk summary cache (12h TTL), and tv-summaries batch endpoint (1.0.37)`
  - `3734752 docs: add REGOLA_OPERATIVA_ANTIGRAVITY.md and enable pre-execution review rule`
- **Ultimi tag:** `v1.0.37-beta.1`, `v1.0.37`, `v1.0.36`, `v1.0.35`, `v1.0.34`
<!-- SNAPSHOT_GIT_END -->

## Governance Files
- `AGENTS.md` — single source of truth for agent operating rules.
- `docs/CONSISTENCY_GUARD.md` — two-level cross-check, prompt critique gate, and fast path.
- `docs/EXCEPTIONS.md` — approved exceptions (`EXC-001`–`EXC-005`).
- `docs/DESIGN.md` — visual tokens location and protected/approved asset inventory.
- `.agents/skills/git-release-workflow/SKILL.md` — Git/release guardrails and `committa` shortcut.
- `PROJECT_MAP.md` — repository map and database schema.
