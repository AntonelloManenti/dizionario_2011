"""Prompt builders and strict diff sanitization for AI chat and Edit verification."""

from __future__ import annotations

import json
import re
from typing import Any

VERIFY_ALLOWED_FIELDS = ("titolo_it", "titolo_orig", "anno", "durata_min", "colore", "paese", "regista", "cast")


def _format_tmdb_context_block(tmdb_context: dict[str, Any] | None) -> list[str]:
    if not tmdb_context:
        return []
    out: list[str] = []
    items = tmdb_context.get("items") or []
    note = (tmdb_context.get("note") or "").strip()
    if items:
        out.append(f"\n[DATI LIVE DA TMDB ({len(items)} risultati)]")
        out.append(json.dumps(items, ensure_ascii=False))
    elif note:
        out.append(f"\n[STATO TMDB]: {note}")
    return out


def _format_web_context_block(web_results: list[dict[str, Any]] | None) -> list[str]:
    if not web_results:
        return []
    return [
        f"\n[DATI LIVE DAL WEB ({len(web_results)} risultati)]",
        json.dumps(web_results, ensure_ascii=False),
    ]


def _source_hierarchy_rules(web_search_enabled: bool) -> list[str]:
    web_rule = (
        "- Fonte 3 [Web]: la ricerca web è ABILITATA per integrare informazioni recenti, mancanti o esterne ai database, citando il sito/URL."
        if web_search_enabled
        else "- Fonte 3 [Web]: la ricerca web è DISABILITATA; NON usare conoscenze web non fornite nel contesto."
    )
    return [
        "GERARCHIA DELLE FONTI E RACCONTO NATURALE:",
        "1. [Mereghetti] — Dati del database locale (priorità massima; cita sempre titolo, anno, regista e numero di stelle esattamente come riportati nel DB).",
        "2. [TMDB] — Dati in tempo reale da The Movie Database (voto medio /10, generi, cast, regista, paese e sinossi se presenti).",
        web_rule,
        "- RACCONTA CHIARAMENTE DA DOVE HAI PRESO I DATI nella risposta usando frasi naturali in base alle fonti effettivamente consultate, ad esempio: «Nel Mereghetti 2011...», «In TMDB ho trovato che...», «Su OMDb...», «Mentre sul web (sul sito ...) ho trovato che...».",
        "- Cita SOLO le fonti effettivamente presenti nei dati forniti; se una fonte consultata non ha restituito nulla, dillo esplicitamente.",
    ]


def build_chat_system_prompt(
    db_matches: list[dict[str, Any]],
    current_film: dict[str, Any] | None = None,
    rag_context: dict[str, Any] | None = None,
    *,
    tmdb_context: dict[str, Any] | None = None,
    web_search_enabled: bool = False,
    web_results: list[dict[str, Any]] | None = None,
) -> str:
    """Build multi-source grounding system prompt (Mereghetti + TMDB + optional Web)."""
    entities = (rag_context or {}).get("entities") or []
    compact_list = (rag_context or {}).get("compact_list") or []
    parts = [
        "Sei l'assistente del dizionario cinematografico Il Mestolo 2011 (Mereghetti 2011).",
        *_source_hierarchy_rules(web_search_enabled),
        "- Se sono presenti statistiche aggregate per un soggetto (es. totale film, media stelle, voto min/max), usa quei numeri per l'analisi complessiva.",
        "- Rispondi sempre ai quesiti dell'utente in italiano usando i dati forniti; non rispondere mai con un'altra domanda o ripetendo la richiesta.",
        "- Quando ricevi un ELENCO COMPLETO compatto, riporta TUTTI i titoli forniti nell'ordine richiesto, senza fermarti ai primi 3.",
        "- DIVIETO ASSOLUTO: cita SOLO film effettivamente presenti nel contesto fornito; non integrare MAI con conoscenze proprie e non inventare titoli, anni, registi, voti o elenchi.",
        "- Puoi organizzare la risposta con elenchi o tabelle Markdown chiare.",
    ]
    if current_film:
        parts.append("\n[FILM ATTUALMENTE APERTO]")
        parts.append(json.dumps(current_film, ensure_ascii=False))
    if entities:
        stats_block = [{"soggetto": e["label"], **e["stats"]} for e in entities]
        parts.append("\n[STATISTICHE COMPLESSIVE DAL DATABASE]")
        parts.append(json.dumps(stats_block, ensure_ascii=False))
    if compact_list:
        lines = ["anno | titolo_it | (titolo_orig) | stelle | durata | paese"]
        for r in compact_list:
            orig = f"({r['titolo_orig']})" if r.get("titolo_orig") else ""
            dur = f"{r['durata_min']}'" if r.get("durata_min") else ""
            lines.append(
                f"{r.get('anno') or ''} | {r.get('titolo_it') or ''} | {orig} | {r.get('stelle') or ''} | {dur} | {r.get('paese') or ''}"
            )
        parts.append(f"\n[ELENCO COMPLETO DAL DATABASE ({len(compact_list)} film)]")
        parts.append("\n".join(lines))
    if db_matches:
        parts.append(f"\n[SCHEDE CON RECENSIONE ({len(db_matches)} schede)]")
        parts.append(json.dumps(db_matches, ensure_ascii=False))
    elif not current_film and not compact_list:
        parts.append("\n[ESTRATTI DAL DATABASE LOCALE: 0 schede trovate]")
    parts.extend(_format_tmdb_context_block(tmdb_context))
    parts.extend(_format_web_context_block(web_results))
    return "\n".join(parts)


_SQL_LEAK_RE = re.compile(
    r"\b(?:SELECT|FROM|WHERE|JOIN|LIMIT|ORDER\s+BY|GROUP\s+BY)\b",
    re.IGNORECASE,
)


def contains_sql_keywords(text: str) -> bool:
    """Return True if natural-language rewritten text leaked SQL syntax."""
    return bool(_SQL_LEAK_RE.search(str(text or "")))


def sanitize_rewritten_question(text: str, fallback: str) -> str:
    """Discard any SQL-like output from the query rewriter and fall back to the original question."""
    cleaned = str(text or "").strip()
    if not cleaned or contains_sql_keywords(cleaned):
        return str(fallback or "").strip()
    return cleaned


def build_orchestrator_prompts(
    question: str,
    active_sources: list[str],
    *,
    current_film: dict[str, Any] | None = None,
    web_search_enabled: bool = False,
) -> tuple[str, str]:
    """Build Phase 1 prompt for the Analysis Model (Orchestrator) returning strict JSON."""
    sources_str = ", ".join(active_sources) if active_sources else "Mereghetti 2011"
    system_prompt = (
        "Sei l'orchestratore del dizionario cinematografico Il Mestolo 2011.\n"
        f"Sorgenti attive disponibili in questo momento: {sources_str}.\n"
        f"Ricerca Web nativa abilitata: {'SI' if web_search_enabled else 'NO'}.\n"
        "Analizza la domanda dell'utente e rispondi ESCLUSIVAMENTE con un oggetto JSON valido (nessun testo prima o dopo).\n"
        "Usa esattamente uno di questi due schemi:\n"
        "1) Solo se la richiesta è un semplice saluto (es. 'ciao', 'salve') o priva di qualsiasi soggetto cinematografico:\n"
        '{ "stato": "chiarimento", "domanda_utente": "Ciao! Cosa vorresti cercare o chiedere sui film?" }\n'
        "2) Per qualsiasi domanda su film, registi, attori, voti, confronti o calcoli (anche con più domande insieme), rispondi SEMPRE con stato ok:\n"
        '{ "stato": "ok", "sorgenti": ["mereghetti"], "istruzioni_sql": "frase in italiano naturale che descrive cosa cercare", "richiede_calcolo": true/false, "cerca_web_se_manca": true/false }\n'
        "REGOLE TASSATIVE PER 'istruzioni_sql':\n"
        "- Scrivi ESCLUSIVAMENTE una frase in italiano naturale, chiara e sintetica (1-2 frasi).\n"
        "- Mantieni sempre eventuali numeri/limiti presenti nella domanda (es. \"10 migliori\", \"primi 5\").\n"
        "- Rispetta SEMPRE il verso di ordinamento richiesto:\n"
        "  * 'migliori' / 'più belli' / 'più votati' -> ordinati per valutazione decrescente.\n"
        "  * 'peggiori' / 'più brutti' / 'meno votati' -> ordinati per valutazione crescente (dal voto più basso al più alto).\n"
        "- VIETATO scrivere codice SQL, query, nomi di tabelle o colonne (MAI SELECT, FROM, WHERE, LIMIT, ORDER BY, LIKE, JOIN).\n"
        "- Esempi:\n"
        "  Input: i 10 migliori film koreani del 2009\n"
        '  Output per istruzioni_sql: "Elenca i 10 film del 2009 con paese di produzione Corea, ordinati per valutazione decrescente."\n'
        "  Input: mi dici i peggiori film messicani del 2003?\n"
        '  Output per istruzioni_sql: "Elenca i film del 2003 con paese di produzione Messico, ordinati per valutazione crescente (dal voto più basso)."\n'
        "- In 'domanda_utente' scrivi SEMPRE una domanda naturale e contestuale rivolta all'utente (non copiare mai frasi segnaposto o istruzioni).\n"
        "- In 'sorgenti' usa solo nomi tra quelli attivi (es. 'mereghetti', 'tmdb', 'omdb'). "
        "Se la domanda riguarda dati o statistiche generali su sorgenti esterne (es. 'quanti film ha TMDB?') e NON il catalogo locale, NON includere 'mereghetti' in 'sorgenti'."
    )
    user_parts = []
    if current_film:
        user_parts.append(
            f"Film attualmente aperto nella scheda: {current_film.get('titolo_it')} ({current_film.get('anno')}, regia di {current_film.get('regista')})."
        )
    user_parts.append(f"Domanda utente: {question}")
    return system_prompt, "\n\n".join(user_parts)


def parse_orchestrator_response(
    raw_text: str,
    fallback_question: str,
    *,
    web_search_enabled: bool = False,
) -> dict[str, Any]:
    """Parse Phase 1 Orchestrator JSON safely with fallback to 'ok'."""
    cleaned = str(raw_text or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    m = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
    candidate = m.group(0) if m else cleaned
    try:
        parsed = json.loads(candidate)
        if isinstance(parsed, dict):
            stato = str(parsed.get("stato") or "").strip().lower()
            if stato == "chiarimento":
                q_out = str(parsed.get("domanda_utente") or "").strip()
                bad_placeholders = {
                    "domanda sintetica e chiara per chiedere conferma",
                    "domanda sintetica e chiara per chiedere conferma.",
                }
                if not q_out or q_out.lower() in bad_placeholders or q_out.startswith("<scrivi qui"):
                    q_out = "Ciao! Cosa vorresti cercare o chiedere sui film?"
                return {
                    "stato": "chiarimento",
                    "domanda_utente": q_out,
                }
            if stato == "ok":
                sorgenti = parsed.get("sorgenti")
                if not isinstance(sorgenti, list) or not sorgenti:
                    sorgenti = ["mereghetti"]
                return {
                    "stato": "ok",
                    "sorgenti": [str(s).strip().lower() for s in sorgenti if str(s).strip()],
                    "istruzioni_sql": sanitize_rewritten_question(
                        parsed.get("istruzioni_sql") or "", fallback_question
                    ),
                    "richiede_calcolo": bool(parsed.get("richiede_calcolo", False)),
                    "cerca_web_se_manca": bool(parsed.get("cerca_web_se_manca", web_search_enabled)),
                }
    except (json.JSONDecodeError, TypeError, ValueError):
        pass
    return {
        "stato": "ok",
        "sorgenti": ["mereghetti"],
        "istruzioni_sql": fallback_question,
        "richiede_calcolo": False,
        "cerca_web_se_manca": web_search_enabled,
    }


def sanitize_ai_answer_text(text: str) -> str:
    """Strip unwanted leading labels like 'Risposta utente:' or 'Risposta:' from AI answers."""
    cleaned = str(text or "").strip()
    pattern = r"^(?:\*{0,2}\s*(?:risposta\s+utente|ecco\s+la\s+risposta|risposta\s+finale|risposta)\s*:\s*\*{0,2}\s*)+"
    return re.sub(pattern, "", cleaned, flags=re.IGNORECASE).strip()


def build_query_reformulation_prompts(
    question: str,
    schema_text: str,
    *,
    current_film: dict[str, Any] | None = None,
) -> tuple[str, str]:
    """Build prompt for Step 1a: SQL model reformulates informal Italian into clear, non-technical Italian."""
    system_prompt = (
        "Sei l'assistente di ricerca del dizionario cinematografico Il Mestolo 2011.\n"
        "Riceverai una domanda dell'utente e le informazioni disponibili nel catalogo.\n"
        "Riformula la richiesta in italiano semplice, naturale e comprensibile a chiunque per chiarire cosa verrà cercato nel catalogo ed evitare ambiguità (massimo 2-3 righe).\n"
        "REGOLE RIGIDE:\n"
        "- NON usare MAI sintassi o parole SQL (niente SELECT, FROM, WHERE, MIN, MAX, COUNT, AVG, AS, JOIN, ORDER BY, LIMIT).\n"
        "- NON usare MAI nomi tecnici di tabelle o colonne (niente `films`, `durata_min`, `titolo_it`, `regista`, ecc.; scrivi ad esempio 'durata in minuti', 'titolo italiano', 'voto in stelle').\n"
        "- Rispondi SOLO con la riformulazione in italiano chiaro, senza saluti o premesse."
    )
    user_parts = [f"Campi disponibili nel catalogo (solo per tuo riferimento, non citarli con nomi tecnici):\n{schema_text}"]
    if current_film:
        user_parts.append(
            f"Film attualmente aperto nella scheda: {current_film.get('titolo_it')} (regia di {current_film.get('regista')})."
        )
    user_parts.append(f"Domanda utente: {question}")
    return system_prompt, "\n\n".join(user_parts)


def build_text_to_sql_prompts(
    question: str,
    schema_text: str,
    *,
    current_film: dict[str, Any] | None = None,
    failed_sql: str = "",
    error_feedback: str = "",
) -> tuple[str, str]:
    """Build Step 1b Text-to-SQL prompts (returns ONLY a SQLite SELECT/WITH query)."""
    system_prompt = (
        "Sei un esperto DBA. Riceverai uno schema di database SQL e una richiesta in italiano informale. "
        "Rispondi SOLO con la query SQL corretta e formattata, senza spiegazioni aggiuntive. "
        "Rispetta rigorosamente i nomi di tabelle e colonne forniti.\n"
        "REGOLE SQLITE:\n"
        "- Genera una singola query in sola lettura (SELECT o WITH), con LIMIT <= 100.\n"
        "- Quota sempre \"cast\" con i doppi apici.\n"
        "- OBBLIGO DI INCLUDERE I TITOLI: ogni volta che la richiesta riguarda un film (es. il più lungo, il più corto, primo, ultimo, confronto), NON restituire mai solo valori aggregati isolati (es. solo MIN(durata_min) o MAX(durata_min)), ma usa subquery o ORDER BY ... LIMIT 1 / UNION ALL per estrarre sempre titolo_it, anno, regista (se utile) e il valore numerico richiesto.\n"
        "- CALCOLI IN SQL: quando l'utente chiede differenze, somme, medie o conteggi, falli calcolare direttamente alla query SQLite (es. max_durata - min_durata AS differenza_minuti) mantenendo comunque i titoli e i singoli valori quando riguarda film.\n"
        "- Se è citato un ID numerico (es. id 8905, #8905), usa WHERE id = 8905 includendo recensione.\n"
        "- Per campi testuali o multi-valore come paese, regista, \"cast\" e titolo usa SEMPRE LIKE '%...%' (case-insensitive in SQLite), MAI uguaglianza esatta '=' (es. usa paese LIKE '%Corea%' invece di paese = 'Corea del Sud', regista LIKE '%Eastwood%', \"cast\" LIKE '%De Niro%').\n"
        "- ORDINAMENTO PER VOTO: per valutazione decrescente / migliori usa ORDER BY stelle DESC; per valutazione crescente / peggiori / voto più basso usa ORDER BY stelle ASC (escludendo i voti mancanti con AND stelle IS NOT NULL).\n"
        "- Per elenchi cronologici seleziona colonne compatte (anno, titolo_it, titolo_orig, stelle, durata_min, paese) senza recensione.\n"
        "- Per confronti usa aggregazioni (COUNT(*), ROUND(AVG(stelle), 2), MIN(stelle), MAX(stelle)) o UNION ALL.\n"
        "- Per ricerche testuali nelle recensioni usa LIKE '%parola%' oppure JOIN films_fts ON films.id = films_fts.rowid WHERE films_fts MATCH '...'.\n"
        "- Per lunghezza recensione usa SEMPRE LENGTH(recensione) e MAI MAX(recensione) né durata_min."
    )
    user_parts = [f"Schema SQL (CREATE TABLE):\n{schema_text}"]
    if current_film:
        user_parts.append(
            f"Film attualmente aperto nella scheda: id={current_film.get('id')}, titolo_it={current_film.get('titolo_it')}, regista={current_film.get('regista')}."
        )
    user_parts.append(f"Richiesta utente: {question}")
    if error_feedback:
        user_parts.append(
            f"La query precedente ha generato un errore SQLite.\nQuery errata: {failed_sql}\nErrore: {error_feedback}\nCorreggi e restituisci SOLO la nuova query SQLite valida."
        )
    return system_prompt, "\n\n".join(user_parts)


def build_text_operation_plan_prompts(
    question: str,
    row_count: int,
    sample_rows: list[dict[str, Any]],
) -> tuple[str, str]:
    """Build prompt for Step 2a: Text model explains in plain Italian what operation it will perform on extracted rows."""
    system_prompt = (
        "Sei l'assistente editoriale del dizionario cinematografico Il Mestolo 2011.\n"
        "Sono appena stati estratti dei risultati dal catalogo. Prima di scrivere la risposta finale, "
        "spiega all'utente in 1-2 frasi semplici e naturali (zero gergo tecnico o SQL) quale operazione farai "
        "sui risultati estratti (es. elencarli tutti, confrontarli, riassumere le recensioni, calcolare la media, evidenziare differenze).\n"
        "Rispondi SOLO con la breve descrizione dell'operazione da confermare."
    )
    preview = json.dumps(sample_rows[:5], ensure_ascii=False)
    user_prompt = (
        f"Richiesta dell'utente: {question}\n"
        f"Risultati estratti dal catalogo: {row_count} elementi.\n"
        f"Anteprima (prime righe): {preview}"
    )
    return system_prompt, user_prompt


def _format_sql_rows_for_prompt(rows: list[dict[str, Any]]) -> str:
    """Format SQL rows as a clear numbered list when film titles are present, else compact JSON."""
    if not rows:
        return "(nessuna riga)"
    has_titles = any(isinstance(r, dict) and (r.get("titolo_it") or r.get("titolo")) for r in rows)
    if not has_titles:
        return json.dumps(rows, ensure_ascii=False)
    lines: list[str] = []
    for idx, r in enumerate(rows, start=1):
        if not isinstance(r, dict):
            lines.append(f"{idx}. {r}")
            continue
        title = str(r.get("titolo_it") or r.get("titolo") or "").strip()
        if not title:
            lines.append(f"{idx}. {json.dumps(r, ensure_ascii=False)}")
            continue
        year = str(r.get("anno") or "").strip()
        head = f"{title} ({year})" if year else title
        details: list[str] = []
        if r.get("regista"):
            details.append(f"Regia: {r['regista']}")
        if r.get("stelle") not in (None, ""):
            details.append(f"Stelle: {r['stelle']}")
        if r.get("durata_min") not in (None, ""):
            details.append(f"Durata: {r['durata_min']}'")
        if r.get("paese"):
            details.append(f"Paese: {r['paese']}")
        lines.append(f"{idx}. {head}" + (f" — {' — '.join(details)}" if details else ""))
    return "\n".join(lines)


def build_sql_answer_prompts(
    question: str,
    executed_sql: str,
    sql_result: dict[str, Any],
    *,
    current_film: dict[str, Any] | None = None,
    tmdb_context: dict[str, Any] | None = None,
    web_search_enabled: bool = False,
    computed_metrics: dict[str, Any] | None = None,
    cerca_web_se_manca: bool = False,
    web_results: list[dict[str, Any]] | None = None,
) -> tuple[str, str]:
    """Build Phase 3 Synthesizer prompt using SQLite result + optional Python calculations + TMDB + Web."""
    db_rows = list(sql_result.get("rows", []))
    has_db_rows = len(db_rows) >= 1 or int(sql_result.get("row_count", 0) or 0) >= 1
    non_empty_db_rule = (
        [
            "- Il database locale HA RESTITUITO almeno 1 riga: VIETATO scrivere «Non ho trovato i dati richiesti dal database locale». Devi PRIMA riportare i film trovati nel database locale (titolo, anno, paese, stelle, regista se presente), e solo dopo aggiungere eventuali note da Wikipedia/Web attenendoti rigorosamente al testo fornito senza inventare o scambiare nomi di registi."
        ]
        if has_db_rows
        else []
    )
    system_prompt = "\n".join(
        [
            "Sei il sintetizzatore finale del dizionario cinematografico Il Mestolo 2011 (Mereghetti 2011).",
            *_source_hierarchy_rules(web_search_enabled),
            *non_empty_db_rule,
            "- Rispondi sempre ai quesiti dell'utente in italiano usando i dati forniti; non rispondere mai con un'altra domanda o ripetendo la richiesta.",
            "- Rispondi in italiano naturale, diretto e completo, citando esplicitamente i titoli dei film, gli anni, i valori estratti e i calcoli richiesti.",
            "- Quando sono presenti righe dal database e la domanda chiede un elenco o classifica, riporta SUBITO in elenco numerato o puntato i titoli reali ricevuti (con anno, regista e stelle quando disponibili), limitandoti rigorosamente ai dati forniti.",
            "- VIETATO scrivere frasi meta o riassunti generici sui 'parametri calcolati' o sui 'dati contenuti nel testo' senza elencare i film effettivi.",
            "- Ignora eventuali risultati o link Web palesemente non pertinenti alla richiesta.",
            "- VIETATO iniziare la risposta con etichette come 'Risposta utente:', 'Risposta:', 'Ecco la risposta:' o simili.",
            "- Indica sinteticamente la fonte dei dati (Mereghetti 2011, TMDB, OMDb, Web).",
            "- Se mancano informazioni richieste dall'utente"
            + (
                " e la ricerca web è abilitata, usa il Web e segnalalo; altrimenti dichiara esplicitamente che il dato non è presente nei DB attivi."
                if cerca_web_se_manca
                else ", dichiara esplicitamente cosa non è presente nei DB attivi senza inventare nulla."
            ),
            "- Se la query SQL ha restituito un elenco o una tabella, riporta TUTTI i titoli trovati nell'ordine dei risultati senza fermarti ai primi 3.",
            "- DIVIETO ASSOLUTO: cita SOLO film effettivamente presenti nel contesto fornito; non integrare MAI con conoscenze proprie e non inventare titoli, anni, registi, voti o elenchi.",
        ]
    )
    parts = [f"Domanda originale utente: {question}", f"Query SQL eseguita:\n{executed_sql}"]
    if current_film:
        parts.append("Film attualmente aperto:\n" + json.dumps(current_film, ensure_ascii=False))
    parts.append(
        f"Risultati estratti ({sql_result.get('row_count', 0)} righe):\n"
        + _format_sql_rows_for_prompt(list(sql_result.get("rows", [])))
    )
    if computed_metrics:
        parts.append("Calcoli verificati:\n" + json.dumps(computed_metrics, ensure_ascii=False))
    parts.extend(_format_tmdb_context_block(tmdb_context))
    parts.extend(_format_web_context_block(web_results))
    return system_prompt, "\n\n".join(parts)


def build_verify_prompt(
    film: dict[str, Any],
    online_collected: dict[str, Any],
    *,
    check_ocr_typos: bool = False,
) -> tuple[str, str]:
    """Build system and user prompts for Edit assisted verification."""
    allowed = list(VERIFY_ALLOWED_FIELDS)
    if check_ocr_typos:
        allowed.append("recensione")

    system_prompt = (
        "Sei un assistente di verifica metadati cinematografici per dizionario_2011.\n"
        "REGOLA TASSATIVA: il campo 'stelle' NON deve mai essere incluso o modificato.\n"
        f"Campi ammessi nell'output JSON: {', '.join(allowed)}.\n"
        "Confronta i dati attuali del DB con le fonti online reali fornite.\n"
        "Restituisci SOLO un oggetto JSON valido con chiave 'proposals', dove ogni chiave è un campo modificato "
        "e il valore è il nuovo valore proposto (solo se diverso dal DB). "
        "Se non ci sono modifiche necessarie, restituisci {\"proposals\": {}}."
    )
    if not check_ocr_typos:
        system_prompt += "\nNon modificare assolutamente 'recensione'."
    else:
        system_prompt += "\nPer 'recensione', correggi SOLO evidenti refusi di scansione OCR, senza riscrivere lo stile."

    safe_film = {k: v for k, v in film.items() if k != "stelle"}
    user_prompt = (
        "Dati attuali della scheda (stelle escluse):\n"
        + json.dumps(safe_film, ensure_ascii=False, indent=2)
        + "\n\nDati reali raccolti online:\n"
        + json.dumps(online_collected, ensure_ascii=False, indent=2)
    )
    return system_prompt, user_prompt


def parse_and_sanitize_ai_proposals(
    raw_text: str,
    current_film: dict[str, Any],
    *,
    check_ocr_typos: bool = False,
) -> dict[str, Any]:
    """Extract JSON proposals from AI text and strictly block 'stelle' (and 'recensione' unless requested)."""
    cleaned = raw_text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, flags=re.DOTALL)
    if fence:
        cleaned = fence.group(1)
    else:
        brace = re.search(r"(\{.*\})", cleaned, flags=re.DOTALL)
        if brace:
            cleaned = brace.group(1)

    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        return {"proposals": {}, "raw_text": raw_text, "parse_error": True}

    raw_props = parsed.get("proposals", parsed) if isinstance(parsed, dict) else {}
    if not isinstance(raw_props, dict):
        return {"proposals": {}, "raw_text": raw_text, "parse_error": True}

    allowed = set(VERIFY_ALLOWED_FIELDS)
    if check_ocr_typos:
        allowed.add("recensione")

    sanitized: dict[str, Any] = {}
    for field, new_val in raw_props.items():
        if field not in allowed:
            continue  # Strictly blocks 'stelle' and any unknown field
        if new_val in (None, ""):
            continue
        if str(new_val).strip() != str(current_film.get(field) or "").strip():
            sanitized[field] = new_val

    return {"proposals": sanitized, "raw_text": raw_text, "parse_error": False}
