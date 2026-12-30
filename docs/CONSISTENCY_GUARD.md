# Consistency & Prompt Critique Guard (`CONSISTENCY_GUARD.md`)

> Non-negotiable pre-action check that strengthens Rule 0 of `AGENTS.md`. Applies in full to architectural, multi-file, ambiguous, or rule-touching requests.

## 0. Fast Path (Trivial, Localized Fixes)
You may skip the full Level 1 cross-check and proceed directly **only** when the request is unambiguous and strictly limited to a trivial, single-file fix (e.g., typo, missing import, small 1–2 line bug fix) that does **not** touch:
- Governance files (`AGENTS.md`, `docs/CONSISTENCY_GUARD.md`, `docs/EXCEPTIONS.md`, `docs/DESIGN.md`, `.agents/skills/**`)
- `app/__init__.py` (or `version.json` once present), Git branch/release state (`dev` vs `main`), `data/db/mereghetti_full.db`, or protected assets listed in `docs/DESIGN.md`

In all other cases, run the full two-level cross-check and Prompt Critique Gate below.

## 1. Targeted Two-Level Cross-Check (Token-Efficient)
Never scan the entire repository. Always check in two targeted levels:
1. **Level 1 — Always (Single Sources of Truth):**
   - `docs/PROJECT_SNAPSHOT.md`
   - `app/__init__.py` (`__version__`, fallback until `version.json` exists — see `EXC-002`)
   - `PROJECT_MAP.md`
   - `docs/EXCEPTIONS.md`
   - `STATO_PROGETTO.md`
   - Active Git branch (`dev` vs `main`) and `git status`
2. **Level 2 — On Demand (Only Files Touched by the Request):**
   - Using `PROJECT_MAP.md`, inspect only the rule files (`docs/DESIGN.md`) and source/test/build files directly impacted by the user's prompt (e.g., `app/*.py`, `app/ui/*`, `.github/workflows/build.yml`).

## 2. What to Verify Before Acting
- **Rule compliance:** Does the prompt risk violating any project constraint (modifying or overwriting `data/db/mereghetti_full.db`, replacing original `stelle`, using `"Mereghetti"` in public repo/titles, touching `main` while working on `dev`, modifying protected assets, skipping `scripts/generate_snapshot.py`, bypassing `git-release-workflow`)?
- **Cross-file consistency:** Are there contradictions, legacy paths, version mismatches (e.g., `app/__init__.py` vs `STATO_PROGETTO.md`), or unpropagated graphic assets?
- **Hidden risks & edge cases:** OS differences (`win32` / `darwin`), Film vs Serie TV compatibility, API rate limits, streaming cache (`streamingAutoBadgesCache`), local hardware limits (Windows CPU-only, 8 GB RAM), or a simpler deterministic solution.

## 3. Prompt Critique Gate
- **If you find ANY inconsistency, rule violation, missing edge case, or hidden risk:**
  - **STOP — do not edit files, write code, or run mutating commands.**
  - Reply concisely using this exact structure:
    1. **Verdetto:** `STOP — Criticità / incoerenze rilevate`
    2. **Violazioni di regole / incoerenze tra file** (citing exact file paths)
    3. **Criticità, rischi o difficoltà non considerate**
    4. **Soluzioni / alternative concrete proposte** (max 3–4 items with brief pros/cons)
    5. **Conferma richiesta:**
       - `1. Procedi comunque come richiesto`
       - `2. Applica la soluzione proposta`
       - `3. Rivedo il prompt`
       - `4. Altro (scrivo io cosa fare)`
- **If the prompt is clear, atomic, conflict-free, and safe:**
  - State briefly **`OK — Nessuna criticità o violazione rilevata, procedo.`** and execute directly.

## 4. Skepticism on Exceptions vs. General Rule Changes
Whenever a prompt explicitly asks to bypass or bend an established rule:
- Do not silently override it.
- Ask clearly whether this is:
  - **A. One-off exception** → record a new row in `docs/EXCEPTIONS.md` and announce `[EXCEPTION RECORDED]` at the top of your reply (never auto-revert it later).
  - **B. General rule change** → update the relevant governance file and announce `[RULE UPDATED]` at the top of your reply.
