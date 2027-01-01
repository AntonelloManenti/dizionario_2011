# Aggiungere una nuova fonte di ricerca (`CERCA NEL DIZIONARIO`)

La ricerca multi-database di **`CERCA NEL DIZIONARIO`** è guidata dal registro centrale **`app/source_registry.py`** per tutti e 3 i media (`movie`, `tv`, `anime`).
Per integrare un nuovo DB locale o un'API esterna (es. AniList, Jikan, TVmaze, dizionario serie TV locale) **non servono `if` sparsi in HTML, JS o CSS**: bastano 3 passi.

---

## Passo 1 — Scrivi l'adapter normalizzato
Crea un modulo (es. `app/anilist.py`) che espone un handler compatibile con `SourceHandler`:

```python
def search_anilist_adapter(
    *,
    query: str,
    filters: dict[str, Any],
    settings: dict[str, Any],
    media_type: str,
    db_path: Path,
    timeout: float,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    items = [
        {
            "id": "12345",
            "source": "anilist",
            "media_type": media_type,
            "titolo_it": "Cowboy Bebop",
            "titolo_orig": "カウボーイビバップ",
            "anno": 1998,
            "regista": "Shinichirō Watanabe",
            "recensione": "Sinossi...",
            "poster_url": "https://...",
            "external_ids": {
                "anilist_id": "1",
                "mal_id": "1",
                "imdb_id": "tt0213338",   # opzionale, abilita merge ID-first
            },
            "ratings": [{"label": "AniList", "kind": "score", "display": "8.7/10"}],
        }
    ]
    return items, {"active": True, "count": len(items)}
```

- Popola sempre `external_ids` (`imdb_id`, `tmdb_id`, `mal_id`, `anilist_id`, `wikidata_id`, `tvdb_id`) quando disponibili: l'orchestratore esegue prima il merge **ID-first** (bloccando falsi merge su ID confliggenti) e poi il fallback controllato titolo + anno ±1.
- Rispetta `timeout` nella richiesta HTTP così il timeout per singola fonte resta reale e non blocca gli altri DB.

---

## Passo 2 — Registra una sola `SourceSpec` in `app/source_registry.py`
Aggiungi la specifica in `_register_builtin_sources()` (o via `register_source(...)`):

```python
SourceSpec(
    id="anilist",
    label="AniList",
    short_label="AniList",
    category="catalog_general",          # una delle 4 categorie fisse
    media_types=("anime",),              # sottoinsieme di ("movie", "tv", "anime")
    role="primary_catalog",              # editorial_local | primary_catalog | enrichment | encyclopedia
    supports_text_search=True,
    supports_discover=True,              # False = saltata automaticamente a testo vuoto
    supports_fields=("titolo_it", "titolo_orig", "regista", "anno"),
    filter_capabilities=("year", "genre"),
    requires_api_key=False,
    settings_key="",
    enabled_by_default=True,
    selectable_in_dropdown=True,
    show_in_source_strip=True,
    display_order=25,
    timeout_sec=5.0,
    merge_priority=15,                   # o field_priorities={"poster": 5}
    handler=search_anilist_adapter,
)
```

Il frontend legge automaticamente `/api/startup` (`search_sources`) e `/api/search/sources`:
- attiva il dropdown `Tutte le fonti ▾` appena un media supera 1 fonte selezionabile;
- genera checkbox, chip di `Ricerca avanzata`, pillole `FONTE` (con passaggio automatico 1 riga ↔ 2 righe) e tag neutri risograph con pallino categoria.

---

## Passo 3 — Aggiungi un test unitario offline (`unittest`)
In `tests/test_<fonte>.py` (o `tests/test_source_registry.py`), verifica senza rete (usando mock e `snapshot_registry()` / `restore_registry()` in `try...finally`):
1. validità della `SourceSpec` (categoria, `media_types`, nessuna collisione ID);
2. esecuzione via `search_all_sources(..., media_type=...)`, deduplica ID-first e `sources_status`;
3. comportamento su timeout / errore parziale senza bloccare le altre fonti.
