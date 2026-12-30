# AGENTS.md — Istruzioni operative (`dizionario_2011`)

- **Revisione critica obbligatoria pre-esecuzione:** prima di modificare qualsiasi file o eseguire comandi che alterino il progetto in risposta a un prompt operativo, leggi e applica rigorosamente `REGOLA_OPERATIVA_ANTIGRAVITY.md`. Non eseguire mai modifiche finché l'utente non scrive esplicitamente `procedi` o `esegui`.

Repository GitHub: **`dizionario_2011`** (non usare "Mereghetti" nel nome del repository né nei titoli pubblici).

## Regole chiave
1. **Piattaforme:** solo desktop **Windows (x64)** e **macOS Apple Silicon (M4 / arm64)**. Nessun target mobile in questa fase.
2. **Database (`data/db/mereghetti_full.db`):**
   - Da committare e pushare **una sola volta** al rilascio iniziale; mai più modificato né ripushato nei rilasci successivi.
   - L'app aggiornata **non deve mai riscaricare né sovrascrivere** il DB già presente sul dispositivo dell'utente (rischio perdita modifiche `Edit`).
   - Le `stelle` originali nel DB **non vanno mai sostituite** da voti di siti esterni.
3. **Coerenza grafica:** ogni pannello, modale, bottone o stato aggiunto deve rispettare palette, tipografia, raggi dei bordi, spaziature e stile dei bottoni esistenti.
4. **Architettura AI (Lazy-Start):**
   - L'AI locale non si avvia mai all'apertura dell'app (solo *on demand* su click "Chiedi a AI").
   - Discovery modelli locali al primo avvio (checkbox) + check leggero successivo; supporto multi-provider cloud/locale con fallback configurabile.
   - Verifica metadati via Wikipedia/Wikidata (esclusi `recensione` e `stelle`), `Edit` manuale e verifica assistita AI solo tramite diff revisionabile.
5. **Hardware & Branch:** evitare build pesanti su macchina locale (Windows CPU-only, 8 GB RAM); lavorare sempre su `dev` e toccare `main` solo secondo protocollo.

## Riferimenti
- Struttura e schema DB: [`PROJECT_MAP.md`](PROJECT_MAP.md) (da aggiornare a ogni cambio file, max 70 righe).
- Regola permanente per `committa` (rigenera `STATO_PROGETTO.md` dal codice reale + `git add -A` + `git commit` + `git push` senza chiedere conferma, riepilogo finale di 2 righe): [`docs/skills/release_protocol.md`](docs/skills/release_protocol.md).
