# PROJECT_MAP.md — `Mestolo-2011`

## Struttura attuale
- `app/__init__.py` — metadata versione pacchetto desktop.
- `app/main.py` — entry point `pywebview` + bridge HTTP locale (`/api/*`).
- `app/config.py` — percorsi OS scrivibili e gestione `settings.json`.
- `app/favorites.py` — persistenza atomica JSON (`favorites.json`) per preferiti `SFOGLIA E VEDI` (`movie`/`tv`/`anime`).
- `app/db.py` — protezione copy-once del DB, ricerca FTS5/LIKE, `editato`/`verificato`.
- `app/wiki.py` — verifica diretta Wikipedia IT / Wikidata e ricerca web cinema.
- `app/tmdb.py` — ricerca live e dettagli film/serie TV/persone tramite API TMDB v3.
- `app/tv_sources.py` — registro modulare fonti Serie TV, schema normalizzato e hook di merge multi-fonte.
- `app/source_registry.py` — registro dichiarativo centrale delle fonti di ricerca (`movie`/`tv`/`anime`), 4 categorie fisse, priorità di merge e serializzazione UI.
- `app/omdb.py` — ricerca live e dettagli film tramite API OMDb.
- `app/unified_search.py` — ricerca parallela multi-fonte, matching deterministico e discrepanze.
- `app/exporter.py` — esportazione condivisa in Excel (`.xlsx`), PDF (`.pdf`) e Word (`.docx`).
- `app/imdb_datasets.py` — sync/import streaming IMDb Non-Commercial Datasets in `imdb_titles.db` separato.
- `app/streaming.py` — sorgenti streaming, risoluzione hub e verifica link (`Gestione Streaming`).
- `app/updater.py` — auto-update da GitHub Releases (`latest.json`, SHA-256, preserva DB).
- `app/ui/index.html`, `app/ui/styles.css`, `app/ui/app.js`, `app/ui/riso-bg.jpg`, `app/ui/export-watermark.png`, `app/ui/AmaticSC-Bold.ttf` — UI unificata, font, sfondo risograph e filigrana esportazioni PDF/DOCX.
- `assets/icon.png`, `assets/icon.ico`, `assets/icon.icns`, `assets/icon-beta.png`, `assets/icon-beta.ico` — icone stabile e Beta (`β`) di `Mestolo 2011`.
- `tests/test_db.py`, `tests/test_wiki.py`, `tests/test_updater.py`, `tests/test_tmdb.py`, `tests/test_tv_sources.py`, `tests/test_omdb.py`, `tests/test_exporter.py`, `tests/test_imdb.py`, `tests/test_streaming.py`, `tests/test_unified_search.py`, `tests/test_source_registry.py`, `tests/test_same_creator.py`, `tests/test_api_routes.py`, `tests/test_favorites.py` — test unitari leggeri.
- `.github/workflows/build.yml` — build parallele Windows x64 (`.exe`) e macOS arm64 (`.dmg`).
- `requirements.txt` — dipendenze runtime (`pywebview`, `certifi`, `openpyxl`, `fpdf2`, `python-docx`).
- `data/db/mereghetti_full.db` — DB SQLite finale (`films` + `films_fts`), committato **solo al primo push**, mai sovrascritto lato utente.
- `scripts/mereghetti_viewer.py.py` — prototipo web Python di riferimento.
- `scripts/generate_snapshot.py` — aggiorna lo snapshot Git in `docs/PROJECT_SNAPSHOT.md`.
- `.agents/skills/git-release-workflow/SKILL.md` — workflow Git/release e shortcut `committa` (Single Source of Truth).
- `docs/CONSISTENCY_GUARD.md`, `docs/EXCEPTIONS.md`, `docs/DESIGN.md`, `docs/ADDING_SOURCES.md`, `docs/PROJECT_SNAPSHOT.md` — governance, eccezioni, asset protetti, guida estensione fonti e snapshot.
- `docs/skills/release_protocol.md`, `REGOLA_OPERATIVA_ANTIGRAVITY.md`, `.antigravityrules` — puntatori brevi alla governance canonica.
- `AGENTS.md`, `PROJECT_MAP.md`, `STATO_PROGETTO.md`, `.gitignore`, `README.md`.

## Schema Database (`data/db/mereghetti_full.db`)
- **Tabella `films`:** `id`, `titolo_it`, `stelle`, `titolo_orig`, `paese`, `anno`, `colore`, `durata_min`, `regista`, `cast`, `recensione`, `editato` (`INTEGER DEFAULT 0`), `verificato` (`INTEGER DEFAULT 0`), `verificato_fonte` (`TEXT`).
- **Indice virtuale `films_fts` (FTS5):** `titolo_it`, `titolo_orig`, `regista`, `cast`, `recensione`, `paese`, `anno`.
