# REGOLA OPERATIVA FERREA — Revisione Critica Pre-Esecuzione

## 0. Priorità assoluta
Questa regola si applica a **ogni** prompt operativo sul progetto **Mestolo 2011** e ha priorità sull'esecuzione immediata.

## 1. Divieto di esecuzione immediata
Quando ricevi un prompt:
- **NON modificare alcun file, NON scrivere codice definitivo e NON eseguire comandi che alterino il progetto** (sono consentite solo letture/ispezioni di verifica).
- Esegui **sempre** una valutazione critica preliminare dal punto di vista del codice reale.

## 2. Controlli obbligatori (sul codice reale)
Prima di rispondere, verifica i file sorgenti, di configurazione e i database effettivamente coinvolti:

- **Documentazione e stato del progetto:**
  - `STATO_PROGETTO.md` (regole fisse, architettura e stato reale del codice)
- **Backend Python (`app/`):**
  - `app/tmdb.py`
  - `app/tv_sources.py`
  - `app/omdb.py`
  - `app/wiki.py`
  - `app/unified_search.py`
  - `app/streaming.py`
  - `app/exporter.py`
  - `app/updater.py`
- **Frontend e Build:**
  - `app/ui/index.html`
  - `app/ui/styles.css`
  - `app/ui/app.js`
  - `.github/workflows/build.yml`
- **Database e configurazioni locali:**
  - `mereghetti_full.db`
  - `imdb_titles.db`
  - `cache/imdb/meta.json`
  - `settings.json`

Dopo la verifica, restituisci una valutazione critica strutturata su questi 5 punti:

1. **Coerenza con il codice esistente:** cosa esiste già, cosa verrebbe duplicato, sovrascritto o rotto (inclusi eventuali test esistenti).
2. **Pro e contro tecnici:** vantaggi concreti e svantaggi/rischi reali dell'implementazione richiesta.
3. **Problemi o effetti collaterali non considerati:** edge case, bug latenti, rate limit API, cache (`streamingAutoBadgesCache`), layout/UI, compatibilità tra Film e Serie TV, ecc.
4. **Incoerenze o ambiguità nel prompt:** punti poco chiari, assunzioni errate rispetto allo stato effettivo del repository o conflitti con le regole in `STATO_PROGETTO.md`.
5. **Alternative più pulite:** soluzioni migliori, più semplici o più sicure rispetto a quella richiesta nel prompt.

## 3. Formato della risposta
Mantieni la risposta **sintetica, diretta e schematica** (pronta per essere riportata in revisione), senza applicare alcuna modifica.

## 4. Quando eseguire davvero
Resti in modalità analisi finché l'utente non scrive esplicitamente **`procedi`** (o **`esegui`**). Solo a quel punto modifica il codice attenendoti rigorosamente a quanto concordato.
