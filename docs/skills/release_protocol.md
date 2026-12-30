# Regola permanente di commit (`committa`) — MESTOLO 2011

Ogni volta che l'utente scrive la parola **`committa`** (anche dentro una frase come "ok committa"), esegui in sequenza questi **3 passaggi senza chiedere conferma**:

1. **Analizza lo stato attuale del codice** del repository e crea (o sovrascrivi) il file **`STATO_PROGETTO.md`** nella root del progetto.
   - Basati **esclusivamente** su ciò che è effettivamente implementato nei file del progetto (non inventare funzioni non ancora scritte o solo discusse).
   - Usa esattamente questa struttura compatta:

```markdown
# STATO PROGETTO: MESTOLO 2011
Ultimo aggiornamento: [DATA E ORA]

## 0. Regola di priorità
Questo documento riflette lo stato reale del codice e ha priorità assoluta su tutte le vecchie conversazioni o appunti precedenti in caso di contrasto.

## 1. Struttura file e architettura
- Stack tecnico (linguaggi, framework, librerie principali)
- Elenco compatto dei file/cartelle principali e relativo ruolo

## 2. Interfaccia e UX attuale
- Palette colori, intestazione (titolo "MESTOLO 2011", sottotitolo "FILM E SERIE TV") e layout generale
- Tab principali (`CERCA NEL DIZIONARIO` e `SFOGLIA E SCOPRI`) e controlli effettivamente visibili in ciascuna
- Comportamento della scheda dettaglio (locandina, trailer, evidenziazione con ereditarietà font, titoli correlati/consigliati cliccabili, barra esportazione, voto IMDb/OMDb, selezione testo)
- Struttura attuale delle Impostazioni

## 3. Database, API e Fonti configurate
- Schema sintetico del database locale SQLite (Mereghetti / IMDb se presente)
- Fonti attive per Film e per Serie TV
- API esterne integrate (TMDB, OMDb, IMDb, YouTube, Internet Archive, ARTE.tv, AI/web search) e gestione chiavi

## 4. Logica Streaming e Provider (regole effettive nel codice)
- Sezione A (Streaming free non ufficiali): ordine, gestione StreamingCommunity (.meme), JSON Stream4Me, filtri anti-domini scaduti, esclusione RaiPlay e feedback di stato/errori
- Sezione B/C (Piattaforme gratuite ufficiali e abbonamenti): quali sono incluse, verifica TMDB (`/watch/providers` `flatrate` vs `free`/`ads`), cache condivisa tra elenco e scheda dettaglio, link/comportamento per singolo servizio (incluso copia titolo per Disney+, NOW/Sky, Paramount+, Infinity+, RaiPlay)

## 5. Funzionalità completate vs Bug aperti / TODO
- **Funzionanti / Completate:** elenco sintetico
- **Bug aperti / TODO / In sospeso:** eventuali problemi noti o commenti `TODO`/`FIXME` presenti nel codice
```

2. **Stage e commit** (includendo sempre `STATO_PROGETTO.md`, e verificando che `data/db/mereghetti_full.db` non sia stato modificato dopo il primo commit iniziale):
   ```powershell
   git add -A
   git commit -m "<messaggio sintetico che riassume le modifiche reali>"
   ```

3. **Push su GitHub:**
   ```powershell
   git push
   ```

## Risposta finale dopo `committa`
- Rispondi **solo** con un riepilogo di 2 righe:
  - Commit creato (con breve descrizione) e conferma che `STATO_PROGETTO.md` è stato aggiornato e pushato su GitHub.
  - Se non è ancora configurato un remote GitHub, avvisa l'utente indicando che deve collegare il repository remoto una volta sola.
- Nessun polling automatico delle build di GitHub Actions dopo il push.
