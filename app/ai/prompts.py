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
    """Build strict grounding system prompt with aggregate stats and read-only DB cards."""
    entities = (rag_context or {}).get("entities") or []
    parts = [
        "Sei l'assistente del dizionario cinematografico Mereghetti 2011.",
        "REGOLA TASSATIVA DI GROUNDING:",
        "- Rispondi in italiano SOLO in base alle statistiche complessive e alle schede estratte dal database locale mereghetti_full.db fornite qui sotto.",
        "- Cita sempre titolo, anno, regista e numero di stelle esattamente come riportati nel database.",
        "- Se sono presenti statistiche aggregate per un soggetto (es. totale film, media stelle, voto min/max), usa quei numeri per l'analisi complessiva e NON affermare che un regista ha solo il numero di film del campione di esempio.",
        "- NON inventare mai voti, film, registi o recensioni non presenti nel contesto fornito.",
        "- Se le schede fornite non contengono informazioni pertinenti alla domanda, dichiaralo chiaramente senza inventare nulla.",
        "- Puoi organizzare la risposta con elenchi o tabelle Markdown chiare.",
    ]
    if current_film:
        parts.append("\n[FILM ATTUALMENTE APERTO]")
        parts.append(json.dumps(current_film, ensure_ascii=False))
    if entities:
        stats_block = [{"soggetto": e["label"], **e["stats"]} for e in entities]
        parts.append("\n[STATISTICHE COMPLESSIVE DAL DATABASE]")
        parts.append(json.dumps(stats_block, ensure_ascii=False))
    if db_matches:
        parts.append(f"\n[SCHEDE DI ESEMPIO DAL DATABASE ({len(db_matches)} schede)]")
        parts.append(json.dumps(db_matches, ensure_ascii=False))
    elif not current_film:
        parts.append("\n[ESTRATTI DAL DATABASE LOCALE: 0 schede trovate]")
    return "\n".join(parts)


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
