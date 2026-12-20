"""Prompt builders and strict diff sanitization for AI chat and Edit verification."""

from __future__ import annotations

import json
import re
from typing import Any

VERIFY_ALLOWED_FIELDS = ("titolo_it", "titolo_orig", "anno", "durata_min", "colore", "paese", "regista", "cast")


def build_chat_system_prompt(
    db_matches: list[dict[str, Any]],
    current_film: dict[str, Any] | None = None,
    rag_context: dict[str, Any] | None = None,
) -> str:
    """Build strict grounding system prompt with aggregate stats, compact lists, and DB cards."""
    entities = (rag_context or {}).get("entities") or []
    compact_list = (rag_context or {}).get("compact_list") or []
    parts = [
        "Sei l'assistente del dizionario cinematografico Mereghetti 2011.",
        "REGOLA TASSATIVA DI GROUNDING:",
        "- Rispondi in italiano SOLO in base ai dati estratti dal database locale mereghetti_full.db forniti qui sotto.",
        "- Cita sempre titolo, anno, regista e numero di stelle esattamente come riportati nel database.",
        "- Se sono presenti statistiche aggregate per un soggetto (es. totale film, media stelle, voto min/max), usa quei numeri per l'analisi complessiva e NON affermare che un regista ha solo il numero di film del campione di esempio.",
        "- Quando ricevi un ELENCO COMPLETO compatto, DEVI riportare TUTTI i titoli forniti nell'ordine richiesto, senza fermarti ai primi 3 e senza omettere film.",
        "- NON inventare mai voti, film, registi o recensioni non presenti nel contesto fornito.",
        "- Se i dati forniti non contengono informazioni pertinenti alla domanda, dichiaralo chiaramente senza inventare nulla.",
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
    return "\n".join(parts)


def build_text_to_sql_prompts(
    question: str,
    schema_text: str,
    *,
    current_film: dict[str, Any] | None = None,
    failed_sql: str = "",
    error_feedback: str = "",
) -> tuple[str, str]:
    """Build Step 1 Text-to-SQL prompts (returns ONLY a SQLite SELECT/WITH query)."""
    system_prompt = (
        "Sei un generatore di query SQLite in sola lettura per il database mereghetti_full.db.\n"
        "Restituisci ESCLUSIVAMENTE una singola query SQLite valida che inizi con SELECT o WITH (nessun commento o testo extra).\n"
        "REGOLE QUERY:\n"
        "- Usa solo le colonne reali: id, titolo_it, stelle, titolo_orig, paese, anno, colore, durata_min, regista, \"cast\", recensione.\n"
        "- Quota sempre \"cast\" con i doppi apici.\n"
        "- Se l'utente cita un ID numerico (es. id8905, id 8905, #8905, scheda 8905), usa WHERE id = 8905 includendo la colonna recensione.\n"
        "- Per ricerche su regista/attore/titolo usa LIKE '%nome%' (es. regista LIKE '%Scorsese%').\n"
        "- Per elenchi o filmografie in ordine cronologico, seleziona solo colonne compatte "
        "(anno, titolo_it, titolo_orig, stelle, durata_min, paese) senza recensione, ordinando per anno ASC (o DESC se richiesto dal più recente) con LIMIT 100.\n"
        "- Per confronti tra soggetti, usa aggregazioni (COUNT(*), ROUND(AVG(stelle), 2), MIN(stelle), MAX(stelle)) "
        "oppure UNION ALL tra sotto-query.\n"
        "- Per ricerche testuali nelle recensioni usa LIKE '%parola%' oppure JOIN films_fts ON films.id = films_fts.rowid WHERE films_fts MATCH '...'.\n"
        "- Per domande sulla lunghezza della recensione ('recensione più lunga' o 'più corta'), usa SEMPRE LENGTH(recensione) e MAI MAX(recensione) né durata_min.\n"
        "  Esempio 'recensione più lunga': SELECT id, titolo_it, anno, regista, stelle, LENGTH(recensione) AS lunghezza_caratteri, recensione FROM films WHERE recensione IS NOT NULL AND recensione != '' ORDER BY LENGTH(recensione) DESC LIMIT 1\n"
        "- Usa sempre un LIMIT <= 100."
    )
    user_parts = [f"Schema database:\n{schema_text}"]
    if current_film:
        user_parts.append(
            f"Film attualmente aperto nella scheda: id={current_film.get('id')}, titolo_it={current_film.get('titolo_it')}, regista={current_film.get('regista')}."
        )
    user_parts.append(f"Domanda utente: {question}")
    if error_feedback:
        user_parts.append(f"La query precedente ha generato un errore SQLite.\nQuery errata: {failed_sql}\nErrore: {error_feedback}\nCorreggi e restituisci SOLO la nuova query SQLite valida.")
    return system_prompt, "\n\n".join(user_parts)


def build_sql_answer_prompts(
    question: str,
    executed_sql: str,
    sql_result: dict[str, Any],
    *,
    current_film: dict[str, Any] | None = None,
) -> tuple[str, str]:
    """Build Step 2 grounded answer prompt using the real SQLite result."""
    system_prompt = (
        "Sei l'assistente del dizionario cinematografico Mereghetti 2011.\n"
        "REGOLA TASSATIVA DI GROUNDING:\n"
        "- Rispondi in italiano SOLO in base ai dati estratti da SQLite forniti qui sotto.\n"
        "- Cita sempre titolo, anno, regista e numero di stelle presenti nei risultati.\n"
        "- Se la query ha restituito un elenco o una tabella, riporta TUTTI i titoli trovati nell'ordine dei risultati senza fermarti ai primi 3.\n"
        "- NON inventare mai voti, film o informazioni assenti dai risultati.\n"
        "- Se i risultati sono vuoti (0 righe), dichiaralo chiaramente."
    )
    parts = [f"Domanda utente: {question}", f"Query SQL eseguita:\n{executed_sql}"]
    if current_film:
        parts.append("Film attualmente aperto:\n" + json.dumps(current_film, ensure_ascii=False))
    parts.append(
        f"Risultati estratti ({sql_result.get('row_count', 0)} righe):\n"
        + json.dumps(sql_result.get("rows", []), ensure_ascii=False)
    )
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
