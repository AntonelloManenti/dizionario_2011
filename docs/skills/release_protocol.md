# Protocollo di rilascio e commit (`committa`) — `dizionario_2011`

Quando l'utente digita **`committa`**, **NON eseguire subito `git commit` né `git push`**.
Mostra prima il selettore interattivo con **esattamente queste 3 opzioni** (senza aggiungere una 4ª voce di input libero, poiché l'interfaccia la include già automaticamente):

1. **Solo Beta**
   - Aggiorna `README.md` (e `CHANGELOG.md` se presente).
   - Incrementa la versione beta (`-beta.N`) nei file di versione dell'app.
   - Verifica con `git status` / `git diff` che `data/db/mereghetti_full.db` **non** sia stato modificato né ri-aggiunto (unica eccezione: il primissimo commit iniziale del repository).
   - Committa su `dev` e pusha su `origin/dev`.

2. **Allinea Main + Rilascia solo Stabile**
   - Aggiorna `README.md` (e `CHANGELOG.md` se presente).
   - Allinea il branch locale `main` a `dev`.
   - Incrementa la versione stabile su `main`.
   - Verifica che `data/db/mereghetti_full.db` **non** venga modificato né ripushato dopo il primo commit iniziale.
   - Committa su `main`, pusha su `origin/main` (e crea/pusha il tag `v*` se previsto).
   - Riporta il working tree locale sul branch `dev`.

3. **Allinea Main + Rilascia sia Beta che Stabile**
   - Aggiorna `README.md` (e `CHANGELOG.md` se presente).
   - Allinea il branch locale `main` a `dev`.
   - Incrementa le rispettive versioni (`-beta.N` su `dev`, stabile su `main`).
   - Verifica che `data/db/mereghetti_full.db` **non** venga modificato né ripushato dopo il primo commit iniziale.
   - Committa e pusha sia `origin/dev` sia `origin/main` (e tag `v*` se previsto).
   - Riporta il working tree locale sul branch `dev`.

## Comportamento dopo il push (GitHub Actions)
- **Annullamento automatico dei run precedenti in coda:** il workflow `.github/workflows/build.yml` usa `concurrency` (`group: build-desktop-release`, `cancel-in-progress: true`) per annullare automaticamente eventuali build precedenti ancora in coda o in corso quando viene pushato un nuovo tag/rilascio. Se necessario e `gh` è disponibile, verifica/annulla eventuali run precedenti rimasti in `queued` prima di lasciare in esecuzione solo l'ultimo push attuale.
- **Nessun polling automatico:** dopo il `push` su GitHub, **non** rimanere in attesa attiva né eseguire polling sullo stato delle build di GitHub Actions.
- Fornisci subito all'utente il link diretto alla pagina dei workflow GitHub Actions per eventuale *Cancel* o *Re-run*:
  - `https://github.com/AntonelloManenti/dizionario_2011/actions`
- Resta in attesa: intervieni con un fix solo se l'utente segnala un errore di build.
