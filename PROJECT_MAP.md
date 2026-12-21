# PROJECT_MAP.md — `dizionario_2011`

## Struttura attuale
- `app/__init__.py` — metadata versione pacchetto desktop.
- `app/main.py` — entry point `pywebview` + bridge HTTP locale (`/api/*`).
- `app/config.py` — percorsi OS scrivibili e gestione `settings.json`.
- `app/db.py` — protezione copy-once del DB, ricerca FTS5/LIKE, `editato`/`verificato`.
- `app/wiki.py` — verifica diretta Wikipedia IT / Wikidata e fonti opzionali OMDb/TMDB.
- `app/tmdb.py` — ricerca live e dettagli film/persone tramite API TMDB v3.
- `app/updater.py` — auto-update da GitHub Releases (`latest.json`, SHA-256, preserva DB).
- `app/ai/discovery.py` — discovery modelli locali (Ollama/LM Studio) senza avvio in RAM.
- `app/ai/providers.py` — chiamate multi-provider cloud/locali con catena di fallback.
- `app/ai/prompts.py` — prompt chat read-only DB e diff assistito in Edit (blocca `stelle`).
- `app/ui/index.html`, `app/ui/styles.css`, `app/ui/app.js` — UI unificata (ricerca, scheda, Edit, Wizard, Impostazioni, Chat, Diff).
- `assets/icon.png`, `assets/icon.ico`, `assets/icon.icns` — icona dell'app (`Mereghetti 2011`).
- `tests/test_db.py`, `tests/test_wiki.py`, `tests/test_ai.py`, `tests/test_updater.py`, `tests/test_tmdb.py` — test unitari leggeri.
- `.github/workflows/build.yml` — build parallele Windows x64 (`.exe`) e macOS arm64 (`.dmg`).
- `requirements.txt` — dipendenze runtime (`pywebview`).
- `data/db/mereghetti_full.db` — DB SQLite finale (`films` + `films_fts`), committato **solo al primo push**, mai sovrascritto lato utente.
- `scripts/mereghetti_viewer.py.py` — prototipo web Python di riferimento.
- `docs/skills/release_protocol.md` — protocollo di rilascio e commit (`committa`).
- `.antigravityrules`, `AGENTS.md`, `PROJECT_MAP.md`, `.gitignore`, `README.md`.

## Schema Database (`data/db/mereghetti_full.db`)
- **Tabella `films`:** `id`, `titolo_it`, `stelle`, `titolo_orig`, `paese`, `anno`, `colore`, `durata_min`, `regista`, `cast`, `recensione`, `editato` (`INTEGER DEFAULT 0`), `verificato` (`INTEGER DEFAULT 0`), `verificato_fonte` (`TEXT`).
- **Indice virtuale `films_fts` (FTS5):** `titolo_it`, `titolo_orig`, `regista`, `cast`, `recensione`, `paese`, `anno`.
