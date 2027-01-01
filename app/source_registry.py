"""Central data-driven Source Registry for multi-database dictionary search."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Iterable

VALID_CATEGORIES: tuple[str, ...] = (
    "editorial_local",
    "catalog_general",
    "ratings_meta",
    "encyclopedia",
)

VALID_MEDIA_TYPES: tuple[str, ...] = ("movie", "tv", "anime")

VALID_ROLES: tuple[str, ...] = (
    "editorial_local",
    "primary_catalog",
    "enrichment",
    "encyclopedia",
)

CATEGORY_META: dict[str, dict[str, str]] = {
    "editorial_local": {
        "id": "editorial_local",
        "label": "Archivio editoriale",
        "color": "#c82348",
    },
    "catalog_general": {
        "id": "catalog_general",
        "label": "Catalogo generale",
        "color": "#115e63",
    },
    "ratings_meta": {
        "id": "ratings_meta",
        "label": "Voti e metadati",
        "color": "#d98218",
    },
    "encyclopedia": {
        "id": "encyclopedia",
        "label": "Enciclopedia e web",
        "color": "#5b6b5d",
    },
}

# Explicit field-level merge precedence for built-in sources.
# Newly registered sources participate automatically via SourceSpec.field_priorities
# or SourceSpec.merge_priority without modifying this table.
FIELD_MERGE_PRIORITY: dict[str, tuple[str, ...]] = {
    "poster": ("tmdb", "omdb", "wikipedia"),
    "synopsis_list": ("tmdb", "omdb", "local", "wikipedia"),
    "titolo_it": ("tmdb", "omdb", "wikipedia", "local"),
    "titolo_orig": ("tmdb", "omdb", "wikipedia", "local"),
    "anno": ("tmdb", "omdb", "wikipedia", "local"),
    "durata_min": ("tmdb", "omdb", "wikipedia", "local"),
    "paese": ("tmdb", "omdb", "wikipedia", "local"),
    "colore": ("local", "tmdb", "omdb", "wikipedia"),
    "regista": ("tmdb", "omdb", "wikipedia", "local"),
    "cast": ("tmdb", "omdb", "wikipedia", "local"),
    "generi": ("tmdb", "omdb", "wikipedia", "local"),
}

SourceHandler = Callable[..., tuple[list[dict[str, Any]], dict[str, Any]]]


@dataclass(frozen=True)
class SourceSpec:
    """Declarative specification of a search source across movie, tv, and anime."""

    id: str
    label: str
    short_label: str
    category: str
    media_types: tuple[str, ...]
    role: str
    supports_text_search: bool = True
    supports_discover: bool = True
    supports_fields: tuple[str, ...] = ()
    filter_capabilities: tuple[str, ...] = ()
    requires_api_key: bool = False
    settings_key: str = ""
    enabled_by_default: bool = True
    selectable_in_dropdown: bool = True
    show_in_source_strip: bool = True
    display_order: int = 100
    timeout_sec: float = 5.5
    merge_priority: int = 50
    field_priorities: dict[str, int] = field(default_factory=dict)
    handler: SourceHandler | None = None

    def __post_init__(self) -> None:
        sid = str(self.id or "").strip().lower()
        if not sid:
            raise ValueError("SourceSpec.id must be a non-empty string")
        if self.category not in VALID_CATEGORIES:
            raise ValueError(
                f"Invalid category {self.category!r} for source {sid!r}; "
                f"expected one of {VALID_CATEGORIES}"
            )
        if self.role not in VALID_ROLES:
            raise ValueError(
                f"Invalid role {self.role!r} for source {sid!r}; "
                f"expected one of {VALID_ROLES}"
            )
        if not self.media_types or any(m not in VALID_MEDIA_TYPES for m in self.media_types):
            raise ValueError(
                f"Invalid media_types {self.media_types!r} for source {sid!r}; "
                f"expected non-empty subset of {VALID_MEDIA_TYPES}"
            )
        if float(self.timeout_sec) <= 0:
            raise ValueError(f"timeout_sec must be > 0 for source {sid!r}")

    def to_entry(self) -> dict[str, str]:
        """Return compact provenance metadata for card/UI badges."""
        return {
            "id": self.id,
            "label": self.label,
            "short_label": self.short_label,
            "category": self.category,
        }


_REGISTRY: dict[str, SourceSpec] = {}


def register_source(spec: SourceSpec, *, replace: bool = False) -> None:
    """Register a SourceSpec into the central registry."""
    sid = spec.id.strip().lower()
    if sid in _REGISTRY and not replace:
        raise ValueError(f"Source ID collision: {sid!r} is already registered")
    _REGISTRY[sid] = spec


def unregister_source(source_id: str) -> SourceSpec | None:
    """Remove a source from the registry by ID."""
    return _REGISTRY.pop(str(source_id or "").strip().lower(), None)


def get_source(source_id: str) -> SourceSpec | None:
    """Look up a registered SourceSpec by ID."""
    return _REGISTRY.get(str(source_id or "").strip().lower())


def snapshot_registry() -> dict[str, SourceSpec]:
    """Return a shallow copy of the current registry (useful for tests)."""
    return dict(_REGISTRY)


def restore_registry(snapshot: dict[str, SourceSpec]) -> None:
    """Restore the registry from a previous snapshot."""
    _REGISTRY.clear()
    _REGISTRY.update(snapshot)


def list_sources(
    media_type: str | None = None,
    *,
    enabled_only: bool = False,
    dropdown_only: bool = False,
) -> list[SourceSpec]:
    """List registered sources sorted by display_order, optionally filtered."""
    mt = str(media_type or "").strip().lower()
    out: list[SourceSpec] = []
    for spec in _REGISTRY.values():
        if mt and mt not in spec.media_types:
            continue
        if enabled_only and not spec.enabled_by_default:
            continue
        if dropdown_only and not spec.selectable_in_dropdown:
            continue
        out.append(spec)
    out.sort(key=lambda s: (s.display_order, s.id))
    return out


def get_source_entry(source_id: str) -> dict[str, str]:
    """Return normalized provenance entry for any source ID (safe fallback if unregistered)."""
    sid = str(source_id or "").strip().lower()
    spec = _REGISTRY.get(sid)
    if spec is not None:
        return spec.to_entry()
    return {
        "id": sid,
        "label": sid.upper() if len(sid) <= 4 else sid.capitalize(),
        "short_label": sid.upper() if len(sid) <= 4 else sid.capitalize(),
        "category": "encyclopedia",
    }


def get_source_label(source_id: str, *, short: bool = True) -> str:
    """Return display label (short_label by default) for a source ID."""
    entry = get_source_entry(source_id)
    return entry["short_label"] if short else entry["label"]


def ordered_sources_for_field(field_name: str, available_ids: Iterable[str]) -> list[str]:
    """Order available source IDs for a given field using explicit priorities + dynamic fallback.

    Priority rules (lower rank wins):
    1. Explicit `SourceSpec.field_priorities[field_name]` if set on the spec.
    2. Explicit position in `FIELD_MERGE_PRIORITY[field_name]` (mapped to `10 * (index + 1)`).
    3. Fallback to `SourceSpec.merge_priority` (default 50), so newly registered sources
       automatically participate in field selection without editing `FIELD_MERGE_PRIORITY`.
    """
    unique_ids = list(dict.fromkeys(str(sid or "").strip().lower() for sid in available_ids if sid))
    explicit_order = FIELD_MERGE_PRIORITY.get(field_name, ())

    def _rank(sid: str) -> tuple[int, int, str]:
        spec = _REGISTRY.get(sid)
        if spec is not None and field_name in spec.field_priorities:
            return (int(spec.field_priorities[field_name]), spec.display_order, sid)
        if sid in explicit_order:
            idx = explicit_order.index(sid)
            return ((idx + 1) * 10, spec.display_order if spec else 100, sid)
        if spec is not None:
            return (int(spec.merge_priority), spec.display_order, sid)
        return (999, 999, sid)

    unique_ids.sort(key=_rank)
    return unique_ids


def ordered_sources_for_display(available_ids: Iterable[str]) -> list[str]:
    """Order source IDs according to registry display_order."""
    unique_ids = list(dict.fromkeys(str(sid or "").strip().lower() for sid in available_ids if sid))

    def _key(sid: str) -> tuple[int, str]:
        spec = _REGISTRY.get(sid)
        return (spec.display_order if spec is not None else 999, sid)

    unique_ids.sort(key=_key)
    return unique_ids


def is_source_configured(spec: SourceSpec, settings: dict[str, Any] | None = None) -> bool:
    """Check whether a source's required API key or settings toggle is satisfied."""
    cfg = settings or {}
    if spec.requires_api_key:
        return bool(str(cfg.get(spec.settings_key) or "").strip())
    if spec.settings_key and not spec.enabled_by_default:
        return bool(cfg.get(spec.settings_key))
    return True


def serialize_source_spec(spec: SourceSpec, settings: dict[str, Any] | None = None) -> dict[str, Any]:
    """Serialize a SourceSpec into a JSON-safe dict for the frontend UI."""
    return {
        "id": spec.id,
        "label": spec.label,
        "short_label": spec.short_label,
        "category": spec.category,
        "media_types": list(spec.media_types),
        "role": spec.role,
        "supports_text_search": spec.supports_text_search,
        "supports_discover": spec.supports_discover,
        "supports_fields": list(spec.supports_fields),
        "filter_capabilities": list(spec.filter_capabilities),
        "requires_api_key": spec.requires_api_key,
        "settings_key": spec.settings_key,
        "enabled_by_default": spec.enabled_by_default,
        "selectable_in_dropdown": spec.selectable_in_dropdown,
        "show_in_source_strip": spec.show_in_source_strip,
        "display_order": spec.display_order,
        "timeout_sec": spec.timeout_sec,
        "merge_priority": spec.merge_priority,
        "configured": is_source_configured(spec, settings),
    }


def serialize_registry_for_ui(
    settings: dict[str, Any] | None = None,
    media_type: str | None = None,
) -> dict[str, Any]:
    """Return full serialized registry payload for `/api/search/sources` and `/api/startup`."""
    specs = list_sources(media_type=media_type)
    serialized = [serialize_source_spec(s, settings) for s in specs]
    by_media: dict[str, list[str]] = {}
    for mt in VALID_MEDIA_TYPES:
        by_media[mt] = [s.id for s in list_sources(media_type=mt)]
    return {
        "categories": dict(CATEGORY_META),
        "sources": serialized,
        "by_media": by_media,
    }


def _register_builtin_sources() -> None:
    """Register the currently active dictionary sources without adding new external APIs."""
    builtins = (
        SourceSpec(
            id="local",
            label="Mereghetti 2011",
            short_label="Mereghetti",
            category="editorial_local",
            media_types=("movie",),
            role="editorial_local",
            supports_text_search=True,
            supports_discover=True,
            supports_fields=(
                "titolo_it",
                "titolo_orig",
                "regista",
                "cast",
                "recensione",
                "paese",
                "anno",
            ),
            filter_capabilities=("year", "duration", "country", "color", "stars"),
            requires_api_key=False,
            settings_key="",
            enabled_by_default=True,
            selectable_in_dropdown=True,
            show_in_source_strip=True,
            display_order=10,
            timeout_sec=4.0,
            merge_priority=40,
        ),
        SourceSpec(
            id="tmdb",
            label="TMDB",
            short_label="TMDB",
            category="catalog_general",
            media_types=("movie", "tv", "anime"),
            role="primary_catalog",
            supports_text_search=True,
            supports_discover=True,
            supports_fields=(
                "titolo_it",
                "titolo_orig",
                "regista",
                "cast",
                "paese",
                "anno",
            ),
            filter_capabilities=(
                "year",
                "duration",
                "genre",
                "country",
                "person",
                "tmdb_rating",
                "technique",
            ),
            requires_api_key=True,
            settings_key="tmdb_api_key",
            enabled_by_default=True,
            selectable_in_dropdown=True,
            show_in_source_strip=True,
            display_order=20,
            timeout_sec=6.0,
            merge_priority=10,
        ),
        SourceSpec(
            id="omdb",
            label="OMDb",
            short_label="OMDb",
            category="ratings_meta",
            media_types=("movie",),
            role="enrichment",
            supports_text_search=True,
            supports_discover=False,
            supports_fields=("titolo_it", "titolo_orig", "anno"),
            filter_capabilities=("year", "imdb_rating"),
            requires_api_key=True,
            settings_key="omdb_api_key",
            enabled_by_default=True,
            selectable_in_dropdown=True,
            show_in_source_strip=True,
            display_order=30,
            timeout_sec=5.0,
            merge_priority=20,
        ),
        SourceSpec(
            id="wikipedia",
            label="Wikipedia",
            short_label="Wikipedia",
            category="encyclopedia",
            media_types=("movie",),
            role="encyclopedia",
            supports_text_search=True,
            supports_discover=False,
            supports_fields=("titolo_it", "titolo_orig", "anno"),
            filter_capabilities=(),
            requires_api_key=False,
            settings_key="",
            enabled_by_default=True,
            selectable_in_dropdown=False,
            show_in_source_strip=False,
            display_order=40,
            timeout_sec=5.5,
            merge_priority=30,
        ),
        SourceSpec(
            id="web",
            label="Web",
            short_label="Web",
            category="encyclopedia",
            media_types=("movie",),
            role="encyclopedia",
            supports_text_search=True,
            supports_discover=False,
            supports_fields=(),
            filter_capabilities=(),
            requires_api_key=False,
            settings_key="allow_ai_web_search",
            enabled_by_default=False,
            selectable_in_dropdown=False,
            show_in_source_strip=False,
            display_order=50,
            timeout_sec=3.8,
            merge_priority=90,
        ),
    )
    for spec in builtins:
        register_source(spec, replace=True)


_register_builtin_sources()
