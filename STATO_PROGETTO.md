# STATO PROGETTO: MESTOLO 2011
Ultimo aggiornamento: 30/12/2026 11:28

## 0. Regola di priorità
Questo documento riflette lo stato reale del codice e ha priorità assoluta su tutte le vecchie conversazioni o appunti precedenti in caso di contrasto.

## 1. Struttura file e architettura
- **Stack tecnico:** Python (stdlib HTTP server `ThreadingHTTPServer`, `sqlite3`, `urllib`, `gzip`, `csv`), `pywebview>=5.3`, `certifi>=2024.8.30`, `openpyxl>=3.1.2`, `fpdf2>=2.8.1`, `python-docx>=1.1.2`; frontend vanilla HTML/CSS/JS; target desktop Windows x64 e macOS Apple Silicon (arm64) via `.github/workflows/build.yml`. Versione corrente: `1.0.36`.
- **File principali:**
  - `app/__init__.py` — versione pacchetto (`1.0.36`).
  - `app/main.py` — entry point `pywebview` e bridge HTTP locale (`/api/*`).
  - `app/config.py` — percorsi OS scrivibili, SSL/CA bundle e `settings.json` (`DEFAULT_SETTINGS` con merge dict annidati).
  - `app/db.py` — copy-once del DB locale, ricerca FTS5/LIKE, `editato`/`verificato`.
  - `app/imdb_datasets.py` — sync incrementale IMDb Non-Commercial Datasets con controllo HTTP `HEAD` preventivo (`ETag`/`Last-Modified`/`Content-Length`), diff `INSERT`/`UPDATE`/skip in `imdb_titles.db` separato, lookup e filtri offline.
  - `app/tmdb.py` — API TMDB v3: ricerca film/serie/persone, `/discover`, generi, dettagli, trailer, correlati/consigliati e `/watch/providers` (`it` + dizionario completo `results` per fallback estero).
  - `app/tv_sources.py` — registro modulare fonti Serie TV, schema normalizzato e ricerca.
  - `app/omdb.py` — ricerca e dettagli film via API OMDb con contatore quota giornaliera.
  - `app/wiki.py` — verifica metadati Wikipedia IT / Wikidata.
  - `app/unified_search.py` — ricerca parallela multi-fonte, matching e ricerca web opzionale.
  - `app/streaming.py` — risoluzione streaming free (`.meme` + JSON Stream4Me), filtri anti-domini scaduti/parcheggiati, piattaforme gratuite ufficiali, servizi in abbonamento, API dedicate (YouTube Data API v3, Internet Archive, ARTE.tv) e fallback estero.
  - `app/exporter.py` — esportazione `.xlsx`, `.pdf`, `.docx`.
  - `app/updater.py` — auto-update da GitHub Releases (SHA-256, preserva `mereghetti_full.db`).
  - `app/ui/index.html`, `app/ui/styles.css`, `app/ui/app.js` (+ sfondo risograph, watermark, font `AmaticSC-Bold.ttf`) — UI unificata.
  - `data/db/mereghetti_full.db` — DB SQLite principale (copy-once, mai sovrascritto lato utente).
  - `tests/test_*.py` — 70 test unitari Python.

## 2. Interfaccia e UX attuale
- **Palette e intestazione:** sfondo carta risograph `#f7edd4` (`--bg-paper`), card `#fdf8eb`, testi/accenti teal `#0e4d52`/`#115e63` e rosso primario `#c82348`. Intestazione con titolo **"Mestolo 2011"** (renderizzato uppercase in `Amatic SC`) e sottotitolo **"Film e serie tv"**.
- **Tab principali:** `Cerca nel dizionario` e `Sfoglia e scopri` (Serie TV senza filtri ordinate per `last_episode_to_air.air_date` desc con `popularity.desc` come tie-breaker, escludendo News/Reality/Soap/Talk; card Serie TV con badge compatto `1 stagione`/`N stagioni` caricato in asincrono tramite cache condivisa max 5 richieste parallele), toggle contenuto `Film` / `Serie TV`, toggle fonti di ricerca (`Tutte le fonti`, `Mereghetti 2011`, `TMDB`, `OMDb`) e pannello `Filtri avanzati` (stelle, anno, durata, colore, paese, genere/voto/persona TMDB, voto/ordinamento IMDb, checkbox campi di ricerca).
- **Scheda dettaglio:** modale con parte superiore riorganizzata su 3 righe fisse (Riga 1: `Vedi in streaming free` e `Guarda trailer` affiancati senza stiramento verticale; Riga 2: badge streaming IT o box azzurro estero a tutta larghezza; Riga 3: feedback dedicato dello streaming free), eventuali pulsanti secondari (indietro / `Apri scheda Mereghetti`) in `.modal-utility-actions` sopra la Riga 1, locandina, box riepilogativo delle stagioni uscite per Serie TV (`Stagione N, episodi M, anno YYYY`/`anno n.d.`), evidenziazione termini di ricerca coerente con i font, titoli correlati/consigliati cliccabili, barra esportazione (`.xlsx`/`.pdf`/`.docx`), voti IMDb/OMDb/TMDB (chip vuoti senza voto/testo nascosti), pulsanti `Edit` / verifica Wikipedia e selezione testo abilitata (`text_select=True`).
- **Impostazioni (5 tab):** `Aggiornamenti`, `Gestione database` (stato/sync incrementale IMDb con data e ora *"DD/MM/YYYY alle HH:MM"* + riepilogo nuovi/aggiornati/invariati, card API Key TMDB, OMDb e YouTube con info inline aperte se vuote e completamente nascoste se già salvate), `Gestione streaming` (sezioni A/B/C), `Disinstalla`, `Info`.

## 3. Database, API e Fonti configurate
- **SQLite locale (`mereghetti_full.db`):** tabella `films` (`id`, `titolo_it`, `stelle`, `titolo_orig`, `paese`, `anno`, `colore`, `durata_min`, `regista`, `cast`, `recensione`, `editato`, `verificato`, `verificato_fonte`) + indice virtuale FTS5 `films_fts`.
- **SQLite separato IMDb (`imdb_titles.db`):** tabella `imdb_titles` (`tconst` PK, `title_type`, `primary_title`, `original_title`, `norm_primary`, `norm_original`, `start_year`, `runtime_min`, `genres`, `average_rating`, `num_votes`) con indici su titoli normalizzati, anno, voto e voti. Metadata e header HTTP salvati in `cache/imdb/meta.json`.
- **Fonti attive:** per Film: Mereghetti 2011, TMDB, OMDb, IMDb locale, Wikipedia/web; per Serie TV: TMDB via `app/tv_sources.py`.
- **API esterne e chiavi (`settings.json`):** `tmdb_api_key`, `omdb_api_key`, `youtube_api_key` (tutte con guida inline visibile solo se la chiave è vuota; nessun link/pulsante info se già salvata); Internet Archive (`archive.org/advancedsearch.php`) e ARTE.tv (`api.arte.tv`) senza chiave API (solo toggle attivo/disattivo); `allow_ai_web_search` booleano.

## 4. Logica Streaming e Provider (regole effettive nel codice)
- **Sezione A (Streaming free non ufficiali):** `StreamingCommunity` fisso al `#1` risolto via bridge `.meme` (mai `/it/search?q=` diretto su `.meme`) + siti caricati live dal JSON Stream4Me (`raw.githubusercontent.com/Stream4me/addon/master/channels.json`) con spunta e riordino `↑`/`↓`. Esclusione automatica di `streamingcommunity`, `raiplay`, `youtube`, `arte`, `mediaset`, `pluto`, `rakuten`, `chili`, `plex`, `archive` e tutte le piattaforme ufficiali (`_EXCLUDED_FREE_JSON_TOKENS`). Rilevamento anti-domini scaduti/parcheggiati (Sedo, GoDaddy, domainname.de, assenza cues cinema). Feedback inline nella Riga 3: `Controllo <Sito>...` durante la verifica, `Aperto su <Sito>` con riga compatta `Scartati:` se altri siti sono falliti, oppure `Nessun sito free raggiungibile al momento` con mini-report elenco e causa reale per ogni sito provato (`errore 404 (pagina non trovata)`, `link non estratto da .meme`, `timeout (nessuna risposta)`, `bloccato (errore 403 / Cloudflare)`, `dominio scaduto o parcheggiato`, `errore di rete / possibile blocco DNS`).
- **Sezione B (Piattaforme gratuite ufficiali):**
  - Via TMDB `results.IT` in `free`/`ads`: `RaiPlay` (con probe diretto `/programmi/<slug>` prioritario e copia titolo se da ricerca TMDB), `Mediaset Infinity`, `Pluto TV`, `Rakuten TV`, `CHILI`, `Plex` (tutte attive di default).
  - Via API dedicate: **YouTube Data API v3** (attiva se `youtube_api_key` impostata), **Internet Archive** (`archive.org/advancedsearch.php`, `mediatype:movies`, `downloads desc`, toggle attivo di default), **ARTE.tv** (`api.arte.tv`, toggle attivo di default).
- **Sezione C (Servizi in abbonamento, TMDB `results.IT.flatrate`):** `Netflix`, `Amazon Prime Video`, `Disney+`, `NOW / Sky`, `Apple TV+`, `Paramount+`, `Crunchyroll`, `MUBI`, `Infinity+` (tutti attivi di default con opt-out). Mappa URL invariata con copia titolo silenziosa negli appunti dove prevista (`Netflix`, `Disney+`, `NOW / Sky`, `Paramount+`, `Infinity+`, `Mediaset Infinity`, `Pluto TV`, `RaiPlay` da TMDB), senza alcun banner `"Titolo copiato per..."` sotto ai badge.
- **Cache condivisa, whitelist e fallback estero:** `/api/streaming/check-services-batch` interroga tutte le piattaforme supportate (`include_all_supported=True`) e restituisce `available` + `foreign_availability`. La cache frontend (`streamingAutoBadgesCache`) è condivisa tra card e scheda dettaglio; il toggle opt-out filtra i badge in fase di rendering (`refreshAllVisibleStreamingBadges`) senza rifare chiamate API. Mai mostrati badge fuori whitelist. Se nessun servizio abilitato è disponibile in `IT`, la card mostra il pill `Solo estero (N)` e la scheda dettaglio il riquadro con paesi e piattaforme esteri.

## 5. Funzionalità completate vs Bug aperti / TODO
- **Funzionanti / Completate:** ricerca locale/multi-fonte/novità/serie TV (con ordinamento ultimo episodio uscito, badge stagioni asincrono con cache e box riepilogativo stagioni uscite); esportazione Excel/PDF/Word; auto-update da GitHub Releases; sync incrementale IMDb con controllo `HEAD`, diff riga per riga, data/ora e riepilogo visibili; info inline API Key (aperte se vuote, nascoste se salvate) per TMDB/OMDb/YouTube; streaming A/B/C con whitelist, opt-out senza re-fetch, `Crunchyroll`, API dedicate e fallback estero; modale dettaglio a 3 righe fisse e mini-report streaming free; 70 test unitari verdi.
- **Bug aperti / TODO / In sospeso:** nessun commento `TODO`/`FIXME` attivo rilevato; `node` non installato localmente nell'ambiente di sviluppo (controllo sintattico `node --check` su `app/ui/app.js` non eseguito in locale).
