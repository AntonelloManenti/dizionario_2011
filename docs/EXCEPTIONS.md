# Approved Exceptions (`EXCEPTIONS.md`)

> Log of explicit, one-off exceptions to established project rules. Exceptions recorded here must **never** be reverted automatically by AI agents.

| ID | Date | Scope | Rule Bypassed | Reason | Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
| EXC-001 | 2026-12-31 | `.github/workflows/build.yml` (`-beta` tags) | Dual-platform target rule (Windows x64 + macOS arm64) | The independent beta channel (`Mestolo 2011 Beta`, `vX.Y.Z-beta.N`) intentionally builds **Windows x64 only** (`build-macos` is skipped when tag contains `-beta`). | Active |
| EXC-002 | 2026-12-31 | Versioning (`app/__init__.py`) | Template rule "`version.json` is the single source of truth" | `version.json` does not exist yet in this repository; `app/__init__.py` (`__version__`) remains the authoritative version source until `version.json` is introduced. `scripts/generate_snapshot.py` falls back to `app/__init__.py`. | Active |
| EXC-003 | 2026-12-31 | `app/ui/styles.css` | Template rule "zero hardcoded colors outside `theme/tokens.css`" | CSS custom properties currently live inline at the top of `app/ui/styles.css` alongside some hardcoded colors (e.g., `.beta-badge` `#d98218`, `#ffffff`). Extraction into `theme/tokens.css` is deferred. | Active |
| EXC-004 | 2026-12-31 | `data/db/mereghetti_full.db` | General expectation that tracked repo files can be updated in future commits | Binary SQLite database committed once at initial release and frozen permanently to protect user local `Edit` modifications on update. Never modify or re-push it in subsequent commits. | Active |
| EXC-005 | 2026-12-31 | Local JS syntax verification (`app/ui/app.js`) | Running local `node --check` before commit | `node` is not installed on the local Windows CPU-only (8 GB RAM) development machine; JS syntax checks cannot be run locally in this environment. | Active |
