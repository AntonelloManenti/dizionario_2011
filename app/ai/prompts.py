"""Prompt builders and strict diff sanitization for AI chat and Edit verification."""

from __future__ import annotations

import json
import re
from typing import Any

VERIFY_ALLOWED_FIELDS = ("titolo_it", "titolo_orig", "anno", "durata_min", "colore", "paese", "regista", "cast")


def build_chat_system_prompt(
    db_matches: list[dict[str, Any]],
    current_film: dict[str, Any] | None = None,
) -> str:
    """Build system prompt with read-only DB context for AI chat."""
    parts = [
        "Sei l'assistente AI integrato nell'app desktop dizionario_2011.",
        "Rispondi in italiano in modo chiaro, conciso e ben strutturato (puoi usare tabelle Markdown o schemi).",
        "Hai accesso in sola lettura al contesto estratto dal database locale dei film fornito qui sotto.",
        "Non inventare mai voti/stelle diversi da quelli presenti nel database.",
    ]
    if current_film:
        parts.append("\n[FILM ATTUALMENTE APERTO]")
        parts.append(json.dumps(current_film, ensure_ascii=False))
    if db_matches:
        parts.append("\n[ESTRATTI DAL DATABASE LOCALE]")
        parts.append(json.dumps(db_matches, ensure_ascii=False))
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
