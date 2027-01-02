const API_ENDPOINTS = Object.freeze({
  startup: '/api/startup',
  settings: '/api/settings',
  favorites: '/api/favorites',
  favoritesToggle: '/api/favorites/toggle',
  search: '/api/search',
  searchSources: '/api/search/sources',
  unifiedSearch: '/api/unified-search',
  wikiSearch: '/api/wiki/search',
  wikiCriticism: '/api/wiki/criticism',
  tmdbSearch: '/api/tmdb/search',
  tmdbNovita: '/api/tmdb/novita',
  tmdbSuggest: '/api/tmdb/suggest',
  tmdbDiscoverSearch: '/api/tmdb/discover-search',
  tmdbRecommendations: '/api/tmdb/recommendations',
  tmdbGenres: '/api/tmdb/genres',
  tmdbWatchProvidersCatalog: '/api/tmdb/watch-providers-catalog',
  tmdbMovie: '/api/tmdb/movie',
  tmdbTv: '/api/tmdb/tv',
  tmdbTvSummaries: '/api/tmdb/tv-summaries',
  tmdbMovieSummaries: '/api/tmdb/movie-summaries',
  localFilm: '/api/film',
  dictionarySameCreator: '/api/dictionary/same-creator',
  omdbSearch: '/api/omdb/search',
  imdbSearch: '/api/imdb/search',
  streamingSources: '/api/streaming/sources',
  streamingVerify: '/api/streaming/verify',
  streamingRefreshJson: '/api/streaming/refresh-json',
  streamingFind: '/api/streaming/find',
  streamingOpen: '/api/streaming/open',
  streamingOpenRaiplay: '/api/streaming/open-raiplay',
  streamingCheckProvider: '/api/streaming/check-provider',
  streamingCheckServicesBatch: '/api/streaming/check-services-batch',
  export: '/api/export',
  verifyWiki: '/api/verify-wiki',
  update: '/api/update',
  markVerified: '/api/mark-verified',
  appUpdateCheck: '/api/app-update/check',
  appUpdateProgress: '/api/app-update/progress',
  appUpdateInstall: '/api/app-update/install',
  appUpdateStageOnExit: '/api/app-update/stage-on-exit',
  appUninstall: '/api/app/uninstall',
});

const form = document.getElementById('searchForm');
const input = document.getElementById('q');
const resultsRootEl = document.getElementById('results');
const resultsSearchEl = document.getElementById('resultsSearch') || resultsRootEl;
const resultsDiscoverMovieEl = document.getElementById('resultsDiscoverMovie') || resultsRootEl;
const resultsDiscoverTvEl = document.getElementById('resultsDiscoverTv') || resultsRootEl;
const resultsDiscoverAnimeEl = document.getElementById('resultsDiscoverAnime') || resultsRootEl;
let resultsEl = resultsSearchEl;

function normalizeMediaType(mt, fallback = 'movie') {
  const val = String(mt || fallback || 'movie').trim().toLowerCase();
  if (val === 'tv' || val === 'anime') return val;
  return 'movie';
}

function isTvLikeMediaType(mt) {
  const val = String(mt || '').trim().toLowerCase();
  return val === 'tv' || val === 'anime';
}

function toTmdbMediaType(mt) {
  return isTvLikeMediaType(mt) ? 'tv' : 'movie';
}
const heroEl = document.getElementById('hero');
const dictAdvOpenBtn = document.getElementById('dictAdvOpenBtn');
const dictAdvModal = document.getElementById('dictAdvModal');
const aiSettingsBtn = document.getElementById('aiSettingsBtn');
const modal = document.getElementById('modal');
const modalBody = document.getElementById('modalBody');
const modalClose = document.getElementById('modalClose');

// ======================== MILK BOTTLE LOADER MODULE ========================
const MILK_LOADER_BASE_DURATION_MS = 6000;
const MILK_LOADER_NUM_PULSES = 6;
const MILK_LOADER_T_FILL_END = 0.56;
const MILK_LOADER_T_FULL_END = 0.70;
const MILK_LOADER_T_EMPTY_END = 0.96;
const MILK_LOADER_INNER_CLIP =
  'M 41 16 L 63 16 L 63 42 C 63 53 81 60 81 73 L 81 124 C 81 131 73 134 52 134 C 31 134 23 131 23 124 L 23 73 C 23 60 41 53 41 42 Z';

let milkLoaderUidCounter = 0;
const milkLoaderActiveInstances = new Set();
const milkLoaderByContainer = new WeakMap();
let milkLoaderRafId = null;
let milkLoaderLastTs = 0;
let milkLoaderTimeSec = 0;
let milkLoaderPhase = 0.06;

function _milkClamp(v, min, max) {
  return Math.max(min, Math.min(max, v));
}

function _milkLerp(a, b, t) {
  return a + (b - a) * t;
}

function _milkEaseInOutCubic(t) {
  return t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
}

function _milkEaseOutCubic(t) {
  return 1 - Math.pow(1 - t, 3);
}

function _milkPrefersReducedMotion() {
  return Boolean(
    typeof window !== 'undefined'
    && window.matchMedia
    && window.matchMedia('(prefers-reduced-motion: reduce)').matches
  );
}

function _ensureMilkLoaderSharedDefs() {
  if (document.getElementById('milkLoaderSharedDefs')) return;
  const ns = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(ns, 'svg');
  svg.setAttribute('id', 'milkLoaderSharedDefs');
  svg.setAttribute('width', '0');
  svg.setAttribute('height', '0');
  svg.setAttribute('aria-hidden', 'true');
  svg.style.position = 'absolute';
  svg.style.width = '0';
  svg.style.height = '0';
  svg.style.overflow = 'hidden';
  svg.style.pointerEvents = 'none';
  svg.innerHTML = `
    <defs>
      <filter id="risograph-ink" x="-8%" y="-8%" width="116%" height="116%">
        <feTurbulence type="fractalNoise" baseFrequency="0.042" numOctaves="2" seed="9" result="noise"></feTurbulence>
        <feDisplacementMap in="SourceGraphic" in2="noise" scale="0.95" xChannelSelector="R" yChannelSelector="G"></feDisplacementMap>
      </filter>
      <linearGradient id="milk-white-grad" x1="0%" y1="0%" x2="100%" y2="0%">
        <stop offset="0%" stop-color="#f2ebdc"></stop>
        <stop offset="22%" stop-color="#fffef9"></stop>
        <stop offset="62%" stop-color="#ffffff"></stop>
        <stop offset="86%" stop-color="#f6f0e3"></stop>
        <stop offset="100%" stop-color="#ece3cf"></stop>
      </linearGradient>
      <linearGradient id="milk-film-grad" x1="0%" y1="0%" x2="0%" y2="100%">
        <stop offset="0%" stop-color="rgba(255,254,249,0)"></stop>
        <stop offset="42%" stop-color="rgba(255,254,249,0.34)"></stop>
        <stop offset="100%" stop-color="rgba(255,254,249,0.52)"></stop>
      </linearGradient>
    </defs>
  `;
  if (document.body) {
    document.body.insertBefore(svg, document.body.firstChild);
  }
}

function _computeMilkBottlePhysics(p) {
  let level = 0;
  let rippleBoost = 0;
  let foamOpacity = 0;
  let filmOpacity = 0;

  if (p < MILK_LOADER_T_FILL_END) {
    const mp = p / MILK_LOADER_T_FILL_END;
    const seg = mp * MILK_LOADER_NUM_PULSES;
    const idx = Math.min(MILK_LOADER_NUM_PULSES - 1, Math.floor(seg));
    const local = seg - idx;
    const segProgress = local < 0.72
      ? _milkEaseOutCubic(local / 0.72) * 0.92
      : 0.92 + ((local - 0.72) / 0.28) * 0.08;
    level = (idx + segProgress) / MILK_LOADER_NUM_PULSES;
    rippleBoost = Math.sin(_milkClamp(local, 0, 1) * Math.PI) * 0.85;
    foamOpacity = _milkClamp(level * 1.15, 0.12, 1);
  } else if (p < MILK_LOADER_T_FULL_END) {
    const ft = (p - MILK_LOADER_T_FILL_END) / (MILK_LOADER_T_FULL_END - MILK_LOADER_T_FILL_END);
    level = 1.0;
    foamOpacity = 1.0;
    rippleBoost = Math.max(0, (1 - ft * 2.1) * 0.35);
  } else if (p < MILK_LOADER_T_EMPTY_END) {
    const et = (p - MILK_LOADER_T_FULL_END) / (MILK_LOADER_T_EMPTY_END - MILK_LOADER_T_FULL_END);
    level = 1.0 - _milkEaseInOutCubic(et);
    foamOpacity = _milkClamp(level * 1.2, 0, 1);
    filmOpacity = Math.sin(_milkClamp(et, 0, 1) * Math.PI) * 0.56;
    rippleBoost = Math.sin(et * Math.PI) * 0.18;
  }

  return { level, rippleBoost, foamOpacity, filmOpacity };
}

function _milkLoaderTick(now) {
  const dt = Math.min(Math.max(0, now - milkLoaderLastTs), 100);
  milkLoaderLastTs = now;
  milkLoaderTimeSec += dt / 1000;
  milkLoaderPhase = (milkLoaderPhase + (dt / MILK_LOADER_BASE_DURATION_MS)) % 1;

  const phys = _computeMilkBottlePhysics(milkLoaderPhase);
  for (const inst of Array.from(milkLoaderActiveInstances)) {
    if (!inst.root || !inst.root.isConnected) {
      milkLoaderActiveInstances.delete(inst);
      continue;
    }
    inst._renderPhysics(phys, milkLoaderTimeSec);
  }

  if (milkLoaderActiveInstances.size > 0) {
    milkLoaderRafId = requestAnimationFrame(_milkLoaderTick);
  } else {
    milkLoaderRafId = null;
  }
}

function _ensureMilkLoaderLoop() {
  if (_milkPrefersReducedMotion()) return;
  if (milkLoaderRafId !== null || milkLoaderActiveInstances.size === 0) return;
  milkLoaderLastTs = performance.now();
  milkLoaderRafId = requestAnimationFrame(_milkLoaderTick);
}

/**
 * Reusable Mestolo 2011 milk bottle loader.
 * Bottle fill/empty loop is strictly decoupled from real `percent` (null hides % row).
 */
function createMilkLoader(container, opts = {}) {
  if (!container) return null;
  _ensureMilkLoaderSharedDefs();

  const existing = milkLoaderByContainer.get(container);
  if (existing) {
    existing.destroy();
  }

  const sizeKey = (opts.size === 'sm' || opts.size === 'md' || opts.size === 'lg') ? opts.size : 'md';
  const isInline = opts.layout === 'inline';
  const isDark = Boolean(opts.dark);
  const heightMap = { sm: 40, md: 68, lg: 108 };
  const height = isInline ? 26 : heightMap[sizeKey];
  const width = Math.round(height * (104 / 142));
  const uid = `milk-inst-${++milkLoaderUidCounter}`;

  const root = document.createElement('div');
  root.className = `milk-loader size-${sizeKey}${isInline ? ' is-inline' : ''}${isDark ? ' is-dark' : ''}`;
  root.setAttribute('role', 'status');
  root.setAttribute('aria-live', 'polite');

  root.innerHTML = `
    <svg class="milk-loader-svg" viewBox="0 0 104 142" width="${width}" height="${height}" aria-hidden="true">
      <defs>
        <clipPath id="${uid}-clip">
          <path d="${MILK_LOADER_INNER_CLIP}" />
        </clipPath>
        <linearGradient id="${uid}-glassGrad" x1="0%" y1="0%" x2="100%" y2="0%">
          <stop offset="0%" stop-color="var(--mb-glass-edge)" />
          <stop offset="28%" stop-color="var(--mb-glass-mid)" />
          <stop offset="72%" stop-color="var(--mb-glass-mid)" />
          <stop offset="100%" stop-color="var(--mb-glass-edge)" />
        </linearGradient>
      </defs>
      <ellipse cx="52" cy="136.5" rx="28" ry="3.8" fill="var(--mb-shadow)" />
      <path d="${MILK_LOADER_INNER_CLIP}" fill="url(#${uid}-glassGrad)" />
      <g clip-path="url(#${uid}-clip)">
        <path id="${uid}-filmL" d="M 23 68 L 32 68 L 30 130 L 23 130 Z" fill="url(#milk-film-grad)" opacity="0" />
        <path id="${uid}-filmR" d="M 72 68 L 81 68 L 81 130 L 74 130 Z" fill="url(#milk-film-grad)" opacity="0" />
        <path id="${uid}-liquid" d="" fill="url(#milk-white-grad)" />
        <g id="${uid}-foamGroup" opacity="0">
          <ellipse id="${uid}-foam1" cx="40" cy="100" rx="8.5" ry="3.1" fill="#ffffff" stroke="var(--mb-meniscus)" stroke-width="0.55" />
          <ellipse id="${uid}-foam2" cx="52" cy="99" rx="10.5" ry="3.6" fill="#fffef9" stroke="var(--mb-meniscus)" stroke-width="0.55" />
          <ellipse id="${uid}-foam3" cx="64" cy="100" rx="8.5" ry="3" fill="#ffffff" stroke="var(--mb-meniscus)" stroke-width="0.55" />
          <circle id="${uid}-fb1" cx="37" cy="99" r="1.6" fill="#ffffff" stroke="var(--mb-meniscus)" stroke-width="0.45" />
          <circle id="${uid}-fb2" cx="57" cy="98.5" r="1.35" fill="#fffef9" stroke="var(--mb-meniscus)" stroke-width="0.45" />
          <circle id="${uid}-fb3" cx="46" cy="101" r="1.1" fill="#ffffff" stroke="var(--mb-meniscus)" stroke-width="0.4" />
        </g>
        <path id="${uid}-meniscus" d="" fill="none" stroke="var(--mb-meniscus)" stroke-width="1.3" stroke-linecap="round" opacity="0" />
      </g>
      <g filter="url(#risograph-ink)" fill="none" stroke="var(--mb-ink)" stroke-linecap="round" stroke-linejoin="round">
        <path d="M 37.5 13 C 37.5 9.2 66.5 9.2 66.5 13 L 66.5 18.5 C 66.5 20 65 20.6 65 22 L 65 42.5 C 65 53 83 60 83 73.5 L 83 124.5 C 83 132.5 74.2 136 52 136 C 29.8 136 21 132.5 21 124.5 L 21 73.5 C 21 60 39 53 39 42.5 L 39 22 C 39 20.6 37.5 20 37.5 18.5 Z" stroke-width="2.05" />
        <path d="M 38.6 22.2 L 38.6 43 C 38.6 53.4 22.2 60.4 22.2 73.8 L 22.2 124 C 22.2 131 30.6 134.5 52 134.5 C 73.4 134.5 81.8 131 81.8 124 L 81.8 73.8 C 81.8 60.4 65.4 53.4 65.4 43 L 65.4 22.2" stroke="var(--mb-ink-soft)" stroke-width="0.85" opacity="0.52" />
        <path d="M 34.5 14 C 34.5 10.8 69.5 10.8 69.5 14 C 69.5 17.4 67.2 19 67.2 19.8 L 36.8 19.8 C 36.8 19 34.5 17.4 34.5 14 Z" stroke-width="1.8" fill="var(--mb-glass-rim)" />
        <ellipse cx="52" cy="12.6" rx="13.8" ry="2.5" stroke-width="1.3" opacity="0.82" />
        <g stroke="var(--mb-ink-soft)" stroke-width="0.82" opacity="0.44">
          <path d="M 73 75 L 73 122" />
          <path d="M 76.5 72 L 76.5 124" />
          <path d="M 72.5 82 L 80 77.5" />
          <path d="M 72 89 L 80.5 84.5" />
          <path d="M 72 96 L 80.5 91.5" />
          <path d="M 72 103 L 80.5 98.5" />
          <path d="M 72 110 L 80.5 105.5" />
          <path d="M 71 117 L 79.5 112.5" />
          <path d="M 58.5 25 L 63.5 22.5" />
          <path d="M 59 31 L 63.8 28.5" />
          <path d="M 24.5 118 L 30.5 122" />
        </g>
      </g>
      <g fill="none" stroke="var(--mb-glass-gloss)" stroke-linecap="round">
        <path d="M 29.8 72 C 28.6 81 28.4 93 28.7 107" stroke-width="2.5" opacity="0.88" />
        <path d="M 29.5 114 L 29.9 120" stroke-width="1.9" opacity="0.78" />
        <path d="M 43.2 26 L 43.2 38" stroke-width="1.5" opacity="0.7" />
      </g>
    </svg>
    <div class="milk-loader-meta">
      <div class="milk-loader-pct" id="${uid}-pct"></div>
      <div class="milk-loader-label" id="${uid}-label"></div>
    </div>
  `;

  container.innerHTML = '';
  container.appendChild(root);

  const elLiquid = root.querySelector(`#${uid}-liquid`);
  const elMeniscus = root.querySelector(`#${uid}-meniscus`);
  const elFilmL = root.querySelector(`#${uid}-filmL`);
  const elFilmR = root.querySelector(`#${uid}-filmR`);
  const elFoamGroup = root.querySelector(`#${uid}-foamGroup`);
  const elFoam1 = root.querySelector(`#${uid}-foam1`);
  const elFoam2 = root.querySelector(`#${uid}-foam2`);
  const elFoam3 = root.querySelector(`#${uid}-foam3`);
  const elFb1 = root.querySelector(`#${uid}-fb1`);
  const elFb2 = root.querySelector(`#${uid}-fb2`);
  const elFb3 = root.querySelector(`#${uid}-fb3`);
  const elPct = root.querySelector(`#${uid}-pct`);
  const elLabel = root.querySelector(`#${uid}-label`);

  function _renderPhysics(phys, timeSec) {
    const yEmpty = 134;
    const yMax = 45; // ~90% capacity, safely below neck
    const surfaceY = _milkLerp(yEmpty, yMax, phys.level);

    if (phys.level > 0.008) {
      const waveAmp = 0.9 + phys.rippleBoost * 2.1;
      const phase = timeSec * 5.8;
      const steps = 16;
      const xStart = 18;
      const xEnd = 86;
      let waveD = '';
      let menD = '';

      for (let i = 0; i <= steps; i++) {
        const u = i / steps;
        const x = _milkLerp(xStart, xEnd, u);
        const wave = Math.sin(u * Math.PI * 2.2 + phase) * waveAmp;
        const y = surfaceY + wave;
        waveD += (i === 0 ? 'M ' : ' L ') + x.toFixed(1) + ' ' + y.toFixed(1);
        menD += (i === 0 ? 'M ' : ' L ') + x.toFixed(1) + ' ' + (y + 0.35).toFixed(1);
      }

      waveD += ` L ${xEnd} ${yEmpty + 4} L ${xStart} ${yEmpty + 4} Z`;
      elLiquid.setAttribute('d', waveD);
      elMeniscus.setAttribute('d', menD);
      elMeniscus.setAttribute('opacity', '0.84');

      elFoamGroup.setAttribute('opacity', phys.foamOpacity.toFixed(2));
      const bob = Math.sin(timeSec * 4.4) * (0.45 + phys.rippleBoost * 0.55);
      elFoam1.setAttribute('cy', (surfaceY - 0.7 + bob * 0.5).toFixed(1));
      elFoam2.setAttribute('cy', (surfaceY - 1.6 - bob * 0.45).toFixed(1));
      elFoam3.setAttribute('cy', (surfaceY - 0.6 + bob * 0.35).toFixed(1));
      elFb1.setAttribute('cy', (surfaceY - 2.3 + bob).toFixed(1));
      elFb2.setAttribute('cy', (surfaceY - 2.8 - bob).toFixed(1));
      elFb3.setAttribute('cy', (surfaceY + 0.6 + bob * 0.4).toFixed(1));
    } else {
      elLiquid.setAttribute('d', '');
      elMeniscus.setAttribute('d', '');
      elMeniscus.setAttribute('opacity', '0');
      elFoamGroup.setAttribute('opacity', '0');
    }

    elFilmL.setAttribute('opacity', phys.filmOpacity.toFixed(2));
    elFilmR.setAttribute('opacity', (phys.filmOpacity * 0.85).toFixed(2));
  }

  function _applyPercent(val) {
    if (typeof val === 'number' && Number.isFinite(val)) {
      const clamped = Math.round(_milkClamp(val, 0, 100));
      root.classList.remove('is-indeterminate');
      elPct.textContent = `${clamped}%`;
    } else {
      root.classList.add('is-indeterminate');
      elPct.textContent = '';
    }
  }

  function _applyLabel(text) {
    elLabel.textContent = typeof text === 'string' ? text.trim() : '';
  }

  function update(patch = {}) {
    if (!patch || typeof patch !== 'object') return;
    if ('percent' in patch) _applyPercent(patch.percent);
    if ('label' in patch) _applyLabel(patch.label);
  }

  function destroy() {
    milkLoaderActiveInstances.delete(instance);
    if (milkLoaderByContainer.get(container) === instance) {
      milkLoaderByContainer.delete(container);
    }
    if (root.parentNode) {
      root.parentNode.removeChild(root);
    }
  }

  const instance = { root, update, destroy, _renderPhysics };
  milkLoaderByContainer.set(container, instance);

  _applyPercent('percent' in opts ? opts.percent : null);
  _applyLabel(opts.label || '');

  if (_milkPrefersReducedMotion()) {
    _renderPhysics(_computeMilkBottlePhysics(0.38), 0.8);
  } else {
    _renderPhysics(_computeMilkBottlePhysics(milkLoaderPhase), milkLoaderTimeSec);
    milkLoaderActiveInstances.add(instance);
    _ensureMilkLoaderLoop();
  }

  return instance;
}

function getMilkLoaderForContainer(container) {
  return container ? (milkLoaderByContainer.get(container) || null) : null;
}

function renderMilkLoaderPlaceholderHtml(opts = {}) {
  const size = (opts.size === 'sm' || opts.size === 'md' || opts.size === 'lg') ? opts.size : 'md';
  const layout = opts.layout === 'inline' ? 'inline' : 'stack';
  const label = typeof opts.label === 'string' ? opts.label : '';
  const pctAttr = (typeof opts.percent === 'number' && Number.isFinite(opts.percent))
    ? ` data-milk-percent="${Math.round(_milkClamp(opts.percent, 0, 100))}"`
    : '';
  const cls = opts.className || (layout === 'inline' ? 'milk-loader-inline-slot' : 'milk-loader-block');
  const tag = layout === 'inline' ? 'span' : 'div';
  const idAttr = opts.id ? ` id="${escHtml(opts.id)}"` : '';
  return `<${tag}${idAttr} class="${escHtml(cls)}" data-milk-loader="1" data-milk-size="${size}" data-milk-layout="${layout}" data-milk-label="${escHtml(label)}"${pctAttr}></${tag}>`;
}

function hydrateMilkLoaders(rootEl) {
  if (!rootEl || typeof rootEl.querySelectorAll !== 'function') return;
  const hosts = rootEl.querySelectorAll('[data-milk-loader="1"]');
  hosts.forEach((host) => {
    const size = host.getAttribute('data-milk-size') || 'md';
    const layout = host.getAttribute('data-milk-layout') || 'stack';
    const label = host.getAttribute('data-milk-label') || '';
    const rawPct = host.getAttribute('data-milk-percent');
    const percent = rawPct !== null && rawPct !== '' ? Number(rawPct) : null;
    host.removeAttribute('data-milk-loader');
    createMilkLoader(host, { size, layout, label, percent });
  });
}


let currentItemsMap = {};

function clearItemsMapByScope(scope) {
  const keys = Object.keys(currentItemsMap);
  if (scope === 'novita_movie' || scope === 'novita_tv' || scope === 'novita_anime') {
    const prefix = `${scope}_`;
    for (const k of keys) {
      if (k.startsWith(prefix)) delete currentItemsMap[k];
    }
    return;
  }
  // Default 'search' scope: clear everything except persistent discover panes
  for (const k of keys) {
    if (!k.startsWith('novita_movie_') && !k.startsWith('novita_tv_') && !k.startsWith('novita_anime_')) {
      delete currentItemsMap[k];
    }
  }
}
let activeKey = null;
let lastQuery = '';
let currentAppVersion = '0.1.0';
let isBetaApp = false;
let currentAppDisplayName = 'Mestolo 2011';
let lastUpdateCheck = null;
let activeSettingsTab = 'updates';
let ignoreBackdropClickUntil = 0;
let modalBackdropMouseDown = false;
let appSettings = {
  tmdb_api_key: '',
  omdb_api_key: '',
  youtube_api_key: '',
  allow_ai_web_search: false,
  streaming_channels_last_updated: '',
  streaming_domain_order: ['streamingcommunity', 'cineblog001', 'ilgeniodellostreaming_cam', 'altadefinizione01'],
  streaming_enabled_domains: {
    streamingcommunity: true,
    cineblog001: true,
    ilgeniodellostreaming_cam: true,
    altadefinizione01: true,
  },
  streaming_anime_fallback_domains: {},
  streaming_anime_domain_order: ['streamingcommunity', 'animeunity', 'animesaturn', 'animeforce', 'animeworld'],
  streaming_anime_enabled_domains: {
    streamingcommunity: true,
    animeunity: true,
    animesaturn: true,
    animeforce: true,
    animeworld: true,
  },
  streaming_anime_custom_sources: [],
  streaming_archive_enabled: true,
  streaming_arte_enabled: false,
  streaming_youtube_enabled: false,
  streaming_free_official: {
    raiplay: true,
    mediaset_infinity: false,
    pluto_tv: false,
    rakuten_tv: false,
    chili: false,
    plex: false,
  },
  streaming_paid_subscriptions: {
    netflix: true,
    prime_video: true,
    disney_plus: true,
    now_sky: true,
    apple_tv_plus: true,
    paramount_plus: false,
    crunchyroll: false,
    mubi: false,
    infinity_plus: false,
  },
  streaming_tmdb_it_providers: [],
  streaming_foreign_providers: [],
};
let lastImdbSyncMessage = '';
let lastImdbSyncPercent = null;
let settingsLoadedFromServer = false;
let startupReadyPromise = null;

function escHtml(s) {
  return String(s ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function escapeRegex(str) {
  return String(str).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

function extractHighlightTerms(rawText, rawQuery) {
  const query = String(rawQuery ?? '').trim();
  if (!query) return [];

  const quoted = [];
  const remainder = query.replace(/"([^"]+)"/g, (_, phrase) => {
    const clean = phrase.trim();
    if (clean) quoted.push(clean);
    return ' ';
  }).trim();

  const terms = [...quoted];
  if (remainder) {
    if (rawText.toLowerCase().includes(remainder.toLowerCase())) {
      terms.push(remainder);
    } else {
      for (const word of remainder.split(/\s+/)) {
        const cleanWord = word.replace(/^"+|"+$/g, '').trim();
        if (cleanWord) terms.push(cleanWord);
      }
    }
  }

  const seen = new Set();
  const unique = [];
  for (const t of terms) {
    const key = t.toLowerCase();
    if (key && !seen.has(key)) {
      seen.add(key);
      unique.push(t);
    }
  }
  unique.sort((a, b) => b.length - a.length);
  return unique;
}

function highlight(text, q) {
  const raw = String(text ?? '');
  if (!raw) return '';
  const terms = extractHighlightTerms(raw, q);
  if (terms.length === 0) return escHtml(raw);

  const re = new RegExp(terms.map(escapeRegex).join('|'), 'gi');
  let out = '';
  let lastIdx = 0;
  let match;

  while ((match = re.exec(raw)) !== null) {
    if (match[0].length === 0) {
      re.lastIndex += 1;
      continue;
    }
    if (match.index > lastIdx) {
      out += escHtml(raw.slice(lastIdx, match.index));
    }
    out += `<mark class="search-highlight">${escHtml(match[0])}</mark>`;
    lastIdx = match.index + match[0].length;
  }

  if (lastIdx < raw.length) {
    out += escHtml(raw.slice(lastIdx));
  }
  return out;
}

function formatStars(val) {
  if (val === null || val === undefined || val === '') return '';
  const num = Number(val);
  const full = Math.floor(num);
  const half = (num - full) >= 0.4 ? '½' : '';
  return '★'.repeat(full) + half + ` (${num.toFixed(1)})`;
}

let imdbStatus = { available: false, count: 0, last_updated: '', size_mb: 0, stale: false, age_days: null };
let imdbSyncJob = null;
let streamingCheckResults = {};
let editingStreamingSourceId = '';

function isImdbStaleDismissed() {
  const until = String((appSettings && appSettings.imdb_stale_dismissed_until) || '').trim();
  if (!until) return false;
  return Date.now() < Date.parse(until);
}

function updateImdbStaleBanner() {
  let banner = document.getElementById('imdbStaleBanner');
  const shouldShow = Boolean(imdbStatus && imdbStatus.available && imdbStatus.stale && !isImdbStaleDismissed() && !imdbSyncJob);
  if (!shouldShow) {
    if (banner) banner.style.display = 'none';
    return;
  }
  if (!banner) {
    banner = document.createElement('div');
    banner.id = 'imdbStaleBanner';
    banner.className = 'download-status-banner';
    document.body.insertBefore(banner, document.body.firstChild);
  }
  const daysTxt = imdbStatus.age_days !== null && imdbStatus.age_days !== undefined ? ` (${imdbStatus.age_days} giorni fa)` : '';
  banner.style.display = 'flex';
  banner.innerHTML = `
    <span>Dati IMDb aggiornati oltre 30 giorni fa${escHtml(daysTxt)}.</span>
    <span style="display:flex;gap:8px;align-items:center;">
      <button type="button" class="btn-ai" style="padding:3px 10px;font-size:0.8rem;" onclick="updateImdbFromBanner()">Aggiorna ora</button>
      <button type="button" class="btn-outline-cream" style="padding:3px 10px;font-size:0.8rem;" onclick="dismissImdbStaleBanner()">Ricordamelo più tardi</button>
    </span>
  `;
}

window.updateImdbFromBanner = function() {
  const banner = document.getElementById('imdbStaleBanner');
  if (banner) banner.style.display = 'none';
  window.openAiSettings('databases');
  setTimeout(() => { window.startImdbSync && window.startImdbSync(); }, 100);
};

window.dismissImdbStaleBanner = async function() {
  const nextDate = new Date(Date.now() + 7 * 24 * 60 * 60 * 1000).toISOString();
  appSettings.imdb_stale_dismissed_until = nextDate;
  const banner = document.getElementById('imdbStaleBanner');
  if (banner) banner.style.display = 'none';
  await persistAppSettings().catch(() => {});
};

function getStreamingSourcesList() {
  if (Array.isArray(appSettings.streaming_sources) && appSettings.streaming_sources.length > 0) {
    return appSettings.streaming_sources;
  }
  return [{
    id: 'streamingcommunity',
    name: 'StreamingCommunity',
    url: 'https://www.streaming-community.meme/',
    is_hub: true,
    is_default: true,
    enabled: true,
    last_status: 'untested',
    last_checked: '',
    last_resolved_url: '',
  }];
}

function renderStreamingManagementHtml() {
  const sources = getStreamingSourcesList();
  const rowsHtml = sources.map(s => {
    const st = s.last_status || 'untested';
    const badge = st === 'ok'
      ? '<span class="role-badge role-ok">Online</span>'
      : (st === 'offline'
          ? '<span class="role-badge role-err">Offline / cambio dominio</span>'
          : '<span class="role-badge role-fallback">Non verificato</span>');
    const detail = streamingCheckResults[s.id] ? ` · ${escHtml(streamingCheckResults[s.id])}` : '';
    const checkedTxt = s.last_checked ? `Ultimo controllo: ${escHtml(String(s.last_checked).slice(0, 16).replace('T', ' '))}` : 'Mai verificato';
    const resolvedHtml = s.last_resolved_url
      ? `<div style="font-size:0.76rem;color:#0f766e;">Dominio risolto: <code>${escHtml(s.last_resolved_url)}</code></div>`
      : '';
    const isEditing = editingStreamingSourceId === s.id;
    const offlineAlert = st === 'offline'
      ? `<div style="margin-top:6px;padding:6px 8px;border-radius:6px;background:#fef2f2;border:1px solid #fecaca;font-size:0.78rem;color:#991b1b;display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
           <span>Il link streaming configurato non risponde (possibile cambio dominio).</span>
           <button type="button" class="btn-outline-cream" style="padding:2px 8px;font-size:0.75rem;" onclick="openEditStreamingSource('${escHtml(s.id)}')">Aggiorna link</button>
         </div>`
      : '';
    const editorHtml = isEditing
      ? `<div style="width:100%;margin-top:8px;padding:8px;border-radius:8px;background:#f8fafc;border:1px solid #e2e8f0;display:flex;gap:6px;flex-wrap:wrap;align-items:center;">
           <input id="editStreamName_${escHtml(s.id)}" type="text" value="${escHtml(s.name)}" placeholder="Nome" style="flex:1;min-width:130px;padding:5px 8px;border:1px solid #cbd5e1;border-radius:6px;" />
           <input id="editStreamUrl_${escHtml(s.id)}" type="url" value="${escHtml(s.url)}" placeholder="https://..." style="flex:2;min-width:220px;padding:5px 8px;border:1px solid #cbd5e1;border-radius:6px;" />
           <label style="font-size:0.78rem;display:flex;gap:4px;align-items:center;">
             <input id="editStreamHub_${escHtml(s.id)}" type="checkbox" ${s.is_hub ? 'checked' : ''} /> Hub
           </label>
           <button type="button" class="btn-save" style="padding:4px 10px;font-size:0.78rem;" onclick="saveEditStreamingSource('${escHtml(s.id)}')">Salva</button>
           <button type="button" class="btn-std" style="padding:4px 10px;font-size:0.78rem;" onclick="cancelEditStreamingSource()">Annulla</button>
         </div>`
      : '';
    const rmOrResetBtn = s.is_default
      ? `<button type="button" class="btn-std" style="padding:2px 8px;font-size:0.75rem;" onclick="resetDefaultStreamingSource()">Ripristina default</button>`
      : `<button type="button" class="btn-danger" style="padding:2px 8px;font-size:0.75rem;" onclick="deleteStreamingSource('${escHtml(s.id)}')">Elimina</button>`;
    return `
      <div class="provider-row" style="flex-wrap:wrap;">
        <div style="min-width:220px;flex:1;">
          <strong>${escHtml(s.name)}</strong> ${s.is_hub ? '<small style="color:#64748b;">(hub)</small>' : ''}
          <div style="font-size:0.78rem;color:#475569;word-break:break-all;"><code>${escHtml(s.url)}</code></div>
          <div style="font-size:0.74rem;color:#64748b;">${checkedTxt}${detail}</div>
          ${resolvedHtml}
        </div>
        <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
          ${badge}
          <button type="button" class="btn-outline-cream" style="padding:2px 8px;font-size:0.75rem;" onclick="verifyStreamingSource('${escHtml(s.id)}')">Verifica link</button>
          <button type="button" class="btn-std" style="padding:2px 8px;font-size:0.75rem;" onclick="openEditStreamingSource('${escHtml(s.id)}')">Modifica</button>
          ${rmOrResetBtn}
        </div>
        ${offlineAlert}
        ${editorHtml}
      </div>
    `;
  }).join('');

  return `
    <div class="sub-panel">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:8px;">
        <h3 style="margin:0;">Gestione Streaming</h3>
        <button type="button" id="verifyAllStreamBtn" class="btn-outline-cream" onclick="verifyStreamingSource('')">Verifica tutti</button>
      </div>
      ${rowsHtml}
      <div id="streamingStatusMsg" style="font-size:0.8rem;color:#475569;margin:6px 0;"></div>
      <div style="margin-top:10px;padding-top:10px;border-top:1px solid #e2e8f0;display:flex;gap:6px;flex-wrap:wrap;align-items:center;">
        <input id="newStreamName" type="text" placeholder="Nome sorgente" style="flex:1;min-width:130px;padding:6px 8px;border:1px solid #cbd5e1;border-radius:6px;" />
        <input id="newStreamUrl" type="url" placeholder="https://esempio.dominio/" style="flex:2;min-width:200px;padding:6px 8px;border:1px solid #cbd5e1;border-radius:6px;" />
        <label style="font-size:0.78rem;display:flex;gap:4px;align-items:center;">
          <input id="newStreamHub" type="checkbox" checked /> È una pagina hub che reindirizza al dominio attivo
        </label>
        <button type="button" class="btn-ai" onclick="addStreamingSource()">Aggiungi sorgente</button>
      </div>
    </div>
  `;
}

window.openEditStreamingSource = function(id) {
  editingStreamingSourceId = id;
  window.openAiSettings('databases');
  setTimeout(() => {
    const inp = document.getElementById(`editStreamUrl_${id}`);
    if (inp) { inp.focus(); inp.select(); }
  }, 60);
};

window.cancelEditStreamingSource = function() {
  editingStreamingSourceId = '';
  window.openAiSettings('databases');
};

window.saveEditStreamingSource = async function(id) {
  const name = (document.getElementById(`editStreamName_${id}`)?.value || '').trim();
  const url = (document.getElementById(`editStreamUrl_${id}`)?.value || '').trim();
  const is_hub = Boolean(document.getElementById(`editStreamHub_${id}`)?.checked);
  const st = document.getElementById('streamingStatusMsg');
  const resp = await fetch('/api/streaming/sources', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ action: 'save', id, name, url, is_hub, enabled: true }),
  });
  const data = await resp.json();
  if (!resp.ok || !data.ok) {
    if (st) st.textContent = data.error || 'Errore salvataggio sorgente.';
    return;
  }
  appSettings.streaming_sources = data.sources;
  editingStreamingSourceId = '';
  window.openAiSettings('databases');
};

window.addStreamingSource = async function() {
  const name = (document.getElementById('newStreamName')?.value || '').trim();
  const url = (document.getElementById('newStreamUrl')?.value || '').trim();
  const is_hub = Boolean(document.getElementById('newStreamHub')?.checked);
  const st = document.getElementById('streamingStatusMsg');
  const resp = await fetch('/api/streaming/sources', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ action: 'save', name, url, is_hub, enabled: true }),
  });
  const data = await resp.json();
  if (!resp.ok || !data.ok) {
    if (st) st.textContent = data.error || 'URL o nome non valido.';
    return;
  }
  appSettings.streaming_sources = data.sources;
  window.openAiSettings('databases');
};

window.deleteStreamingSource = async function(id) {
  const resp = await fetch('/api/streaming/sources', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ action: 'delete', id }),
  });
  const data = await resp.json();
  if (resp.ok && data.ok) {
    appSettings.streaming_sources = data.sources;
    window.openAiSettings('databases');
  }
};

window.resetDefaultStreamingSource = async function() {
  const resp = await fetch('/api/streaming/sources', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ action: 'reset_default' }),
  });
  const data = await resp.json();
  if (resp.ok && data.ok) {
    appSettings.streaming_sources = data.sources;
    delete streamingCheckResults.streamingcommunity;
    window.openAiSettings('databases');
  }
};

const OFFICIAL_FREE_PLATFORMS = [
  { key: 'raiplay', label: 'RaiPlay', short: 'RaiPlay' },
  { key: 'mediaset_infinity', label: 'Mediaset Infinity', short: 'Mediaset Infinity' },
  { key: 'pluto_tv', label: 'Pluto TV', short: 'Pluto TV' },
  { key: 'rakuten_tv', label: 'Rakuten TV', short: 'Rakuten TV' },
  { key: 'chili', label: 'CHILI', short: 'CHILI' },
  { key: 'plex', label: 'Plex', short: 'Plex' },
];

const PAID_STREAMING_SERVICES = [
  { key: 'netflix', label: 'Netflix', short: 'Netflix' },
  { key: 'prime_video', label: 'Amazon Prime Video', short: 'Prime Video' },
  { key: 'disney_plus', label: 'Disney+', short: 'Disney+' },
  { key: 'now_sky', label: 'NOW / Sky', short: 'NOW / Sky' },
  { key: 'apple_tv_plus', label: 'Apple TV+', short: 'Apple TV+' },
  { key: 'paramount_plus', label: 'Paramount+', short: 'Paramount+' },
  { key: 'crunchyroll', label: 'Crunchyroll', short: 'Crunchyroll' },
  { key: 'mubi', label: 'MUBI', short: 'MUBI' },
  { key: 'infinity_plus', label: 'Infinity+', short: 'Infinity+' },
];

const SUPPORTED_STREAMING_KEYS = new Set([
  ...OFFICIAL_FREE_PLATFORMS.map(s => s.key),
  ...PAID_STREAMING_SERVICES.map(s => s.key),
  'youtube',
  'internet_archive',
  'arte_tv',
]);

function getExtraItProvidersList() {
  return Array.isArray(appSettings.streaming_tmdb_it_providers)
    ? appSettings.streaming_tmdb_it_providers.filter(p => p && typeof p.provider_id === 'number' && String(p.provider_name || '').trim())
    : [];
}

function getForeignProvidersList() {
  return Array.isArray(appSettings.streaming_foreign_providers)
    ? appSettings.streaming_foreign_providers.filter(p => p && typeof p.provider_id === 'number' && String(p.provider_name || '').trim())
    : [];
}

function isAllowedStreamingBadgeKey(key) {
  const k = String(key || '').trim();
  if (!k) return false;
  if (SUPPORTED_STREAMING_KEYS.has(k)) return true;
  if (k.startsWith('tmdb_it_')) {
    const pid = Number(k.slice('tmdb_it_'.length));
    return Number.isInteger(pid) && getExtraItProvidersList().some(p => p.provider_id === pid);
  }
  if (k.startsWith('tmdb_foreign_')) {
    const pid = Number(k.slice('tmdb_foreign_'.length));
    return Number.isInteger(pid) && getForeignProvidersList().some(p => p.provider_id === pid);
  }
  return false;
}

function isStreamingPlatformEnabled(key) {
  const k = String(key || '').trim();
  if (!isAllowedStreamingBadgeKey(k)) return false;
  if (k.startsWith('tmdb_it_') || k.startsWith('tmdb_foreign_')) return true;
  if (k === 'youtube') {
    const hasKey = Boolean(String(appSettings.youtube_api_key || '').trim());
    return hasKey && appSettings.streaming_youtube_enabled === true;
  }
  if (k === 'internet_archive') return appSettings.streaming_archive_enabled !== false;
  if (k === 'arte_tv') return appSettings.streaming_arte_enabled === true;
  if (OFFICIAL_FREE_PLATFORMS.some(s => s.key === k)) {
    if (k === 'raiplay' && appSettings.streaming_raiplay_enabled === false) return false;
    const freeMap = (appSettings.streaming_free_official && typeof appSettings.streaming_free_official === 'object')
      ? appSettings.streaming_free_official
      : {};
    return freeMap[k] !== false;
  }
  const subs = (appSettings.streaming_paid_subscriptions && typeof appSettings.streaming_paid_subscriptions === 'object')
    ? appSettings.streaming_paid_subscriptions
    : {};
  return subs[k] !== false;
}

function getEnabledPaidServices() {
  return PAID_STREAMING_SERVICES.filter(s => isStreamingPlatformEnabled(s.key));
}

function renderPaidStreamingButtonsHtml(itemKey, isCard = false) {
  const item = currentItemsMap[itemKey] || {};
  const itemMediaType = normalizeMediaType(item.media_type || (typeof mediaType === 'string' ? mediaType : 'movie'));
  const cls = isCard ? 'btn-streaming-paid btn-streaming-sm' : 'btn-streaming-paid';
  const btns = [];
  if (appSettings.streaming_raiplay_enabled !== false) {
    btns.push(`<button type="button" class="${cls}" title="Apri su RaiPlay" onclick="apriRaiPlay('${itemKey}', event, ${isCard ? 'true' : 'false'})">RaiPlay</button>`);
  }
  const active = getEnabledPaidServices();
  for (const s of active) {
    btns.push(`<button type="button" class="${cls}" title="Verifica disponibilità su ${escHtml(s.label)} in Italia" onclick="verificaEApriAbbonamento('${itemKey}', '${escHtml(s.key)}', event, ${isCard ? 'true' : 'false'}, '${itemMediaType}')">${escHtml(s.short)}</button>`);
  }
  return btns.join('');
}

window.apriRaiPlay = async function(itemKey, ev = null, isCard = false) {
  if (ev) ev.stopPropagation();
  const f = currentItemsMap[itemKey];
  const slot = isCard
    ? document.getElementById(`cardStream_${itemKey}`)
    : document.getElementById('streamingPanel');
  const btn = (ev && ev.currentTarget && ev.currentTarget.tagName === 'BUTTON') ? ev.currentTarget : null;
  if (!f) return;

  const origLabel = btn ? btn.textContent : 'RaiPlay';
  const compactStyle = isCard
    ? ' style="margin:6px 0 0;padding:6px 10px;font-size:0.78rem;flex-wrap:wrap;"'
    : ' style="flex-wrap:wrap;"';

  if (btn) {
    btn.disabled = true;
  }
  if (slot && slot.isConnected) {
    slot.innerHTML = `<div class="streaming-status-box is-loading"${compactStyle}><div class="milk-loader-slot" style="width:100%;display:flex;justify-content:${isCard ? 'flex-start' : 'center'};"></div></div>`;
    createMilkLoader(slot.querySelector('.milk-loader-slot'), {
      size: 'sm',
      layout: isCard ? 'inline' : 'stack',
      label: 'Verifica RaiPlay',
      percent: null,
    });
  }

  const fallbackSearchUrl = `https://www.raiplay.it/ricerca?q=${encodeURIComponent(String(f.titolo_it || f.titolo_orig || f.title || f.name || '').trim())}`;
  try {
    const resp = await fetch(API_ENDPOINTS.streamingOpenRaiplay || '/api/streaming/open-raiplay', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        title_it: String(f.titolo_it || f.title || f.name || '').trim(),
        title_orig: String(f.titolo_orig || f.original_title || f.original_name || '').trim(),
        open_browser: true,
      }),
    });
    if (!resp.ok) throw new Error('request failed');
    const res = await resp.json();
    const targetUrl = (res && (res.open_url || res.search_url)) || fallbackSearchUrl;
    const msg = (res && res.match_mode === 'direct') ? 'Aperto direttamente su RaiPlay' : 'Aperto su RaiPlay (ricerca)';
    if (slot && slot.isConnected) {
      const btnCls = isCard ? 'btn-streaming-paid btn-streaming-sm' : 'btn-streaming-paid';
      slot.innerHTML = `
        <div class="streaming-status-box is-found"${compactStyle}>
          <div style="flex:1;min-width:180px;"><strong>${escHtml(msg)}</strong></div>
          <a class="${btnCls}" href="${escHtml(targetUrl)}" target="_blank" rel="noopener noreferrer" onclick="event.stopPropagation()">Apri RaiPlay</a>
        </div>
      `;
    }
  } catch {
    window.open(fallbackSearchUrl, '_blank', 'noopener,noreferrer');
    if (slot && slot.isConnected) {
      const btnCls = isCard ? 'btn-streaming-paid btn-streaming-sm' : 'btn-streaming-paid';
      slot.innerHTML = `
        <div class="streaming-status-box is-found"${compactStyle}>
          <div style="flex:1;min-width:180px;"><strong>Aperto su RaiPlay (ricerca)</strong></div>
          <a class="${btnCls}" href="${escHtml(fallbackSearchUrl)}" target="_blank" rel="noopener noreferrer" onclick="event.stopPropagation()">Apri RaiPlay</a>
        </div>
      `;
    }
  } finally {
    if (btn && btn.isConnected) {
      btn.disabled = false;
      btn.textContent = origLabel;
    }
  }
};

const streamingAutoBadgesCache = new Map();
const streamingAutoBadgesInflight = new Map(); // cacheKey -> Promise
const STREAMING_BADGE_MAX_CONCURRENCY = 4;
const streamingBadgePendingQueue = [];
const streamingBadgeQueuedByKey = new Map(); // primaryKey -> queueTask
let streamingBadgeActiveCount = 0;
let streamingBadgeObserver = null;

function normalizeBadgeTitle(raw) {
  return String(raw || '')
    .toLowerCase()
    .normalize('NFKD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/[^a-z0-9]+/g, ' ')
    .trim();
}

function getEnabledAutoServicesSignature() {
  const itIds = getExtraItProvidersList().map(p => p.provider_id).sort((a, b) => a - b).join(',');
  const frIds = getForeignProvidersList().map(p => p.provider_id).sort((a, b) => a - b).join(',');
  const freeMap = (appSettings && typeof appSettings.streaming_free_official === 'object' && appSettings.streaming_free_official) || {};
  const rp = (appSettings.streaming_raiplay_enabled !== false && freeMap.raiplay !== false) ? '1' : '0';
  const ar = (appSettings.streaming_archive_enabled !== false) ? '1' : '0';
  const at = (appSettings.streaming_arte_enabled === true) ? '1' : '0';
  const yt = (Boolean(String(appSettings.youtube_api_key || '').trim()) && appSettings.streaming_youtube_enabled === true) ? '1' : '0';
  return `all-v4|it:${itIds}|fr:${frIds}|probes:${rp}${ar}${at}${yt}`;
}

function getStreamingBadgeCacheKeys(norm, sig) {
  const keys = [];
  const mt = toTmdbMediaType(norm.media_type);
  if (norm.tmdb_id) {
    keys.push(`${sig}|${mt}|tmdb:${norm.tmdb_id}`);
  }
  const tIt = normalizeBadgeTitle(norm.title_it);
  const tOrig = normalizeBadgeTitle(norm.title_orig);
  const yr = String(norm.year || '').trim();
  if (tIt) keys.push(`${sig}|${mt}|title:${tIt}|${yr}`);
  if (tOrig && tOrig !== tIt) keys.push(`${sig}|${mt}|title:${tOrig}|${yr}`);
  return keys;
}

function getCachedStreamingBadges(norm, sig) {
  const keys = getStreamingBadgeCacheKeys(norm, sig);
  for (const k of keys) {
    if (streamingAutoBadgesCache.has(k)) {
      return { hit: true, entry: streamingAutoBadgesCache.get(k) };
    }
  }
  return { hit: false, entry: { available: [], foreign_availability: [] } };
}

function setCachedStreamingBadges(norm, sig, entry, resolvedTmdbId = null) {
  const normalizedEntry = Array.isArray(entry)
    ? { available: entry, foreign_availability: [] }
    : {
        available: Array.isArray(entry?.available) ? entry.available : [],
        foreign_availability: Array.isArray(entry?.foreign_availability) ? entry.foreign_availability : [],
      };
  const keys = getStreamingBadgeCacheKeys(norm, sig);
  if (resolvedTmdbId) {
    const mt = toTmdbMediaType(norm.media_type);
    const rKey = `${sig}|${mt}|tmdb:${resolvedTmdbId}`;
    if (!keys.includes(rKey)) keys.unshift(rKey);
  }
  for (const k of keys) {
    streamingAutoBadgesCache.set(k, normalizedEntry);
  }
  return keys;
}

function updateBadgeSlotsForKeys(keys, entry) {
  if (!Array.isArray(keys) || !keys.length) return;
  const keySet = new Set(keys);
  document.querySelectorAll('.streaming-auto-badges[data-badge-keys]').forEach(el => {
    const attr = String(el.getAttribute('data-badge-keys') || '');
    if (!attr) return;
    const elKeys = attr.split('||');
    if (elKeys.some(k => keySet.has(k))) {
      const isCardSlot = el.getAttribute('data-badge-card') === '1';
      const slotItemKey = el.getAttribute('data-badge-item-key') || '';
      el.removeAttribute('data-badge-pending');
      el.innerHTML = renderAutoBadgeLinksHtml(entry, isCardSlot, slotItemKey);
    }
  });
}

function refreshAllVisibleStreamingBadges() {
  const sig = getEnabledAutoServicesSignature();
  let hasPendingReobserve = false;
  document.querySelectorAll('.streaming-auto-badges[data-badge-keys]').forEach(el => {
    const isCardSlot = el.getAttribute('data-badge-card') === '1';
    const slotItemKey = el.getAttribute('data-badge-item-key') || '';
    let attr = String(el.getAttribute('data-badge-keys') || '');
    let elKeys = attr ? attr.split('||') : [];
    const f = slotItemKey ? currentItemsMap[slotItemKey] : null;
    if (sig && f) {
      const explicitType = resolveItemMediaType(f, slotItemKey);
      const norm = normalizzaDatiStreaming(f, explicitType);
      const freshKeys = getStreamingBadgeCacheKeys(norm, sig);
      if (freshKeys.length) {
        const freshAttr = freshKeys.join('||');
        if (freshAttr !== attr) {
          el.setAttribute('data-badge-keys', freshAttr);
          elKeys = freshKeys;
        }
      }
    }
    const hitKey = elKeys.find(k => streamingAutoBadgesCache.has(k));
    if (hitKey) {
      el.removeAttribute('data-badge-pending');
      el.innerHTML = renderAutoBadgeLinksHtml(streamingAutoBadgesCache.get(hitKey), isCardSlot, slotItemKey);
    } else if (slotItemKey && f) {
      el.innerHTML = '';
      if (isCardSlot) {
        el.setAttribute('data-badge-pending', '1');
        hasPendingReobserve = true;
      } else {
        scheduleAutoBadgesCheck(slotItemKey, false);
      }
    }
  });
  if (hasPendingReobserve) {
    observePendingStreamingBadges(document);
  }
}

function copyTitleToClipboardSilent(text) {
  const val = String(text || '').trim();
  if (!val) return;
  if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
    navigator.clipboard.writeText(val).catch(() => {});
    return;
  }
  try {
    const ta = document.createElement('textarea');
    ta.value = val;
    ta.style.position = 'fixed';
    ta.style.opacity = '0';
    document.body.appendChild(ta);
    ta.focus();
    ta.select();
    document.execCommand('copy');
    document.body.removeChild(ta);
  } catch {
    // ignore
  }
}

window.handleAutoServiceBadgeClick = function(ev, itemKey, copyTitle, titleEnc, noticeEnc, isCard) {
  if (ev) ev.stopPropagation();
  if (copyTitle) {
    const titleText = decodeURIComponent(titleEnc || '');
    copyTitleToClipboardSilent(titleText);
  }
};

function renderAutoBadgeLinksHtml(cacheEntry, isCard = false, itemKey = '') {
  const entry = Array.isArray(cacheEntry)
    ? { available: cacheEntry, foreign_availability: [] }
    : (cacheEntry || { available: [], foreign_availability: [] });
  const rawList = Array.isArray(entry.available) ? entry.available : [];
  // Strict whitelist + opt-out filtering at render time (no re-fetching required).
  // Keep user-added non-IT providers (tmdb_foreign_*) separate from IT availability so
  // "Fuori Italia" filtering and "Solo estero (N)" badges stay strictly 1:1 consistent.
  const enabledAll = rawList.filter(b => b && isAllowedStreamingBadgeKey(String(b.key || '')) && isStreamingPlatformEnabled(b.key));
  const enabledIt = enabledAll.filter(b => !String(b.key || '').startsWith('tmdb_foreign_'));
  const enabledForeignCustom = enabledAll.filter(b => String(b.key || '').startsWith('tmdb_foreign_'));
  const foreignList = Array.isArray(entry.foreign_availability) ? entry.foreign_availability : [];

  const cls = isCard ? 'btn-streaming-paid btn-streaming-sm' : 'btn-streaming-paid';
  const renderBadgeBtn = (b) => {
    const isFreeOff = b.category === 'free_official';
    const extraCls = isFreeOff ? ' is-free-official' : '';
    const copyFlag = b.copy_title ? 'true' : 'false';
    const titleEnc = encodeURIComponent(String(b.title_to_copy || ''));
    const noticeEnc = encodeURIComponent(String(b.notice || ''));
    const safeKey = escHtml(itemKey || '');
    const hintTitle = b.notice ? ` title="${escHtml(b.notice)}"` : '';
    return `<a class="${cls}${extraCls}" href="${escHtml(b.url)}" target="_blank" rel="noopener noreferrer"${hintTitle} onclick="handleAutoServiceBadgeClick(event, '${safeKey}', ${copyFlag}, '${titleEnc}', '${noticeEnc}', ${isCard ? 'true' : 'false'})">${escHtml(b.short || b.label || b.key)}</a>`;
  };

  if (!enabledIt.length) {
    const customForeignHtml = enabledForeignCustom.map(renderBadgeBtn).join('');
    if (!foreignList.length) return customForeignHtml;
    if (isCard) {
      const summary = foreignList.slice(0, 4).map(c => `${c.country_name || c.country_code}: ${(c.providers || []).slice(0, 2).join(', ')}`).join(' · ');
      return `${customForeignHtml}<span class="streaming-foreign-pill" title="${escHtml('Non disponibile su piattaforme abilitate in IT. Estero: ' + summary)}">Solo estero (${foreignList.length})</span>`;
    }
    const itemsHtml = foreignList.slice(0, 8).map(c => {
      const provs = (c.providers || []).join(', ');
      return `<li><strong>${escHtml(c.country_name || c.country_code)}</strong> (${escHtml(c.country_code)}): ${escHtml(provs)}</li>`;
    }).join('');
    return `
      ${customForeignHtml}
      <div class="streaming-foreign-box">
        <div class="streaming-foreign-title">Non disponibile su piattaforme abilitate in Italia (IT).</div>
        <div style="font-size:0.78rem;color:#475569;margin-bottom:4px;">Disponibile all'estero secondo TMDB:</div>
        <ul class="streaming-foreign-list">${itemsHtml}</ul>
      </div>
    `;
  }

  return enabledAll.map(renderBadgeBtn).join('');
}

let searchBadgeCheckGeneration = 0;
let searchPendingBadgeChecks = 0;
let searchTotalBadgeChecks = 0;

function syncSearchAvailCheckingNote() {
  // Background card badge population stays silent on already-rendered grids (consistent with Sfoglia e vedi).
}

function pruneStaleSearchBadgeQueue() {
  for (let i = streamingBadgePendingQueue.length - 1; i >= 0; i--) {
    const task = streamingBadgePendingQueue[i];
    if (task.isSearchCard && task.gen !== searchBadgeCheckGeneration) {
      streamingBadgePendingQueue.splice(i, 1);
      for (const k of task.keys) {
        if (streamingBadgeQueuedByKey.get(k) === task) {
          streamingBadgeQueuedByKey.delete(k);
        }
        if (streamingAutoBadgesInflight.get(k) === task.promise) {
          streamingAutoBadgesInflight.delete(k);
        }
      }
      task.resolve(null);
    }
  }
}

function pumpStreamingBadgeQueue() {
  while (streamingBadgeActiveCount < STREAMING_BADGE_MAX_CONCURRENCY && streamingBadgePendingQueue.length > 0) {
    // Pick highest-priority task (lowest numeric priority: 0=modal, 1=visible card, 2=distribution filter)
    let bestIdx = 0;
    for (let i = 1; i < streamingBadgePendingQueue.length; i++) {
      if (streamingBadgePendingQueue[i].priority < streamingBadgePendingQueue[bestIdx].priority) {
        bestIdx = i;
        if (streamingBadgePendingQueue[bestIdx].priority === 0) break;
      }
    }
    const task = streamingBadgePendingQueue.splice(bestIdx, 1)[0];
    for (const k of task.keys) {
      if (streamingBadgeQueuedByKey.get(k) === task) {
        streamingBadgeQueuedByKey.delete(k);
      }
    }

    if (task.isSearchCard && task.gen !== searchBadgeCheckGeneration) {
      for (const k of task.keys) {
        if (streamingAutoBadgesInflight.get(k) === task.promise) {
          streamingAutoBadgesInflight.delete(k);
        }
      }
      task.resolve(null);
      continue;
    }

    const cachedNow = getCachedStreamingBadges(task.norm, task.sig);
    if (cachedNow.hit) {
      for (const k of task.keys) {
        if (streamingAutoBadgesInflight.get(k) === task.promise) {
          streamingAutoBadgesInflight.delete(k);
        }
      }
      updateBadgeSlotsForKeys(task.keys, cachedNow.entry);
      task.resolve(cachedNow.entry);
      continue;
    }

    streamingBadgeActiveCount += 1;
    (async () => {
      let resolvedEntry = null;
      try {
        const resp = await fetch(API_ENDPOINTS.streamingCheckServicesBatch || '/api/streaming/check-services-batch', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(task.norm),
        });
        if (resp.ok) {
          const data = await resp.json();
          if (data && data.ok && Array.isArray(data.available)) {
            const entry = {
              available: data.available,
              foreign_availability: Array.isArray(data.foreign_availability) ? data.foreign_availability : [],
            };
            const allKeys = setCachedStreamingBadges(task.norm, task.sig, entry, data.tmdb_id || null);
            updateBadgeSlotsForKeys(allKeys, entry);
            resolvedEntry = entry;
          }
        }
      } catch {
        // silent: never wipe already-cached badges, no error text
      } finally {
        for (const k of task.keys) {
          if (streamingAutoBadgesInflight.get(k) === task.promise) {
            streamingAutoBadgesInflight.delete(k);
          }
        }
        streamingBadgeActiveCount = Math.max(0, streamingBadgeActiveCount - 1);
        task.resolve(resolvedEntry);
        pumpStreamingBadgeQueue();
      }
    })();
  }
}

function enqueueStreamingBadgeFetch(norm, sig, opts = {}) {
  const priority = typeof opts.priority === 'number' ? opts.priority : 1;
  const isSearchCard = Boolean(opts.isSearchCard);
  const gen = typeof opts.gen === 'number' ? opts.gen : searchBadgeCheckGeneration;
  const keys = getStreamingBadgeCacheKeys(norm, sig);
  if (!keys.length) return Promise.resolve(null);

  const cached = getCachedStreamingBadges(norm, sig);
  if (cached.hit) {
    return Promise.resolve(cached.entry);
  }

  const inflightKey = keys.find(k => streamingAutoBadgesInflight.has(k));
  if (inflightKey) {
    const existingTask = streamingBadgeQueuedByKey.get(inflightKey);
    if (existingTask) {
      if (!isSearchCard) {
        existingTask.isSearchCard = false;
      }
      if (priority < existingTask.priority) {
        existingTask.priority = priority;
      }
    }
    return streamingAutoBadgesInflight.get(inflightKey);
  }

  let resolveFn = null;
  const promise = new Promise(resolve => { resolveFn = resolve; });
  const primaryKey = keys[0];
  const task = {
    priority,
    primaryKey,
    keys,
    norm,
    sig,
    isSearchCard,
    gen,
    promise,
    resolve: resolveFn,
  };
  for (const k of keys) {
    streamingAutoBadgesInflight.set(k, promise);
    streamingBadgeQueuedByKey.set(k, task);
  }
  streamingBadgePendingQueue.push(task);
  pumpStreamingBadgeQueue();
  return promise;
}

function triggerPendingBadgeSlot(el) {
  if (!el || el.getAttribute('data-badge-pending') !== '1') return;
  el.removeAttribute('data-badge-pending');
  const itemKey = el.getAttribute('data-badge-item-key') || '';
  if (itemKey) {
    scheduleAutoBadgesCheck(itemKey, true);
  }
}

function ensureStreamingBadgeObserver() {
  if (streamingBadgeObserver || typeof IntersectionObserver !== 'function') {
    return streamingBadgeObserver;
  }
  streamingBadgeObserver = new IntersectionObserver(entries => {
    for (const entry of entries) {
      if (!entry.isIntersecting) continue;
      const target = entry.target;
      streamingBadgeObserver.unobserve(target);
      if (target.matches && target.matches('.streaming-auto-badges[data-badge-pending="1"]')) {
        triggerPendingBadgeSlot(target);
        continue;
      }
      target.querySelectorAll('.streaming-auto-badges[data-badge-pending="1"]').forEach(triggerPendingBadgeSlot);
    }
  }, { root: null, rootMargin: '250px 0px', threshold: 0.01 });
  return streamingBadgeObserver;
}

function observePendingStreamingBadges(rootEl) {
  const scope = rootEl || document;
  if (!scope || typeof scope.querySelectorAll !== 'function') return;
  const pendingSlots = scope.querySelectorAll('.streaming-auto-badges[data-badge-pending="1"]');
  if (!pendingSlots.length) return;
  const obs = ensureStreamingBadgeObserver();
  const scopeVisible = (scope === document) || (scope.offsetParent !== null);
  const vh = (typeof window !== 'undefined' && window.innerHeight) ? window.innerHeight : 900;
  const seenTargets = new Set();
  pendingSlots.forEach(el => {
    // Observe the visible card/parent container, NOT the empty <span> (hidden via .streaming-auto-badges:empty { display: none })
    const target = (el.closest && el.closest('.card')) || el.parentElement || el;
    if (scopeVisible && target && typeof target.getBoundingClientRect === 'function') {
      const rect = target.getBoundingClientRect();
      if ((rect.width > 0 || rect.height > 0) && rect.bottom >= -250 && rect.top <= vh + 250) {
        triggerPendingBadgeSlot(el);
        return;
      }
    }
    if (obs && target) {
      if (!seenTargets.has(target)) {
        seenTargets.add(target);
        obs.observe(target);
      }
    } else {
      triggerPendingBadgeSlot(el);
    }
  });
}

function scheduleAutoBadgesCheck(itemKey, isCard = false) {
  const sig = getEnabledAutoServicesSignature();
  if (!sig) return;
  const f = currentItemsMap[itemKey];
  if (!f) return;
  const explicitType = resolveItemMediaType(f, itemKey);
  const norm = normalizzaDatiStreaming(f, explicitType);
  const keys = getStreamingBadgeCacheKeys(norm, sig);
  if (!keys.length) return;

  const cached = getCachedStreamingBadges(norm, sig);
  if (cached.hit) {
    setTimeout(() => updateBadgeSlotsForKeys(keys, cached.entry), 0);
    return;
  }

  const isSearchCard = isCard && String(itemKey || '').startsWith('item_');
  const gen = searchBadgeCheckGeneration;

  if (isSearchCard) {
    searchPendingBadgeChecks += 1;
    searchTotalBadgeChecks += 1;
  }

  const reqPromise = enqueueStreamingBadgeFetch(norm, sig, {
    priority: isCard ? 1 : 0,
    isSearchCard,
    gen,
  });
  if (isSearchCard && reqPromise && typeof reqPromise.finally === 'function') {
    reqPromise.finally(() => {
      if (gen === searchBadgeCheckGeneration) {
        searchPendingBadgeChecks = Math.max(0, searchPendingBadgeChecks - 1);
      }
    });
  }
}

function renderStreamingFreeButtonHtml(itemKey, isCard = false) {
  const cls = isCard ? 'btn-streaming btn-streaming-sm' : 'btn-streaming';
  return `<button type="button" class="${cls}"${isCard ? ' style="margin-left:0;"' : ''} onclick="apriStreamingFree('${itemKey}', event, ${isCard ? 'true' : 'false'})">Vedi in streaming free</button>`;
}

function renderStreamingBadgesSlotHtml(itemKey, isCard = false) {
  const slotId = `${isCard ? 'cardAutoBadges_' : 'modalAutoBadges_'}${itemKey}`;
  const sig = getEnabledAutoServicesSignature();
  const f = currentItemsMap[itemKey];
  let cachedHtml = '';
  let keysAttr = '';
  let pendingAttr = '';
  if (sig && f) {
    const explicitType = resolveItemMediaType(f, itemKey);
    const norm = normalizzaDatiStreaming(f, explicitType);
    const keys = getStreamingBadgeCacheKeys(norm, sig);
    keysAttr = keys.join('||');
    const cached = getCachedStreamingBadges(norm, sig);
    if (cached.hit) {
      cachedHtml = renderAutoBadgeLinksHtml(cached.entry, isCard, itemKey);
    } else if (!isCard) {
      // Modal slot: immediate highest-priority check
      scheduleAutoBadgesCheck(itemKey, false);
    } else {
      // Card slot: deferred to IntersectionObserver (rootMargin 250px) + shared concurrency queue
      pendingAttr = ' data-badge-pending="1"';
    }
  }
  const tag = isCard ? 'span' : 'div';
  const cls = isCard ? 'streaming-auto-badges' : 'streaming-auto-badges modal-streaming-platforms';
  return `<${tag} class="${cls}" id="${slotId}" data-badge-keys="${escHtml(keysAttr)}" data-badge-card="${isCard ? '1' : '0'}" data-badge-item-key="${escHtml(itemKey)}"${pendingAttr}>${cachedHtml}</${tag}>`;
}

function renderStreamingActionButtonsHtml(itemKey, isCard = false) {
  return `<span class="streaming-actions-inline"${isCard ? ' style="margin-left:auto;"' : ''}>${renderStreamingFreeButtonHtml(itemKey, isCard)}${renderStreamingBadgesSlotHtml(itemKey, isCard)}</span>`;
}

function normalizzaDatiStreaming(item, explicitMediaType = '') {
  const f = item || {};
  // Use primary source fields of the record only (never mix uncertain local_film/local_tv data)
  const titleIt = String(f.titolo_it || f.title || f.name || '').trim();
  const titleOrig = String(f.titolo_orig || f.original_title || f.original_name || '').trim();
  const rawDate = String(f.anno || f.release_date || f.first_air_date || '').trim();
  const yearMatch = rawDate.match(/\b(?:19|20)\d{2}\b/);
  const fallbackGlobalType = (typeof mediaType === 'string' && mediaType) ? mediaType : 'movie';
  const resolvedMediaType = normalizeMediaType(explicitMediaType || f.media_type || fallbackGlobalType);
  let tmdbId = '';
  if (f.tmdb_id) {
    tmdbId = String(f.tmdb_id);
  } else if (f.source === 'tmdb' && f.id) {
    tmdbId = String(f.id);
  } else if (typeof f.tmdb_url === 'string') {
    const m = f.tmdb_url.match(/\/(?:movie|tv)\/(\d+)/);
    if (m) tmdbId = m[1];
  }
  return {
    title_it: titleIt,
    title_orig: titleOrig,
    year: yearMatch ? yearMatch[0] : '',
    duration_min: f.durata_min || '',
    media_type: resolvedMediaType,
    tmdb_id: tmdbId,
  };
}

window.verificaEApriAbbonamento = async function(itemKey, serviceKey, ev = null, isCard = false, explicitMediaType = '') {
  if (ev) ev.stopPropagation();
  const f = currentItemsMap[itemKey];
  const slot = isCard
    ? document.getElementById(`cardStream_${itemKey}`)
    : document.getElementById('streamingPanel');
  const btn = (ev && ev.currentTarget && ev.currentTarget.tagName === 'BUTTON') ? ev.currentTarget : null;
  if (!f) return;

  const svc = PAID_STREAMING_SERVICES.find(s => s.key === serviceKey);
  const label = svc ? svc.label : serviceKey;
  const shortLabel = svc ? svc.short : label;
  const origLabel = btn ? btn.textContent : shortLabel;
  const resolvedType = explicitMediaType || f.media_type || (typeof mediaType === 'string' ? mediaType : 'movie');
  const compactStyle = isCard
    ? ' style="margin:6px 0 0;padding:6px 10px;font-size:0.78rem;flex-wrap:wrap;"'
    : ' style="flex-wrap:wrap;"';

  if (btn) {
    btn.disabled = true;
  }
  if (slot && slot.isConnected) {
    slot.innerHTML = `<div class="streaming-status-box is-loading"${compactStyle}><div class="milk-loader-slot" style="width:100%;display:flex;justify-content:${isCard ? 'flex-start' : 'center'};"></div></div>`;
    createMilkLoader(slot.querySelector('.milk-loader-slot'), {
      size: 'sm',
      layout: isCard ? 'inline' : 'stack',
      label: `Verifica ${shortLabel}`,
      percent: null,
    });
  }

  try {
    const resp = await fetch(API_ENDPOINTS.streamingCheckProvider || '/api/streaming/check-provider', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        ...normalizzaDatiStreaming(f, resolvedType),
        service_key: serviceKey,
        open_browser: true,
      }),
    });
    if (!resp.ok) {
      throw new Error('request failed');
    }
    const res = await resp.json();
    if (!isCard && activeKey !== itemKey) return;
    if (res && res.ok && res.available && (res.open_url || res.search_url)) {
      const targetUrl = res.open_url || res.search_url;
      const msg = `Disponibile su ${shortLabel}`;
      if (slot && slot.isConnected) {
        const btnCls = isCard ? 'btn-streaming-paid btn-streaming-sm' : 'btn-streaming-paid';
        slot.innerHTML = `
          <div class="streaming-status-box is-found"${compactStyle}>
            <div style="flex:1;min-width:180px;"><strong>${escHtml(msg)}</strong></div>
            <a class="${btnCls}" href="${escHtml(targetUrl)}" target="_blank" rel="noopener noreferrer" onclick="event.stopPropagation()">Apri ${escHtml(shortLabel)}</a>
          </div>
        `;
      }
      return;
    }
    let userMsg = `Non disponibile su ${shortLabel}`;
    if (res && res.status === 'missing_key') {
      userMsg = 'Verifica non riuscita';
    } else if (res && res.status === 'tmdb_error') {
      userMsg = 'Verifica non riuscita';
    }
    if (slot && slot.isConnected) {
      slot.innerHTML = `
        <div class="streaming-status-box is-offline"${compactStyle}>
          <span>${escHtml(userMsg)}</span>
        </div>
      `;
    }
  } catch {
    const errMsg = 'Verifica non riuscita';
    if (slot && slot.isConnected) {
      slot.innerHTML = `<div class="streaming-status-box is-offline"${compactStyle}><span>${escHtml(errMsg)}</span></div>`;
    }
  } finally {
    if (btn && btn.isConnected) {
      btn.disabled = false;
      btn.textContent = origLabel;
    }
  }
};

function renderStreamingAttemptsHtml(items, heading = 'Siti provati') {
  const list = Array.isArray(items) ? items.filter((a) => a && !a.ok && a.source_name) : [];
  if (!list.length) return '';
  const rows = list
    .map((a) => `<li><strong>${escHtml(a.source_name)}</strong>: ${escHtml(a.reason || 'errore di rete')}</li>`)
    .join('');
  return `
    <div class="streaming-attempts-box">
      <div class="streaming-attempts-title">${escHtml(heading)}:</div>
      <ul class="streaming-attempts-list">${rows}</ul>
    </div>
  `;
}

function renderStreamingSkippedLineHtml(items) {
  const list = Array.isArray(items) ? items.filter((a) => a && !a.ok && a.source_name) : [];
  if (!list.length) return '';
  const summary = list
    .map((a) => `${escHtml(a.source_name)} (${escHtml(a.reason || 'errore di rete')})`)
    .join(', ');
  return `<div class="streaming-skipped-line"><strong>Scartati:</strong> ${summary}</div>`;
}

function resolveItemMediaType(item, itemKey = '') {
  const f = item || {};
  const direct = String(f.media_type || '').trim().toLowerCase();
  if (direct === 'anime' || direct === 'tv' || direct === 'movie') {
    return direct;
  }
  const key = String(itemKey || '').trim().toLowerCase();
  if (key.startsWith('novita_anime_') || key.startsWith('rec_anime_') || key.startsWith('creator_anime_')) {
    return 'anime';
  }
  if (key.startsWith('novita_tv_') || key.startsWith('rec_tv_') || key.startsWith('creator_tv_')) {
    return 'tv';
  }
  if (key.startsWith('novita_movie_') || key.startsWith('rec_movie_') || key.startsWith('creator_movie_')) {
    return 'movie';
  }
  if (typeof appMode === 'string' && appMode === 'discover') {
    return normalizeMediaType(typeof novitaMediaType === 'string' ? novitaMediaType : 'movie');
  }
  return normalizeMediaType(typeof mediaType === 'string' ? mediaType : 'movie');
}

let favoritesByType = { movie: [], tv: [], anime: [] };
let favoriteIdsByType = { movie: new Set(), tv: new Set(), anime: new Set() };
const favoriteToggleInFlight = new Set();
let activeModalItem = null;
let activeModalItemKey = null;

function getModalOrMapItem(itemKey, isModal = false) {
  if (isModal && activeModalItem && activeModalItemKey === itemKey) {
    return activeModalItem;
  }
  if (currentItemsMap[itemKey]) return currentItemsMap[itemKey];
  if (activeModalItem && activeModalItemKey === itemKey) return activeModalItem;
  return null;
}

function getItemTmdbId(f) {
  if (!f || typeof f !== 'object') return null;
  const candidates = [f.tmdb_id, f.id];
  for (const cand of candidates) {
    const num = Number(cand);
    if (Number.isInteger(num) && num > 0) return num;
  }
  if (f.tmdb_url) {
    const m = String(f.tmdb_url).match(/\/(?:movie|tv)\/(\d+)/);
    if (m && m[1]) {
      const num = Number(m[1]);
      if (Number.isInteger(num) && num > 0) return num;
    }
  }
  return null;
}

function getFavoriteCount(mtype) {
  const norm = normalizeMediaType(mtype);
  return Array.isArray(favoritesByType[norm]) ? favoritesByType[norm].length : 0;
}

function isFavoriteItem(mtype, tmdbId) {
  const norm = normalizeMediaType(mtype);
  const num = Number(tmdbId);
  if (!Number.isInteger(num) || num <= 0) return false;
  return Boolean(favoriteIdsByType[norm] && favoriteIdsByType[norm].has(num));
}

function normalizeDiscoverFavoriteItem(it, mtype) {
  const normType = normalizeMediaType(mtype);
  const isTv = isTvLikeMediaType(normType);
  const tmdbId = getItemTmdbId(it);
  const tmdbUrl = (it && it.tmdb_url)
    ? String(it.tmdb_url)
    : (tmdbId ? `https://www.themoviedb.org/${isTv ? 'tv' : 'movie'}/${tmdbId}` : '');
  const overview = String((it && (it.recensione || it.overview)) || '').trim();
  const existingReviews = Array.isArray(it && it.reviews) && it.reviews.length > 0 ? it.reviews : null;
  const reviews = existingReviews || (overview ? [{
    source: 'tmdb',
    label: 'Sinossi',
    text: overview,
    url: tmdbUrl,
  }] : []);
  return {
    ...it,
    media_type: normType,
    source: 'unified',
    sources: ['tmdb'],
    tmdb_url: tmdbUrl,
    ratings: Array.isArray(it && it.ratings) ? it.ratings : [],
    reviews,
  };
}

function applyFavoritesPayload(favs) {
  const next = { movie: [], tv: [], anime: [] };
  const nextIds = { movie: new Set(), tv: new Set(), anime: new Set() };
  if (favs && typeof favs === 'object') {
    for (const mtype of ['movie', 'tv', 'anime']) {
      const list = Array.isArray(favs[mtype]) ? favs[mtype] : [];
      next[mtype] = list.map(it => normalizeDiscoverFavoriteItem(it, mtype));
      for (const it of next[mtype]) {
        const tid = getItemTmdbId(it);
        if (tid) nextIds[mtype].add(tid);
      }
    }
  }
  favoritesByType = next;
  favoriteIdsByType = nextIds;
}

async function loadFavoritesFromServer() {
  try {
    const resp = await fetch(API_ENDPOINTS.favorites);
    if (!resp.ok) return;
    const data = await resp.json();
    if (data && data.ok && data.favorites) {
      applyFavoritesPayload(data.favorites);
      syncFavoritesPillsInAllDiscoverPanes();
      syncAllVisibleFavoriteStarsInDom();
    }
  } catch (err) {
    console.warn('Favorites load skipped:', err);
  }
}

function buildFavoriteSnapshotFromItem(f, mtype, tmdbId) {
  const isTv = isTvLikeMediaType(mtype);
  const snap = {
    id: tmdbId,
    tmdb_id: tmdbId,
    media_type: mtype,
    source: 'tmdb',
    titolo_it: f.titolo_it || f.title || f.name || '(Senza titolo)',
    titolo_orig: f.titolo_orig || f.original_title || f.original_name || '',
    poster_path: f.poster_path || '',
    poster_url: f.poster_url || '',
    release_date: f.release_date || f.first_air_date || '',
    anno: f.anno ?? null,
    last_episode_air_date: f.last_episode_air_date || '',
    stagioni: f.stagioni ?? f.number_of_seasons ?? null,
    episodi: f.episodi ?? f.number_of_episodes ?? null,
    generi: f.generi || '',
    genre_ids: Array.isArray(f.genre_ids) ? f.genre_ids.slice() : [],
    paese: f.paese || '',
    durata_min: f.durata_min ?? null,
    regista: f.regista || '',
    recensione: f.recensione || f.overview || '',
    tmdb_vote: f.tmdb_vote ?? f.vote_average ?? null,
    tmdb_votes: f.tmdb_votes ?? f.vote_count ?? null,
    tmdb_url: f.tmdb_url || `https://www.themoviedb.org/${isTv ? 'tv' : 'movie'}/${tmdbId}`,
  };
  if (Array.isArray(f.seasons) && f.seasons.length > 0) {
    snap.seasons = f.seasons.map(s => ({
      season_number: s.season_number,
      name: s.name || '',
      episode_count: s.episode_count || 0,
      air_date: s.air_date || '',
    }));
  }
  return snap;
}

function buildFavoriteStarSvgHtml(active) {
  if (active) {
    return '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 2.4l2.92 5.92 6.53.95-4.72 4.6 1.11 6.5L12 17.3l-5.84 3.07 1.11-6.5-4.72-4.6 6.53-.95L12 2.4z" fill="currentColor" stroke="#b8680c" stroke-width="1.4" stroke-linejoin="round"/></svg>';
  }
  return '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 2.4l2.92 5.92 6.53.95-4.72 4.6 1.11 6.5L12 17.3l-5.84 3.07 1.11-6.5-4.72-4.6 6.53-.95L12 2.4z" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linejoin="round"/></svg>';
}

function renderFavoriteStarButtonHtml(f, itemKey, isModal = false) {
  if (!f) return '';
  if (isModal && appMode !== 'discover') return '';
  const tmdbId = getItemTmdbId(f);
  if (!tmdbId) return '';
  const mtype = resolveItemMediaType(f, itemKey);
  const active = isFavoriteItem(mtype, tmdbId);
  const favKey = `${mtype}:${tmdbId}`;
  const pending = favoriteToggleInFlight.has(favKey);
  const label = active ? 'Rimuovi dai preferiti' : 'Aggiungi ai preferiti';
  return `<button type="button" class="fav-star-btn${active ? ' is-active' : ''}${pending ? ' is-pending' : ''}" data-fav-key="${escHtml(favKey)}" aria-pressed="${active ? 'true' : 'false'}" aria-label="${label}" title="${label}"${pending ? ' disabled' : ''} onclick="toggleFavoriteFromUi(event, '${escHtml(itemKey)}', ${isModal ? 'true' : 'false'})">${buildFavoriteStarSvgHtml(active)}</button>`;
}

function setFavoriteButtonsPendingState(favKey, isPending) {
  const btns = document.querySelectorAll(`.fav-star-btn[data-fav-key="${favKey}"]`);
  btns.forEach(btn => {
    btn.classList.toggle('is-pending', Boolean(isPending));
    btn.disabled = Boolean(isPending);
  });
}

function syncFavoriteButtonsInDom(mtype, tmdbId) {
  const norm = normalizeMediaType(mtype);
  const active = isFavoriteItem(norm, tmdbId);
  const favKey = `${norm}:${tmdbId}`;
  const label = active ? 'Rimuovi dai preferiti' : 'Aggiungi ai preferiti';
  const btns = document.querySelectorAll(`.fav-star-btn[data-fav-key="${favKey}"]`);
  btns.forEach(btn => {
    btn.classList.toggle('is-active', active);
    btn.setAttribute('aria-pressed', active ? 'true' : 'false');
    btn.setAttribute('aria-label', label);
    btn.setAttribute('title', label);
    btn.innerHTML = buildFavoriteStarSvgHtml(active);
  });
}

function syncAllVisibleFavoriteStarsInDom() {
  const btns = document.querySelectorAll('.fav-star-btn[data-fav-key]');
  btns.forEach(btn => {
    const raw = String(btn.getAttribute('data-fav-key') || '');
    const parts = raw.split(':');
    if (parts.length !== 2) return;
    const mtype = normalizeMediaType(parts[0]);
    const tmdbId = Number(parts[1]);
    if (!Number.isInteger(tmdbId) || tmdbId <= 0) return;
    const active = isFavoriteItem(mtype, tmdbId);
    const label = active ? 'Rimuovi dai preferiti' : 'Aggiungi ai preferiti';
    btn.classList.toggle('is-active', active);
    btn.setAttribute('aria-pressed', active ? 'true' : 'false');
    btn.setAttribute('aria-label', label);
    btn.setAttribute('title', label);
    btn.innerHTML = buildFavoriteStarSvgHtml(active);
  });
}

function syncFavoritesPillsInAllDiscoverPanes() {
  const panes = [
    { mtype: 'movie', el: resultsDiscoverMovieEl },
    { mtype: 'tv', el: resultsDiscoverTvEl },
    { mtype: 'anime', el: resultsDiscoverAnimeEl },
  ];
  for (const { mtype, el } of panes) {
    if (!el) continue;
    const presetsRow = el.querySelector('.novita-presets-row');
    if (!presetsRow) continue;
    const count = getFavoriteCount(mtype);
    const isCurrentActivePane = (appMode === 'discover' && novitaMediaType === mtype);
    const isFavViewActive = isCurrentActivePane
      ? (novitaViewKind === 'favorites')
      : (discoverStates[mtype] && discoverStates[mtype].viewKind === 'favorites');
    let pill = presetsRow.querySelector('.novita-preset-pill.is-favorites');
    if (count > 0) {
      if (!pill) {
        pill = document.createElement('button');
        pill.type = 'button';
        pill.className = 'novita-preset-pill is-favorites';
        pill.setAttribute('data-fav-pill-type', mtype);
        pill.setAttribute('onclick', 'selectNovitaFavorites()');
        presetsRow.appendChild(pill);
      }
      pill.classList.toggle('active', Boolean(isFavViewActive));
      pill.innerHTML = `<span class="fav-pill-star" aria-hidden="true">★</span> Preferiti (${count})`;
    } else if (pill) {
      pill.remove();
    }
  }
}

window.selectNovitaFavorites = function() {
  const mtype = normalizeMediaType(novitaMediaType);
  const favItems = Array.isArray(favoritesByType[mtype]) ? favoritesByType[mtype] : [];
  if (favItems.length === 0) {
    selectNovitaPreset('latest');
    return;
  }
  const reqId = ++novitaRequestId;
  novitaViewKind = 'favorites';
  novitaSimilarTo = null;
  novitaSimilarBaseItems = [];
  novitaDiscoverSearch = null;
  novitaDistribution = 'both';
  novitaMode = 'favorites';
  novitaHasMore = false;
  novitaLoadingMore = false;
  novitaTotalResults = favItems.length;
  closeNovitaSimilarPopover();
  closeNovitaSearchPopover();

  const itemsCopy = favItems.map(it => normalizeDiscoverFavoriteItem(it, mtype));
  renderNovitaView(itemsCopy, { skipAutoHydrate: false });
  discoverStates[mtype].initialized = true;
  saveCurrentDiscoverState(mtype);
  window.scrollTo({ top: 0, behavior: 'smooth' });

  if (isTvLikeMediaType(mtype)) {
    const missingIds = itemsCopy
      .filter(it => (it.stagioni == null || !it.last_episode_air_date) && getNumericTvId(it))
      .map(it => getNumericTvId(it));
    if (missingIds.length > 0) {
      hydrateNovitaTvFilteredSummaries(reqId, mtype, missingIds, '');
    }
  } else {
    const missingIds = itemsCopy
      .filter(it => (!it.regista || !it.durata_min || !it.paese) && it.id)
      .map(it => Number(it.id));
    if (missingIds.length > 0) {
      hydrateNovitaMovieSummaries(reqId, missingIds);
    }
  }
};

window.toggleFavoriteFromUi = async function(ev, itemKey, isModal = false) {
  if (ev) {
    ev.stopPropagation();
    ev.preventDefault();
  }
  const f = getModalOrMapItem(itemKey, isModal);
  if (!f) return;
  const tmdbId = getItemTmdbId(f);
  if (!tmdbId) return;
  const mtype = resolveItemMediaType(f, itemKey);
  const favKey = `${mtype}:${tmdbId}`;
  if (favoriteToggleInFlight.has(favKey)) return;

  favoriteToggleInFlight.add(favKey);
  setFavoriteButtonsPendingState(favKey, true);
  try {
    const resp = await fetch(API_ENDPOINTS.favoritesToggle, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        media_type: mtype,
        tmdb_id: tmdbId,
        item: buildFavoriteSnapshotFromItem(f, mtype, tmdbId),
      }),
    });
    const data = await resp.json().catch(() => null);
    if (!resp.ok || !data || !data.ok || !data.favorites) {
      return;
    }
    applyFavoritesPayload(data.favorites);
    syncFavoriteButtonsInDom(mtype, tmdbId);
    syncFavoritesPillsInAllDiscoverPanes();

    // Handle live updates when currently viewing Preferiti for this media type
    if (appMode === 'discover' && novitaMediaType === mtype && novitaViewKind === 'favorites') {
      const remaining = Array.isArray(favoritesByType[mtype]) ? favoritesByType[mtype] : [];
      if (!data.is_favorite) {
        if (remaining.length === 0) {
          // Return active pane to 'Ultime uscite'; keep modal open if triggered from modal
          selectNovitaPreset('latest');
        } else {
          novitaLastItems = novitaLastItems.filter(it => getItemTmdbId(it) !== tmdbId);
          novitaTotalResults = novitaLastItems.length;
          const cardEl = resultsEl ? resultsEl.querySelector(`.card.novita-card[data-fav-card-key="${favKey}"]`) : null;
          if (cardEl) {
            const cKey = cardEl.getAttribute('data-item-key');
            cardEl.remove();
            if (cKey && (!isModal || cKey !== activeModalItemKey)) {
              delete currentItemsMap[cKey];
            }
          }
          updateNovitaFilterCountText();
          saveCurrentDiscoverState(mtype);
        }
      } else {
        // User re-starred an item from the open modal while still on Preferiti view
        const itemsCopy = remaining.map(it => normalizeDiscoverFavoriteItem(it, mtype));
        novitaTotalResults = itemsCopy.length;
        renderNovitaView(itemsCopy, { skipAutoHydrate: false });
        saveCurrentDiscoverState(mtype);
      }
    }
  } catch (err) {
    console.warn('Favorite toggle failed:', err);
  } finally {
    favoriteToggleInFlight.delete(favKey);
    setFavoriteButtonsPendingState(favKey, false);
  }
};

window.apriStreamingFree = async function(itemKey, ev = null, isCard = false) {
  if (ev) ev.stopPropagation();
  const f = getModalOrMapItem(itemKey, !isCard);
  const slot = isCard
    ? document.getElementById(`cardStream_${itemKey}`)
    : document.getElementById('streamingPanel');
  const btn = (ev && ev.currentTarget && ev.currentTarget.tagName === 'BUTTON')
    ? ev.currentTarget
    : (!isCard ? document.querySelector('#modalBody .modal-top-actions .btn-streaming') : null);
  if (!f || !slot) return;

  const compactStyle = isCard
    ? ' style="margin:6px 0 0;padding:6px 10px;font-size:0.78rem;flex-wrap:wrap;"'
    : '';
  const origLabel = btn ? btn.textContent : 'Vedi in streaming free';
  const resolvedMediaType = resolveItemMediaType(f, itemKey);
  const isAnime = resolvedMediaType === 'anime';
  const sharedDomains = getDynamicFallbackDomainsObject();
  let activeSourcesTotal = 0;
  if (isAnime) {
    const customSources = getAnimeCustomSourcesList();
    const activeAnimeOrder = getStreamingAnimeOrder(sharedDomains, getStreamingAnimeEnabledMap(customSources), customSources);
    activeSourcesTotal = activeAnimeOrder.length;
  } else {
    const activeFreeOrder = getStreamingFreeOrder(sharedDomains, getStreamingFreeEnabledMap());
    activeSourcesTotal = activeFreeOrder.length;
  }
  const baseStreamLabel = isAnime ? 'Verifica fonti anime' : 'Verifica streaming';
  let streamLoader = null;
  const triedFreeSources = new Set();
  const checkedAnimeSources = new Set();

  if (btn && btn.isConnected) {
    btn.disabled = true;
  }
  if (slot.isConnected) {
    slot.innerHTML = `<div class="streaming-status-box is-loading"${compactStyle}><div class="milk-loader-slot" style="width:100%;display:flex;justify-content:${isCard ? 'flex-start' : 'center'};"></div></div>`;
    streamLoader = createMilkLoader(slot.querySelector('.milk-loader-slot'), {
      size: 'sm',
      layout: isCard ? 'inline' : 'stack',
      label: baseStreamLabel,
      percent: activeSourcesTotal > 0 ? 0 : null,
    });
  }

  try {
    const resp = await fetch(API_ENDPOINTS.streamingOpen || '/api/streaming/open', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ...normalizzaDatiStreaming(f, resolvedMediaType), stream: true }),
    });
    const contentType = String(resp.headers.get('content-type') || '').toLowerCase();
    let res = null;

    if (contentType.includes('ndjson') && resp.body && typeof resp.body.getReader === 'function') {
      const reader = resp.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';
      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split('\n');
        buffer = lines.pop() || '';
        for (const line of lines) {
          const trimmed = line.trim();
          if (!trimmed) continue;
          try {
            const payload = JSON.parse(trimmed);
            if (!isCard && activeKey !== itemKey) return;
            if (!slot.isConnected) return;
            if (payload.event === 'trying') {
              if (payload.source_id === 'refresh') {
                if (streamLoader) streamLoader.update({ percent: null, label: 'Aggiornamento fonti' });
              } else if (!isAnime) {
                const sid = String(payload.source_id || payload.source_name || '').trim();
                if (sid) triedFreeSources.add(sid);
                const completed = Math.max(0, triedFreeSources.size - 1);
                const pct = activeSourcesTotal > 0
                  ? Math.min(99, Math.round((completed / activeSourcesTotal) * 100))
                  : null;
                if (streamLoader) streamLoader.update({ percent: pct, label: baseStreamLabel });
              }
            } else if (payload.event === 'checked' && isAnime) {
              // Track real progress only; never flash a provisional winner before 'done'.
              const sid = String(payload.source_id || payload.source_name || '').trim();
              if (sid) checkedAnimeSources.add(sid);
              const pct = activeSourcesTotal > 0
                ? Math.min(99, Math.round((checkedAnimeSources.size / activeSourcesTotal) * 100))
                : null;
              if (streamLoader) streamLoader.update({ percent: pct, label: baseStreamLabel });
            } else if (payload.event === 'done' && payload.result) {
              res = payload.result;
            }
          } catch {
            // ignore malformed line
          }
        }
      }
      const tail = buffer.trim();
      if (!res && tail) {
        try {
          const payload = JSON.parse(tail);
          if (payload.event === 'done' && payload.result) res = payload.result;
        } catch {
          // ignore
        }
      }
    } else {
      res = await resp.json();
    }

    if (!isCard && activeKey !== itemKey) return;
    if (!slot.isConnected) return;
    if (!res) {
      throw new Error('Risposta vuota dal server');
    }
    if (res.channels_updated_at) {
      appSettings.streaming_channels_last_updated = String(res.channels_updated_at);
      const tsEl = document.getElementById('cfgStreamJsonLastUpdated');
      if (tsEl) {
        tsEl.textContent = `Ultimo aggiornamento: ${formatStreamingJsonUpdated(appSettings.streaming_channels_last_updated)}`;
      }
    }
    const targetUrl = (res.ok && (res.open_url || res.search_url)) ? (res.open_url || res.search_url) : '';
    const failedList = (Array.isArray(res.skipped) && res.skipped.length)
      ? res.skipped
      : (Array.isArray(res.attempts) ? res.attempts.filter((a) => a && !a.ok) : []);

    if (isAnime) {
      if (res.ok && targetUrl) {
        const siteLabel = res.source_name || 'Fonte anime';
        const matchLabel = res.match_mode === 'direct'
          ? 'link diretto al titolo'
          : 'pagina risultati';
        const skippedHtml = renderStreamingSkippedLineHtml(failedList);
        slot.innerHTML = `
          <div class="streaming-status-box is-found"${compactStyle}>
            <div class="streaming-status-content">
              <div><strong>Aperto su ${escHtml(siteLabel)}</strong> <span class="streaming-match-mode">(${escHtml(matchLabel)})</span></div>
              ${skippedHtml}
            </div>
          </div>
        `;
        return;
      }
      const orderedAttempts = (Array.isArray(res.attempts) && res.attempts.length)
        ? res.attempts
        : failedList;
      const titleLine = res.status === 'not_found'
        ? 'Titolo non trovato sulle fonti anime abilitate'
        : 'Fonti streaming anime al momento non raggiungibili';
      const reportHtml = orderedAttempts.length
        ? renderStreamingAttemptsHtml(orderedAttempts, 'Fonti provate')
        : `<div class="streaming-attempts-box">${escHtml(res.message || 'Nessuna fonte anime abilitata.')}</div>`;
      const dnsHintHtml = res.dns_hint === true
        ? '<div class="streaming-dns-hint">Suggerimento: in presenza di errori di rete, timeout o blocchi DNS prova a impostare i DNS <strong>1.1.1.1</strong> / <strong>8.8.8.8</strong>.</div>'
        : '';
      slot.innerHTML = `
        <div class="streaming-status-box is-offline"${compactStyle}>
          <div class="streaming-status-content">
            <div><strong>${escHtml(titleLine)}</strong></div>
            ${reportHtml}
            ${dnsHintHtml}
          </div>
        </div>
      `;
      return;
    }

    if (res.ok && targetUrl) {
      const siteLabel = res.source_name || 'StreamingCommunity';
      const skippedHtml = renderStreamingSkippedLineHtml(failedList);
      slot.innerHTML = `
        <div class="streaming-status-box is-found"${compactStyle}>
          <div class="streaming-status-content">
            <div><strong>Aperto su ${escHtml(siteLabel)}</strong></div>
            ${skippedHtml}
          </div>
        </div>
      `;
      return;
    }
    const reportHtml = failedList.length
      ? renderStreamingAttemptsHtml(failedList, 'Siti verificati')
      : '<div class="streaming-attempts-box">Errore di rete / possibile blocco DNS</div>';
    slot.innerHTML = `
      <div class="streaming-status-box is-offline"${compactStyle}>
        <div class="streaming-status-content">
          <div><strong>Servizi streaming free al momento non raggiungibili</strong></div>
          ${reportHtml}
        </div>
      </div>
    `;
  } catch {
    if (!isCard && activeKey !== itemKey) return;
    if (!slot.isConnected) return;
    const errTitle = isAnime
      ? 'Fonti streaming anime al momento non raggiungibili'
      : 'Servizi streaming free al momento non raggiungibili';
    slot.innerHTML = `
      <div class="streaming-status-box is-offline"${compactStyle}>
        <div class="streaming-status-content">
          <div><strong>${escHtml(errTitle)}</strong></div>
          <div class="streaming-attempts-box">Errore di rete durante la verifica</div>
        </div>
      </div>
    `;
  } finally {
    if (btn && btn.isConnected) {
      btn.disabled = false;
      btn.textContent = origLabel;
      btn.title = '';
    }
  }
};

window.verifyStreamingSource = async function(id) {
  const st = document.getElementById('streamingStatusMsg');
  if (st) {
    createMilkLoader(st, { size: 'sm', layout: 'inline', label: 'Verifica link', percent: null });
  }
  try {
    const resp = await fetch('/api/streaming/verify', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ id }),
    });
    const data = await resp.json();
    if (resp.ok && data.ok) {
      appSettings.streaming_sources = data.sources;
      (data.results || []).forEach(r => {
        if (r && r.id) streamingCheckResults[r.id] = r.detail || (r.last_status === 'ok' ? 'Online' : 'Offline');
      });
      window.openAiSettings('databases');
    } else if (st) {
      st.textContent = data.error || 'Errore verifica link.';
    }
  } catch (err) {
    if (st) st.textContent = 'Errore rete: ' + err.message;
  }
};

function formatImdbVotesCompact(votes) {
  const n = Number(votes);
  if (!Number.isFinite(n) || n < 0 || votes === null || votes === undefined || votes === '') return '';
  if (n >= 1000000) return `${(n / 1000000).toFixed(1).replace(/\.0$/, '')}M`;
  if (n >= 1000) return n >= 10000 ? `${Math.round(n / 1000)}k` : `${(n / 1000).toFixed(1).replace(/\.0$/, '')}k`;
  return String(Math.round(n));
}

function formatImdbBadgeHtml(f, detailed = false) {
  if (!f || f.imdb_rating === null || f.imdb_rating === undefined || f.imdb_rating === '') return '';
  const rating = Number(f.imdb_rating);
  if (!Number.isFinite(rating)) return '';
  const votesTxt = formatImdbVotesCompact(f.imdb_votes);
  if (detailed) {
    const label = `${rating.toFixed(1)} / 10${votesTxt ? ` (${votesTxt} voti)` : ''}`;
    const id = String(f.imdb_id || '').trim();
    if (id.startsWith('tt')) {
      return `<a class="role-badge role-best" style="text-decoration:none;" href="https://www.imdb.com/title/${escHtml(id)}/" target="_blank" rel="noopener">IMDb ${escHtml(label)}</a>`;
    }
    return `<span class="role-badge role-best">IMDb ${escHtml(label)}</span>`;
  }
  const titleAttr = votesTxt ? ` title="IMDb ${rating.toFixed(1)}/10 (${votesTxt} voti)"` : '';
  return `<span class="role-badge role-best" style="font-size:0.74rem;padding:1px 6px;"${titleAttr}>IMDb ${rating.toFixed(1)}${votesTxt ? ` (${votesTxt})` : ''}</span>`;
}

function formatFilmRating(f, detailed = false) {
  if (f && f.source === 'tmdb') {
    if (f.tmdb_vote === null || f.tmdb_vote === undefined) return '';
    const base = `★ ${Number(f.tmdb_vote).toFixed(1)}/10`;
    if (detailed && f.tmdb_vote_count) {
      return `${base} (${Number(f.tmdb_vote_count).toLocaleString('it-IT')} voti TMDB)`;
    }
    return base;
  }
  return formatStars(f ? f.stelle : null);
}

let appMode = 'search'; // 'search' | 'discover'
let modalHistory = [];
let searchSource = 'all';
let mediaType = 'movie';
let tmdbGenresLoaded = false;
let novitaGenresList = [];
let novitaGenresByType = { movie: [], tv: [], anime: [] };
let novitaMediaType = 'movie';
let novitaSelectedGenres = new Set();
let novitaSelectedYears = new Set();
let novitaSelectedDecade = '';
let novitaYearFrom = '';
let novitaYearTo = '';
let novitaVoteMin = '';
let novitaVoteMax = '';
let novitaSelectedCountries = new Set();
let novitaDistribution = 'both'; // 'both' | 'it' | 'foreign'
let novitaUserSort = 'preset'; // 'preset' | 'latest' | 'seasons' | 'episodes' | 'year' | 'rating'
let novitaLastItems = [];
let novitaMode = 'latest60';
let novitaSortBy = '';
let novitaPage = 1;
let novitaTotalPages = 1;
let novitaTotalResults = 0;
let novitaTmdbTotalResults = 0;
let novitaCapped = false;
let novitaHasMore = false;
let novitaLoadingMore = false;
let novitaRequestId = 0;
let novitaNextKeyIdx = 0;
let novitaDistChecking = false;
let novitaDistPercent = null;
let novitaDistLabel = 'Verifica piattaforme';
let novitaDistAppendMode = false;
let novitaActivePreset = 'latest';
let novitaViewKind = 'preset'; // 'preset' | 'similar' | 'search' | 'advanced'
let novitaSearchModalView = 'text'; // 'text' | 'advanced'
let novitaSimilarTo = null; // { id, title, year } | null
let novitaSimilarBaseItems = [];
let novitaSimilarSort = 'relevance'; // 'relevance' | 'rating' | 'newest' | 'oldest'
let novitaSimilarOpen = false;
let novitaSimilarSuggestTimer = null;
let novitaSimilarAbortCtrl = null;
let novitaSimilarSuggestions = [];
let novitaDiscoverSearch = null; // { query, personId, personName, personRole } | null
let novitaSearchOpen = false;
let novitaSearchSuggestTimer = null;
let novitaSearchAbortCtrl = null;
let novitaSearchSuggestions = { titles: [], people: [] };

function createEmptyAdvancedParams() {
  return {
    genres: new Set(),
    years: new Set(),
    decade: '',
    yearFrom: '',
    yearTo: '',
    voteMin: '',
    voteMax: '',
    countries: new Set(),
    distribution: 'both',
    tecnica: 'all',
  };
}

function cloneAdvancedParams(src) {
  const s = src || createEmptyAdvancedParams();
  return {
    genres: new Set(s.genres || []),
    years: new Set(s.years || []),
    decade: String(s.decade || ''),
    yearFrom: String(s.yearFrom || ''),
    yearTo: String(s.yearTo || ''),
    voteMin: String(s.voteMin || ''),
    voteMax: String(s.voteMax || ''),
    countries: new Set(s.countries || []),
    distribution: (s.distribution === 'it' || s.distribution === 'foreign') ? s.distribution : 'both',
    tecnica: (s.tecnica === 'live' || s.tecnica === 'animation') ? s.tecnica : 'all',
  };
}

let novitaAdvancedApplied = createEmptyAdvancedParams();
let novitaAdvancedDraft = createEmptyAdvancedParams();
let novitaAdvancedSort = 'latest'; // 'latest' | 'oldest' | 'rating' | 'popularity' | 'seasons' | 'episodes'

// In-memory session seed for Discover preset shuffling (regenerated on every app launch)
const NOVITA_SESSION_SEED = (() => {
  try {
    if (window.crypto && typeof window.crypto.getRandomValues === 'function') {
      return window.crypto.getRandomValues(new Uint32Array(1))[0] >>> 0;
    }
  } catch {
    // fallback below
  }
  return (Math.floor(Math.random() * 0xFFFFFFFF) >>> 0);
})();
const NOVITA_SHUFFLE_PRESETS = new Set(['top_rated', 'hidden_gems', 'short', 'miniseries', 'classics', 'catalog']);

function hashNovitaSeedKey(str) {
  let h = 0x811c9dc5;
  const s = String(str || '');
  for (let i = 0; i < s.length; i++) {
    h ^= s.charCodeAt(i);
    h = Math.imul(h, 0x01000193);
  }
  // Murmur3 32-bit finalizer (fmix32) for full avalanche on similar TMDB IDs
  h ^= h >>> 16;
  h = Math.imul(h, 0x85ebca6b);
  h ^= h >>> 13;
  h = Math.imul(h, 0xc2b2ae35);
  h ^= h >>> 16;
  return h >>> 0;
}

function isNovitaShuffleActive(presetOverride = null, sortOverride = null) {
  if (novitaViewKind !== 'preset') return false;
  if (novitaSimilarTo || novitaDiscoverSearch) return false;
  const preset = String(presetOverride || novitaActivePreset || 'latest');
  if (!NOVITA_SHUFFLE_PRESETS.has(preset)) return false;
  const sort = sortOverride != null ? String(sortOverride) : normalizeNovitaUserSort();
  return sort === 'preset';
}

function shuffleNovitaItemsDeterministically(items, mediaType, preset) {
  if (!Array.isArray(items) || items.length <= 1) return Array.isArray(items) ? items.slice() : [];
  const prefix = `${NOVITA_SESSION_SEED}|${mediaType}|${preset}|`;
  return items
    .map((item, idx) => {
      const idPart = (item && item.id != null) ? String(item.id) : String(item && item.titolo_it ? item.titolo_it : idx);
      return {
        item,
        key: hashNovitaSeedKey(prefix + idPart),
        idx,
      };
    })
    .sort((a, b) => (a.key - b.key) || (a.idx - b.idx))
    .map(entry => entry.item);
}

function createEmptyDiscoverState() {
  return {
    initialized: false,
    scrollY: 0,
    selectedGenres: new Set(),
    selectedYears: new Set(),
    selectedDecade: '',
    yearFrom: '',
    yearTo: '',
    voteMin: '',
    voteMax: '',
    selectedCountries: new Set(),
    distribution: 'both',
    userSort: 'preset',
    lastItems: [],
    mode: 'latest60',
    sortBy: '',
    page: 1,
    totalPages: 1,
    totalResults: 0,
    tmdbTotalResults: 0,
    capped: false,
    hasMore: false,
    loadingMore: false,
    nextKeyIdx: 0,
    distChecking: false,
    activePreset: 'latest',
    viewKind: 'preset',
    similarTo: null,
    similarBaseItems: [],
    similarSort: 'relevance',
    discoverSearch: null,
    advancedApplied: createEmptyAdvancedParams(),
    advancedSort: 'latest',
  };
}

const searchTabState = {
  mediaType: 'movie',
  searchSource: 'all',
  scrollY: 0,
};
let discoverMediaType = 'movie';
const discoverStates = {
  movie: createEmptyDiscoverState(),
  tv: createEmptyDiscoverState(),
  anime: createEmptyDiscoverState(),
};

function getDiscoverResultsEl(mtype) {
  const norm = normalizeMediaType(mtype);
  if (norm === 'tv') return resultsDiscoverTvEl;
  if (norm === 'anime') return resultsDiscoverAnimeEl;
  return resultsDiscoverMovieEl;
}

function showActiveResultsPane() {
  const activeEl = appMode === 'discover'
    ? getDiscoverResultsEl(discoverMediaType)
    : resultsSearchEl;
  if (resultsSearchEl && resultsSearchEl !== resultsRootEl) {
    resultsSearchEl.style.display = (activeEl === resultsSearchEl) ? '' : 'none';
  }
  if (resultsDiscoverMovieEl && resultsDiscoverMovieEl !== resultsRootEl) {
    resultsDiscoverMovieEl.style.display = (activeEl === resultsDiscoverMovieEl) ? '' : 'none';
  }
  if (resultsDiscoverTvEl && resultsDiscoverTvEl !== resultsRootEl) {
    resultsDiscoverTvEl.style.display = (activeEl === resultsDiscoverTvEl) ? '' : 'none';
  }
  if (resultsDiscoverAnimeEl && resultsDiscoverAnimeEl !== resultsRootEl) {
    resultsDiscoverAnimeEl.style.display = (activeEl === resultsDiscoverAnimeEl) ? '' : 'none';
  }
  resultsEl = activeEl;
  if (activeEl) {
    observePendingStreamingBadges(activeEl);
  }
  return activeEl;
}

function saveCurrentDiscoverState(mtype) {
  const target = normalizeMediaType(mtype);
  const st = discoverStates[target];
  if (!st) return;
  st.selectedGenres = new Set(novitaSelectedGenres);
  st.selectedYears = new Set(novitaSelectedYears);
  st.selectedDecade = novitaSelectedDecade;
  st.yearFrom = novitaYearFrom;
  st.yearTo = novitaYearTo;
  st.voteMin = novitaVoteMin;
  st.voteMax = novitaVoteMax;
  st.selectedCountries = new Set(novitaSelectedCountries);
  st.distribution = novitaDistribution;
  st.userSort = novitaUserSort;
  st.lastItems = novitaLastItems;
  st.mode = novitaMode;
  st.sortBy = novitaSortBy;
  st.page = novitaPage;
  st.totalPages = novitaTotalPages;
  st.totalResults = novitaTotalResults;
  st.tmdbTotalResults = novitaTmdbTotalResults;
  st.capped = novitaCapped;
  st.hasMore = novitaHasMore;
  st.loadingMore = novitaLoadingMore;
  st.nextKeyIdx = novitaNextKeyIdx;
  st.distChecking = novitaDistChecking;
  st.activePreset = novitaActivePreset;
  st.viewKind = novitaViewKind;
  st.similarTo = novitaSimilarTo ? { ...novitaSimilarTo } : null;
  st.similarBaseItems = Array.isArray(novitaSimilarBaseItems) ? novitaSimilarBaseItems : [];
  st.similarSort = novitaSimilarSort || 'relevance';
  st.discoverSearch = novitaDiscoverSearch ? { ...novitaDiscoverSearch } : null;
  st.advancedApplied = cloneAdvancedParams(novitaAdvancedApplied);
  st.advancedSort = novitaAdvancedSort || 'latest';
}

function loadDiscoverStateIntoGlobals(mtype) {
  const target = normalizeMediaType(mtype);
  const st = discoverStates[target];
  if (!st) return;
  novitaMediaType = target;
  novitaGenresList = novitaGenresByType[target] || [];
  novitaSelectedGenres = new Set(st.selectedGenres);
  novitaSelectedYears = new Set(st.selectedYears);
  novitaSelectedDecade = st.selectedDecade;
  novitaYearFrom = st.yearFrom;
  novitaYearTo = st.yearTo;
  novitaVoteMin = st.voteMin;
  novitaVoteMax = st.voteMax;
  novitaSelectedCountries = new Set(st.selectedCountries);
  novitaDistribution = st.distribution;
  novitaUserSort = st.userSort;
  novitaLastItems = st.lastItems;
  novitaMode = st.mode;
  novitaSortBy = st.sortBy;
  novitaPage = st.page;
  novitaTotalPages = st.totalPages;
  novitaTotalResults = st.totalResults;
  novitaTmdbTotalResults = Number(st.tmdbTotalResults || 0);
  novitaCapped = Boolean(st.capped);
  novitaHasMore = st.hasMore;
  novitaLoadingMore = st.loadingMore;
  novitaNextKeyIdx = st.nextKeyIdx;
  novitaDistChecking = st.distChecking;
  novitaActivePreset = st.activePreset !== undefined ? st.activePreset : 'latest';
  novitaViewKind = st.viewKind || 'preset';
  novitaSimilarTo = st.similarTo ? { ...st.similarTo } : null;
  novitaSimilarBaseItems = Array.isArray(st.similarBaseItems) ? st.similarBaseItems : [];
  novitaSimilarSort = st.similarSort || 'relevance';
  novitaSimilarOpen = false;
  novitaDiscoverSearch = st.discoverSearch ? { ...st.discoverSearch } : null;
  novitaSearchOpen = false;
  novitaSearchModalView = 'text';
  novitaAdvancedApplied = cloneAdvancedParams(st.advancedApplied);
  novitaAdvancedSort = st.advancedSort || 'latest';
}

function restoreScrollPosition(y) {
  const targetY = Number(y) || 0;
  requestAnimationFrame(() => {
    window.scrollTo({ top: targetY, behavior: 'auto' });
  });
}
let isOffline = false;
let omdbQuotaStatus = { count: 0, limit: 1000, rate_limited: false, rate_limited_until: '' };
const OMDB_RATE_LIMIT_TOOLTIP = 'Limite giornaliero OMDb raggiunto (1.000/1.000). Si riattiva a mezzanotte UTC.';
const OFFLINE_TOOLTIP = 'Connessione internet assente';

const DICT_STATIC_MOVIE_GENRES = [
  { id: 28, name: 'Azione' },
  { id: 12, name: 'Avventura' },
  { id: 35, name: 'Commedia' },
  { id: 80, name: 'Crime' },
  { id: 99, name: 'Documentario' },
  { id: 18, name: 'Dramma' },
  { id: 10751, name: 'Famiglia' },
  { id: 14, name: 'Fantasy' },
  { id: 36, name: 'Storia' },
  { id: 27, name: 'Horror' },
  { id: 10402, name: 'Musica' },
  { id: 9648, name: 'Mistero' },
  { id: 10749, name: 'Romance' },
  { id: 878, name: 'Fantascienza' },
  { id: 53, name: 'Thriller' },
  { id: 10752, name: 'Guerra' },
  { id: 37, name: 'Western' },
];

let tmdbGenresByMedia = { movie: null, tv: null };

async function ensureTmdbGenresLoaded(forMedia = null) {
  const mtype = toTmdbMediaType(forMedia || mediaType);
  if (Array.isArray(tmdbGenresByMedia[mtype]) && tmdbGenresByMedia[mtype].length > 0) {
    if (dictAdvModalOpen && toTmdbMediaType(mediaType) === mtype) {
      renderDictAdvModal();
    }
    return;
  }
  try {
    const resp = await fetch(`/api/tmdb/genres?media_type=${encodeURIComponent(mtype)}`);
    const data = await resp.json();
    if (data.ok && Array.isArray(data.genres) && data.genres.length > 0) {
      tmdbGenresByMedia[mtype] = data.genres.filter(g => String(g && g.id) !== '16');
      if (dictAdvModalOpen && toTmdbMediaType(mediaType) === mtype) {
        renderDictAdvModal();
      }
    }
  } catch { /* fallback static genres used */ }
}

// ======================== DATA-DRIVEN SOURCE REGISTRY ========================
const SOURCE_CATEGORY_FALLBACK = Object.freeze({
  editorial_local: { id: 'editorial_local', label: 'Archivio editoriale', color: '#c82348' },
  catalog_general: { id: 'catalog_general', label: 'Catalogo generale', color: '#115e63' },
  ratings_meta: { id: 'ratings_meta', label: 'Voti e metadati', color: '#d98218' },
  encyclopedia: { id: 'encyclopedia', label: 'Enciclopedia e web', color: '#5b6b5d' },
});

const DEFAULT_SEARCH_SOURCES_LIST = [
  {
    id: 'local', label: 'Mereghetti 2011', short_label: 'Mereghetti',
    category: 'editorial_local', media_types: ['movie'], role: 'editorial_local',
    supports_text_search: true, supports_discover: true,
    supports_fields: ['titolo_it', 'titolo_orig', 'regista', 'cast', 'recensione', 'paese', 'anno'],
    filter_capabilities: ['year', 'duration', 'country', 'color', 'stars'],
    requires_api_key: false, settings_key: '', enabled_by_default: true,
    selectable_in_dropdown: true, show_in_source_strip: true, display_order: 10,
  },
  {
    id: 'tmdb', label: 'TMDB', short_label: 'TMDB',
    category: 'catalog_general', media_types: ['movie', 'tv', 'anime'], role: 'primary_catalog',
    supports_text_search: true, supports_discover: true,
    supports_fields: ['titolo_it', 'titolo_orig', 'regista', 'cast', 'paese', 'anno'],
    filter_capabilities: ['year', 'duration', 'genre', 'country', 'person', 'tmdb_rating', 'technique'],
    requires_api_key: true, settings_key: 'tmdb_api_key', enabled_by_default: true,
    selectable_in_dropdown: true, show_in_source_strip: true, display_order: 20,
  },
  {
    id: 'omdb', label: 'OMDb', short_label: 'OMDb',
    category: 'ratings_meta', media_types: ['movie'], role: 'enrichment',
    supports_text_search: true, supports_discover: false,
    supports_fields: ['titolo_it', 'titolo_orig', 'anno'],
    filter_capabilities: ['year', 'imdb_rating'],
    requires_api_key: true, settings_key: 'omdb_api_key', enabled_by_default: true,
    selectable_in_dropdown: true, show_in_source_strip: true, display_order: 30,
  },
  {
    id: 'wikipedia', label: 'Wikipedia', short_label: 'Wikipedia',
    category: 'encyclopedia', media_types: ['movie'], role: 'encyclopedia',
    supports_text_search: true, supports_discover: false,
    supports_fields: ['titolo_it', 'titolo_orig', 'anno'],
    filter_capabilities: [],
    requires_api_key: false, settings_key: '', enabled_by_default: true,
    selectable_in_dropdown: false, show_in_source_strip: false, display_order: 40,
  },
  {
    id: 'web', label: 'Web', short_label: 'Web',
    category: 'encyclopedia', media_types: ['movie'], role: 'encyclopedia',
    supports_text_search: true, supports_discover: false,
    supports_fields: [], filter_capabilities: [],
    requires_api_key: false, settings_key: 'allow_ai_web_search', enabled_by_default: false,
    selectable_in_dropdown: false, show_in_source_strip: false, display_order: 50,
  },
];

let searchSourceRegistry = {
  categories: { ...SOURCE_CATEGORY_FALLBACK },
  sources: [...DEFAULT_SEARCH_SOURCES_LIST],
  byId: Object.fromEntries(DEFAULT_SEARCH_SOURCES_LIST.map(s => [s.id, s])),
};

// Per-media source selection: null means "all selectable sources", otherwise non-empty string[]
let selectedSourcesByMedia = {
  movie: null,
  tv: null,
  anime: null,
};

function applySearchSourceRegistry(payload) {
  if (!payload || !Array.isArray(payload.sources) || payload.sources.length === 0) return;
  const sorted = [...payload.sources].sort((a, b) => (a.display_order || 100) - (b.display_order || 100));
  searchSourceRegistry = {
    categories: { ...SOURCE_CATEGORY_FALLBACK, ...(payload.categories || {}) },
    sources: sorted,
    byId: Object.fromEntries(sorted.map(s => [s.id, s])),
  };
}

function getSourceSpec(sourceId) {
  const sid = String(sourceId || '').trim().toLowerCase();
  return searchSourceRegistry.byId[sid] || null;
}

function getSourceEntry(src) {
  if (src && typeof src === 'object') {
    const sid = String(src.id || '').trim().toLowerCase();
    const spec = getSourceSpec(sid);
    return {
      id: sid,
      label: src.label || (spec ? spec.label : sid),
      short_label: src.short_label || src.label || (spec ? spec.short_label : sid),
      category: src.category || (spec ? spec.category : 'encyclopedia'),
    };
  }
  const sid = String(src || '').trim().toLowerCase();
  const spec = getSourceSpec(sid);
  if (spec) {
    return {
      id: spec.id,
      label: spec.label,
      short_label: spec.short_label || spec.label,
      category: spec.category || 'encyclopedia',
    };
  }
  return {
    id: sid,
    label: sid ? (sid.length <= 4 ? sid.toUpperCase() : sid.charAt(0).toUpperCase() + sid.slice(1)) : '',
    short_label: sid ? (sid.length <= 4 ? sid.toUpperCase() : sid.charAt(0).toUpperCase() + sid.slice(1)) : '',
    category: 'encyclopedia',
  };
}

function getRegisteredSourcesForMedia(mtype, opts = {}) {
  const mt = normalizeMediaType(mtype || mediaType);
  return searchSourceRegistry.sources.filter(spec => {
    if (!Array.isArray(spec.media_types) || !spec.media_types.includes(mt)) return false;
    if (opts.dropdownOnly && !spec.selectable_in_dropdown) return false;
    if (opts.stripOnly && !spec.show_in_source_strip) return false;
    return true;
  });
}

function getSourceAvailability(spec) {
  if (!spec) return { available: false, reason: 'Fonte non registrata' };
  const isLocal = spec.role === 'editorial_local';
  if (!isLocal && isOffline) {
    return { available: false, reason: OFFLINE_TOOLTIP };
  }
  if (spec.requires_api_key && spec.settings_key) {
    const hasKey = Boolean(String(appSettings[spec.settings_key] || '').trim());
    if (!hasKey) {
      return { available: false, reason: `Richiede chiave ${spec.short_label || spec.label}` };
    }
  }
  if (spec.id === 'omdb' && Boolean(omdbQuotaStatus && omdbQuotaStatus.rate_limited)) {
    return { available: false, reason: OMDB_RATE_LIMIT_TOOLTIP };
  }
  return { available: true, reason: '' };
}

function normalizeSelectedSourcesForMedia(mtype, rawSelection) {
  const mt = normalizeMediaType(mtype || mediaType);
  const selectable = getRegisteredSourcesForMedia(mt, { dropdownOnly: true });
  const availIds = selectable.filter(s => getSourceAvailability(s).available).map(s => s.id);
  const allIds = selectable.map(s => s.id);
  if (rawSelection === null || rawSelection === undefined || rawSelection === 'all') return null;
  const arr = Array.isArray(rawSelection) ? rawSelection : [rawSelection];
  const valid = Array.from(new Set(arr.map(x => String(x || '').trim().toLowerCase()).filter(id => availIds.includes(id))));
  if (valid.length === 0) return null;
  if (allIds.length > 0 && valid.length >= availIds.length && availIds.length === allIds.length) return null;
  return valid;
}

function getEffectiveSelectedSourceIds(mtype) {
  const mt = normalizeMediaType(mtype || mediaType);
  const norm = normalizeSelectedSourcesForMedia(mt, selectedSourcesByMedia[mt]);
  selectedSourcesByMedia[mt] = norm;
  return norm;
}

function syncLegacySearchSourceVar(mtype) {
  if (appMode === 'discover') {
    searchSource = 'novita';
    return;
  }
  const mt = normalizeMediaType(mtype || mediaType);
  const sel = getEffectiveSelectedSourceIds(mt);
  if (sel === null) {
    searchSource = 'all';
  } else if (sel.length === 1) {
    searchSource = sel[0];
  } else {
    searchSource = 'all';
  }
}

function formatSelectedSourcesLabel(mtype, sel) {
  const mt = normalizeMediaType(mtype || mediaType);
  const selectable = getRegisteredSourcesForMedia(mt, { dropdownOnly: true });
  if (selectable.length === 1) return selectable[0].label;
  if (sel === null || !Array.isArray(sel) || sel.length === 0) return 'Tutte le fonti';
  if (sel.length === 1) {
    const spec = getSourceSpec(sel[0]);
    return spec ? spec.label : sel[0];
  }
  return `${sel.length} fonti`;
}

function closeAllSearchDropdowns() {
  for (const id of ['searchSourceDropdown', 'searchExportDropdown']) {
    const dd = document.getElementById(id);
    if (!dd) continue;
    dd.classList.remove('open');
    const btn = dd.querySelector('.search-dropdown-btn');
    if (btn) btn.setAttribute('aria-expanded', 'false');
  }
}

window.toggleSearchSourceMenu = function(ev) {
  if (ev) ev.stopPropagation();
  const dd = document.getElementById('searchSourceDropdown');
  if (!dd) return;
  const willOpen = !dd.classList.contains('open');
  closeAllSearchDropdowns();
  if (willOpen) {
    dd.classList.add('open');
    const btn = document.getElementById('searchSourceBtn');
    if (btn) btn.setAttribute('aria-expanded', 'true');
  }
};

function _triggerSearchAfterSourceChange() {
  const mt = normalizeMediaType(mediaType);
  const applied = dictAdvAppliedByMedia[mt];
  if (applied) {
    applied.sources = selectedSourcesByMedia[mt] ? [...selectedSourcesByMedia[mt]] : null;
    applied.source = searchSource;
    runSearch(false, { fromAdvanced: true });
  } else if (input && input.value.trim()) {
    runSearch(false);
  } else if (resultsSearchEl) {
    resultsSearchEl.innerHTML = '';
  }
}

window.selectAllSearchSources = function(ev) {
  if (ev) ev.stopPropagation();
  const mt = normalizeMediaType(mediaType);
  appMode = 'search';
  selectedSourcesByMedia[mt] = null;
  closeAllSearchDropdowns();
  syncSourceButtonsAndFilters();
  _triggerSearchAfterSourceChange();
};

window.selectOnlySearchSource = function(srcId, ev) {
  if (ev) ev.stopPropagation();
  const mt = normalizeMediaType(mediaType);
  const spec = getSourceSpec(srcId);
  if (!spec || !getSourceAvailability(spec).available) return;
  appMode = 'search';
  selectedSourcesByMedia[mt] = [spec.id];
  closeAllSearchDropdowns();
  syncSourceButtonsAndFilters();
  _triggerSearchAfterSourceChange();
};

window.toggleSearchSourceCheckbox = function(srcId, ev) {
  if (ev) ev.stopPropagation();
  const mt = normalizeMediaType(mediaType);
  const spec = getSourceSpec(srcId);
  if (!spec || !getSourceAvailability(spec).available) return;
  const selectable = getRegisteredSourcesForMedia(mt, { dropdownOnly: true });
  const availIds = selectable.filter(s => getSourceAvailability(s).available).map(s => s.id);
  const cur = getEffectiveSelectedSourceIds(mt);
  let nextSet = new Set(cur === null ? availIds : cur);
  if (nextSet.has(spec.id)) {
    if (nextSet.size <= 1) {
      // Never allow 0 selected sources: reset cleanly to "all"
      selectedSourcesByMedia[mt] = null;
    } else {
      nextSet.delete(spec.id);
      selectedSourcesByMedia[mt] = Array.from(nextSet);
    }
  } else {
    nextSet.add(spec.id);
    selectedSourcesByMedia[mt] = (nextSet.size >= availIds.length && availIds.length === selectable.length)
      ? null
      : Array.from(nextSet);
  }
  syncSourceButtonsAndFilters();
  _triggerSearchAfterSourceChange();
};

window.selectSearchSourceFromMenu = function(src) {
  if (src === 'all') {
    window.selectAllSearchSources();
  } else {
    window.selectOnlySearchSource(src);
  }
};

window.toggleSearchExportMenu = function(ev) {
  if (ev) ev.stopPropagation();
  const dd = document.getElementById('searchExportDropdown');
  if (!dd) return;
  const willOpen = !dd.classList.contains('open');
  closeAllSearchDropdowns();
  if (willOpen) {
    dd.classList.add('open');
    const btn = document.getElementById('searchExportBtn');
    if (btn) btn.setAttribute('aria-expanded', 'true');
  }
};

window.selectSearchExportFormat = function(fmt) {
  closeAllSearchDropdowns();
  window.exportResults(fmt);
};

document.addEventListener('click', (e) => {
  if (!e.target || !e.target.closest || !e.target.closest('.search-dropdown')) {
    closeAllSearchDropdowns();
  }
});

function renderSearchSourceDropdownMenu(mt, selectableSpecs, selectedIds) {
  const menuEl = document.getElementById('searchSourceMenu');
  if (!menuEl) return;
  const isAll = selectedIds === null;
  const availIds = selectableSpecs.filter(s => getSourceAvailability(s).available).map(s => s.id);
  const checkedSet = new Set(isAll ? availIds : selectedIds);

  const rowsHtml = selectableSpecs.map(spec => {
    const av = getSourceAvailability(spec);
    const isChecked = av.available && checkedSet.has(spec.id);
    const disAttr = av.available ? '' : ' disabled';
    const titleAttr = av.reason ? ` title="${escHtml(av.reason)}"` : '';
    const onlyBtnHtml = av.available
      ? `<button type="button" class="search-dropdown-solo-btn" onclick="selectOnlySearchSource('${escHtml(spec.id)}', event)" title="Cerca solo in ${escHtml(spec.label)}">Solo</button>`
      : '';
    return `
      <div class="search-source-row${av.available ? '' : ' is-disabled'}"${titleAttr} onclick="event.stopPropagation()">
        <label class="search-source-check-label">
          <input type="checkbox"${isChecked ? ' checked' : ''}${disAttr} onchange="toggleSearchSourceCheckbox('${escHtml(spec.id)}', event)" />
          <span class="search-src-dot cat-${escHtml(spec.category)}" aria-hidden="true"></span>
          <span>${escHtml(spec.label)}</span>
        </label>
        ${onlyBtnHtml}
      </div>
    `;
  }).join('');

  menuEl.innerHTML = `
    <button type="button" class="search-dropdown-item${isAll ? ' active' : ''}" data-source="all" role="option" aria-selected="${isAll ? 'true' : 'false'}" onclick="selectAllSearchSources(event)">Tutte le fonti</button>
    <div class="search-source-divider" aria-hidden="true"></div>
    ${rowsHtml}
  `;
}

function syncSourceButtonsAndFilters() {
  const hasTmdb = Boolean((appSettings.tmdb_api_key || '').trim());

  const modeSearchBtn = document.getElementById('modeSearchBtn');
  const modeDiscoverBtn = document.getElementById('modeDiscoverBtn');
  const searchBarRowEl = document.getElementById('searchBarRow');
  const searchFormEl = document.getElementById('searchForm');
  const searchSourceDropdownEl = document.getElementById('searchSourceDropdown');
  const searchSourceLabelEl = document.getElementById('searchSourceLabel');
  const isDiscover = appMode === 'discover';
  document.body.classList.toggle('mode-discover', isDiscover);
  document.body.classList.toggle('mode-search', !isDiscover);
  if (modeSearchBtn) {
    modeSearchBtn.classList.toggle('active', !isDiscover);
    modeSearchBtn.setAttribute('aria-selected', !isDiscover ? 'true' : 'false');
  }
  if (modeDiscoverBtn) {
    modeDiscoverBtn.classList.toggle('active', isDiscover);
    modeDiscoverBtn.setAttribute('aria-selected', isDiscover ? 'true' : 'false');
    modeDiscoverBtn.disabled = !hasTmdb || isOffline;
    modeDiscoverBtn.title = isOffline ? OFFLINE_TOOLTIP : (hasTmdb ? 'Sfoglia e scopri Film e Serie TV su TMDB' : 'Richiede chiave TMDB');
  }
  if (searchBarRowEl) {
    searchBarRowEl.style.display = isDiscover ? 'none' : '';
  }
  if (searchFormEl) {
    searchFormEl.style.display = isDiscover ? 'none' : '';
  }
  if (isDiscover) {
    closeAllSearchDropdowns();
  }

  const filmModeBtn = document.getElementById('mediaFilmBtn');
  const tvModeBtn = document.getElementById('mediaTvBtn');
  const animeModeBtn = document.getElementById('mediaAnimeBtn');
  if (filmModeBtn) {
    const isFilm = mediaType === 'movie';
    filmModeBtn.classList.toggle('active', isFilm);
    filmModeBtn.setAttribute('aria-selected', isFilm ? 'true' : 'false');
  }
  if (tvModeBtn) {
    const isTv = mediaType === 'tv';
    tvModeBtn.classList.toggle('active', isTv);
    tvModeBtn.setAttribute('aria-selected', isTv ? 'true' : 'false');
  }
  if (animeModeBtn) {
    const isAnime = mediaType === 'anime';
    animeModeBtn.classList.toggle('active', isAnime);
    animeModeBtn.setAttribute('aria-selected', isAnime ? 'true' : 'false');
  }

  const mt = normalizeMediaType(mediaType);
  const selectableSpecs = getRegisteredSourcesForMedia(mt, { dropdownOnly: true });
  const selectedIds = getEffectiveSelectedSourceIds(mt);
  syncLegacySearchSourceVar(mt);

  // Hide pre-search source dropdown when a media has <= 1 selectable source (auto-activates when a 2nd DB is added)
  if (searchSourceDropdownEl) {
    searchSourceDropdownEl.style.display = (isDiscover || selectableSpecs.length <= 1) ? 'none' : '';
  }
  if (searchSourceLabelEl) {
    searchSourceLabelEl.textContent = formatSelectedSourcesLabel(mt, selectedIds);
  }
  if (!isDiscover && selectableSpecs.length > 1) {
    renderSearchSourceDropdownMenu(mt, selectableSpecs, selectedIds);
  }

  const tmdbAvailable = hasTmdb && !isOffline;
  if (appMode === 'search' && tmdbAvailable) {
    ensureTmdbGenresLoaded(mediaType);
  }
  if (typeof updateDictAdvOpenBtn === 'function') {
    updateDictAdvOpenBtn();
  }
  if (typeof dictAdvModalOpen !== 'undefined' && dictAdvModalOpen) {
    renderDictAdvModal();
  }
}

window.setAppMode = function(nextMode) {
  const target = nextMode === 'discover' ? 'discover' : 'search';
  if (appMode === target) {
    if (target === 'discover' && !(appSettings.tmdb_api_key || '').trim()) {
      renderMissingApiKeyPrompt('tmdb');
    }
    return;
  }

  // Save state & scroll position of the tab we are leaving
  if (appMode === 'discover') {
    discoverStates[discoverMediaType].scrollY = window.scrollY;
    saveCurrentDiscoverState(discoverMediaType);
  } else {
    searchTabState.scrollY = window.scrollY;
    searchTabState.mediaType = mediaType;
    searchTabState.searchSource = searchSource;
  }

  if (target === 'discover') {
    appMode = 'discover';
    searchSource = 'novita';
    mediaType = discoverMediaType;
    loadDiscoverStateIntoGlobals(discoverMediaType);
    showActiveResultsPane();
    syncSourceButtonsAndFilters();
    closeDictAdvModal();
    updateDictAdvOpenBtn();
    if (!(appSettings.tmdb_api_key || '').trim()) {
      renderMissingApiKeyPrompt('tmdb');
      return;
    }
    if (!discoverStates[discoverMediaType].initialized) {
      loadNovita(false, false);
    } else {
      restoreScrollPosition(discoverStates[discoverMediaType].scrollY);
    }
    return;
  }

  appMode = 'search';
  mediaType = searchTabState.mediaType || 'movie';
  searchSource = (searchTabState.searchSource && searchTabState.searchSource !== 'novita')
    ? searchTabState.searchSource
    : 'all';
  showActiveResultsPane();
  syncSourceButtonsAndFilters();
  updateDictAdvOpenBtn();
  restoreScrollPosition(searchTabState.scrollY);
};

window.toggleNovita = function() {
  window.setAppMode(appMode === 'discover' ? 'search' : 'discover');
};

window.setSearchSource = function(src) {
  if (src === 'novita') {
    window.setAppMode('discover');
    return;
  }
  appMode = 'search';
  const mt = normalizeMediaType(mediaType);
  if (!src || src === 'all') {
    selectedSourcesByMedia[mt] = null;
  } else {
    const spec = getSourceSpec(src);
    if (spec && spec.requires_api_key && spec.settings_key && !String(appSettings[spec.settings_key] || '').trim()) {
      renderMissingApiKeyPrompt(spec.id);
      return;
    }
    selectedSourcesByMedia[mt] = spec ? [spec.id] : null;
  }
  syncSourceButtonsAndFilters();
  updateDictAdvOpenBtn();

  if ((appSettings.tmdb_api_key || '').trim()) {
    ensureTmdbGenresLoaded();
  }
  _triggerSearchAfterSourceChange();
};

function cleanPersonQuery(rawName) {
  return String(rawName || '').replace(/\[[^\]]*\]/g, '').trim();
}

function buildClickableChips(rawStr, mode, q) {
  if (!rawStr) return '';
  const parts = String(rawStr).split(',').map(s => s.trim()).filter(Boolean);
  return parts.map(part => {
    const clean = cleanPersonQuery(part);
    const enc = encodeURIComponent(clean);
    return `<button type="button" class="tag-link" onclick="quickSearch('${mode}', decodeURIComponent('${enc}'))">${escHtml(part)}</button>`;
  }).join(' ');
}

function showAppToast(message, tone = 'info', autoHideMs = 0) {
  let banner = document.getElementById('appToastBanner');
  if (!banner) {
    banner = document.createElement('div');
    banner.id = 'appToastBanner';
    banner.style.cssText = 'position:fixed;top:14px;right:14px;z-index:9999;max-width:420px;padding:10px 14px;border-radius:10px;font-size:0.86rem;font-weight:600;box-shadow:0 8px 24px rgba(15,23,42,0.18);transition:opacity 0.2s ease;';
    document.body.appendChild(banner);
  }
  if (tone === 'warn') {
    banner.style.background = '#fffbeb';
    banner.style.border = '1px solid #fcd34d';
    banner.style.color = '#92400e';
  } else if (tone === 'ok') {
    banner.style.background = '#dcfce7';
    banner.style.border = '1px solid #86efac';
    banner.style.color = '#166534';
  } else {
    banner.style.background = '#eff6ff';
    banner.style.border = '1px solid #93c5fd';
    banner.style.color = '#1e3a8a';
  }
  banner.textContent = message;
  banner.style.display = 'block';
  if (window._appToastTimer) clearTimeout(window._appToastTimer);
  if (autoHideMs > 0) {
    window._appToastTimer = setTimeout(() => {
      if (banner) banner.style.display = 'none';
    }, autoHideMs);
  }
}

window.showDownloadCloseWarning = function() {
  showAppToast(
    'Download in corso: l\'app resterà aperta per completarlo. Verrai avvisato al termine!',
    'warn',
    8000,
  );
};

window.showDownloadFinishedNotice = function() {
  showAppToast(
    'Download completato! Ora puoi chiudere l\'app in sicurezza.',
    'ok',
    8000,
  );
};

window.addEventListener('beforeunload', (e) => {
  if (imdbSyncJob && !imdbSyncJob.done) {
    e.preventDefault();
    e.returnValue = 'Download in corso: attendere il completamento prima di chiudere.';
    return e.returnValue;
  }
});

function closeModal() {
  wikiCriticismModalToken += 1;
  modal.classList.remove('open');
  modalHistory = [];
  activeModalItem = null;
  activeModalItemKey = null;
}

window.addEventListener('blur', () => {
  ignoreBackdropClickUntil = Date.now() + 600;
});
window.addEventListener('focus', () => {
  ignoreBackdropClickUntil = Date.now() + 350;
});

modalClose.addEventListener('click', closeModal);
modal.addEventListener('mousedown', (e) => {
  modalBackdropMouseDown = (e.target === modal);
});
modal.addEventListener('click', (e) => {
  if (Date.now() < ignoreBackdropClickUntil) return;
  if (e.target === modal && modalBackdropMouseDown) closeModal();
  modalBackdropMouseDown = false;
});
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') {
    const openDd = document.querySelector('.search-dropdown.open');
    if (openDd) {
      closeAllSearchDropdowns();
      return;
    }
    if (isPosterLightboxOpen()) {
      closePosterLightbox();
      return;
    }
    if (dictAdvModalOpen) {
      closeDictAdvModal();
      return;
    }
    if (modal && modal.classList.contains('open')) {
      closeModal();
      return;
    }
    if (novitaSimilarOpen) {
      closeNovitaSimilarPopover();
      return;
    }
    if (novitaSearchOpen) {
      closeNovitaSearchPopover();
      return;
    }
  }
});

// ======================== DICTIONARY ADVANCED SEARCH LIGHTBOX ========================
const DICT_ADV_FIELD_DEFS = {
  movie: [
    { key: 'titolo_it', label: 'Titolo' },
    { key: 'titolo_orig', label: 'Titolo orig.' },
    { key: 'regista', label: 'Regista' },
    { key: 'cast', label: 'Cast' },
    { key: 'recensione', label: 'Recensione', localOnly: true },
    { key: 'paese', label: 'Paese' },
    { key: 'anno', label: 'Anno' },
  ],
  tv: [
    { key: 'titolo_it', label: 'Titolo' },
    { key: 'titolo_orig', label: 'Titolo orig.' },
    { key: 'regista', label: 'Creatore' },
    { key: 'cast', label: 'Cast' },
    { key: 'paese', label: 'Paese' },
    { key: 'anno', label: 'Anno' },
  ],
  anime: [
    { key: 'titolo_it', label: 'Titolo' },
    { key: 'titolo_orig', label: 'Titolo orig.' },
    { key: 'regista', label: 'Creatore' },
    { key: 'paese', label: 'Paese' },
    { key: 'anno', label: 'Anno' },
  ],
};

function getDictAdvDefaultFields(mtype) {
  const defs = DICT_ADV_FIELD_DEFS[normalizeMediaType(mtype)] || DICT_ADV_FIELD_DEFS.movie;
  return defs.map(d => d.key);
}

function createEmptyDictAdvState(mtype) {
  const mt = normalizeMediaType(mtype || mediaType);
  const sel = getEffectiveSelectedSourceIds(mt);
  return {
    query: '',
    source: sel && sel.length === 1 ? sel[0] : 'all',
    sources: sel ? [...sel] : null,
    yearMin: '',
    yearMax: '',
    durMin: '',
    durMax: '',
    genre: '',
    paese: '',
    person: '',
    tecnica: '',
    colore: '',
    starsMin: '',
    starsMax: '',
    voteMin: '',
    imdbMin: '',
    fields: getDictAdvDefaultFields(mt),
  };
}

function cloneDictAdvState(src, mtype) {
  const base = createEmptyDictAdvState(mtype);
  if (!src || typeof src !== 'object') return base;
  return {
    ...base,
    ...src,
    sources: Array.isArray(src.sources) ? [...src.sources] : (src.sources === null ? null : base.sources),
    fields: Array.isArray(src.fields) ? [...src.fields] : [...base.fields],
  };
}

let dictAdvSavedByMedia = {
  movie: createEmptyDictAdvState('movie'),
  tv: createEmptyDictAdvState('tv'),
  anime: createEmptyDictAdvState('anime'),
};
let dictAdvAppliedByMedia = {
  movie: null,
  tv: null,
  anime: null,
};
let dictAdvDraft = null;
let dictAdvModalOpen = false;
let dictAdvBackdropMouseDown = false;

function getActiveSpecsForSelection(mtype, selectionOrSource) {
  const mt = normalizeMediaType(mtype);
  const selectable = getRegisteredSourcesForMedia(mt, { dropdownOnly: true });
  const availSpecs = selectable.filter(s => getSourceAvailability(s).available);
  let selArr = null;
  if (Array.isArray(selectionOrSource)) {
    selArr = selectionOrSource;
  } else if (typeof selectionOrSource === 'string' && selectionOrSource && selectionOrSource !== 'all') {
    selArr = [selectionOrSource];
  }
  if (!selArr || selArr.length === 0) return availSpecs;
  const selSet = new Set(selArr);
  const matched = availSpecs.filter(s => selSet.has(s.id));
  return matched.length > 0 ? matched : availSpecs;
}

function getDictAdvFieldCapability(mtype, selectionOrSource) {
  const mt = normalizeMediaType(mtype);
  const isTv = isTvLikeMediaType(mt);
  const hasImdb = Boolean(imdbStatus && imdbStatus.available);
  const activeSpecs = getActiveSpecsForSelection(mt, selectionOrSource);
  const capSet = new Set();
  const fieldSet = new Set();
  for (const spec of activeSpecs) {
    for (const c of (spec.filter_capabilities || [])) capSet.add(c);
    for (const f of (spec.supports_fields || [])) fieldSet.add(f);
  }
  const hasTmdb = Boolean((appSettings.tmdb_api_key || '').trim());
  const hasOmdb = Boolean((appSettings.omdb_api_key || '').trim());
  const tmdbAvail = hasTmdb && !isOffline;
  const localActive = activeSpecs.some(s => s.role === 'editorial_local');
  const tmdbActive = activeSpecs.some(s => s.id === 'tmdb');
  const omdbActive = activeSpecs.some(s => s.id === 'omdb');
  const nonDiscoverSpecs = activeSpecs.filter(s => s.supports_discover === false);
  return {
    mt, isTv, activeSpecs, capSet, fieldSet,
    hasTmdb, hasOmdb, hasImdb, tmdbAvail,
    localActive, tmdbActive, omdbActive,
    nonDiscoverSpecs,
    durEnabled: !isTv && capSet.has('duration'),
    genreEnabled: capSet.has('genre'),
    paeseEnabled: capSet.has('country'),
    personEnabled: capSet.has('person'),
    tecnicaEnabled: !isTv && capSet.has('technique'),
    coloreEnabled: capSet.has('color'),
    starsEnabled: capSet.has('stars'),
    voteEnabled: capSet.has('tmdb_rating'),
    imdbEnabled: hasImdb || capSet.has('imdb_rating'),
  };
}

function buildCapabilityDotsHtml(mt, capKey, includeImdbLocal = false) {
  const specs = getRegisteredSourcesForMedia(mt, { dropdownOnly: true })
    .filter(s => Array.isArray(s.filter_capabilities) && s.filter_capabilities.includes(capKey));
  const seenCats = [];
  const names = [];
  for (const s of specs) {
    names.push(s.short_label || s.label);
    if (!seenCats.includes(s.category)) seenCats.push(s.category);
  }
  if (includeImdbLocal) {
    if (!names.includes('IMDb locale')) names.unshift('IMDb locale');
    if (!seenCats.includes('ratings_meta')) seenCats.push('ratings_meta');
  }
  if (seenCats.length === 0) return '';
  const dots = seenCats.map(c => `<span class="search-src-dot cat-${escHtml(c)}" aria-hidden="true"></span>`).join('');
  return `<span class="adv-label-dots" title="${escHtml(names.join(' · '))}">${dots}</span>`;
}

function countDictAdvCriteria(state, mtype) {
  if (!state) return 0;
  const mt = normalizeMediaType(mtype || mediaType);
  const cap = getDictAdvFieldCapability(mt, state.sources !== undefined ? state.sources : state.source);
  let count = 0;
  if (String(state.yearMin || '').trim()) count += 1;
  if (String(state.yearMax || '').trim()) count += 1;
  if (cap.durEnabled && String(state.durMin || '').trim()) count += 1;
  if (cap.durEnabled && String(state.durMax || '').trim()) count += 1;
  if (cap.genreEnabled && String(state.genre || '').trim()) count += 1;
  if (cap.paeseEnabled && String(state.paese || '').trim()) count += 1;
  if (cap.personEnabled && String(state.person || '').trim()) count += 1;
  if (cap.tecnicaEnabled && String(state.tecnica || '').trim()) count += 1;
  if (cap.coloreEnabled && String(state.colore || '').trim()) count += 1;
  if (cap.starsEnabled && String(state.starsMin || '').trim()) count += 1;
  if (cap.starsEnabled && String(state.starsMax || '').trim()) count += 1;
  if (cap.voteEnabled && String(state.voteMin || '').trim()) count += 1;
  if (cap.imdbEnabled && String(state.imdbMin || '').trim()) count += 1;

  if (String(state.query || '').trim()) {
    const defs = DICT_ADV_FIELD_DEFS[mt] || DICT_ADV_FIELD_DEFS.movie;
    const eligibleKeys = defs
      .filter(d => cap.fieldSet.size === 0 || cap.fieldSet.has(d.key))
      .map(d => d.key);
    const chosen = new Set(Array.isArray(state.fields) ? state.fields : eligibleKeys);
    if (eligibleKeys.some(k => !chosen.has(k))) count += 1;
  }
  return count;
}

function updateDictAdvOpenBtn() {
  if (!dictAdvOpenBtn) return;
  const applied = dictAdvAppliedByMedia[mediaType];
  const activeCount = applied ? countDictAdvCriteria(applied, mediaType) : 0;
  const hasActive = Boolean(applied && (activeCount > 0 || String(applied.query || '').trim()));
  dictAdvOpenBtn.textContent = activeCount > 0 ? `Ricerca avanzata (${activeCount})` : 'Ricerca avanzata';
  dictAdvOpenBtn.classList.toggle('has-filters', hasActive && activeCount > 0);
  dictAdvOpenBtn.setAttribute('aria-expanded', dictAdvModalOpen ? 'true' : 'false');
}

function getDictGenresForMedia(mtype) {
  const tm = toTmdbMediaType(mtype);
  const loaded = tmdbGenresByMedia[tm];
  if (Array.isArray(loaded) && loaded.length > 0) {
    return loaded.filter(g => String(g && g.id) !== '16');
  }
  return tm === 'movie' ? DICT_STATIC_MOVIE_GENRES : [];
}

function formatDictAdvSummaryText(state, mtype) {
  if (!state) return '';
  const mt = normalizeMediaType(mtype || mediaType);
  const cap = getDictAdvFieldCapability(mt, state.sources !== undefined ? state.sources : state.source);
  const parts = [];
  const qTxt = String(state.query || '').trim();
  if (qTxt) parts.push(`"${qTxt}"`);
  if (cap.tecnicaEnabled) {
    if (state.tecnica === 'live') parts.push('Live-action');
    else if (state.tecnica === 'animation') parts.push('Animazione');
  }
  if (cap.genreEnabled && state.genre) {
    const gList = getDictGenresForMedia(mt);
    const found = gList.find(g => String(g.id) === String(state.genre));
    parts.push(found ? found.name : `Genere ${state.genre}`);
  }
  if (state.yearMin || state.yearMax) {
    if (state.yearMin && state.yearMax) {
      parts.push(state.yearMin === state.yearMax ? state.yearMin : `${state.yearMin}–${state.yearMax}`);
    } else if (state.yearMin) {
      parts.push(`dal ${state.yearMin}`);
    } else {
      parts.push(`fino al ${state.yearMax}`);
    }
  }
  if (cap.durEnabled && (state.durMin || state.durMax)) {
    if (state.durMin && state.durMax) parts.push(`${state.durMin}–${state.durMax} min`);
    else if (state.durMin) parts.push(`≥ ${state.durMin} min`);
    else parts.push(`≤ ${state.durMax} min`);
  }
  if (cap.paeseEnabled && state.paese) parts.push(state.paese);
  if (cap.personEnabled && state.person) parts.push(state.person);
  if (cap.coloreEnabled && state.colore) parts.push(state.colore === 'b/n' ? 'B/N' : 'Colori');
  if (cap.starsEnabled && (state.starsMin || state.starsMax)) {
    if (state.starsMin && state.starsMax) parts.push(`${state.starsMin}–${state.starsMax} ★`);
    else if (state.starsMin) parts.push(`≥ ${state.starsMin} ★`);
    else parts.push(`≤ ${state.starsMax} ★`);
  }
  if (cap.voteEnabled && state.voteMin) parts.push(`TMDB ≥ ${state.voteMin}`);
  if (cap.imdbEnabled && state.imdbMin) parts.push(`IMDb ≥ ${state.imdbMin}`);
  if (qTxt) {
    const defs = DICT_ADV_FIELD_DEFS[mt] || DICT_ADV_FIELD_DEFS.movie;
    const eligible = defs.filter(d => cap.fieldSet.size === 0 || cap.fieldSet.has(d.key));
    const chosen = new Set(Array.isArray(state.fields) ? state.fields : eligible.map(d => d.key));
    if (eligible.some(d => !chosen.has(d.key))) {
      const names = eligible.filter(d => chosen.has(d.key)).map(d => d.label);
      if (names.length > 0) parts.push(`campi: ${names.join(', ')}`);
    }
  }
  return parts.join(' · ');
}

function renderDictAdvModal() {
  if (!dictAdvModal || !dictAdvModalOpen || !dictAdvDraft) return;
  const mt = normalizeMediaType(mediaType);
  const d = dictAdvDraft;
  const draftSources = d.sources !== undefined ? d.sources : (d.source && d.source !== 'all' ? [d.source] : null);
  const cap = getDictAdvFieldCapability(mt, draftSources);
  const mediaLabel = mt === 'anime' ? 'Anime' : (mt === 'tv' ? 'Serie TV' : 'Film');
  const queryPlaceholder = mt === 'anime'
    ? 'Titolo, creatore o parola chiave (facoltativo)...'
    : (mt === 'tv' ? 'Titolo, creatore, attore o parola chiave (facoltativo)...' : 'Titolo, regista, attore o parola chiave (facoltativo)...');

  // Registry-driven sources strip
  const selectableSpecs = getRegisteredSourcesForMedia(mt, { dropdownOnly: true });
  let sourcesBarHtml = '';
  if (selectableSpecs.length > 1) {
    const isAll = draftSources === null;
    const selSet = new Set(isAll ? [] : draftSources);
    const allChip = `<button type="button" class="dict-adv-source-chip${isAll ? ' active' : ''}" onclick="setDictAdvDraftSource('all')">Tutte le fonti</button>`;
    const specChips = selectableSpecs.map(spec => {
      const av = getSourceAvailability(spec);
      const isSelected = !isAll && selSet.has(spec.id);
      const disAttr = av.available ? '' : ' disabled';
      const titleAttr = av.reason ? ` title="${escHtml(av.reason)}"` : '';
      return `<button type="button" class="dict-adv-source-chip${isSelected ? ' active' : ''}"${disAttr}${titleAttr} onclick="toggleDictAdvDraftSource('${escHtml(spec.id)}')"><span class="search-src-dot cat-${escHtml(spec.category)}" aria-hidden="true"></span>${escHtml(spec.label)}</button>`;
    }).join('');
    sourcesBarHtml = `
      <div class="dict-adv-sources-bar">
        <span class="dict-adv-sources-label">Fonti</span>
        <div class="dict-adv-sources-pills" role="group" aria-label="Fonti di ricerca">${allChip}${specChips}</div>
      </div>
    `;
  } else if (selectableSpecs.length === 1) {
    const only = selectableSpecs[0];
    sourcesBarHtml = `
      <div class="dict-adv-sources-bar">
        <span class="dict-adv-sources-label">Fonte attiva</span>
        <span class="dict-adv-source-readonly"><span class="search-src-dot cat-${escHtml(only.category)}" aria-hidden="true"></span>${escHtml(only.label)}</span>
      </div>
    `;
  }

  // Band 1: Query + CAMPI DI RICERCA (driven by supports_fields)
  const hasQuery = Boolean(String(d.query || '').trim());
  const fieldDefs = DICT_ADV_FIELD_DEFS[mt] || DICT_ADV_FIELD_DEFS.movie;
  const chosenFields = new Set(Array.isArray(d.fields) ? d.fields : getDictAdvDefaultFields(mt));
  const fieldChipsHtml = fieldDefs.map(fd => {
    const unavailable = cap.fieldSet.size > 0 && !cap.fieldSet.has(fd.key);
    const disabled = !hasQuery || unavailable;
    const checked = !unavailable && chosenFields.has(fd.key);
    const titleAttr = unavailable ? ' title="Non supportato dalle fonti selezionate"' : '';
    return `<button type="button" class="adv-field-chip${checked ? ' is-checked' : ''}"${disabled ? ' disabled' : ''}${titleAttr} onclick="toggleDictAdvDraftField('${fd.key}')"><span class="adv-chip-check" aria-hidden="true">✓</span>${escHtml(fd.label)}</button>`;
  }).join('');

  // Genres select options
  const genres = getDictGenresForMedia(mt);
  const genreOptsHtml = '<option value="">Tutti i generi</option>' +
    genres.map(g => `<option value="${escHtml(String(g.id))}"${String(d.genre) === String(g.id) ? ' selected' : ''}>${escHtml(g.name)}</option>`).join('');

  // Stars / Votes options
  const starOpts = (sel) => {
    const vals = ['0.5', '1', '1.5', '2', '2.5', '3', '3.5', '4'];
    return '<option value="">Qualsiasi</option>' +
      vals.map(v => `<option value="${v}"${String(sel) === v ? ' selected' : ''}>${Number(v).toFixed(1)} ★</option>`).join('');
  };
  const voteOpts = (sel, prefix) => {
    const vals = ['5', '6', '6.5', '7', '7.5', '8', '8.5'];
    return '<option value="">Qualsiasi</option>' +
      vals.map(v => `<option value="${v}"${String(sel) === v ? ' selected' : ''}>${prefix ? `${prefix} ${Number(v).toFixed(1)}` : `${Number(v).toFixed(1)}+`}</option>`).join('');
  };

  const tmdbReason = !cap.hasTmdb ? 'Richiede chiave TMDB' : (isOffline ? OFFLINE_TOOLTIP : 'Non supportato dalle fonti selezionate');
  const localReason = 'Disponibile solo con una fonte editoriale locale attiva';
  const personLabel = mt === 'anime' ? 'CREATORE' : (mt === 'tv' ? 'CREATORE / ATTORE' : 'REGISTA / ATTORE');
  const personPlaceholder = mt === 'anime' ? 'es. Miyazaki, Anno...' : (mt === 'tv' ? 'es. Vince Gilligan, Cranston...' : 'es. Scorsese, De Niro...');

  const durDotsHtml = buildCapabilityDotsHtml(mt, 'duration');
  const yearDotsHtml = buildCapabilityDotsHtml(mt, 'year');
  const genreDotsHtml = buildCapabilityDotsHtml(mt, 'genre');
  const paeseDotsHtml = buildCapabilityDotsHtml(mt, 'country');
  const personDotsHtml = buildCapabilityDotsHtml(mt, 'person');
  const techDotsHtml = buildCapabilityDotsHtml(mt, 'technique');
  const starsDotsHtml = buildCapabilityDotsHtml(mt, 'stars');
  const colorDotsHtml = buildCapabilityDotsHtml(mt, 'color');
  const voteDotsHtml = buildCapabilityDotsHtml(mt, 'tmdb_rating');
  const imdbDotsHtml = buildCapabilityDotsHtml(mt, 'imdb_rating', true);

  // Band 2: Common criteria
  const durHtml = !cap.isTv ? `
    <div class="adv-field${cap.durEnabled ? '' : ' disabled-filter'}"${cap.durEnabled ? '' : ' title="Non supportato dalle fonti selezionate"'}>
      <label for="dictAdvDurMin"><span>DURATA MIN</span>${durDotsHtml}</label>
      <input id="dictAdvDurMin" type="number" min="1" max="999" placeholder="es. 60" value="${escHtml(d.durMin)}"${cap.durEnabled ? '' : ' disabled'} oninput="setDictAdvDraftValue('durMin', this.value)" />
    </div>
    <div class="adv-field${cap.durEnabled ? '' : ' disabled-filter'}"${cap.durEnabled ? '' : ' title="Non supportato dalle fonti selezionate"'}>
      <label for="dictAdvDurMax"><span>DURATA MAX</span>${durDotsHtml}</label>
      <input id="dictAdvDurMax" type="number" min="1" max="999" placeholder="es. 150" value="${escHtml(d.durMax)}"${cap.durEnabled ? '' : ' disabled'} oninput="setDictAdvDraftValue('durMax', this.value)" />
    </div>
  ` : '';

  const tecnicaBandHtml = !cap.isTv ? `
    <div class="adv-tecnica-band${cap.tecnicaEnabled ? '' : ' disabled-filter'}" title="${escHtml(cap.tecnicaEnabled ? 'Filtra per tecnica (TMDB). In «Tutte le fonti» i titoli presenti solo su Mereghetti 2011 vengono esclusi.' : tmdbReason)}">
      <div class="adv-tecnica-label">
        <span>TECNICA</span>${techDotsHtml}
      </div>
      <div class="adv-tecnica-controls">
        <div class="adv-tecnica-segmented" role="group" aria-label="Tecnica film">
          <button type="button" class="adv-tecnica-btn${!d.tecnica ? ' active' : ''}"${cap.tecnicaEnabled ? '' : ' disabled'} onclick="setDictAdvDraftTecnica('')">Tutte</button>
          <button type="button" class="adv-tecnica-btn${d.tecnica === 'live' ? ' active' : ''}"${cap.tecnicaEnabled ? '' : ' disabled'} onclick="setDictAdvDraftTecnica('live')">Live-action</button>
          <button type="button" class="adv-tecnica-btn${d.tecnica === 'animation' ? ' active' : ''}"${cap.tecnicaEnabled ? '' : ' disabled'} onclick="setDictAdvDraftTecnica('animation')">Animazione</button>
        </div>
        <span class="adv-tecnica-note">Esclude titoli solo Mereghetti 2011 privi di metadati TMDB</span>
      </div>
    </div>
  ` : '';

  // Band 3: Source-specific criteria
  const movieSpecificHtml = !cap.isTv ? `
    <div class="adv-field${cap.starsEnabled ? '' : ' disabled-filter'}"${cap.starsEnabled ? '' : ` title="${escHtml(localReason)}"`}>
      <label for="dictAdvStarsMin"><span>STELLE MIN</span>${starsDotsHtml}</label>
      <select id="dictAdvStarsMin"${cap.starsEnabled ? '' : ' disabled'} onchange="setDictAdvDraftValue('starsMin', this.value)">${starOpts(d.starsMin)}</select>
    </div>
    <div class="adv-field${cap.starsEnabled ? '' : ' disabled-filter'}"${cap.starsEnabled ? '' : ` title="${escHtml(localReason)}"`}>
      <label for="dictAdvStarsMax"><span>STELLE MAX</span>${starsDotsHtml}</label>
      <select id="dictAdvStarsMax"${cap.starsEnabled ? '' : ' disabled'} onchange="setDictAdvDraftValue('starsMax', this.value)">${starOpts(d.starsMax)}</select>
    </div>
    <div class="adv-field${cap.coloreEnabled ? '' : ' disabled-filter'}"${cap.coloreEnabled ? '' : ` title="${escHtml(localReason)}"`}>
      <label for="dictAdvColore"><span>COLORE</span>${colorDotsHtml}</label>
      <select id="dictAdvColore"${cap.coloreEnabled ? '' : ' disabled'} onchange="setDictAdvDraftValue('colore', this.value)">
        <option value=""${!d.colore ? ' selected' : ''}>Tutti</option>
        <option value="col"${d.colore === 'col' ? ' selected' : ''}>Colori (col)</option>
        <option value="b/n"${d.colore === 'b/n' ? ' selected' : ''}>Bianco e nero (b/n)</option>
      </select>
    </div>
  ` : '';

  // Registry-driven empty-query skip note (from supports_discover === false)
  let nonDiscoverNoteHtml = '';
  if (!hasQuery && cap.nonDiscoverSpecs.length > 0) {
    const names = cap.nonDiscoverSpecs.map(s => s.short_label || s.label).join(' / ');
    const allNeedQuery = cap.activeSpecs.length > 0 && cap.activeSpecs.every(s => s.supports_discover === false);
    const noteText = allNeedQuery
      ? `Attenzione: le fonti selezionate (${names}) richiedono un testo di ricerca per restituire risultati.`
      : `Nota: senza testo di ricerca, ${names} non ${cap.nonDiscoverSpecs.length === 1 ? 'viene interrogata' : 'vengono interrogate'} automaticamente.`;
    nonDiscoverNoteHtml = `<p class="dict-adv-omdb-note">${escHtml(noteText)}</p>`;
  }

  const canSubmit = hasQuery || countDictAdvCriteria(d, mt) > 0;
  const presentCats = Array.from(new Set(
    selectableSpecs.map(s => s.category).concat(cap.hasImdb ? ['ratings_meta'] : [])
  ));
  const legendItemsHtml = presentCats.map(catId => {
    const meta = searchSourceRegistry.categories[catId] || SOURCE_CATEGORY_FALLBACK[catId];
    if (!meta) return '';
    return `<span class="adv-dot-legend-item"><span class="search-src-dot cat-${escHtml(catId)}" aria-hidden="true"></span>${escHtml(meta.label)}</span>`;
  }).filter(Boolean).join('');
  const legendHtml = legendItemsHtml
    ? `<div class="adv-dot-legend" aria-label="Legenda categorie fonti">${legendItemsHtml}</div>`
    : '';

  dictAdvModal.innerHTML = `
    <div class="dict-adv-card" onclick="event.stopPropagation()">
      <div class="dict-adv-header">
        <h3 id="dictAdvTitle" class="dict-adv-title">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><line x1="4" y1="6" x2="20" y2="6"></line><line x1="4" y1="12" x2="20" y2="12"></line><line x1="4" y1="18" x2="20" y2="18"></line><circle cx="9" cy="6" r="2" fill="var(--surface-soft)"></circle><circle cx="15" cy="12" r="2" fill="var(--surface-soft)"></circle><circle cx="10" cy="18" r="2" fill="var(--surface-soft)"></circle></svg>
          <span>Ricerca avanzata — ${escHtml(mediaLabel)}</span>
        </h3>
        <button type="button" class="dict-adv-close" aria-label="Chiudi" onclick="closeDictAdvModal()">×</button>
      </div>
      ${sourcesBarHtml}
      <div class="dict-adv-body">
        <div class="dict-adv-section">
          <div class="dict-adv-section-head">
            <label for="dictAdvQuery" class="dict-adv-section-title">Testo di ricerca (facoltativo)</label>
          </div>
          <input id="dictAdvQuery" type="text" class="dict-adv-query-input" placeholder="${escHtml(queryPlaceholder)}" value="${escHtml(d.query)}" oninput="onDictAdvQueryInput(this.value)" onkeydown="if(event.key==='Enter'){event.preventDefault();submitDictAdvSearch();}" autocomplete="off" />
          <div class="dict-adv-fields-wrap${hasQuery ? '' : ' is-dimmed'}">
            <div class="dict-adv-fields-head">
              <span class="adv-checks-title">CAMPI DI RICERCA</span>
              ${hasQuery ? '' : '<span class="dict-adv-fields-note">Inserisci un testo per restringere i campi di ricerca</span>'}
            </div>
            <div class="adv-field-chips">${fieldChipsHtml}</div>
          </div>
        </div>

        <div class="dict-adv-section">
          <div class="dict-adv-section-head">
            <span class="dict-adv-section-title">Criteri comuni</span>
          </div>
          <div class="dict-adv-grid${cap.isTv ? ' cols-3' : ''}">
            <div class="adv-field">
              <label for="dictAdvYearMin"><span>ANNO DA</span>${yearDotsHtml}</label>
              <input id="dictAdvYearMin" type="number" min="1895" max="2027" placeholder="es. 1980" value="${escHtml(d.yearMin)}" oninput="setDictAdvDraftValue('yearMin', this.value)" />
            </div>
            <div class="adv-field">
              <label for="dictAdvYearMax"><span>ANNO A</span>${yearDotsHtml}</label>
              <input id="dictAdvYearMax" type="number" min="1895" max="2027" placeholder="es. 2025" value="${escHtml(d.yearMax)}" oninput="setDictAdvDraftValue('yearMax', this.value)" />
            </div>
            ${durHtml}
            <div class="adv-field${cap.genreEnabled ? '' : ' disabled-filter'}"${cap.genreEnabled ? '' : ` title="${escHtml(tmdbReason)}"`}>
              <label for="dictAdvGenre"><span>GENERE</span>${genreDotsHtml}</label>
              <select id="dictAdvGenre"${cap.genreEnabled ? '' : ' disabled'} onchange="setDictAdvDraftValue('genre', this.value)">${genreOptsHtml}</select>
            </div>
            <div class="adv-field${cap.paeseEnabled ? '' : ' disabled-filter'}"${cap.paeseEnabled ? '' : ` title="${escHtml(tmdbReason)}"`}>
              <label for="dictAdvPaese"><span>PAESE</span>${paeseDotsHtml}</label>
              <input id="dictAdvPaese" type="text" list="tmdbCountryList" placeholder="es. Italia, USA, IT..." value="${escHtml(d.paese)}"${cap.paeseEnabled ? '' : ' disabled'} oninput="setDictAdvDraftValue('paese', this.value)" />
            </div>
            <div class="adv-field${cap.personEnabled ? '' : ' disabled-filter'}"${cap.personEnabled ? '' : ` title="${escHtml(tmdbReason)}"`}>
              <label for="dictAdvPerson"><span>${escHtml(personLabel)}</span>${personDotsHtml}</label>
              <input id="dictAdvPerson" type="text" placeholder="${escHtml(personPlaceholder)}" value="${escHtml(d.person)}"${cap.personEnabled ? '' : ' disabled'} oninput="setDictAdvDraftValue('person', this.value)" />
            </div>
          </div>
          ${tecnicaBandHtml}
        </div>

        <div class="dict-adv-section">
          <div class="dict-adv-section-head">
            <span class="dict-adv-section-title">Criteri specifici per fonte</span>
            ${legendHtml}
          </div>
          <div class="dict-adv-grid${cap.isTv ? ' cols-2' : ' cols-3'}">
            ${movieSpecificHtml}
            <div class="adv-field${cap.voteEnabled ? '' : ' disabled-filter'}"${cap.voteEnabled ? '' : ` title="${escHtml(tmdbReason)}"`}>
              <label for="dictAdvVoteMin"><span>VOTO TMDB MIN</span>${voteDotsHtml}</label>
              <select id="dictAdvVoteMin"${cap.voteEnabled ? '' : ' disabled'} onchange="setDictAdvDraftValue('voteMin', this.value)">${voteOpts(d.voteMin, '')}</select>
            </div>
            <div class="adv-field${cap.imdbEnabled ? '' : ' disabled-filter'}"${cap.imdbEnabled ? '' : ' title="Richiede IMDb Datasets locale o chiave OMDb"'}>
              <label for="dictAdvImdbMin"><span>VOTO IMDB MIN</span>${imdbDotsHtml}</label>
              <select id="dictAdvImdbMin"${cap.imdbEnabled ? '' : ' disabled'} onchange="setDictAdvDraftValue('imdbMin', this.value)">${voteOpts(d.imdbMin, '≥')}</select>
            </div>
          </div>
          ${nonDiscoverNoteHtml}
        </div>
      </div>
      <div class="dict-adv-footer">
        <button type="button" class="adv-reset-pill" onclick="resetDictAdvDraft()">↻ Azzera campi</button>
        <button type="button" id="dictAdvSubmitBtn" class="dict-adv-submit-pill"${canSubmit ? '' : ' disabled'} onclick="submitDictAdvSearch()">Avvia ricerca</button>
      </div>
    </div>
  `;
}

window.openDictAdvModal = function() {
  if (!dictAdvModal || appMode === 'discover') return;
  const mt = normalizeMediaType(mediaType);
  dictAdvDraft = cloneDictAdvState(dictAdvSavedByMedia[mt], mt);
  const curSel = getEffectiveSelectedSourceIds(mt);
  dictAdvDraft.sources = curSel ? [...curSel] : null;
  dictAdvDraft.source = curSel && curSel.length === 1 ? curSel[0] : 'all';
  const outerQuery = input ? input.value.trim() : '';
  if (outerQuery) {
    dictAdvDraft.query = outerQuery;
  } else if (!dictAdvAppliedByMedia[mt]) {
    dictAdvDraft.query = '';
  }
  dictAdvModalOpen = true;
  dictAdvModal.classList.add('open');
  if ((appSettings.tmdb_api_key || '').trim() && !isOffline) {
    ensureTmdbGenresLoaded(mt);
  }
  renderDictAdvModal();
  updateDictAdvOpenBtn();
  const qEl = document.getElementById('dictAdvQuery');
  if (qEl) setTimeout(() => qEl.focus(), 15);
};

window.closeDictAdvModal = function() {
  if (!dictAdvModalOpen) return;
  dictAdvModalOpen = false;
  dictAdvDraft = null;
  if (dictAdvModal) {
    dictAdvModal.classList.remove('open');
    dictAdvModal.innerHTML = '';
  }
  updateDictAdvOpenBtn();
};

if (dictAdvModal) {
  dictAdvModal.addEventListener('mousedown', (e) => {
    dictAdvBackdropMouseDown = (e.target === dictAdvModal);
  });
  dictAdvModal.addEventListener('click', (e) => {
    if (Date.now() < ignoreBackdropClickUntil) return;
    if (e.target === dictAdvModal && dictAdvBackdropMouseDown) closeDictAdvModal();
    dictAdvBackdropMouseDown = false;
  });
}

window.onDictAdvQueryInput = function(val) {
  if (!dictAdvDraft) return;
  const hadQuery = Boolean(String(dictAdvDraft.query || '').trim());
  dictAdvDraft.query = val;
  const hasQuery = Boolean(String(val || '').trim());
  if (hadQuery !== hasQuery) {
    renderDictAdvModal();
    const qEl = document.getElementById('dictAdvQuery');
    if (qEl) {
      qEl.focus();
      const len = qEl.value.length;
      try { qEl.setSelectionRange(len, len); } catch { /* ignore */ }
    }
    return;
  }
  const btn = document.getElementById('dictAdvSubmitBtn');
  if (btn) btn.disabled = !(hasQuery || countDictAdvCriteria(dictAdvDraft, mediaType) > 0);
};

window.setDictAdvDraftValue = function(key, val) {
  if (!dictAdvDraft) return;
  dictAdvDraft[key] = String(val || '');
  const btn = document.getElementById('dictAdvSubmitBtn');
  if (btn) {
    const hasQuery = Boolean(String(dictAdvDraft.query || '').trim());
    btn.disabled = !(hasQuery || countDictAdvCriteria(dictAdvDraft, mediaType) > 0);
  }
};

window.setDictAdvDraftSource = function(src) {
  if (!dictAdvDraft) return;
  if (!src || src === 'all') {
    dictAdvDraft.sources = null;
    dictAdvDraft.source = 'all';
  } else {
    dictAdvDraft.sources = [src];
    dictAdvDraft.source = src;
  }
  renderDictAdvModal();
};

window.toggleDictAdvDraftSource = function(srcId) {
  if (!dictAdvDraft) return;
  const mt = normalizeMediaType(mediaType);
  const selectable = getRegisteredSourcesForMedia(mt, { dropdownOnly: true });
  const availIds = selectable.filter(s => getSourceAvailability(s).available).map(s => s.id);
  if (!availIds.includes(srcId)) return;
  const cur = dictAdvDraft.sources;
  if (cur === null) {
    dictAdvDraft.sources = [srcId];
  } else {
    const next = new Set(cur);
    if (next.has(srcId)) {
      if (next.size <= 1) {
        dictAdvDraft.sources = null;
      } else {
        next.delete(srcId);
        dictAdvDraft.sources = Array.from(next);
      }
    } else {
      next.add(srcId);
      dictAdvDraft.sources = (next.size >= availIds.length && availIds.length === selectable.length)
        ? null
        : Array.from(next);
    }
  }
  dictAdvDraft.source = (dictAdvDraft.sources && dictAdvDraft.sources.length === 1) ? dictAdvDraft.sources[0] : 'all';
  renderDictAdvModal();
};

window.setDictAdvDraftTecnica = function(val) {
  if (!dictAdvDraft) return;
  dictAdvDraft.tecnica = (val === 'live' || val === 'animation') ? val : '';
  renderDictAdvModal();
};

window.toggleDictAdvDraftField = function(fieldKey) {
  if (!dictAdvDraft) return;
  const mt = normalizeMediaType(mediaType);
  const current = new Set(Array.isArray(dictAdvDraft.fields) ? dictAdvDraft.fields : getDictAdvDefaultFields(mt));
  if (current.has(fieldKey)) {
    if (current.size <= 1) return; // keep at least one field active
    current.delete(fieldKey);
  } else {
    current.add(fieldKey);
  }
  dictAdvDraft.fields = Array.from(current);
  renderDictAdvModal();
};

window.resetDictAdvDraft = function() {
  if (!dictAdvDraft) return;
  const mt = normalizeMediaType(mediaType);
  const curSrc = dictAdvDraft.source;
  const curSources = dictAdvDraft.sources ? [...dictAdvDraft.sources] : null;
  dictAdvDraft = createEmptyDictAdvState(mt);
  dictAdvDraft.source = curSrc;
  dictAdvDraft.sources = curSources;
  renderDictAdvModal();
};

window.submitDictAdvSearch = function() {
  if (!dictAdvDraft) return;
  const mt = normalizeMediaType(mediaType);
  const hasQuery = Boolean(String(dictAdvDraft.query || '').trim());
  const critCount = countDictAdvCriteria(dictAdvDraft, mt);
  if (!hasQuery && critCount === 0) return;

  const finalized = cloneDictAdvState(dictAdvDraft, mt);
  finalized.query = String(finalized.query || '').trim();
  dictAdvSavedByMedia[mt] = cloneDictAdvState(finalized, mt);
  dictAdvAppliedByMedia[mt] = cloneDictAdvState(finalized, mt);

  selectedSourcesByMedia[mt] = finalized.sources ? [...finalized.sources] : null;
  syncLegacySearchSourceVar(mt);
  searchTabState.searchSource = searchSource;
  if (input) input.value = finalized.query;

  closeDictAdvModal();
  syncSourceButtonsAndFilters();
  updateDictAdvOpenBtn();
  runSearch(false, { fromAdvanced: true });
};

window.clearActiveDictAdvSearch = function() {
  const mt = normalizeMediaType(mediaType);
  dictAdvAppliedByMedia[mt] = null;
  dictAdvSavedByMedia[mt] = createEmptyDictAdvState(mt);
  updateDictAdvOpenBtn();
  if (input && input.value.trim()) {
    runSearch(false);
  } else if (resultsSearchEl) {
    resultsSearchEl.innerHTML = '';
    heroEl.classList.remove('compact');
  }
};

window.quickSearch = function(mode, value) {
  closeModal();
  const mt = normalizeMediaType(mediaType);
  const next = createEmptyDictAdvState(mt);
  next.source = mt === 'movie' ? (searchSource === 'novita' ? 'all' : searchSource) : 'all';
  if (mode === 'person') {
    next.query = value;
    next.fields = mt === 'anime' ? ['regista'] : ['regista', 'cast'];
  } else if (mode === 'year') {
    next.query = '';
    next.yearMin = String(value);
    next.yearMax = String(value);
  } else if (mode === 'country') {
    next.query = '';
    next.paese = String(value);
  } else if (mode === 'color') {
    next.query = '';
    next.colore = String(value).toLowerCase().startsWith('b') ? 'b/n' : 'col';
  }
  if (input) input.value = next.query;
  dictAdvSavedByMedia[mt] = cloneDictAdvState(next, mt);
  dictAdvAppliedByMedia[mt] = cloneDictAdvState(next, mt);
  updateDictAdvOpenBtn();
  runSearch(false, { fromAdvanced: true });
};

function exitNovitaToClassicSearch() {
  if (searchSource !== 'novita' && appMode !== 'discover') return;
  appMode = 'search';
  searchSource = 'all';
  syncSourceButtonsAndFilters();
  updateDictAdvOpenBtn();
  if (input.value.trim()) {
    runSearch(false);
  } else if (resultsEl) {
    resultsEl.innerHTML = '';
  }
}

input.addEventListener('focus', () => {
  if (searchSource === 'novita') {
    exitNovitaToClassicSearch();
  }
});

input.addEventListener('input', () => {
  if (searchSource === 'novita') {
    exitNovitaToClassicSearch();
  }
  if (!input.value.trim()) lastQuery = '';
  updateDictAdvOpenBtn();
});

updateDictAdvOpenBtn();

let lastSearchEndpoint = '/api/search?';
let lastSearchParamsStr = '';
let lastSearchGroups = [];
let lastSearchSource = 'local';

const tmdbTvDetailsCache = new Map();
const tmdbTvDetailsInflight = new Map();
const tmdbTvHydrateQueue = [];
let tmdbTvHydrateActive = 0;
const TMDB_TV_HYDRATE_MAX_CONCURRENCY = 5;

function formatSeasonsCountLabel(count) {
  const n = Number(count);
  if (!Number.isFinite(n) || n <= 0) return '';
  const intN = Math.floor(n);
  if (intN <= 0) return '';
  return intN === 1 ? '1 stagione' : `${intN} stagioni`;
}

function getNumericTvId(f) {
  if (!f) return '';
  const isTv = isTvLikeMediaType(f.media_type) || (typeof mediaType === 'string' && isTvLikeMediaType(mediaType));
  if (!isTv) return '';
  if (f.tmdb_id && /^\d+$/.test(String(f.tmdb_id))) return String(f.tmdb_id);
  if (f.id && /^\d+$/.test(String(f.id))) return String(f.id);
  if (typeof f.tmdb_url === 'string') {
    const m = f.tmdb_url.match(/\/tv\/(\d+)/);
    if (m) return m[1];
  }
  return '';
}

function updateTvSeasonsBadges(tvId, stagioni) {
  const lbl = formatSeasonsCountLabel(stagioni);
  if (!lbl) return;
  document.querySelectorAll(`.tv-seasons-pill[data-tv-id="${tvId}"]`).forEach(el => {
    el.textContent = lbl;
  });
}

function pumpTvHydrateQueue() {
  while (tmdbTvHydrateActive < TMDB_TV_HYDRATE_MAX_CONCURRENCY && tmdbTvHydrateQueue.length > 0) {
    const tvId = tmdbTvHydrateQueue.shift();
    if (!tvId || tmdbTvDetailsCache.has(tvId) || tmdbTvDetailsInflight.has(tvId)) continue;
    tmdbTvHydrateActive++;
    const p = fetch(`${API_ENDPOINTS.tmdbTv}?id=${encodeURIComponent(tvId)}`)
      .then(r => (r.ok ? r.json() : null))
      .then(d => {
        if (!d || !d.ok || !d.film) return null;
        tmdbTvDetailsCache.set(tvId, d.film);
        if (d.film.stagioni) updateTvSeasonsBadges(tvId, d.film.stagioni);
        return d.film;
      })
      .catch(() => null)
      .finally(() => {
        tmdbTvDetailsInflight.delete(tvId);
        tmdbTvHydrateActive = Math.max(0, tmdbTvHydrateActive - 1);
        pumpTvHydrateQueue();
      });
    tmdbTvDetailsInflight.set(tvId, p);
  }
}

function scheduleTvSeasonsHydration(tvId) {
  if (!tvId) return;
  if (tmdbTvDetailsCache.has(tvId)) {
    const cached = tmdbTvDetailsCache.get(tvId);
    if (cached && cached.stagioni) {
      setTimeout(() => updateTvSeasonsBadges(tvId, cached.stagioni), 0);
    }
    return;
  }
  if (tmdbTvDetailsInflight.has(tvId) || tmdbTvHydrateQueue.includes(tvId)) return;
  tmdbTvHydrateQueue.push(tvId);
  pumpTvHydrateQueue();
}

function renderCardSeasonsBadgeHtml(f, options = {}) {
  const tvId = getNumericTvId(f);
  if (!tvId) return '';
  let count = f.stagioni;
  if ((!count || Number(count) <= 0) && tmdbTvDetailsCache.has(tvId)) {
    const cached = tmdbTvDetailsCache.get(tvId);
    if (cached && cached.stagioni) count = cached.stagioni;
  }
  const lbl = formatSeasonsCountLabel(count);
  if (lbl) {
    return `<span class="tv-seasons-pill" data-tv-id="${escHtml(tvId)}">${escHtml(lbl)}</span>`;
  }
  if (!options.skipAutoHydrate) {
    scheduleTvSeasonsHydration(tvId);
  }
  return `<span class="tv-seasons-pill" data-tv-id="${escHtml(tvId)}"></span>`;
}

function renderTvSeasonsBoxHtml(f) {
  if (!f || !isTvLikeMediaType(f.media_type)) return '';
  const tvId = getNumericTvId(f);
  let seasons = Array.isArray(f.seasons) ? f.seasons : [];
  if (!seasons.length && tvId && tmdbTvDetailsCache.has(tvId)) {
    const cached = tmdbTvDetailsCache.get(tvId);
    if (cached && Array.isArray(cached.seasons)) seasons = cached.seasons;
  }
  if (!seasons.length) return '';
  const todayIso = new Date().toISOString().slice(0, 10);
  const cleaned = seasons
    .filter(s => {
      if (!s) return false;
      const num = Number(s.season_number);
      const eps = Number(s.episode_count);
      if (!Number.isFinite(num) || num <= 0) return false;
      if (!Number.isFinite(eps) || eps <= 0) return false;
      const ad = String(s.air_date || '').trim();
      if (ad && ad > todayIso) return false;
      return true;
    })
    .sort((a, b) => Number(a.season_number) - Number(b.season_number));
  if (!cleaned.length) return '';
  const rowsHtml = cleaned.map(s => {
    const num = Math.floor(Number(s.season_number));
    const eps = Math.floor(Number(s.episode_count));
    const ad = String(s.air_date || '').trim();
    const yr = s.year || (ad.length >= 4 && /^\d{4}/.test(ad) ? ad.slice(0, 4) : '');
    const yearLabel = yr ? `anno ${yr}` : 'anno n.d.';
    return `<li>Stagione ${num}, episodi ${eps}, ${yearLabel}</li>`;
  }).join('');
  return `
    <div class="tv-seasons-box">
      <div class="tv-seasons-box-title">Stagioni</div>
      <ul class="tv-seasons-list">${rowsHtml}</ul>
    </div>
  `;
}

function renderGroupCardsHtml(g, itemCounterObj) {
  let cardsHtml = '';
  for (const f of (g.items || [])) {
    const key = 'item_' + (itemCounterObj.count++);
    currentItemsMap[key] = f;
    const metaParts = [];
    if (f.titolo_orig) metaParts.push(escHtml(f.titolo_orig));
    if (f.paese) metaParts.push(escHtml(f.paese));
    if (f.anno) metaParts.push(escHtml(String(f.anno)));
    if (f.colore) metaParts.push(escHtml(f.colore));
    if (f.durata_min) metaParts.push(escHtml(f.durata_min + "'"));

    const imdbBadge = formatImdbBadgeHtml(f, false);
    cardsHtml += `<article class="card" onclick="openCardFromList('${key}')">`;
    cardsHtml += `<div class="card-top"><h2 class="film-title">${escHtml(f.titolo_it || '(Senza titolo)')}</h2><div class="stars" style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">${formatFilmRating(f)}${imdbBadge}${renderStreamingActionButtonsHtml(key, true)}</div></div>`;
    if (metaParts.length) cardsHtml += `<div class="meta">${metaParts.join(' &middot; ')}${renderCardSeasonsBadgeHtml(f)}</div>`;
    else {
      const sb = renderCardSeasonsBadgeHtml(f);
      if (sb) cardsHtml += `<div class="meta">${sb}</div>`;
    }
    if (f.regista) cardsHtml += `<div class="meta"><strong>Regia:</strong> ${escHtml(f.regista)}</div>`;
    cardsHtml += `<div id="cardStream_${key}" onclick="event.stopPropagation()"></div>`;
    cardsHtml += `</article>`;
  }
  return cardsHtml;
}

function buildSectionInnerHtml(g, itemCounterObj) {
  const isTruncated = Boolean(g.truncated) || Boolean(g.total_count && g.total_count > g.items.length);
  let inner = '';
  if (isTruncated) {
    const totalLabel = (g.total_count && g.total_count > g.items.length)
      ? `${g.total_count}`
      : `${g.items.length}+`;
    const limitText = `Visualizzati i primi ${g.items.length} di ${totalLabel} risultati. I risultati completi si possono scaricare dai pulsanti di esportazione qui sopra.`;
    inner += `<div class="section-limit-note"><span>${escHtml(limitText)}</span><button type="button" class="btn-std section-show-all-btn" onclick="showAllCategoryResults(this, '${escHtml(g.field)}')">Mostra tutti</button></div>`;
  }
  inner += renderGroupCardsHtml(g, itemCounterObj);
  inner += `<div class="section-footer"><button type="button" class="btn-link section-close-bottom" onclick="closeResultSection(this)">Chiudi ${escHtml(g.label)} ▴</button></div>`;
  return inner;
}

window.showAllCategoryResults = async function(btnEl, fieldName) {
  const section = btnEl && btnEl.closest('.section');
  if (!section) return;
  btnEl.disabled = true;
  const noteRow = btnEl.closest('.section-limit-note');
  let inlineSlot = null;
  if (noteRow) {
    inlineSlot = document.createElement('span');
    inlineSlot.className = 'milk-loader-inline-slot';
    noteRow.appendChild(inlineSlot);
    createMilkLoader(inlineSlot, { size: 'sm', layout: 'inline', label: 'Caricamento risultati', percent: null });
  }
  try {
    const p = new URLSearchParams(lastSearchParamsStr);
    p.set('show_all', '1');
    if (lastSearchSource === 'local' && fieldName && fieldName !== 'all') {
      p.set('field', fieldName);
    }
    const resp = await fetch(lastSearchEndpoint + p.toString());
    const data = await resp.json();
    const matched = (data.groups || []).find(g => g.field === fieldName) || (data.groups || [])[0];
    if (!matched) {
      if (inlineSlot && inlineSlot.parentNode) inlineSlot.remove();
      btnEl.disabled = false;
      return;
    }
    const gIdx = lastSearchGroups.findIndex(g => g.field === fieldName);
    if (gIdx >= 0) lastSearchGroups[gIdx] = matched;

    const badgeEl = section.querySelector('.section-header .badge');
    if (badgeEl) {
      badgeEl.textContent = matched.truncated ? `${matched.items.length}+` : String(matched.items.length);
    }
    const bodyEl = section.querySelector('.section-body');
    if (bodyEl) {
      const counterObj = { count: Object.keys(currentItemsMap).length };
      bodyEl.innerHTML = buildSectionInnerHtml(matched, counterObj);
      observePendingStreamingBadges(bodyEl);
    }
  } catch (err) {
    if (inlineSlot && inlineSlot.parentNode) inlineSlot.remove();
    btnEl.disabled = false;
  }
};

function getExportLoaderLabel(fmt) {
  const key = String(fmt || '').toLowerCase();
  if (key === 'xlsx') return 'Esportazione Excel';
  if (key === 'pdf') return 'Esportazione PDF';
  if (key === 'docx') return 'Esportazione Word';
  return 'Esportazione file';
}

async function performExportRequest(payload, statusElId) {
  const st = statusElId ? document.getElementById(statusElId) : null;
  if (st) {
    createMilkLoader(st, {
      size: 'sm',
      layout: 'inline',
      label: getExportLoaderLabel(payload && payload.format),
      percent: null,
    });
  }
  try {
    const resp = await fetch('/api/export', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const ct = (resp.headers.get('Content-Type') || '').toLowerCase();
    if (ct.includes('application/json')) {
      const data = await resp.json();
      if (!resp.ok || (!data.ok && !data.cancelled)) {
        if (st) st.textContent = data.error || 'Errore esportazione';
        return;
      }
      if (data.cancelled) {
        if (st) st.textContent = '';
        return;
      }
      if (st) st.textContent = 'File salvato!';
      return;
    }
    if (!resp.ok) {
      if (st) st.textContent = 'Errore esportazione';
      return;
    }
    const blob = await resp.blob();
    const disp = resp.headers.get('Content-Disposition') || '';
    const m = disp.match(/filename="([^"]+)"/);
    const filename = m ? m[1] : `esportazione.${payload.format}`;
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
    if (st) st.textContent = 'Download avviato!';
  } catch (err) {
    if (st) st.textContent = 'Errore: ' + err.message;
  }
}

window.exportResults = async function(fmt) {
  if (!lastSearchGroups || lastSearchGroups.length === 0) return;
  const filters = {};
  new URLSearchParams(lastSearchParamsStr).forEach((v, k) => { filters[k] = v; });
  await performExportRequest(
    {
      format: fmt,
      mode: 'list',
      query: lastQuery,
      source: lastSearchSource,
      filters,
      export_all: lastSearchSource !== 'all' && lastSearchSource !== 'wiki',
      groups: lastSearchGroups,
    },
    'exportListStatus',
  );
};

window.exportSingleFilm = async function(itemKey, fmt) {
  const film = getModalOrMapItem(itemKey, true) || currentItemsMap[itemKey];
  if (!film) return;
  const exportFilm = { ...film };
  const critInfo = getWikiCriticismItemInfo(film, itemKey);
  if (critInfo && critInfo.sig) {
    let critData = wikiCriticismCacheBySig.get(critInfo.sig) || null;
    if (!critData && wikiCriticismPromiseBySig.has(critInfo.sig)) {
      try {
        critData = await Promise.race([
          wikiCriticismPromiseBySig.get(critInfo.sig),
          new Promise(resolve => setTimeout(() => resolve(null), 2500)),
        ]);
      } catch (_) {
        critData = null;
      }
    }
    if (critData && critData.found && String(critData.text || '').trim()) {
      exportFilm.wiki_criticism = String(critData.text).trim();
    }
  }
  await performExportRequest(
    { format: fmt, mode: 'single', film: exportFilm },
    'exportSingleStatus',
  );
};

window.toggleResultSection = function(headerEl) {
  const section = headerEl && headerEl.closest('.section');
  if (!section) return;
  const isOpen = section.classList.toggle('open');
  headerEl.setAttribute('aria-expanded', isOpen ? 'true' : 'false');
  const chev = headerEl.querySelector('.section-chevron');
  if (chev) chev.textContent = isOpen ? '▾' : '▸';
  const hint = headerEl.querySelector('.section-toggle-hint');
  if (hint) hint.textContent = isOpen ? 'Chiudi' : 'Mostra';
  if (!isOpen && section.getBoundingClientRect().top < 0) {
    section.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }
};

window.closeResultSection = function(btnEl) {
  const section = btnEl && btnEl.closest('.section');
  if (!section) return;
  section.classList.remove('open');
  const headerEl = section.querySelector('.section-header');
  if (headerEl) {
    headerEl.setAttribute('aria-expanded', 'false');
    const chev = headerEl.querySelector('.section-chevron');
    if (chev) chev.textContent = '▸';
    const hint = headerEl.querySelector('.section-toggle-hint');
    if (hint) hint.textContent = 'Mostra';
  }
  if (section.getBoundingClientRect().top < 0) {
    section.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }
};

const DISCREPANCY_LABELS = {
  anno: 'Anno',
  durata_min: 'Durata',
  regista: 'Regia',
  titolo_orig: 'Titolo orig.',
};

function renderSourceBadge(src) {
  const entry = getSourceEntry(src);
  if (!entry.id && !entry.short_label) return '';
  return `<span class="src-badge" title="${escHtml(entry.label)}"><span class="search-src-dot cat-${escHtml(entry.category)}" aria-hidden="true"></span>${escHtml(entry.short_label)}</span>`;
}

function renderDiscrepanciesHtml(discrepancies, opts = {}) {
  if (!discrepancies || typeof discrepancies !== 'object') return '';
  const keys = Object.keys(discrepancies);
  if (keys.length === 0) return '';
  const plainSources = Boolean(opts && opts.plainSources);
  const lines = keys.map(k => {
    const entries = discrepancies[k] || [];
    const formatted = plainSources
      ? entries.map(e => {
          const entry = getSourceEntry(e.source);
          const srcName = entry.short_label || entry.label || String(e.source || '').trim();
          return srcName ? `${escHtml(e.value)} (${escHtml(srcName)})` : escHtml(e.value);
        }).join(' · ')
      : entries.map(e => `${escHtml(e.value)} ${renderSourceBadge(e.source)}`).join(' / ');
    return `<div class="unified-discrepancy-line"><strong>${escHtml(DISCREPANCY_LABELS[k] || k)}:</strong> ${formatted}</div>`;
  }).join('');
  return `<div class="unified-discrepancies">${lines}</div>`;
}

function formatVotesLocale(votes) {
  const n = Number(votes);
  if (!Number.isFinite(n) || n <= 0) return '';
  return `${Math.round(n).toLocaleString('it-IT')} voti`;
}

function normalizeRatingForStrip(r) {
  if (!r) return null;
  const src = String(r.source || '').trim().toLowerCase();
  const rawLabel = String(r.label || '').trim();
  const displayText = String(r.display || '').trim();
  const hasStarVal = (src === 'local' || r.kind === 'stars') && r.value !== undefined && r.value !== null && r.value !== '';

  if (src === 'local' || r.kind === 'stars') {
    const numVal = Number(r.value);
    const valText = Number.isFinite(numVal) ? `★ ${numVal.toFixed(1)}` : displayText;
    if (!valText) return null;
    return {
      dedupKey: 'local',
      label: 'MEREGHETTI',
      value: valText,
      sub: '',
      isMereghetti: true,
    };
  }

  const isImdb = src === 'imdb' || /imdb/i.test(rawLabel);
  if (isImdb) {
    let valPart = displayText.replace(/\s*\([^)]*voti[^)]*\)\s*$/i, '').replace(/\s*\/\s*10/i, '/10').trim();
    if (!valPart && r.value !== undefined && r.value !== null && r.value !== '') {
      const n = Number(r.value);
      valPart = Number.isFinite(n) ? `${n.toFixed(1)}/10` : String(r.value);
    }
    if (!valPart) return null;
    let sub = formatVotesLocale(r.votes ?? r.count);
    if (!sub) {
      const m = displayText.match(/\(([^)]*voti[^)]*)\)/i);
      if (m) sub = m[1].trim();
    }
    return {
      dedupKey: 'imdb',
      label: 'IMDb',
      value: valPart,
      sub,
      isMereghetti: false,
    };
  }

  if (src === 'tmdb') {
    let valPart = displayText.replace(/\s*\([^)]*voti[^)]*\)\s*$/i, '').replace(/\s*\/\s*10/i, '/10').trim();
    if (!valPart && r.value !== undefined && r.value !== null && r.value !== '') {
      const n = Number(r.value);
      valPart = Number.isFinite(n) ? `${n.toFixed(1)}/10` : String(r.value);
    }
    if (!valPart) return null;
    let sub = formatVotesLocale(r.count ?? r.votes);
    if (!sub) {
      const m = displayText.match(/\(([^)]*voti[^)]*)\)/i);
      if (m) sub = m[1].trim();
    }
    return {
      dedupKey: 'tmdb',
      label: 'TMDB',
      value: valPart,
      sub,
      isMereghetti: false,
    };
  }

  const strippedLabel = rawLabel.replace(/^OMDb\s*·\s*/i, '').trim();
  const entry = getSourceEntry(src);
  const baseLabel = (strippedLabel && strippedLabel.toLowerCase() !== 'omdb')
    ? strippedLabel
    : (entry.short_label || entry.label || src);
  const valPart = displayText.replace(/\s*\([^)]*voti[^)]*\)\s*$/i, '').trim()
    || (r.value !== undefined && r.value !== null && r.value !== '' ? String(r.value) : '');
  if (!valPart) return null;
  let sub = formatVotesLocale(r.count ?? r.votes);
  if (!sub) {
    const m = displayText.match(/\(([^)]*voti[^)]*)\)/i);
    if (m) sub = m[1].trim();
  }
  const labelText = /^imdb$/i.test(baseLabel) ? 'IMDb' : String(baseLabel || '').toUpperCase();
  return {
    dedupKey: `${src}:${labelText.toLowerCase()}`,
    label: labelText,
    value: valPart,
    sub,
    isMereghetti: false,
  };
}

function renderUnifiedRatingsHtml(ratings, opts = {}) {
  if (!Array.isArray(ratings) || ratings.length === 0) return '';
  if (opts && opts.layout === 'strip') {
    const normalized = [];
    const seenIdx = new Map();
    for (const r of ratings) {
      const cell = normalizeRatingForStrip(r);
      if (!cell) continue;
      if (cell.dedupKey === 'imdb' && seenIdx.has('imdb')) {
        const prevIdx = seenIdx.get('imdb');
        if (!normalized[prevIdx].sub && cell.sub) {
          normalized[prevIdx] = cell;
        }
        continue;
      }
      seenIdx.set(cell.dedupKey, normalized.length);
      normalized.push(cell);
    }
    if (normalized.length === 0) return '';
    const cellsHtml = normalized.map(c => {
      const cls = c.isMereghetti ? 'dict-rating-cell dict-rating-cell--mereghetti' : 'dict-rating-cell';
      const subHtml = c.sub ? `<span class="dict-rating-sub">${escHtml(c.sub)}</span>` : '';
      return `<div class="${cls}" role="listitem"><span class="dict-rating-label">${escHtml(c.label)}</span><span class="dict-rating-value">${escHtml(c.value)}</span>${subHtml}</div>`;
    }).join('');
    return `<div class="dict-ratings-strip" role="list" aria-label="Valutazioni">${cellsHtml}</div>`;
  }

  const hideTmdbBadge = Boolean(opts && opts.hideTmdbBadge);
  const chips = ratings.map(r => {
    if (!r) return '';
    const hasStarVal = r.kind === 'stars' && r.value !== undefined && r.value !== null && r.value !== '';
    const displayText = String(r.display || '').trim();
    const rawLabel = String(r.label || '').trim();
    const isImdb = r.source === 'imdb' || /imdb/i.test(rawLabel);
    if (isImdb) {
      if (!displayText && !hasStarVal) return '';
      const normDisp = displayText
        ? displayText.replace(/\s*\/\s*10/i, ' / 10')
        : formatStars(r.value);
      const votesNum = Number(r.votes);
      const votesTxt = (Number.isFinite(votesNum) && votesNum > 0 && !/voti/i.test(normDisp))
        ? ` (${formatImdbVotesCompact(votesNum)} voti)`
        : '';
      return `<span class="unified-rating-chip"><strong>IMDb ${escHtml(normDisp + votesTxt)}</strong></span>`;
    }
    const extraLbl = (r.source === 'omdb' && rawLabel && rawLabel !== 'OMDb')
      ? `<span style="color:var(--muted);font-size:0.76rem;">${escHtml(rawLabel.replace(/^OMDb\s*·\s*/i, ''))}</span>`
      : '';
    if (!hasStarVal && !displayText && !extraLbl) return '';
    const valHtml = hasStarVal
      ? `<strong>${escHtml(formatStars(r.value))}</strong>`
      : (displayText ? `<strong>${escHtml(displayText)}</strong>` : '');
    const badgeHtml = (r.source === 'tmdb' && hideTmdbBadge) ? '' : `${renderSourceBadge(r.source)} `;
    return `<span class="unified-rating-chip">${badgeHtml}${extraLbl}${extraLbl && valHtml ? ' ' : ''}${valHtml}</span>`;
  }).filter(Boolean).join('');
  if (!chips) return '';
  return `<div class="unified-ratings-row">${chips}</div>`;
}

const UNIFIED_CATEGORY_LABELS = {
  titolo: 'Titolo',
  regista: 'Regista',
  cast: 'Cast',
  recensione: 'Recensione',
  trama: 'Trama',
  altro: 'Altro',
};
const UNIFIED_CATEGORY_ORDER = ['titolo', 'regista', 'cast', 'recensione', 'trama', 'altro'];
const UNIFIED_CATEGORY_COLORS = Object.freeze({
  titolo: '#1d4ed8',
  regista: '#0f766e',
  cast: '#b45309',
  recensione: '#be123c',
  trama: '#6d28d9',
  altro: '#115e63',
});

function getUnifiedCardBorderColor(f, activeCat) {
  if (activeCat && activeCat !== 'all' && UNIFIED_CATEGORY_COLORS[activeCat]) {
    return UNIFIED_CATEGORY_COLORS[activeCat];
  }
  const cats = Array.isArray(f && f.match_categories) ? f.match_categories : [];
  for (const cat of UNIFIED_CATEGORY_ORDER) {
    if (cats.includes(cat) && UNIFIED_CATEGORY_COLORS[cat]) {
      return UNIFIED_CATEGORY_COLORS[cat];
    }
  }
  return '#115e63';
}
const UNIFIED_SOURCE_ORDER = ['local', 'tmdb', 'omdb', 'wikipedia', 'web'];
let activeUnifiedCategory = 'all';
let activeUnifiedSourceFilter = 'all';
let lastUnifiedData = null;
let lastUnifiedQuery = '';
let skipSuggestionsForQuery = '';

window.applySuggestedQuery = function(qNew) {
  input.value = qNew;
  skipSuggestionsForQuery = qNew;
  runSearch(false);
};

window.dismissSuggestedQuery = function(qOrig) {
  skipSuggestionsForQuery = qOrig;
  const b = document.getElementById('didYouMeanBanner');
  if (b) b.remove();
};

window.setUnifiedCategory = function(cat) {
  if (!lastUnifiedData) return;
  activeUnifiedCategory = (cat && cat === activeUnifiedCategory && cat !== 'all') ? 'all' : (cat || 'all');
  renderUnifiedResults(lastUnifiedData, lastUnifiedQuery, false);
};

window.setUnifiedSourceFilter = function(src) {
  if (!lastUnifiedData) return;
  activeUnifiedSourceFilter = (src && src === activeUnifiedSourceFilter && src !== 'all') ? 'all' : (src || 'all');
  renderUnifiedResults(lastUnifiedData, lastUnifiedQuery, false);
};

let activeUnifiedSortField = 'relevance';
let activeUnifiedSortDir = 'desc';

function getUnifiedSortScore(f) {
  if (!f) return null;
  if (f.imdb_rating !== null && f.imdb_rating !== undefined && f.imdb_rating !== '') {
    const v = Number(f.imdb_rating);
    if (Number.isFinite(v)) return v;
  }
  if (f.tmdb_vote !== null && f.tmdb_vote !== undefined && f.tmdb_vote !== '') {
    const v = Number(f.tmdb_vote);
    if (Number.isFinite(v)) return v;
  }
  if (f.stelle !== null && f.stelle !== undefined && f.stelle !== '') {
    const s = Number(f.stelle);
    if (Number.isFinite(s)) return s * 2.5;
  }
  return null;
}

function getUnifiedSortNumber(val) {
  if (val === null || val === undefined || val === '') return null;
  const n = Number(val);
  return Number.isFinite(n) && n > 0 ? n : null;
}

function sortUnifiedItems(list, field, dir) {
  if (!Array.isArray(list) || list.length <= 1 || !field || field === 'relevance') {
    return list;
  }
  const factor = dir === 'asc' ? 1 : -1;
  const indexed = list.map((item, idx) => ({ item, idx }));
  indexed.sort((a, b) => {
    let va = null;
    let vb = null;
    if (field === 'title') {
      va = String(a.item.titolo_it || a.item.titolo_orig || '').trim().toLocaleLowerCase('it-IT');
      vb = String(b.item.titolo_it || b.item.titolo_orig || '').trim().toLocaleLowerCase('it-IT');
      if (!va && !vb) return a.idx - b.idx;
      if (!va) return 1;
      if (!vb) return -1;
      const cmp = va.localeCompare(vb, 'it-IT');
      return cmp !== 0 ? cmp * factor : a.idx - b.idx;
    }
    if (field === 'year') {
      va = getUnifiedSortNumber(a.item.anno);
      vb = getUnifiedSortNumber(b.item.anno);
    } else if (field === 'rating') {
      va = getUnifiedSortScore(a.item);
      vb = getUnifiedSortScore(b.item);
    } else if (field === 'imdb_rating') {
      va = getUnifiedSortNumber(a.item.imdb_rating);
      vb = getUnifiedSortNumber(b.item.imdb_rating);
    } else if (field === 'imdb_votes') {
      va = getUnifiedSortNumber(a.item.imdb_votes);
      vb = getUnifiedSortNumber(b.item.imdb_votes);
    } else if (field === 'duration') {
      va = getUnifiedSortNumber(a.item.durata_min);
      vb = getUnifiedSortNumber(b.item.durata_min);
    }
    if (va === null && vb === null) return a.idx - b.idx;
    if (va === null) return 1;
    if (vb === null) return -1;
    return va !== vb ? (va - vb) * factor : a.idx - b.idx;
  });
  return indexed.map(x => x.item);
}

window.setUnifiedSort = function(field) {
  const allowed = ['relevance', 'title', 'year', 'rating', 'imdb_rating', 'imdb_votes', 'duration'];
  activeUnifiedSortField = allowed.includes(field) ? field : 'relevance';
  if (activeUnifiedSortField === 'title') activeUnifiedSortDir = 'asc';
  else if (activeUnifiedSortField !== 'relevance') activeUnifiedSortDir = 'desc';
  if (lastUnifiedData) renderUnifiedResults(lastUnifiedData, lastUnifiedQuery, false);
};

window.toggleUnifiedSortDir = function() {
  if (activeUnifiedSortField === 'relevance') return;
  activeUnifiedSortDir = activeUnifiedSortDir === 'asc' ? 'desc' : 'asc';
  if (lastUnifiedData) renderUnifiedResults(lastUnifiedData, lastUnifiedQuery, false);
};

function buildSearchCardMetaHtml(f) {
  const isTv = isTvLikeMediaType(f.media_type || mediaType);
  const rows = [];
  if (isTv) {
    if (f.last_episode_air_date) {
      rows.push(`<div class="novita-card-meta-row"><strong>Ultimo episodio:</strong> ${escHtml(formatDateItalianLong(f.last_episode_air_date))}</div>`);
    } else if (f.release_date) {
      rows.push(`<div class="novita-card-meta-row"><strong>Data di uscita:</strong> ${escHtml(formatDateItalianLong(f.release_date))}</div>`);
    } else if (f.anno) {
      rows.push(`<div class="novita-card-meta-row"><strong>Data di uscita:</strong> ${escHtml(String(f.anno))}</div>`);
    }
    if (f.generi) {
      rows.push(`<div class="novita-card-meta-row"><strong>Genere:</strong> ${escHtml(f.generi)}</div>`);
    }
    const durTxt = formatRuntimeMinutes(f.durata_min);
    if (durTxt) {
      rows.push(`<div class="novita-card-meta-row"><strong>Durata:</strong> ${escHtml(durTxt)}</div>`);
    }
    if (f.paese) {
      rows.push(`<div class="novita-card-meta-row"><strong>Paese di produzione:</strong> ${escHtml(f.paese)}</div>`);
    }
  } else {
    if (f.release_date) {
      rows.push(`<div class="novita-card-meta-row"><strong>Data di uscita:</strong> ${escHtml(formatDateItalianLong(f.release_date))}</div>`);
    } else if (f.anno) {
      rows.push(`<div class="novita-card-meta-row"><strong>Data di uscita:</strong> ${escHtml(String(f.anno))}</div>`);
    }
    if (f.generi) {
      rows.push(`<div class="novita-card-meta-row"><strong>Genere:</strong> ${escHtml(f.generi)}</div>`);
    }
    if (f.regista) {
      rows.push(`<div class="novita-card-meta-row"><strong>Regia:</strong> ${escHtml(f.regista)}</div>`);
    }
    const durTxt = formatRuntimeMinutes(f.durata_min);
    if (durTxt) {
      rows.push(`<div class="novita-card-meta-row"><strong>Durata:</strong> ${escHtml(durTxt)}</div>`);
    }
    if (f.paese) {
      rows.push(`<div class="novita-card-meta-row"><strong>Paese di produzione:</strong> ${escHtml(f.paese)}</div>`);
    }
  }
  const seasonsBadge = isTv ? renderCardSeasonsBadgeHtml(f) : '';
  const metaHtml = rows.length ? `<div class="novita-card-meta-list">${rows.join('')}</div>` : '';
  const seasonsHtml = seasonsBadge ? `<div class="novita-card-seasons-row">${seasonsBadge}</div>` : '';
  return metaHtml + seasonsHtml;
}

function getSearchCardPreviewText(f) {
  if (Array.isArray(f.reviews) && f.reviews.length > 0) {
    const roleRank = (srcId) => {
      const spec = getSourceSpec(srcId);
      if (!spec) return 50;
      if (spec.role === 'primary_catalog') return 10;
      if (spec.role === 'enrichment') return 20;
      if (spec.role === 'editorial_local') return 30;
      return 40;
    };
    const nonEmpty = f.reviews
      .filter(r => r && String(r.text || '').trim())
      .map((r, idx) => ({ r, rank: roleRank(r.source), idx }))
      .sort((a, b) => (a.rank - b.rank) || (a.idx - b.idx));
    if (nonEmpty.length > 0) return String(nonEmpty[0].r.text).trim();
  }
  return String(f.recensione || f.extract || '').trim();
}

let searchFilterStripObserver = null;

function applySearchFilterStripStackedState(panel) {
  if (!panel) return;
  const minW = Number(panel.dataset.minSingleRowWidth || 0);
  if (!minW) return;
  const shouldStack = panel.clientWidth < minW;
  panel.classList.toggle('is-stacked', shouldStack);
}

function initSearchFilterStripAdaptive(containerEl) {
  if (searchFilterStripObserver) {
    try { searchFilterStripObserver.disconnect(); } catch { /* ignore */ }
    searchFilterStripObserver = null;
  }
  if (!containerEl) return;
  const panel = containerEl.querySelector('.search-filter-panel');
  const topEl = panel && panel.querySelector('.search-filter-top');
  if (!panel || !topEl) return;

  // Measure single-row minimum width once while unstacked, then reuse fixed threshold to avoid flicker loops
  panel.classList.remove('is-stacked');
  const minSingleRowWidth = Math.ceil(topEl.scrollWidth) + 2;
  panel.dataset.minSingleRowWidth = String(minSingleRowWidth);
  applySearchFilterStripStackedState(panel);

  if (typeof ResizeObserver !== 'undefined') {
    searchFilterStripObserver = new ResizeObserver(() => {
      applySearchFilterStripStackedState(panel);
    });
    searchFilterStripObserver.observe(panel);
  }
}

window.addEventListener('resize', () => {
  const panel = resultsSearchEl && resultsSearchEl.querySelector('.search-filter-panel');
  if (panel) applySearchFilterStripStackedState(panel);
});

function renderUnifiedResults(data, q, resetCategory = true) {
  if (resetCategory) {
    activeUnifiedCategory = 'all';
    activeUnifiedSourceFilter = 'all';
  }
  lastUnifiedData = data;
  lastUnifiedQuery = q;

  const allItems = Array.isArray(data.items) ? data.items : [];
  const st = data.sources_status || {};
  const mt = normalizeMediaType(data.media_type || mediaType);
  const isTvSearch = isTvLikeMediaType(mt);
  const showCategoryBand = Boolean(String(q || '').trim());

  const stripSpecs = getRegisteredSourcesForMedia(mt, { stripOnly: true });
  const extraStatusIds = Object.keys(st).filter(k => {
    const spec = getSourceSpec(k);
    if (spec && !spec.show_in_source_strip) return false;
    return !stripSpecs.some(s => s.id === k);
  });
  const orderedStripIds = [...stripSpecs.map(s => s.id), ...extraStatusIds];

  // Cross-filtered item subsets so TROVATO IN and FONTE counts stay in sync
  const itemsForCatCounts = activeUnifiedSourceFilter === 'all'
    ? allItems
    : allItems.filter(f => Array.isArray(f.sources) && f.sources.includes(activeUnifiedSourceFilter));
  const itemsForSrcCounts = activeUnifiedCategory === 'all'
    ? allItems
    : allItems.filter(f => Array.isArray(f.match_categories) && f.match_categories.includes(activeUnifiedCategory));

  // Compute category counts dynamically over the currently selected source
  const catCounts = {};
  for (const cat of UNIFIED_CATEGORY_ORDER) catCounts[cat] = 0;
  for (const f of itemsForCatCounts) {
    const cats = Array.isArray(f.match_categories) ? f.match_categories : [];
    for (const c of cats) {
      if (UNIFIED_CATEGORY_ORDER.includes(c)) catCounts[c] += 1;
    }
  }

  // Compute per-source counts dynamically over the currently selected category
  const srcCounts = {};
  for (const sKey of orderedStripIds) srcCounts[sKey] = 0;
  for (const f of itemsForSrcCounts) {
    const srcs = Array.isArray(f.sources) ? f.sources : [];
    for (const sKey of srcs) {
      srcCounts[sKey] = (srcCounts[sKey] || 0) + 1;
    }
  }

  // Determine active sources to show in FONTE band (including 0-result, skipped_no_query, timeout, or errored sources)
  const primarySourcesToShow = orderedStripIds.filter(sKey => {
    const sInfo = st[sKey];
    if (!sInfo) return (srcCounts[sKey] || 0) > 0;
    return Boolean(
      sInfo.active
      || sInfo.reason === 'requires_query'
      || sInfo.status === 'skipped_no_query'
      || sInfo.status === 'timeout'
      || sInfo.status === 'error'
      || sInfo.error
      || (srcCounts[sKey] || 0) > 0
    );
  });

  const showSourceBand = primarySourcesToShow.length > 1;
  if (!showCategoryBand) activeUnifiedCategory = 'all';
  if (!showSourceBand) activeUnifiedSourceFilter = 'all';
  if (typeof data.offline === 'boolean' && data.offline !== isOffline) {
    isOffline = data.offline;
    syncSourceButtonsAndFilters();
  }
  if (st.omdb && st.omdb.quota) {
    omdbQuotaStatus = { ...omdbQuotaStatus, ...st.omdb.quota };
    syncSourceButtonsAndFilters();
  }

  // Combine SEZIONE and FONTE filters locally, then apply ORDINA PER
  const filteredItems = allItems.filter(f => {
    const catOk = (activeUnifiedCategory === 'all')
      || (Array.isArray(f.match_categories) && f.match_categories.includes(activeUnifiedCategory));
    const srcOk = (activeUnifiedSourceFilter === 'all')
      || (Array.isArray(f.sources) && f.sources.includes(activeUnifiedSourceFilter));
    return catOk && srcOk;
  });
  const items = sortUnifiedItems(filteredItems, activeUnifiedSortField, activeUnifiedSortDir);

  const catLabelFor = (cat) => {
    if (cat === 'regista' && isTvSearch) return 'Creatori';
    return UNIFIED_CATEGORY_LABELS[cat] || cat;
  };

  const catPillsHtml = [
    `<button type="button" class="search-pill${activeUnifiedCategory === 'all' ? ' active' : ''}" onclick="setUnifiedCategory('all')">Tutte <span class="search-pill-count">${itemsForCatCounts.length}</span></button>`,
    ...UNIFIED_CATEGORY_ORDER
      .filter(cat => (catCounts[cat] || 0) > 0 || activeUnifiedCategory === cat)
      .map(cat => `<button type="button" class="search-pill${activeUnifiedCategory === cat ? ' active' : ''}" onclick="setUnifiedCategory('${cat}')">${escHtml(catLabelFor(cat))} <span class="search-pill-count">${catCounts[cat]}</span></button>`),
  ].join('');

  const srcPillsHtml = [
    `<button type="button" class="search-pill${activeUnifiedSourceFilter === 'all' ? ' active' : ''}" onclick="setUnifiedSourceFilter('all')">Tutte <span class="search-pill-count">${itemsForSrcCounts.length}</span></button>`,
    ...primarySourcesToShow.map(sKey => {
      const entry = getSourceEntry(sKey);
      const lbl = entry.short_label || sKey;
      const cnt = srcCounts[sKey] || 0;
      const sInfo = st[sKey] || {};
      const errMsg = sInfo.error ? String(sInfo.error) : '';
      const isErr = Boolean(errMsg) || sInfo.status === 'timeout' || sInfo.status === 'error';
      const isNotQueried = !isErr && (sInfo.reason === 'requires_query' || sInfo.status === 'skipped_no_query');
      const isZero = !isErr && cnt === 0;
      const isActive = activeUnifiedSourceFilter === sKey;
      const cls = `search-pill${isActive ? ' active' : ''}${isErr ? ' is-error' : (isZero ? ' is-zero' : '')}`;
      const disabledAttr = (isErr || (isZero && !isActive)) ? ' disabled' : '';
      const titleAttr = isErr
        ? ` title="${escHtml(lbl + ': ' + (errMsg || 'Errore o timeout'))}"`
        : (isNotQueried
            ? ` title="${escHtml(lbl + ': non interrogata (richiede un testo di ricerca)')}"`
            : (isZero ? ` title="${escHtml(lbl + ': nessun risultato')}"` : ''));
      const rightHtml = isErr
        ? `<span class="search-pill-warn" aria-label="Errore">⚠</span>`
        : `<span class="search-pill-count">${cnt}</span>`;
      return `<button type="button" class="${cls}"${disabledAttr}${titleAttr} onclick="setUnifiedSourceFilter('${escHtml(sKey)}')"><span class="search-src-dot cat-${escHtml(entry.category)}" aria-hidden="true"></span>${escHtml(lbl)} ${rightHtml}</button>`;
    }),
  ].join('');

  const suggestions = Array.isArray(data.suggestions) ? data.suggestions : [];
  const dymHtml = (suggestions.length > 0 && q && skipSuggestionsForQuery !== q)
    ? `<div id="didYouMeanBanner" class="did-you-mean-banner">
         <strong>Forse cercavi:</strong>
         ${suggestions.map(s => `<button type="button" class="did-you-mean-pill" onclick="applySuggestedQuery(decodeURIComponent('${encodeURIComponent(s)}'))">${escHtml(s)}</button>`).join('')}
         <button type="button" class="did-you-mean-skip" onclick="dismissSuggestedQuery(decodeURIComponent('${encodeURIComponent(q)}'))">Cerca comunque "${escHtml(q)}"</button>
       </div>`
    : '';

  const sortDirArrow = activeUnifiedSortDir === 'asc' ? '↑' : '↓';
  const sortDirTitle = activeUnifiedSortDir === 'asc' ? 'Ordine crescente (clicca per invertire)' : 'Ordine decrescente (clicca per invertire)';
  const offlineBadgeHtml = (isOffline || data.offline)
    ? `<span class="role-badge role-best" title="${escHtml(OFFLINE_TOOLTIP)}">Offline — solo Mereghetti 2011</span>`
    : '';

  const topBandsHtml = (showCategoryBand || showSourceBand || offlineBadgeHtml)
    ? `<div class="search-filter-panel">
        <div class="search-filter-top">
          ${showCategoryBand ? `<div class="search-filter-group is-section">
            <span class="search-filter-label">TROVATO IN</span>
            <div class="search-filter-pills">${catPillsHtml}</div>
          </div>` : ''}
          ${(showSourceBand || offlineBadgeHtml) ? `<div class="search-filter-group is-source">
            ${showSourceBand ? '<span class="search-filter-label">FONTE</span>' : ''}
            ${offlineBadgeHtml}
            ${showSourceBand ? `<div class="search-filter-pills">${srcPillsHtml}</div>` : ''}
          </div>` : ''}
        </div>
      </div>`
    : '';

  let html = dymHtml + topBandsHtml;

  if (items.length === 0) {
    lastSearchGroups = [];
    const errorDetails = Object.keys(st)
      .filter(k => st[k] && (st[k].error || st[k].status === 'timeout' || st[k].status === 'error'))
      .map(k => {
        const entry = getSourceEntry(k);
        return `${entry.short_label}: ${st[k].error || 'Timeout'}`;
      });
    const hasLocalFilter = activeUnifiedCategory !== 'all' || activeUnifiedSourceFilter !== 'all';
    const msg = allItems.length > 0 && hasLocalFilter
      ? 'Nessun risultato corrisponde ai filtri selezionati.'
      : (errorDetails.length > 0
          ? `Errore nella ricerca — ${errorDetails.join(' | ')}`
          : 'Nessun risultato trovato nelle fonti attive.');
    resultsEl.innerHTML = html + `<div class="empty-msg">${escHtml(msg)}</div>`;
    initSearchFilterStripAdaptive(resultsEl);
    return;
  }

  lastSearchGroups = [{
    field: 'unified',
    label: 'Risultati (Tutte le fonti)',
    color: '#115e63',
    items,
    total_count: items.length,
    truncated: false,
  }];

  searchBadgeCheckGeneration += 1;
  searchPendingBadgeChecks = 0;
  searchTotalBadgeChecks = 0;
  pruneStaleSearchBadgeQueue();

  const appliedAdv = dictAdvAppliedByMedia[mediaType];
  const advSummaryTxt = appliedAdv ? formatDictAdvSummaryText(appliedAdv, mediaType) : '';
  const isLocallyNarrowed = (activeUnifiedCategory !== 'all' || activeUnifiedSourceFilter !== 'all') && items.length !== allItems.length;
  const countDisplay = isLocallyNarrowed
    ? `Mostrati ${items.length.toLocaleString('it-IT')} di ${allItems.length.toLocaleString('it-IT')} risultati`
    : `${items.length.toLocaleString('it-IT')} ${items.length === 1 ? 'titolo' : 'titoli'}`;
  const advSummaryHtml = appliedAdv && advSummaryTxt
    ? `<span class="search-results-adv-summary">· Ricerca avanzata: <strong>${escHtml(advSummaryTxt)}</strong></span>`
    : '';
  const clearAdvBtnHtml = appliedAdv
    ? `<button type="button" class="search-results-clear-btn" onclick="clearActiveDictAdvSearch()" title="Azzera criteri di ricerca avanzata">× Azzera</button>`
    : '';

  const exportDropdownHtml = `
    <span class="search-filter-divider" aria-hidden="true"></span>
    <div id="searchExportDropdown" class="search-dropdown">
      <button type="button" id="searchExportBtn" class="search-dropdown-btn search-export-btn" aria-haspopup="menu" aria-expanded="false" onclick="toggleSearchExportMenu(event)">
        <span>Esporta</span>
        <span class="search-dropdown-caret" aria-hidden="true">▾</span>
      </button>
      <div id="searchExportMenu" class="search-dropdown-menu" role="menu" aria-label="Esporta elenco">
        <button type="button" class="search-dropdown-item" role="menuitem" onclick="selectSearchExportFormat('xlsx')">Excel (.xlsx)</button>
        <button type="button" class="search-dropdown-item" role="menuitem" onclick="selectSearchExportFormat('pdf')">PDF (.pdf)</button>
        <button type="button" class="search-dropdown-item" role="menuitem" onclick="selectSearchExportFormat('docx')">Word (.docx)</button>
      </div>
    </div>
    <span id="exportListStatus" class="export-status"></span>
  `;

  html += `
    <div class="search-utility-row">
      <div class="search-results-count-row">
        <strong>Titoli trovati:</strong>
        <span>${escHtml(countDisplay)}</span>
        ${advSummaryHtml}
        ${clearAdvBtnHtml}
      </div>
      <div class="search-utility-right">
        <span class="search-filter-label">ORDINA PER</span>
        <select id="unifiedSortSelect" class="search-sort-select" aria-label="Ordina per" onchange="setUnifiedSort(this.value)">
          <option value="relevance"${activeUnifiedSortField === 'relevance' ? ' selected' : ''}>Rilevanza</option>
          <option value="title"${activeUnifiedSortField === 'title' ? ' selected' : ''}>Titolo</option>
          <option value="year"${activeUnifiedSortField === 'year' ? ' selected' : ''}>Anno</option>
          <option value="rating"${activeUnifiedSortField === 'rating' ? ' selected' : ''}>Voto</option>
          <option value="imdb_rating"${activeUnifiedSortField === 'imdb_rating' ? ' selected' : ''}>Voto IMDb</option>
          <option value="imdb_votes"${activeUnifiedSortField === 'imdb_votes' ? ' selected' : ''}>Numero voti IMDb</option>
          <option value="duration"${activeUnifiedSortField === 'duration' ? ' selected' : ''}>Durata</option>
        </select>
        <button type="button" id="unifiedSortDirBtn" class="search-sort-dir-btn" ${activeUnifiedSortField === 'relevance' ? 'disabled' : ''} title="${escHtml(sortDirTitle)}" aria-label="${escHtml(sortDirTitle)}" onclick="toggleUnifiedSortDir()">${sortDirArrow}</button>
        ${exportDropdownHtml}
      </div>
    </div>
  `;

  let cardsHtml = '';
  let idx = 0;
  for (const f of items) {
    const key = 'item_' + (idx++);
    currentItemsMap[key] = f;
    const badgeList = (Array.isArray(f.source_entries) && f.source_entries.length > 0)
      ? f.source_entries
      : (f.sources || []);
    const badges = badgeList.map(renderSourceBadge).join('');
    const posterHtml = f.poster_url
      ? `<img class="unified-poster" src="${escHtml(f.poster_url)}" alt="${escHtml(f.titolo_it || '')}" loading="lazy" />`
      : `<div class="search-card-poster-placeholder">Nessuna locandina</div>`;

    const metaHtml = buildSearchCardMetaHtml(f);
    const previewText = getSearchCardPreviewText(f);
    const previewHtml = previewText
      ? `<div class="novita-card-synopsis"><strong>Sinossi:</strong> ${escHtml(previewText)}</div>`
      : '';
    const footerHtml = badges
      ? `<div class="search-card-footer">${badges}</div>`
      : '';

    cardsHtml += `
      <article class="card unified-card novita-card" data-item-key="${escHtml(key)}" onclick="openCardFromList('${key}')">
        <div class="unified-card-layout">
          ${posterHtml}
          <div class="unified-card-main">
            <h2 class="film-title novita-card-title">${escHtml(f.titolo_it || '(Senza titolo)')}</h2>
            <div class="novita-card-actions" onclick="event.stopPropagation()">${renderStreamingActionButtonsHtml(key, true)}</div>
            <div id="cardStream_${key}" onclick="event.stopPropagation()"></div>
            ${metaHtml}
            ${previewHtml}
            ${footerHtml}
          </div>
        </div>
      </article>
    `;
  }
  html += `<div class="novita-cards-grid">${cardsHtml}</div>`;
  resultsEl.innerHTML = html;
  initSearchFilterStripAdaptive(resultsEl);
  observePendingStreamingBadges(resultsEl);
}

function renderSingleTabWebIntegrationHtml(data, primarySourceKey, primaryCount) {
  const webSt = data && data.web_status;
  const webItems = Array.isArray(data && data.web_results) ? data.web_results : [];
  if (!webSt || !webSt.active) return { summaryHtml: '', resultsHtml: '' };

  const webCountTxt = webSt.error ? 'errore' : String(webSt.count ?? webItems.length);
  const webTitle = webSt.error ? ` title="${escHtml(webSt.error)}"` : '';
  const summaryHtml = `
    <div class="unified-sources-summary">
      <div class="unified-sources-row">
        <strong style="color:var(--ink-teal-dark);">Fonti interrogate:</strong>
        <span class="unified-rating-chip" style="padding:2px 8px;font-size:0.76rem;">${renderSourceBadge(primarySourceKey)} <span>${escHtml(String(primaryCount))}</span></span>
        <span class="unified-rating-chip" style="padding:2px 8px;font-size:0.76rem;"${webTitle}>${renderSourceBadge('web')} <span>${escHtml(webCountTxt)}</span></span>
      </div>
    </div>
  `;
  const resultsHtml = webItems.length > 0
    ? `<div class="unified-review-block" style="margin-top:12px;">
         <div class="unified-review-header">${renderSourceBadge('web')} <span>Approfondimenti Web</span></div>
         <ul class="unified-web-list">
           ${webItems.map(w => `<li><a href="${escHtml(w.url)}" target="_blank" rel="noopener">${escHtml(w.title || w.url)}</a>${w.snippet ? ` — ${escHtml(w.snippet)}` : ''}</li>`).join('')}
         </ul>
       </div>`
    : '';
  return { summaryHtml, resultsHtml };
}

function renderWikiResults(data, q) {
  const items = Array.isArray(data.items) ? data.items : [];
  if (data.error) {
    resultsEl.innerHTML = `<div class="error-msg">${escHtml(data.error)}</div>`;
    return;
  }
  const webInt = renderSingleTabWebIntegrationHtml(data, 'wikipedia', items.length);
  if (items.length === 0) {
    lastSearchGroups = [];
    resultsEl.innerHTML = webInt.summaryHtml + '<div class="empty-msg">Nessuna voce trovata su Wikipedia.</div>' + webInt.resultsHtml;
    return;
  }
  lastSearchGroups = [{
    field: 'wikipedia',
    label: 'Risultati (Wikipedia)',
    color: '#334155',
    items,
    total_count: items.length,
    truncated: false,
  }];
  let html = webInt.summaryHtml + `
    <div class="export-bar">
      <span class="export-bar-label">Esporta elenco:</span>
      <button type="button" class="btn-std export-btn" onclick="exportResults('xlsx')">Excel (.xlsx)</button>
      <button type="button" class="btn-std export-btn" onclick="exportResults('pdf')">PDF (.pdf)</button>
      <button type="button" class="btn-std export-btn" onclick="exportResults('docx')">Word (.docx)</button>
      <span id="exportListStatus" class="export-status"></span>
    </div>
  `;
  let idx = 0;
  for (const f of items) {
    const key = 'item_' + (idx++);
    currentItemsMap[key] = f;
    const posterHtml = f.poster_url
      ? `<img class="unified-poster" src="${escHtml(f.poster_url)}" alt="${escHtml(f.titolo_it || '')}" loading="lazy" />`
      : '';
    html += `
      <article class="card unified-card" onclick="openCardFromList('${key}')">
        <div class="unified-card-layout">
          ${posterHtml}
          <div class="unified-card-main">
            <div class="unified-badges-row">${renderSourceBadge('wikipedia')}</div>
            <div class="card-top">
              <h2 class="film-title">${escHtml(f.titolo_it || '(Senza titolo)')}</h2>
              ${f.anno ? `<span class="meta"><strong>${escHtml(String(f.anno))}</strong></span>` : ''}
            </div>
            ${f.extract ? `<div class="unified-review-snippet" style="margin-top:6px;">${escHtml(f.extract)}</div>` : ''}
          </div>
        </div>
      </article>
    `;
  }
  html += webInt.resultsHtml;
  resultsEl.innerHTML = html;
}

let modalEditReturnContext = null;

function syncLocalFilmIntoUnified(parentKey, updatedLocal) {
  const parent = currentItemsMap[parentKey];
  if (!parent || !updatedLocal) return;
  parent.local_film = updatedLocal;
  parent.local_id = updatedLocal.id ?? parent.local_id;
  if (updatedLocal.stelle !== undefined) {
    parent.stelle = updatedLocal.stelle;
  }
  if (Array.isArray(parent.ratings)) {
    const idx = parent.ratings.findIndex(r => r && r.source === 'local');
    const hasStars = updatedLocal.stelle !== null && updatedLocal.stelle !== undefined && updatedLocal.stelle !== '';
    if (hasStars) {
      const nextRating = {
        source: 'local',
        label: 'Mereghetti',
        kind: 'stars',
        value: Number(updatedLocal.stelle),
        display: `${Number(updatedLocal.stelle).toFixed(1)}/4`,
      };
      if (idx >= 0) parent.ratings[idx] = nextRating;
      else parent.ratings.unshift(nextRating);
    } else if (idx >= 0) {
      parent.ratings.splice(idx, 1);
    }
  }
  if (Array.isArray(parent.reviews)) {
    const revIdx = parent.reviews.findIndex(r => r && r.source === 'local');
    const nextText = String(updatedLocal.recensione || '').trim();
    if (nextText) {
      if (revIdx >= 0) {
        parent.reviews[revIdx] = { ...parent.reviews[revIdx], text: nextText };
      } else {
        parent.reviews.unshift({
          source: 'local',
          label: 'Giudizio Mereghetti 2011',
          badge: 'Mereghetti',
          text: nextText,
          dubious: parent.local_match_status === 'dubious',
        });
      }
    } else if (revIdx >= 0) {
      parent.reviews.splice(revIdx, 1);
    }
  }
  if (!parent.tmdb_id && !parent.omdb_url) {
    if (updatedLocal.titolo_it) parent.titolo_it = updatedLocal.titolo_it;
    if (updatedLocal.titolo_orig !== undefined) parent.titolo_orig = updatedLocal.titolo_orig;
    if (updatedLocal.anno !== undefined) parent.anno = updatedLocal.anno;
    if (updatedLocal.durata_min !== undefined) parent.durata_min = updatedLocal.durata_min;
    if (updatedLocal.paese !== undefined) parent.paese = updatedLocal.paese;
    if (updatedLocal.regista !== undefined) parent.regista = updatedLocal.regista;
    if (updatedLocal.cast !== undefined) parent.cast = updatedLocal.cast;
  }
}

window.openLocalEditFromModal = function(itemKey) {
  const f = getModalOrMapItem(itemKey, true);
  if (!f) return;
  if (f.local_film) {
    const localKey = itemKey + '_local';
    currentItemsMap[localKey] = f.local_film;
    modalEditReturnContext = { parentKey: itemKey, localKey };
    renderModalEdit(localKey);
    return;
  }
  modalEditReturnContext = null;
  renderModalEdit(itemKey);
};

window.openLocalFromUnified = function(itemKey) {
  window.openLocalEditFromModal(itemKey);
};

function normalizeMatchText(raw) {
  return String(raw || '')
    .toLowerCase()
    .normalize('NFKD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/\s+/g, ' ')
    .trim();
}

function textMatchesTokens(text, tokens) {
  if (!tokens.length) return false;
  const hay = normalizeMatchText(text);
  if (!hay) return false;
  return tokens.every(tok => hay.includes(tok));
}

function computeSingleMatchCategories(item, sourceKey, q) {
  const tokens = (normalizeMatchText(q).match(/[a-z0-9]+/g) || []).filter(t => t.length >= 2);
  const found = new Set();
  if (tokens.length > 0) {
    if (textMatchesTokens(item.titolo_it, tokens) || textMatchesTokens(item.titolo_orig, tokens)) {
      found.add('titolo');
    }
    if (textMatchesTokens(item.regista, tokens)) {
      found.add('regista');
    }
    if (textMatchesTokens(item.cast, tokens)) {
      found.add('cast');
    }
    if (sourceKey === 'local' && textMatchesTokens(item.recensione, tokens)) {
      found.add('recensione');
    } else if (sourceKey !== 'local' && (textMatchesTokens(item.recensione, tokens) || textMatchesTokens(item.extract, tokens))) {
      found.add('trama');
    }
  }
  if (found.size === 0) found.add('altro');
  return UNIFIED_CATEGORY_ORDER.filter(cat => found.has(cat));
}

function adaptSingleSourceToUnified(data, sourceKey, q) {
  const normSrc = sourceKey === 'wiki' ? 'wikipedia' : sourceKey;
  const webItems = Array.isArray(data && data.web_results) ? data.web_results : [];
  const webStatus = (data && data.web_status && typeof data.web_status === 'object') ? data.web_status : null;

  let rawItems = [];
  if (normSrc === 'wikipedia') {
    rawItems = Array.isArray(data && data.items) ? data.items : [];
  } else {
    const seen = new Set();
    for (const g of (Array.isArray(data && data.groups) ? data.groups : [])) {
      for (const it of (Array.isArray(g && g.items) ? g.items : [])) {
        const dedupKey = (it.id !== undefined && it.id !== null && it.id !== '')
          ? String(it.id)
          : `${it.imdb_id || it.tmdb_id || it.titolo_it || ''}|${it.anno || ''}`;
        if (seen.has(dedupKey)) continue;
        seen.add(dedupKey);
        rawItems.push(it);
      }
    }
  }

  const items = rawItems.map(it => {
    const ratings = [];
    if (normSrc === 'local' && it.stelle !== undefined && it.stelle !== null && it.stelle !== '') {
      ratings.push({
        source: 'local',
        label: 'Mereghetti',
        kind: 'stars',
        value: Number(it.stelle),
        display: `${Number(it.stelle).toFixed(1)}/4`,
      });
    } else if (normSrc === 'tmdb' && it.tmdb_vote !== undefined && it.tmdb_vote !== null && it.tmdb_vote !== '') {
      const cnt = Number(it.tmdb_vote_count || 0);
      ratings.push({
        source: 'tmdb',
        label: 'TMDB',
        kind: 'score',
        value: Number(it.tmdb_vote),
        count: cnt,
        display: `${Number(it.tmdb_vote).toFixed(1)}/10` + (cnt ? ` (${cnt.toLocaleString('it-IT')} voti)` : ''),
      });
    } else if (normSrc === 'omdb') {
      if (it.imdb_rating) {
        ratings.push({ source: 'omdb', label: 'OMDb · IMDb', kind: 'score', display: `${it.imdb_rating}/10` });
      } else if (it.tmdb_vote !== undefined && it.tmdb_vote !== null && it.tmdb_vote !== '') {
        ratings.push({ source: 'omdb', label: 'OMDb · IMDb', kind: 'score', display: `${Number(it.tmdb_vote).toFixed(1)}/10` });
      }
      if (it.rotten_tomatoes) {
        ratings.push({ source: 'omdb', label: 'Rotten Tomatoes', kind: 'score', display: String(it.rotten_tomatoes) });
      }
    }

    const reviews = [];
    const revText = normSrc === 'wikipedia' ? (it.extract || '') : (it.recensione || '');
    if (revText) {
      reviews.push({
        source: normSrc,
        label: normSrc === 'local' ? 'Recensione Mereghetti' : (normSrc === 'wikipedia' ? 'Estratto Wikipedia' : (normSrc === 'tmdb' ? 'Trama TMDB' : 'Trama OMDb')),
        text: revText,
      });
    }

    const sources = webItems.length > 0 ? [normSrc, 'web'] : [normSrc];
    return {
      ...it,
      sources,
      ratings,
      reviews,
      web_results: webItems,
      match_categories: computeSingleMatchCategories(it, normSrc, q),
    };
  });

  const categoryCounts = {};
  for (const cat of UNIFIED_CATEGORY_ORDER) categoryCounts[cat] = 0;
  for (const card of items) {
    for (const cat of (card.match_categories || [])) {
      categoryCounts[cat] = (categoryCounts[cat] || 0) + 1;
    }
  }

  const sourcesStatus = (data && data.sources_status && typeof data.sources_status === 'object')
    ? { ...data.sources_status, [normSrc]: { active: true, ...(data.sources_status[normSrc] || {}), count: items.length } }
    : { [normSrc]: { active: true, count: items.length } };
  if (webStatus && webStatus.active) {
    sourcesStatus.web = webStatus;
  }

  return {
    items,
    offline: Boolean(data && data.offline),
    category_counts: categoryCounts,
    suggestions: [],
    web_results: webItems,
    sources_status: sourcesStatus,
  };
}

async function runSearch(keepScroll = false, opts = {}) {
  const fromAdvanced = Boolean(opts && opts.fromAdvanced);
  const mt = normalizeMediaType(mediaType);
  if (!fromAdvanced) {
    dictAdvAppliedByMedia[mt] = null;
    updateDictAdvOpenBtn();
  }
  const applied = fromAdvanced ? dictAdvAppliedByMedia[mt] : null;
  const q = applied ? String(applied.query || '').trim() : input.value.trim();
  lastQuery = q;

  const selectedIds = getEffectiveSelectedSourceIds(mt);
  const selectableSpecs = getRegisteredSourcesForMedia(mt, { dropdownOnly: true });
  const targetSpecs = selectedIds
    ? selectableSpecs.filter(s => selectedIds.includes(s.id))
    : selectableSpecs;
  const availTargetSpecs = targetSpecs.filter(s => getSourceAvailability(s).available);

  if (availTargetSpecs.length === 0) {
    const missingKeySpec = targetSpecs.find(s => s.requires_api_key && s.settings_key && !String(appSettings[s.settings_key] || '').trim());
    if (missingKeySpec) {
      renderMissingApiKeyPrompt(missingKeySpec.id);
      return;
    }
    resultsEl.innerHTML = '<div class="empty-msg">Nessuna fonte disponibile per la ricerca corrente.</div>';
    return;
  }

  const advCount = applied ? countDictAdvCriteria(applied, mt) : 0;
  if (!q && advCount === 0) {
    resultsEl.innerHTML = '<div class="empty-msg">Inserisci un titolo, un regista, un attore o una parola, oppure usa «Ricerca avanzata».</div>';
    return;
  }
  if (!q && availTargetSpecs.every(s => s.supports_discover === false)) {
    const names = availTargetSpecs.map(s => s.label).join(', ');
    resultsEl.innerHTML = `<div class="empty-msg">${escHtml(`Le fonti selezionate (${names}) richiedono un testo di ricerca e vengono saltate senza parole chiave.`)}</div>`;
    return;
  }

  const params = new URLSearchParams();
  params.set('media_type', mt);
  if (q) params.set('q', q);
  if (selectedIds && selectedIds.length > 0) {
    params.set('sources', selectedIds.join(','));
  }

  if (applied) {
    const cap = getDictAdvFieldCapability(mt, selectedIds);
    const setIf = (k, v) => {
      const val = String(v || '').trim();
      if (val) params.set(k, val);
    };
    setIf('year_min', applied.yearMin);
    setIf('year_max', applied.yearMax);
    if (cap.durEnabled) { setIf('dur_min', applied.durMin); setIf('dur_max', applied.durMax); }
    if (cap.genreEnabled) setIf('genre', applied.genre);
    if (cap.paeseEnabled) setIf('paese', applied.paese);
    if (cap.personEnabled) setIf('person', applied.person);
    if (cap.tecnicaEnabled) setIf('tecnica', applied.tecnica);
    if (cap.coloreEnabled) setIf('colore', applied.colore);
    if (cap.starsEnabled) { setIf('stars_min', applied.starsMin); setIf('stars_max', applied.starsMax); }
    if (cap.voteEnabled) setIf('vote_min', applied.voteMin);
    if (cap.imdbEnabled) setIf('imdb_min', applied.imdbMin);

    if (q && Array.isArray(applied.fields) && applied.fields.length > 0) {
      params.set('fields', applied.fields.join(','));
    }
  }

  heroEl.classList.add('compact');
  clearItemsMapByScope('search');

  const loadingLabel = selectedIds && selectedIds.length === 1
    ? `Ricerca su ${getSourceEntry(selectedIds[0]).label}`
    : 'Ricerca nel dizionario';
  resultsEl.innerHTML = renderMilkLoaderPlaceholderHtml({ size: 'lg', label: loadingLabel, percent: null });
  hydrateMilkLoaders(resultsEl);

  try {
    const endpoint = `${API_ENDPOINTS.unifiedSearch}?`;
    const resp = await fetch(endpoint + params.toString());
    const data = await resp.json();
    if (!resp.ok || data.error) {
      resultsEl.innerHTML = `<div class="error-msg">${escHtml(data.error || 'Errore ricerca')}</div>`;
      return;
    }

    lastSearchEndpoint = endpoint;
    lastSearchParamsStr = params.toString();
    lastSearchSource = 'all';

    lastSearchGroups = [];
    renderUnifiedResults(data, q);
    if (!keepScroll) window.scrollTo({ top: 0, behavior: 'smooth' });
  } catch (err) {
    resultsEl.innerHTML = `<div class="error-msg">Errore locale: ${escHtml(err.message)}</div>`;
  }
}

const NOVITA_COUNTRY_OPTIONS = [
  ['IT', 'Italia'],
  ['US', 'USA'],
  ['FR', 'Francia'],
  ['GB', 'Regno Unito'],
  ['DE', 'Germania'],
  ['ES', 'Spagna'],
  ['JP', 'Giappone'],
  ['KR', 'Corea del Sud'],
  ['CA', 'Canada'],
];

const NOVITA_EXTRA_COUNTRY_OPTIONS = [
  ['AR', 'Argentina'],
  ['AU', 'Australia'],
  ['AT', 'Austria'],
  ['BE', 'Belgio'],
  ['BA', 'Bosnia ed Erzegovina'],
  ['BR', 'Brasile'],
  ['BG', 'Bulgaria'],
  ['CL', 'Cile'],
  ['CN', 'Cina'],
  ['CO', 'Colombia'],
  ['HR', 'Croazia'],
  ['CU', 'Cuba'],
  ['DK', 'Danimarca'],
  ['EG', 'Egitto'],
  ['EE', 'Estonia'],
  ['PH', 'Filippine'],
  ['FI', 'Finlandia'],
  ['GE', 'Georgia'],
  ['GR', 'Grecia'],
  ['HK', 'Hong Kong'],
  ['IN', 'India'],
  ['ID', 'Indonesia'],
  ['IR', 'Iran'],
  ['IE', 'Irlanda'],
  ['IS', 'Islanda'],
  ['IL', 'Israele'],
  ['KZ', 'Kazakistan'],
  ['LV', 'Lettonia'],
  ['LB', 'Libano'],
  ['LT', 'Lituania'],
  ['LU', 'Lussemburgo'],
  ['MY', 'Malesia'],
  ['MA', 'Marocco'],
  ['MX', 'Messico'],
  ['NG', 'Nigeria'],
  ['NO', 'Norvegia'],
  ['NZ', 'Nuova Zelanda'],
  ['NL', 'Paesi Bassi'],
  ['PK', 'Pakistan'],
  ['PE', 'Perù'],
  ['PL', 'Polonia'],
  ['PT', 'Portogallo'],
  ['CZ', 'Rep. Ceca'],
  ['RO', 'Romania'],
  ['RU', 'Russia'],
  ['RS', 'Serbia'],
  ['SG', 'Singapore'],
  ['SK', 'Slovacchia'],
  ['SI', 'Slovenia'],
  ['ZA', 'Sudafrica'],
  ['SE', 'Svezia'],
  ['CH', 'Svizzera'],
  ['TW', 'Taiwan'],
  ['TH', 'Thailandia'],
  ['TN', 'Tunisia'],
  ['TR', 'Turchia'],
  ['UA', 'Ucraina'],
  ['HU', 'Ungheria'],
  ['UY', 'Uruguay'],
  ['VE', 'Venezuela'],
  ['VN', 'Vietnam'],
];

const NOVITA_TV_FORMAT_GENRE_IDS = ['10763', '10764', '10766', '10767'];
const NOVITA_TV_FORMAT_GENRE_SET = new Set(NOVITA_TV_FORMAT_GENRE_IDS);

window.toggleNovitaCountryMenu = function(ev) {
  if (ev) ev.stopPropagation();
  const menu = resultsEl ? resultsEl.querySelector('.country-more-menu') : null;
  if (menu) menu.classList.toggle('open');
};

document.addEventListener('click', (e) => {
  document.querySelectorAll('.country-more-menu.open').forEach(menu => {
    if (!e.target.closest('.country-more-wrap')) menu.classList.remove('open');
  });
});

const NOVITA_PRESETS_MOVIE = [
  { key: 'latest', label: 'Ultime uscite' },
  { key: 'top_rated', label: 'I più votati' },
  { key: 'hidden_gems', label: 'Gemme nascoste' },
  { key: 'short', label: 'Brevi (≤ 95 min)' },
  { key: 'classics', label: 'Classici' },
  { key: 'catalog', label: 'Intero catalogo' },
];

const NOVITA_PRESETS_TV = [
  { key: 'latest', label: 'Ultime uscite' },
  { key: 'top_rated', label: 'I più votati' },
  { key: 'hidden_gems', label: 'Gemme nascoste' },
  { key: 'miniseries', label: 'Miniserie' },
  { key: 'classics', label: 'Classici' },
  { key: 'catalog', label: 'Intero catalogo' },
];

function getNovitaPresets(mtype) {
  return isTvLikeMediaType(mtype || novitaMediaType) ? NOVITA_PRESETS_TV : NOVITA_PRESETS_MOVIE;
}

function getNovitaPresetLabel(presetKey, mtype) {
  const list = getNovitaPresets(mtype);
  const found = list.find(p => p.key === presetKey);
  return found ? found.label : 'Ultime uscite';
}

function clearNovitaManualFiltersState() {
  novitaSelectedGenres.clear();
  novitaSelectedYears.clear();
  novitaSelectedDecade = '';
  novitaYearFrom = '';
  novitaYearTo = '';
  novitaVoteMin = '';
  novitaVoteMax = '';
  novitaSelectedCountries.clear();
  novitaDistribution = 'both';
  novitaUserSort = 'preset';
}

function clearNovitaYearFilterOnly() {
  novitaSelectedYears.clear();
  novitaSelectedDecade = '';
  novitaYearFrom = '';
  novitaYearTo = '';
}

function isManualYearIncompatibleWithMaxYear(maxYear) {
  if (novitaYearFrom || novitaYearTo) {
    const lo = novitaYearFrom ? parseInt(novitaYearFrom, 10) : 1890;
    const hi = novitaYearTo ? parseInt(novitaYearTo, 10) : 9999;
    return Math.min(lo, hi) > maxYear;
  }
  if (novitaSelectedDecade) {
    const decadeMinMap = {
      '2010s': 2010,
      '2000s': 2000,
      '1990s': 1990,
      '1980s': 1980,
      '1970s': 1970,
      'pre-1970': 1890,
    };
    const dMin = decadeMinMap[novitaSelectedDecade];
    return typeof dMin === 'number' && dMin > maxYear;
  }
  if (novitaSelectedYears.size > 0) {
    for (const y of novitaSelectedYears) {
      if (parseInt(y, 10) <= maxYear) return false;
    }
    return true;
  }
  return false;
}

function isManualYearIncompatibleWithMovieLatest() {
  const now = new Date();
  const cutoff = new Date(now.getTime() - 30 * 24 * 60 * 60 * 1000);
  const minAllowedYear = cutoff.getFullYear();
  const maxAllowedYear = now.getFullYear();
  if (novitaYearFrom || novitaYearTo) {
    const lo = novitaYearFrom ? parseInt(novitaYearFrom, 10) : 1890;
    const hi = novitaYearTo ? parseInt(novitaYearTo, 10) : maxAllowedYear;
    const effLo = Math.min(lo, hi);
    const effHi = Math.max(lo, hi);
    return effHi < minAllowedYear || effLo > maxAllowedYear;
  }
  if (novitaSelectedDecade) {
    // Decade options are 2010s and earlier (all strictly before the last 30 days)
    return true;
  }
  if (novitaSelectedYears.size > 0) {
    for (const y of novitaSelectedYears) {
      const yi = parseInt(y, 10);
      if (yi >= minAllowedYear && yi <= maxAllowedYear) return false;
    }
    return true;
  }
  return false;
}

let novitaModalBackdropMouseDown = null;

function syncNovitaModalScrollLock() {
  const anyOpen = Boolean(novitaSimilarOpen || novitaSearchOpen);
  document.body.classList.toggle('novita-modal-open', anyOpen);
}

window.onNovitaModalBackdropMouseDown = function(ev, modalKind) {
  novitaModalBackdropMouseDown = (ev && ev.target === ev.currentTarget) ? modalKind : null;
};

window.onNovitaModalBackdropClick = function(ev, modalKind) {
  if (Date.now() < ignoreBackdropClickUntil) return;
  const matched = ev && ev.target === ev.currentTarget && novitaModalBackdropMouseDown === modalKind;
  novitaModalBackdropMouseDown = null;
  if (!matched) return;
  if (modalKind === 'similar') closeNovitaSimilarPopover(false);
  else if (modalKind === 'search') closeNovitaSearchPopover(false);
};

function closeNovitaSimilarPopover() {
  novitaSimilarOpen = false;
  if (novitaSimilarSuggestTimer) {
    clearTimeout(novitaSimilarSuggestTimer);
    novitaSimilarSuggestTimer = null;
  }
  if (novitaSimilarAbortCtrl) {
    try { novitaSimilarAbortCtrl.abort(); } catch {}
    novitaSimilarAbortCtrl = null;
  }
  document.querySelectorAll('.novita-similar-modal.open').forEach(el => el.classList.remove('open'));
  document.querySelectorAll('.novita-tool-similar[aria-expanded="true"]').forEach(el => el.setAttribute('aria-expanded', 'false'));
  syncNovitaModalScrollLock();
}

function closeNovitaSearchPopover() {
  novitaSearchOpen = false;
  if (novitaSearchSuggestTimer) {
    clearTimeout(novitaSearchSuggestTimer);
    novitaSearchSuggestTimer = null;
  }
  if (novitaSearchAbortCtrl) {
    try { novitaSearchAbortCtrl.abort(); } catch {}
    novitaSearchAbortCtrl = null;
  }
  document.querySelectorAll('.novita-search-modal.open').forEach(el => el.classList.remove('open'));
  document.querySelectorAll('.novita-tool-search[aria-expanded="true"]').forEach(el => el.setAttribute('aria-expanded', 'false'));
  syncNovitaModalScrollLock();
}

const NOVITA_RECENT_YEARS = ['2026', '2025', '2024', '2023', '2022', '2021', '2020'];
const NOVITA_DECADE_OPTIONS = [
  ['2010s', '2010s'],
  ['2000s', '2000s'],
  ['1990s', '1990s'],
  ['1980s', '1980s'],
  ['1970s', '1970s'],
  ['pre-1970', 'Pre-1970'],
];

function getNovitaYearOptions() {
  return NOVITA_RECENT_YEARS;
}

const _IT_MONTHS_LONG = [
  'gennaio', 'febbraio', 'marzo', 'aprile', 'maggio', 'giugno',
  'luglio', 'agosto', 'settembre', 'ottobre', 'novembre', 'dicembre',
];

function formatDateItalianLong(dateStr) {
  const s = String(dateStr || '').trim();
  const m = s.match(/^(\d{4})-(\d{2})-(\d{2})$/);
  if (!m) return s;
  const year = m[1];
  const monthIdx = parseInt(m[2], 10) - 1;
  const day = parseInt(m[3], 10);
  if (monthIdx < 0 || monthIdx > 11 || day < 1 || day > 31) return s;
  return `${day} ${_IT_MONTHS_LONG[monthIdx]} ${year}`;
}

function formatRuntimeMinutes(val) {
  const n = Number(val);
  if (!Number.isFinite(n) || n <= 0) return '';
  return `${Math.round(n)} min`;
}

function isNovitaSingleYearFilter() {
  if (novitaYearFrom && novitaYearTo && String(novitaYearFrom) === String(novitaYearTo)) return true;
  if (!novitaYearFrom && !novitaYearTo && !novitaSelectedDecade && novitaSelectedYears.size === 1) return true;
  return false;
}

function getNovitaSortOptions() {
  const isTv = isTvLikeMediaType(novitaMediaType);
  const hideYear = isNovitaSingleYearFilter();
  const opts = [
    { value: 'preset', label: 'Predefinito del preset' },
    { value: 'latest', label: 'Ultime uscite' },
    { value: 'popularity', label: 'Popolarità' },
  ];
  if (isTv) {
    opts.push({ value: 'seasons', label: 'Numero di stagioni' });
    opts.push({ value: 'episodes', label: 'Numero di episodi' });
  }
  if (!hideYear) {
    opts.push({ value: 'year', label: 'Anno' });
  }
  opts.push({ value: 'rating', label: 'Valutazione' });
  return opts;
}

function normalizeNovitaUserSort() {
  const allowed = new Set(getNovitaSortOptions().map(o => o.value));
  if (!allowed.has(novitaUserSort)) novitaUserSort = 'preset';
  return novitaUserSort;
}

function hasActiveNovitaFilters() {
  return novitaSelectedGenres.size > 0
    || novitaSelectedYears.size > 0
    || Boolean(novitaSelectedDecade)
    || Boolean(novitaYearFrom)
    || Boolean(novitaYearTo)
    || Boolean(novitaVoteMin)
    || Boolean(novitaVoteMax)
    || novitaSelectedCountries.size > 0
    || novitaDistribution !== 'both';
}

window.setMediaType = function(nextType) {
  const next = normalizeMediaType(nextType);
  if (appMode === 'discover') {
    if (discoverMediaType === next) return;
    closeNovitaSimilarPopover(true);
    closeNovitaSearchPopover(true);
    discoverStates[discoverMediaType].scrollY = window.scrollY;
    saveCurrentDiscoverState(discoverMediaType);
    discoverMediaType = next;
    mediaType = next;
    loadDiscoverStateIntoGlobals(next);
    showActiveResultsPane();
    syncSourceButtonsAndFilters();
    updateDictAdvOpenBtn();
    if (!(appSettings.tmdb_api_key || '').trim()) {
      renderMissingApiKeyPrompt('tmdb');
      return;
    }
    if (!discoverStates[next].initialized) {
      loadNovita(false, false);
    } else {
      syncFavoritesPillsInAllDiscoverPanes();
      syncAllVisibleFavoriteStarsInDom();
      restoreScrollPosition(discoverStates[next].scrollY);
    }
    return;
  }

  if (mediaType === next) return;
  closeDictAdvModal();
  mediaType = next;
  searchTabState.mediaType = next;
  syncLegacySearchSourceVar(next);
  searchTabState.searchSource = searchSource;
  showActiveResultsPane();
  syncSourceButtonsAndFilters();
  updateDictAdvOpenBtn();
  const applied = dictAdvAppliedByMedia[next];
  if (applied) {
    if (input) input.value = applied.query || '';
    runSearch(false, { fromAdvanced: true });
  } else if (input.value.trim()) {
    runSearch(false);
  } else {
    resultsSearchEl.innerHTML = '';
  }
};

window.setNovitaMediaType = function(mtype) {
  window.setMediaType(mtype);
};

window.selectNovitaPreset = function(presetKey) {
  const key = String(presetKey || 'latest').trim() || 'latest';
  novitaViewKind = 'preset';
  novitaSimilarTo = null;
  novitaSimilarBaseItems = [];
  novitaDiscoverSearch = null;
  clearNovitaManualFiltersState();
  closeNovitaSimilarPopover();
  closeNovitaSearchPopover();
  novitaActivePreset = key;
  normalizeNovitaUserSort();
  loadNovita(true, false);
};

window.toggleNovitaSimilarPopover = function(ev) {
  if (ev) ev.stopPropagation();
  const nextOpen = !novitaSimilarOpen;
  if (!nextOpen) {
    closeNovitaSimilarPopover();
    return;
  }
  closeNovitaSimilarPopover();
  closeNovitaSearchPopover();
  if (!resultsEl) return;
  novitaSimilarOpen = true;
  const pop = resultsEl.querySelector('.novita-similar-modal');
  const btn = resultsEl.querySelector('.novita-tool-similar');
  if (pop) pop.classList.add('open');
  if (btn) btn.setAttribute('aria-expanded', 'true');
  syncNovitaModalScrollLock();
  const inp = pop ? pop.querySelector('.novita-similar-input') : null;
  if (inp) {
    inp.value = '';
    const listEl = pop.querySelector('.novita-similar-list');
    if (listEl) listEl.innerHTML = '';
    setTimeout(() => inp.focus(), 10);
  }
};

window.toggleNovitaSearchPopover = function(ev) {
  if (ev) ev.stopPropagation();
  const nextOpen = !novitaSearchOpen;
  if (!nextOpen) {
    closeNovitaSearchPopover(false);
    return;
  }
  closeNovitaSimilarPopover(true);
  closeNovitaSearchPopover(true);
  if (!resultsEl) return;
  novitaSearchOpen = true;
  novitaSearchModalView = 'text';
  const pop = resultsEl.querySelector('.novita-search-modal');
  const btn = resultsEl.querySelector('.novita-tool-search');
  if (pop) {
    pop.classList.add('open');
    const card = pop.querySelector('.novita-modal-card');
    if (card) {
      card.outerHTML = buildNovitaSearchModalCardHtml();
      hydrateMilkLoaders(pop);
    }
  }
  if (btn) btn.setAttribute('aria-expanded', 'true');
  syncNovitaModalScrollLock();
  const inp = pop ? pop.querySelector('.novita-search-input') : null;
  if (inp) {
    inp.value = novitaDiscoverSearch && !novitaDiscoverSearch.personId ? String(novitaDiscoverSearch.query || '') : '';
    const listEl = pop.querySelector('.novita-search-list');
    if (listEl) listEl.innerHTML = '';
    setTimeout(() => {
      inp.focus();
      if (inp.value) inp.select();
    }, 10);
  }
};

window.submitNovitaSearchFromModal = function() {
  const inp = resultsEl ? resultsEl.querySelector('.novita-search-modal .novita-search-input') : null;
  const q = String(inp ? inp.value : '').trim();
  if (!q) {
    if (inp) inp.focus();
    return;
  }
  closeNovitaSearchPopover();
  clearNovitaManualFiltersState();
  novitaViewKind = 'search';
  novitaActivePreset = '';
  novitaSimilarTo = null;
  novitaSimilarBaseItems = [];
  novitaDiscoverSearch = { query: q, personId: null, personName: '', personRole: '' };
  loadNovitaDiscoverSearch(novitaDiscoverSearch);
};

window.onNovitaSearchKeydown = function(ev, rawVal) {
  if (!ev || ev.key !== 'Enter') return;
  ev.preventDefault();
  const q = String(rawVal || '').trim();
  if (!q) return;
  closeNovitaSearchPopover();
  clearNovitaManualFiltersState();
  novitaViewKind = 'search';
  novitaActivePreset = '';
  novitaSimilarTo = null;
  novitaSimilarBaseItems = [];
  novitaDiscoverSearch = { query: q, personId: null, personName: '', personRole: '' };
  loadNovitaDiscoverSearch(novitaDiscoverSearch);
};

window.onNovitaSearchInput = function(rawVal) {
  const q = String(rawVal || '').trim();
  const listEl = resultsEl ? resultsEl.querySelector('.novita-search-list') : null;
  if (novitaSearchSuggestTimer) {
    clearTimeout(novitaSearchSuggestTimer);
    novitaSearchSuggestTimer = null;
  }
  if (novitaSearchAbortCtrl) {
    try { novitaSearchAbortCtrl.abort(); } catch {}
    novitaSearchAbortCtrl = null;
  }
  if (q.length < 2) {
    novitaSearchSuggestions = { titles: [], people: [] };
    if (listEl) listEl.innerHTML = '';
    return;
  }
  if (listEl) {
    listEl.innerHTML = `<div class="novita-similar-status">${renderMilkLoaderPlaceholderHtml({ size: 'sm', layout: 'inline', label: 'Ricerca suggerimenti', percent: null })}</div>`;
    hydrateMilkLoaders(listEl);
  }
  const reqType = novitaMediaType;
  novitaSearchSuggestTimer = setTimeout(async () => {
    const ctrl = new AbortController();
    novitaSearchAbortCtrl = ctrl;
    try {
      const params = new URLSearchParams({ q, media_type: reqType, limit: '5', include_people: '1' });
      const resp = await fetch(`${API_ENDPOINTS.tmdbSuggest}?${params.toString()}`, { signal: ctrl.signal });
      const data = await resp.json();
      if (!novitaSearchOpen || reqType !== novitaMediaType) return;
      const targetList = resultsEl ? resultsEl.querySelector('.novita-search-list') : null;
      if (!targetList) return;
      if (!resp.ok || !data.ok) {
        targetList.innerHTML = `<div class="novita-similar-status">${escHtml(data.error || 'Errore ricerca suggerimenti')}</div>`;
        return;
      }
      const titles = Array.isArray(data.items) ? data.items : [];
      const people = Array.isArray(data.people) ? data.people : [];
      novitaSearchSuggestions = { titles, people };
      if (titles.length === 0 && people.length === 0) {
        targetList.innerHTML = '<div class="novita-similar-status">Nessun suggerimento · premi Invio per cercare</div>';
        return;
      }
      let html = '';
      if (people.length > 0) {
        html += `<div class="novita-search-section-label">${isTvLikeMediaType(reqType) ? 'Creatori, registi e cast' : 'Registi e cast'}</div>`;
        html += people.map((p, idx) => {
          const avatar = p.profile_url
            ? `<img class="novita-similar-thumb is-person" src="${escHtml(p.profile_url)}" alt="" loading="lazy" />`
            : `<span class="novita-similar-thumb is-person is-empty"></span>`;
          const sub = [p.role, p.known_for].filter(Boolean).join(' · ');
          return `
            <button type="button" class="novita-similar-option" onclick="selectNovitaSearchPerson(${idx})">
              ${avatar}
              <span class="novita-similar-text">
                <span class="novita-similar-name">${escHtml(p.name)}</span>
                ${sub ? `<span class="novita-similar-orig">${escHtml(sub)}</span>` : ''}
              </span>
            </button>
          `;
        }).join('');
      }
      if (titles.length > 0) {
        const titlesLabel = reqType === 'anime' ? 'Anime' : (reqType === 'tv' ? 'Serie TV' : 'Film');
        html += `<div class="novita-search-section-label">${titlesLabel}</div>`;
        html += titles.map((it, idx) => {
          const poster = it.poster_url
            ? `<img class="novita-similar-thumb" src="${escHtml(it.poster_url)}" alt="" loading="lazy" />`
            : `<span class="novita-similar-thumb is-empty"></span>`;
          const yearTxt = it.anno ? ` (${escHtml(String(it.anno))})` : '';
          const origSub = (it.titolo_orig && it.titolo_orig.toLowerCase() !== String(it.titolo_it || '').toLowerCase())
            ? `<span class="novita-similar-orig">${escHtml(it.titolo_orig)}</span>`
            : '';
          return `
            <button type="button" class="novita-similar-option" onclick="selectNovitaSearchTitle(${idx})">
              ${poster}
              <span class="novita-similar-text">
                <span class="novita-similar-name">${escHtml(it.titolo_it)}${yearTxt}</span>
                ${origSub}
              </span>
            </button>
          `;
        }).join('');
      }
      targetList.innerHTML = html;
    } catch (err) {
      if (err && err.name === 'AbortError') return;
      const targetList = resultsEl ? resultsEl.querySelector('.novita-search-list') : null;
      if (targetList) targetList.innerHTML = '<div class="novita-similar-status">Errore di rete</div>';
    }
  }, 300);
};

window.selectNovitaSearchPerson = function(idx) {
  const person = (novitaSearchSuggestions.people || [])[Number(idx)];
  if (!person || !person.id) return;
  closeNovitaSearchPopover();
  clearNovitaManualFiltersState();
  novitaViewKind = 'search';
  novitaActivePreset = '';
  novitaSimilarTo = null;
  novitaSimilarBaseItems = [];
  novitaDiscoverSearch = {
    query: String(person.name || ''),
    personId: Number(person.id),
    personName: String(person.name || ''),
    personRole: String(person.role || ''),
  };
  loadNovitaDiscoverSearch(novitaDiscoverSearch);
};

window.selectNovitaSearchTitle = function(idx) {
  const item = (novitaSearchSuggestions.titles || [])[Number(idx)];
  if (!item || !item.titolo_it) return;
  closeNovitaSearchPopover();
  clearNovitaManualFiltersState();
  novitaViewKind = 'search';
  novitaActivePreset = '';
  novitaSimilarTo = null;
  novitaSimilarBaseItems = [];
  novitaDiscoverSearch = {
    query: String(item.titolo_it || ''),
    personId: null,
    personName: '',
    personRole: '',
  };
  loadNovitaDiscoverSearch(novitaDiscoverSearch);
};

async function loadNovitaDiscoverSearch(searchSpec) {
  if (appMode !== 'discover' || searchSource !== 'novita' || !searchSpec) return;
  const reqMediaType = novitaMediaType;
  const reqResultsEl = getDiscoverResultsEl(reqMediaType);
  const reqId = ++novitaRequestId;
  novitaPage = 1;
  novitaTotalPages = 1;
  novitaHasMore = false;
  novitaLoadingMore = false;
  novitaDistChecking = false;
  novitaMode = 'search';
  novitaLastItems = [];

  const displayLabel = searchSpec.personName || searchSpec.query || '';
  reqResultsEl.innerHTML = renderNovitaFilterBoxHtml({ loading: true })
    + renderMilkLoaderPlaceholderHtml({ size: 'lg', label: 'Ricerca nel catalogo', percent: null });
  hydrateMilkLoaders(reqResultsEl);

  try {
    const params = new URLSearchParams({
      media_type: reqMediaType,
      limit: '30',
    });
    if (searchSpec.personId) {
      params.set('person_id', String(searchSpec.personId));
    } else {
      params.set('q', String(searchSpec.query || ''));
    }
    const resp = await fetch(`${API_ENDPOINTS.tmdbDiscoverSearch}?${params.toString()}`);
    const data = await resp.json();
    if (reqId !== novitaRequestId || appMode !== 'discover' || searchSource !== 'novita' || reqMediaType !== novitaMediaType) return;
    if (!resp.ok || data.error) {
      if (data.missing_key) {
        renderMissingApiKeyPrompt('tmdb', data.error);
        return;
      }
      reqResultsEl.innerHTML = renderNovitaFilterBoxHtml()
        + renderNovitaViewHeaderHtml()
        + `<div class="error-msg">${escHtml(data.error || 'Errore ricerca TMDB')}</div>`;
      return;
    }
    const items = Array.isArray(data.items) ? data.items : [];
    novitaTotalResults = items.length;
    novitaHasMore = false;
    renderNovitaView(items, { skipAutoHydrate: true });
    discoverStates[reqMediaType].initialized = true;
    saveCurrentDiscoverState(reqMediaType);

    const missingIds = Array.isArray(data.missing_summary_ids) ? data.missing_summary_ids : [];
    if (isTvLikeMediaType(reqMediaType) && missingIds.length > 0) {
      hydrateNovitaTvFilteredSummaries(reqId, reqMediaType, missingIds, '');
    } else if (reqMediaType === 'movie' && missingIds.length > 0) {
      hydrateNovitaMovieSummaries(reqId, missingIds);
    }
  } catch (err) {
    if (reqId !== novitaRequestId || appMode !== 'discover' || searchSource !== 'novita' || reqMediaType !== novitaMediaType) return;
    reqResultsEl.innerHTML = renderNovitaFilterBoxHtml()
      + renderNovitaViewHeaderHtml()
      + `<div class="error-msg">Errore locale: ${escHtml(err.message)}</div>`;
  }
}

window.onNovitaSimilarInput = function(rawVal) {
  const q = String(rawVal || '').trim();
  const listEl = resultsEl ? resultsEl.querySelector('.novita-similar-modal .novita-similar-list') : null;
  if (novitaSimilarSuggestTimer) {
    clearTimeout(novitaSimilarSuggestTimer);
    novitaSimilarSuggestTimer = null;
  }
  if (novitaSimilarAbortCtrl) {
    try { novitaSimilarAbortCtrl.abort(); } catch {}
    novitaSimilarAbortCtrl = null;
  }
  if (q.length < 2) {
    novitaSimilarSuggestions = [];
    if (listEl) listEl.innerHTML = '';
    return;
  }
  if (listEl) {
    listEl.innerHTML = `<div class="novita-similar-status">${renderMilkLoaderPlaceholderHtml({ size: 'sm', layout: 'inline', label: 'Ricerca suggerimenti', percent: null })}</div>`;
    hydrateMilkLoaders(listEl);
  }
  const reqType = novitaMediaType;
  novitaSimilarSuggestTimer = setTimeout(async () => {
    const ctrl = new AbortController();
    novitaSimilarAbortCtrl = ctrl;
    try {
      const params = new URLSearchParams({ q, media_type: reqType, limit: '8' });
      const resp = await fetch(`${API_ENDPOINTS.tmdbSuggest}?${params.toString()}`, { signal: ctrl.signal });
      const data = await resp.json();
      if (!novitaSimilarOpen || reqType !== novitaMediaType) return;
      const targetList = resultsEl ? resultsEl.querySelector('.novita-similar-modal .novita-similar-list') : null;
      if (!targetList) return;
      if (!resp.ok || !data.ok) {
        targetList.innerHTML = `<div class="novita-similar-status">${escHtml(data.error || 'Errore ricerca suggerimenti')}</div>`;
        return;
      }
      const items = Array.isArray(data.items) ? data.items : [];
      novitaSimilarSuggestions = items;
      if (items.length === 0) {
        targetList.innerHTML = '<div class="novita-similar-status">Nessun titolo trovato</div>';
        return;
      }
      targetList.innerHTML = items.map((it, idx) => {
        const poster = it.poster_url
          ? `<img class="novita-similar-thumb" src="${escHtml(it.poster_url)}" alt="" loading="lazy" />`
          : `<span class="novita-similar-thumb is-empty"></span>`;
        const yearTxt = it.anno ? ` (${escHtml(String(it.anno))})` : '';
        const origSub = (it.titolo_orig && it.titolo_orig.toLowerCase() !== String(it.titolo_it || '').toLowerCase())
          ? `<span class="novita-similar-orig">${escHtml(it.titolo_orig)}</span>`
          : '';
        return `
          <button type="button" class="novita-similar-option" onclick="selectNovitaSimilarSuggestion(${idx})">
            ${poster}
            <span class="novita-similar-text">
              <span class="novita-similar-name">${escHtml(it.titolo_it)}${yearTxt}</span>
              ${origSub}
            </span>
          </button>
        `;
      }).join('');
    } catch (err) {
      if (err && err.name === 'AbortError') return;
      const targetList = resultsEl ? resultsEl.querySelector('.novita-similar-modal .novita-similar-list') : null;
      if (targetList) targetList.innerHTML = '<div class="novita-similar-status">Errore di rete</div>';
    }
  }, 300);
};

window.selectNovitaSimilarSuggestion = function(idx) {
  const item = novitaSimilarSuggestions[Number(idx)];
  if (!item || !item.id) return;
  closeNovitaSimilarPopover();
  closeNovitaSearchPopover();
  clearNovitaManualFiltersState();
  novitaViewKind = 'similar';
  novitaActivePreset = '';
  novitaDiscoverSearch = null;
  novitaSimilarSort = 'relevance';
  novitaSimilarBaseItems = [];
  novitaSimilarTo = {
    id: Number(item.id),
    title: String(item.titolo_it || ''),
    year: item.anno || null,
  };
  loadNovitaSimilar(novitaSimilarTo.id, novitaSimilarTo.title, novitaSimilarTo.year);
};

function sortNovitaSimilarItems(items, sortMode) {
  const list = Array.isArray(items) ? items.slice() : [];
  if (!sortMode || sortMode === 'relevance') return list;
  if (sortMode === 'rating') {
    return list.sort((a, b) => {
      const cntA = Number(a && a.tmdb_vote_count ? a.tmdb_vote_count : 0);
      const cntB = Number(b && b.tmdb_vote_count ? b.tmdb_vote_count : 0);
      const vA = (cntA > 0 && a && a.tmdb_vote != null && Number.isFinite(Number(a.tmdb_vote))) ? Number(a.tmdb_vote) : -1;
      const vB = (cntB > 0 && b && b.tmdb_vote != null && Number.isFinite(Number(b.tmdb_vote))) ? Number(b.tmdb_vote) : -1;
      if (vA === -1 && vB === -1) return 0;
      if (vA === -1) return 1;
      if (vB === -1) return -1;
      if (vB !== vA) return vB - vA;
      return cntB - cntA;
    });
  }
  const getDateKey = (it) => {
    const raw = String((it && (it.release_date || it.first_air_date)) || '').trim();
    if (/^\d{4}-\d{2}-\d{2}$/.test(raw)) return raw;
    if (it && it.anno && /^\d{4}$/.test(String(it.anno))) return `${it.anno}-01-01`;
    return '';
  };
  return list.sort((a, b) => {
    const dA = getDateKey(a);
    const dB = getDateKey(b);
    if (!dA && !dB) return 0;
    if (!dA) return 1;
    if (!dB) return -1;
    return sortMode === 'oldest' ? dA.localeCompare(dB) : dB.localeCompare(dA);
  });
}

window.setNovitaSimilarSort = function(nextSort) {
  const allowed = new Set(['relevance', 'rating', 'newest', 'oldest']);
  novitaSimilarSort = allowed.has(nextSort) ? nextSort : 'relevance';
  const sorted = sortNovitaSimilarItems(novitaSimilarBaseItems, novitaSimilarSort);
  renderNovitaView(sorted, { skipAutoHydrate: true });
  saveCurrentDiscoverState(novitaMediaType);
};

async function loadNovitaSimilar(itemId, title, year) {
  if (appMode !== 'discover' || searchSource !== 'novita') return;
  const reqMediaType = novitaMediaType;
  const reqResultsEl = getDiscoverResultsEl(reqMediaType);
  const reqId = ++novitaRequestId;
  novitaPage = 1;
  novitaTotalPages = 1;
  novitaHasMore = false;
  novitaLoadingMore = false;
  novitaDistChecking = false;
  novitaMode = 'similar';
  novitaLastItems = [];

  reqResultsEl.innerHTML = renderNovitaFilterBoxHtml()
    + renderMilkLoaderPlaceholderHtml({ size: 'lg', label: 'Ricerca titoli simili', percent: null });
  hydrateMilkLoaders(reqResultsEl);

  try {
    const params = new URLSearchParams({
      id: String(itemId),
      media_type: reqMediaType,
      mode: 'discover',
      limit: '20',
    });
    const resp = await fetch(`${API_ENDPOINTS.tmdbRecommendations}?${params.toString()}`);
    const data = await resp.json();
    if (reqId !== novitaRequestId || appMode !== 'discover' || searchSource !== 'novita' || reqMediaType !== novitaMediaType) return;
    if (!resp.ok || data.error) {
      if (data.missing_key) {
        renderMissingApiKeyPrompt('tmdb', data.error);
        return;
      }
      reqResultsEl.innerHTML = renderNovitaFilterBoxHtml()
        + renderNovitaViewHeaderHtml()
        + `<div class="error-msg">${escHtml(data.error || 'Errore caricamento titoli simili')}</div>`;
      return;
    }
    const items = Array.isArray(data.items) ? data.items : [];
    novitaSimilarBaseItems = items.slice();
    novitaTotalResults = items.length;
    novitaHasMore = false;
    const displayItems = sortNovitaSimilarItems(novitaSimilarBaseItems, novitaSimilarSort);
    renderNovitaView(displayItems, { skipAutoHydrate: true });
    discoverStates[reqMediaType].initialized = true;
    saveCurrentDiscoverState(reqMediaType);

    const missingIds = Array.isArray(data.missing_summary_ids) ? data.missing_summary_ids : [];
    if (isTvLikeMediaType(reqMediaType) && missingIds.length > 0) {
      hydrateNovitaTvFilteredSummaries(reqId, reqMediaType, missingIds, '');
    } else if (reqMediaType === 'movie' && missingIds.length > 0) {
      hydrateNovitaMovieSummaries(reqId, missingIds);
    }
  } catch (err) {
    if (reqId !== novitaRequestId || appMode !== 'discover' || searchSource !== 'novita' || reqMediaType !== novitaMediaType) return;
    reqResultsEl.innerHTML = renderNovitaFilterBoxHtml()
      + renderNovitaViewHeaderHtml()
      + `<div class="error-msg">Errore locale: ${escHtml(err.message)}</div>`;
  }
}

window.loadMoreNovita = function() {
  if (novitaLoadingMore || !novitaHasMore) return;
  if (novitaViewKind === 'advanced') {
    loadNovitaAdvanced(true, true);
    return;
  }
  loadNovita(true, true);
};

function getNovitaViewCountText(loading = false) {
  if (loading) return '';
  if (novitaViewKind === 'favorites') {
    const vc = getNovitaVisibleItems().length;
    return `${vc} ${vc === 1 ? 'titolo' : 'titoli'}`;
  }
  if (novitaViewKind === 'similar' && novitaSimilarTo) {
    const vc = getNovitaVisibleItems().length;
    return `${vc} ${vc === 1 ? 'titolo consigliato' : 'titoli consigliati'}`;
  }
  if (novitaViewKind === 'search' && novitaDiscoverSearch) {
    const vc = getNovitaVisibleItems().length;
    return `${vc} ${vc === 1 ? 'risultato' : 'risultati'}`;
  }
  if (novitaViewKind === 'advanced') {
    if (novitaDistribution !== 'both') {
      const visible = getNovitaVisibleItems().length;
      const loaded = novitaLastItems.length;
      return `Mostrati ${visible} di ${loaded} risultati`;
    }
    const tot = Number(novitaTotalResults || novitaLastItems.length);
    return `${tot.toLocaleString('it-IT')} ${tot === 1 ? 'titolo' : 'titoli'}`;
  }
  return getNovitaFilterCountLabel();
}

function formatNovitaAdvancedSummary(params, mtype) {
  const p = params || createEmptyAdvancedParams();
  const parts = [];
  if (normalizeMediaType(mtype || novitaMediaType) === 'movie') {
    if (p.tecnica === 'live') parts.push('Live-action');
    else if (p.tecnica === 'animation') parts.push('Animazione');
  }
  if (p.genres && p.genres.size > 0) {
    const genreList = novitaGenresByType[mtype] || novitaGenresList || [];
    const byId = new Map(genreList.map(g => [String(g.id), String(g.name)]));
    const names = Array.from(p.genres).map(id => byId.get(String(id)) || String(id));
    parts.push(names.join(', '));
  }
  if (p.yearFrom || p.yearTo) {
    if (p.yearFrom && p.yearTo) {
      parts.push(p.yearFrom === p.yearTo ? p.yearFrom : `${p.yearFrom}–${p.yearTo}`);
    } else if (p.yearFrom) {
      parts.push(`dal ${p.yearFrom}`);
    } else {
      parts.push(`fino al ${p.yearTo}`);
    }
  } else if (p.decade) {
    const decEntry = NOVITA_DECADE_OPTIONS.find(([k]) => k === p.decade);
    parts.push(decEntry ? `anni ${decEntry[1]}` : p.decade);
  } else if (p.years && p.years.size > 0) {
    parts.push(Array.from(p.years).sort().join(', '));
  }
  if (p.countries && p.countries.size > 0) {
    parts.push(Array.from(p.countries).join(', '));
  }
  if (p.voteMin || p.voteMax) {
    if (p.voteMin && p.voteMax) parts.push(`voto ${p.voteMin}–${p.voteMax}`);
    else if (p.voteMin) parts.push(`voto ≥ ${p.voteMin}`);
    else parts.push(`voto ≤ ${p.voteMax}`);
  }
  if (p.distribution === 'it') parts.push('In Italia');
  else if (p.distribution === 'foreign') parts.push('Fuori Italia');
  return parts.length > 0 ? parts.join(' · ') : 'Tutto il catalogo';
}

function getNovitaAdvancedSortOptions(mtype) {
  const isTv = isTvLikeMediaType(mtype || novitaMediaType);
  const opts = [
    { value: 'latest', label: 'Da più recente' },
    { value: 'oldest', label: 'Più vecchi' },
    { value: 'rating', label: 'Voto' },
    { value: 'popularity', label: 'Popolarità' },
  ];
  if (isTv) {
    opts.push({ value: 'seasons', label: 'Numero di stagioni' });
    opts.push({ value: 'episodes', label: 'Numero di episodi' });
  }
  return opts;
}

function renderNovitaViewHeaderHtml(options = {}) {
  const countText = getNovitaViewCountText(Boolean(options.loading));
  const isSimilar = novitaViewKind === 'similar' && Boolean(novitaSimilarTo);
  const isAdvanced = novitaViewKind === 'advanced';
  const isTextSearch = novitaViewKind === 'search' && Boolean(novitaDiscoverSearch);

  let refHtml = '';
  let sortHtml = '';

  if (isSimilar) {
    const titleTxt = `${novitaSimilarTo.title}${novitaSimilarTo.year ? ` (${novitaSimilarTo.year})` : ''}`;
    refHtml = `<span class="novita-view-similar-ref">· Simili a <strong>«${escHtml(titleTxt)}»</strong></span>`;
    const simOpts = [
      { value: 'relevance', label: 'Più pertinenti' },
      { value: 'rating', label: 'Voto' },
      { value: 'newest', label: 'Da più recente' },
      { value: 'oldest', label: 'Più vecchi' },
    ].map(o => `<option value="${o.value}"${novitaSimilarSort === o.value ? ' selected' : ''}>${escHtml(o.label)}</option>`).join('');
    sortHtml = `
      <div class="novita-view-sort-wrap">
        <span class="novita-drawer-label-inline">ORDINA PER</span>
        <select class="novita-pill-select novita-sort-select" aria-label="Ordina risultati simili" onchange="setNovitaSimilarSort(this.value)">${simOpts}</select>
      </div>
    `;
  } else if (isAdvanced) {
    const summaryTxt = formatNovitaAdvancedSummary(novitaAdvancedApplied, novitaMediaType);
    const distNote = novitaDistribution !== 'both'
      ? ` <span class="novita-local-filter-note">· Filtro applicato sui risultati caricati</span>`
      : '';
    refHtml = `<span class="novita-view-similar-ref">· Ricerca avanzata: <strong>${escHtml(summaryTxt)}</strong>${distNote}</span>`;
    const advOpts = getNovitaAdvancedSortOptions(novitaMediaType)
      .map(o => `<option value="${o.value}"${novitaAdvancedSort === o.value ? ' selected' : ''}>${escHtml(o.label)}</option>`)
      .join('');
    sortHtml = `
      <div class="novita-view-sort-wrap">
        <span class="novita-drawer-label-inline">ORDINA PER</span>
        <select class="novita-pill-select novita-sort-select" aria-label="Ordina ricerca avanzata" onchange="setNovitaAdvancedSort(this.value)">${advOpts}</select>
      </div>
    `;
  } else if (isTextSearch) {
    refHtml = `<span class="novita-view-similar-ref">· Cerca: <strong>${escHtml(novitaDiscoverSearch.personName || `«${novitaDiscoverSearch.query}»`)}</strong>${novitaDiscoverSearch.personRole ? ` (${escHtml(novitaDiscoverSearch.personRole)})` : ''}</span>`;
  }

  return `
    <div class="novita-view-header">
      <div class="novita-view-title-group">
        <span class="novita-view-count-label">Titoli trovati:</span>
        <span class="novita-view-subtitle">${escHtml(countText)}</span>
        ${refHtml}
      </div>
      ${sortHtml}
    </div>
  `;
}

function syncNovitaSearchModalContent() {
  if (!resultsEl) return;
  const modal = resultsEl.querySelector('.novita-search-modal');
  if (!modal) return;
  const card = modal.querySelector('.novita-modal-card');
  if (card) {
    card.outerHTML = buildNovitaSearchModalCardHtml();
    hydrateMilkLoaders(modal);
  }
}

window.openNovitaAdvancedView = function() {
  if (!novitaSearchOpen) return;
  novitaAdvancedDraft = cloneAdvancedParams(novitaAdvancedApplied);
  novitaSearchModalView = 'advanced';
  syncNovitaSearchModalContent();
};

window.backToNovitaTextSearch = function() {
  if (!novitaSearchOpen) return;
  novitaSearchModalView = 'text';
  syncNovitaSearchModalContent();
  const inp = resultsEl ? resultsEl.querySelector('.novita-search-modal .novita-search-input') : null;
  if (inp) setTimeout(() => inp.focus(), 10);
};

window.resetNovitaAdvancedDraft = function() {
  novitaAdvancedDraft = createEmptyAdvancedParams();
  syncNovitaSearchModalContent();
};

window.toggleNovitaAdvDraftGenre = function(idStr) {
  const key = String(idStr);
  if (novitaAdvancedDraft.genres.has(key)) novitaAdvancedDraft.genres.delete(key);
  else novitaAdvancedDraft.genres.add(key);
  syncNovitaSearchModalContent();
};

window.toggleNovitaAdvDraftYear = function(yrStr) {
  const key = String(yrStr);
  novitaAdvancedDraft.decade = '';
  novitaAdvancedDraft.yearFrom = '';
  novitaAdvancedDraft.yearTo = '';
  if (novitaAdvancedDraft.years.has(key)) novitaAdvancedDraft.years.delete(key);
  else novitaAdvancedDraft.years.add(key);
  syncNovitaSearchModalContent();
};

window.toggleNovitaAdvDraftDecade = function(decadeKey) {
  const key = String(decadeKey || '').toLowerCase();
  novitaAdvancedDraft.years.clear();
  novitaAdvancedDraft.yearFrom = '';
  novitaAdvancedDraft.yearTo = '';
  novitaAdvancedDraft.decade = (novitaAdvancedDraft.decade === key) ? '' : key;
  syncNovitaSearchModalContent();
};

window.setNovitaAdvDraftYearRange = function() {
  const fromEl = resultsEl ? resultsEl.querySelector('[data-novita-adv="year-from"]') : null;
  const toEl = resultsEl ? resultsEl.querySelector('[data-novita-adv="year-to"]') : null;
  novitaAdvancedDraft.yearFrom = fromEl ? fromEl.value : '';
  novitaAdvancedDraft.yearTo = toEl ? toEl.value : '';
  if (novitaAdvancedDraft.yearFrom || novitaAdvancedDraft.yearTo) {
    novitaAdvancedDraft.years.clear();
    novitaAdvancedDraft.decade = '';
  }
  syncNovitaSearchModalContent();
};

window.toggleNovitaAdvDraftCountry = function(code) {
  const key = String(code).toUpperCase();
  if (novitaAdvancedDraft.countries.has(key)) novitaAdvancedDraft.countries.delete(key);
  else novitaAdvancedDraft.countries.add(key);
  syncNovitaSearchModalContent();
};

window.setNovitaAdvDraftVoteRange = function() {
  const minEl = resultsEl ? resultsEl.querySelector('[data-novita-adv="vote-min"]') : null;
  const maxEl = resultsEl ? resultsEl.querySelector('[data-novita-adv="vote-max"]') : null;
  novitaAdvancedDraft.voteMin = minEl ? minEl.value : '';
  novitaAdvancedDraft.voteMax = maxEl ? maxEl.value : '';
};

window.setNovitaAdvDraftDistribution = function(nextDist) {
  const val = (nextDist === 'it' || nextDist === 'foreign') ? nextDist : 'both';
  novitaAdvancedDraft.distribution = val;
  syncNovitaSearchModalContent();
};

window.setNovitaAdvDraftTecnica = function(nextTecnica) {
  const val = (nextTecnica === 'live' || nextTecnica === 'animation') ? nextTecnica : 'all';
  novitaAdvancedDraft.tecnica = val;
  syncNovitaSearchModalContent();
};

window.submitNovitaAdvancedSearch = function() {
  novitaAdvancedApplied = cloneAdvancedParams(novitaAdvancedDraft);
  novitaAdvancedSort = 'latest';
  novitaDistribution = novitaAdvancedApplied.distribution;
  novitaViewKind = 'advanced';
  novitaActivePreset = '';
  novitaSimilarTo = null;
  novitaSimilarBaseItems = [];
  novitaDiscoverSearch = null;
  closeNovitaSearchPopover();
  loadNovitaAdvanced(false, false);
};

window.setNovitaAdvancedSort = function(nextSort) {
  const allowed = new Set(getNovitaAdvancedSortOptions(novitaMediaType).map(o => o.value));
  novitaAdvancedSort = allowed.has(nextSort) ? nextSort : 'latest';
  if (isTvLikeMediaType(novitaMediaType) && (novitaAdvancedSort === 'seasons' || novitaAdvancedSort === 'episodes')) {
    sortNovitaTvLoadedByMetric(novitaAdvancedSort);
    saveCurrentDiscoverState(novitaMediaType);
    return;
  }
  loadNovitaAdvanced(true, false);
};

function buildNovitaAdvancedQueryParams(reqMediaType, targetPage) {
  const p = novitaAdvancedApplied || createEmptyAdvancedParams();
  const params = new URLSearchParams();
  params.set('media_type', reqMediaType);
  params.set('preset', 'advanced');
  params.set('page', String(targetPage));
  const sortVal = novitaAdvancedSort || 'latest';
  if (sortVal !== 'seasons' && sortVal !== 'episodes') {
    params.set('sort_by', sortVal);
  } else {
    params.set('sort_by', 'latest');
  }
  if (reqMediaType === 'movie' && (p.tecnica === 'live' || p.tecnica === 'animation')) {
    params.set('tecnica', p.tecnica);
  }
  if (p.genres && p.genres.size > 0) params.set('genres', Array.from(p.genres).join(','));
  if (p.yearFrom) params.set('year_from', p.yearFrom);
  if (p.yearTo) params.set('year_to', p.yearTo);
  if (!p.yearFrom && !p.yearTo && p.decade) params.set('decade', p.decade);
  if (!p.yearFrom && !p.yearTo && !p.decade && p.years && p.years.size > 0) {
    params.set('years', Array.from(p.years).join(','));
  }
  if (p.voteMin) params.set('vote_min', p.voteMin);
  if (p.voteMax) params.set('vote_max', p.voteMax);
  if (p.countries && p.countries.size > 0) params.set('countries', Array.from(p.countries).join(','));
  return params;
}

async function loadNovitaAdvanced(keepScroll = false, append = false) {
  if (appMode !== 'discover' || searchSource !== 'novita') return;
  const reqMediaType = novitaMediaType;
  const reqResultsEl = getDiscoverResultsEl(reqMediaType);
  const reqId = ++novitaRequestId;
  const targetPage = append ? (novitaPage + 1) : 1;
  const params = buildNovitaAdvancedQueryParams(reqMediaType, targetPage);

  if (append) {
    novitaLoadingMore = true;
    const moreWrap = reqResultsEl.querySelector('#novitaLoadMoreWrap');
    const moreBtn = reqResultsEl.querySelector('#novitaLoadMoreBtn');
    if (moreWrap) {
      createMilkLoader(moreWrap, { size: 'sm', label: 'Caricamento altri titoli', percent: null });
    } else if (moreBtn) {
      moreBtn.disabled = true;
    }
  } else {
    novitaPage = 1;
    novitaHasMore = false;
    novitaTmdbTotalResults = 0;
    novitaCapped = false;
    novitaDistChecking = false;
    novitaDistPercent = null;
    novitaDistLabel = 'Verifica piattaforme';
    novitaDistAppendMode = false;
    reqResultsEl.innerHTML = renderNovitaFilterBoxHtml({ loading: true })
      + renderMilkLoaderPlaceholderHtml({ size: 'lg', label: 'Ricerca nel catalogo', percent: null });
    hydrateMilkLoaders(reqResultsEl);
  }

  try {
    const resp = await fetch(`${API_ENDPOINTS.tmdbNovita}?${params.toString()}`);
    const data = await resp.json();
    if (reqId !== novitaRequestId || appMode !== 'discover' || searchSource !== 'novita' || reqMediaType !== novitaMediaType) return;
    if (!resp.ok || data.error) {
      if (data.missing_key) {
        renderMissingApiKeyPrompt('tmdb', data.error);
        return;
      }
      if (!append) {
        reqResultsEl.innerHTML = renderNovitaFilterBoxHtml() + renderNovitaViewHeaderHtml() + `<div class="error-msg">${escHtml(data.error || 'Errore ricerca avanzata')}</div>`;
      }
      return;
    }
    if (Array.isArray(data.genres) && data.genres.length > 0) {
      novitaGenresByType[reqMediaType] = data.genres;
      novitaGenresList = data.genres;
    }
    novitaMode = 'filtered';
    novitaSortBy = data.sort_by || '';
    novitaPage = Number(data.page || targetPage);
    novitaTotalPages = Number(data.total_pages || 1);
    novitaTotalResults = Number(data.total_results || 0);
    novitaTmdbTotalResults = 0;
    novitaCapped = false;
    novitaHasMore = Boolean(data.has_more);

    const newItems = Array.isArray(data.items) ? data.items : [];
    const missingIds = Array.isArray(data.missing_summary_ids) ? data.missing_summary_ids : [];
    let combined;
    if (append) {
      const existingIds = new Set(novitaLastItems.filter(it => it && it.id != null).map(it => String(it.id)));
      const appendOnly = newItems.filter(it => it == null || it.id == null || !existingIds.has(String(it.id)));
      combined = novitaLastItems.concat(appendOnly);
    } else {
      combined = newItems;
    }
    novitaLoadingMore = false;

    if (isTvLikeMediaType(reqMediaType) && (novitaAdvancedSort === 'seasons' || novitaAdvancedSort === 'episodes')) {
      sortNovitaItemsByMetric(combined, novitaAdvancedSort);
    }

    if (novitaDistribution !== 'both') {
      novitaLastItems = combined;
      discoverStates[reqMediaType].initialized = true;
      saveCurrentDiscoverState(reqMediaType);
      if (!keepScroll && !append) window.scrollTo({ top: 0, behavior: 'smooth' });

      if (isTvLikeMediaType(reqMediaType)) {
        hydrateNovitaTvFilteredSummaries(reqId, reqMediaType, missingIds, (novitaAdvancedSort === 'seasons' || novitaAdvancedSort === 'episodes') ? novitaAdvancedSort : '');
      } else if (reqMediaType === 'movie' && missingIds.length > 0) {
        hydrateNovitaMovieSummaries(reqId, missingIds);
      }

      applyNovitaDistributionOnLoadedItems({ append });
    } else {
      renderNovitaView(combined, { skipAutoHydrate: true });
      discoverStates[reqMediaType].initialized = true;
      saveCurrentDiscoverState(reqMediaType);
      if (!keepScroll && !append) window.scrollTo({ top: 0, behavior: 'smooth' });

      if (isTvLikeMediaType(reqMediaType)) {
        hydrateNovitaTvFilteredSummaries(reqId, reqMediaType, missingIds, (novitaAdvancedSort === 'seasons' || novitaAdvancedSort === 'episodes') ? novitaAdvancedSort : '');
      } else if (reqMediaType === 'movie' && missingIds.length > 0) {
        hydrateNovitaMovieSummaries(reqId, missingIds);
      }
    }
  } catch (err) {
    novitaLoadingMore = false;
    if (reqId !== novitaRequestId || appMode !== 'discover' || searchSource !== 'novita' || reqMediaType !== novitaMediaType) return;
    if (!append) {
      reqResultsEl.innerHTML = renderNovitaFilterBoxHtml() + renderNovitaViewHeaderHtml() + `<div class="error-msg">Errore locale: ${escHtml(err.message)}</div>`;
    }
  }
}

function buildNovitaSearchModalCardHtml() {
  const isAdvanced = novitaSearchModalView === 'advanced';
  const searchPlaceholder = isTvLikeMediaType(novitaMediaType)
    ? 'Cerca per titolo, creatore/regista o attore/trice…'
    : 'Cerca per titolo, regista o attore/trice…';

  if (!isAdvanced) {
    return `
      <div class="novita-modal-card" onclick="event.stopPropagation()">
        <div class="novita-modal-header">
          <h3 class="novita-modal-title">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="11" cy="11" r="8"></circle><line x1="21" y1="21" x2="16.65" y2="16.65"></line></svg>
            <span>CERCA IN SFOGLIA E VEDI</span>
          </h3>
          <button type="button" class="novita-modal-close" aria-label="Chiudi" onclick="closeNovitaSearchPopover(false)">×</button>
        </div>
        <div class="novita-modal-body">
          <div class="novita-search-bar">
            <input type="text" class="novita-similar-input novita-search-input" placeholder="${escHtml(searchPlaceholder)}" oninput="onNovitaSearchInput(this.value)" onkeydown="onNovitaSearchKeydown(event, this.value)" autocomplete="off" />
            <button type="button" class="novita-search-submit-btn" onclick="submitNovitaSearchFromModal()">Cerca</button>
          </div>
          <div class="novita-similar-list novita-search-list"></div>
          <div class="novita-search-adv-trigger-row">
            <button type="button" class="novita-search-adv-trigger-btn" onclick="openNovitaAdvancedView()">
              <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><line x1="4" y1="6" x2="20" y2="6"></line><line x1="4" y1="12" x2="20" y2="12"></line><line x1="4" y1="18" x2="20" y2="18"></line><circle cx="9" cy="6" r="2" fill="var(--surface-soft)"></circle><circle cx="15" cy="12" r="2" fill="var(--surface-soft)"></circle><circle cx="10" cy="18" r="2" fill="var(--surface-soft)"></circle></svg>
              <span>Ricerca avanzata</span>
            </button>
          </div>
        </div>
      </div>
    `;
  }

  const d = novitaAdvancedDraft || createEmptyAdvancedParams();
  const makeGenrePill = (g) => {
    const idStr = String(g.id);
    const active = d.genres.has(idStr) ? ' active' : '';
    return `<button type="button" class="novita-filter-chip${active}" onclick="toggleNovitaAdvDraftGenre('${escHtml(idStr)}')">${escHtml(g.name)}</button>`;
  };

  let genreRowsHtml = '';
  const filteredGenresList = Array.isArray(novitaGenresList)
    ? novitaGenresList.filter(g => String(g && g.id) !== '16')
    : [];
  if (filteredGenresList.length === 0) {
    genreRowsHtml = `<div class="novita-chip-row">${renderMilkLoaderPlaceholderHtml({ size: 'sm', layout: 'inline', label: 'Caricamento generi', percent: null })}</div>`;
  } else if (isTvLikeMediaType(novitaMediaType)) {
    const mainGenres = filteredGenresList.filter(g => !NOVITA_TV_FORMAT_GENRE_SET.has(String(g.id)));
    const formatById = new Map(
      filteredGenresList
        .filter(g => NOVITA_TV_FORMAT_GENRE_SET.has(String(g.id)))
        .map(g => [String(g.id), g])
    );
    const formatGenres = NOVITA_TV_FORMAT_GENRE_IDS.map(id => formatById.get(id)).filter(Boolean);
    const row1Genres = mainGenres.slice(0, 8);
    const row2MainGenres = mainGenres.slice(8);
    const formatBlockHtml = formatGenres.length > 0
      ? `<span class="novita-format-divider" aria-hidden="true"></span><span class="novita-format-label">FORMAT TV:</span>${formatGenres.map(makeGenrePill).join('')}`
      : '';
    genreRowsHtml = `
      <div class="novita-chip-row">${row1Genres.map(makeGenrePill).join('')}</div>
      <div class="novita-chip-row novita-chip-row-tv-second">${row2MainGenres.map(makeGenrePill).join('')}${formatBlockHtml}</div>
    `;
  } else {
    const splitIdx = Math.ceil(filteredGenresList.length / 2);
    const row1Genres = filteredGenresList.slice(0, splitIdx);
    const row2Genres = filteredGenresList.slice(splitIdx);
    genreRowsHtml = `
      <div class="novita-chip-row">${row1Genres.map(makeGenrePill).join('')}</div>
      ${row2Genres.length > 0 ? `<div class="novita-chip-row">${row2Genres.map(makeGenrePill).join('')}</div>` : ''}
    `;
  }

  const yearPills = getNovitaYearOptions().map(y => {
    const active = d.years.has(y) ? ' active' : '';
    return `<button type="button" class="novita-filter-chip${active}" onclick="toggleNovitaAdvDraftYear('${y}')">${y}</button>`;
  }).join('');

  const decadePills = NOVITA_DECADE_OPTIONS.map(([key, label]) => {
    const active = d.decade === key ? ' active' : '';
    return `<button type="button" class="novita-filter-chip${active}" onclick="toggleNovitaAdvDraftDecade('${key}')">${escHtml(label)}</button>`;
  }).join('');

  const buildYearSelectOpts = (selectedVal, ascending) => {
    const maxYear = Math.max(2026, new Date().getFullYear());
    let h = '<option value="">Tutti</option>';
    if (ascending) {
      for (let y = 1900; y <= maxYear; y++) {
        const ys = String(y);
        h += `<option value="${ys}"${String(selectedVal) === ys ? ' selected' : ''}>${ys}</option>`;
      }
    } else {
      for (let y = maxYear; y >= 1900; y--) {
        const ys = String(y);
        h += `<option value="${ys}"${String(selectedVal) === ys ? ' selected' : ''}>${ys}</option>`;
      }
    }
    return h;
  };

  const primaryCodes = new Set(NOVITA_COUNTRY_OPTIONS.map(([code]) => code));
  const makeCountryPill = ([code, label], forceActive = false) => {
    const active = (forceActive || d.countries.has(code)) ? ' active' : '';
    return `<button type="button" class="novita-filter-chip${active}" onclick="toggleNovitaAdvDraftCountry('${code}')">${escHtml(label)} (${code})</button>`;
  };
  const countryRow1Pills = NOVITA_COUNTRY_OPTIONS.slice(0, 5).map(entry => makeCountryPill(entry)).join('');
  const countryRow2Pills = NOVITA_COUNTRY_OPTIONS.slice(5).map(entry => makeCountryPill(entry)).join('');
  const extraSelectedPills = NOVITA_EXTRA_COUNTRY_OPTIONS
    .filter(([code]) => d.countries.has(code) && !primaryCodes.has(code))
    .map(entry => makeCountryPill(entry, true))
    .join('');
  const extraMenuItems = NOVITA_EXTRA_COUNTRY_OPTIONS.map(([code, label]) => {
    const active = d.countries.has(code) ? ' active' : '';
    return `<button type="button" class="country-more-item${active}" onclick="toggleNovitaAdvDraftCountry('${code}')">${escHtml(label)} (${code})</button>`;
  }).join('');
  const countryMoreHtml = `
    <span class="country-more-wrap">
      <button type="button" class="novita-country-more-btn" onclick="toggleNovitaCountryMenu(event)">+ Altri paesi ▾</button>
      <div class="country-more-menu" onclick="event.stopPropagation()">
        ${extraMenuItems}
      </div>
    </span>
  `;

  const voteOpts = (selectedVal, placeholder) => {
    let h = `<option value="">${placeholder}</option>`;
    for (let v = 1; v <= 10; v += 0.5) {
      const vs = v.toFixed(1);
      h += `<option value="${vs}"${String(selectedVal) === vs ? ' selected' : ''}>${vs}</option>`;
    }
    return h;
  };

  const distBtn = (val, label) => {
    const active = d.distribution === val ? ' active' : '';
    return `<button type="button" class="novita-dist-btn${active}" onclick="setNovitaAdvDraftDistribution('${val}')">${label}</button>`;
  };

  const tecnicaBtn = (val, label) => {
    const active = (d.tecnica || 'all') === val ? ' active' : '';
    return `<button type="button" class="novita-dist-btn${active}" onclick="setNovitaAdvDraftTecnica('${val}')">${label}</button>`;
  };
  const tecnicaRowHtml = novitaMediaType === 'movie'
    ? `
        <div class="novita-tecnica-row">
          <span class="novita-drawer-label-inline">TECNICA</span>
          <div class="novita-dist-segmented" role="group" aria-label="Filtro tecnica film">
            ${tecnicaBtn('all', 'Tutte')}
            ${tecnicaBtn('live', 'Live-action')}
            ${tecnicaBtn('animation', 'Animazione')}
          </div>
        </div>
      `
    : '';

  const advTitle = novitaMediaType === 'anime'
    ? 'RICERCA AVANZATA · ANIME'
    : (novitaMediaType === 'tv' ? 'RICERCA AVANZATA · SERIE TV' : 'RICERCA AVANZATA · FILM');

  return `
    <div class="novita-modal-card is-filters" onclick="event.stopPropagation()">
      <div class="novita-modal-header">
        <h3 class="novita-modal-title">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><line x1="4" y1="6" x2="20" y2="6"></line><line x1="4" y1="12" x2="20" y2="12"></line><line x1="4" y1="18" x2="20" y2="18"></line><circle cx="9" cy="6" r="2" fill="var(--surface-soft)"></circle><circle cx="15" cy="12" r="2" fill="var(--surface-soft)"></circle><circle cx="10" cy="18" r="2" fill="var(--surface-soft)"></circle></svg>
          <span>${escHtml(advTitle)}</span>
        </h3>
        <button type="button" class="novita-modal-close" aria-label="Chiudi" onclick="closeNovitaSearchPopover(false)">×</button>
      </div>
      <div class="novita-modal-body is-filters">
        <div class="novita-drawer-band novita-drawer-genres">
          ${tecnicaRowHtml}
          <div class="novita-drawer-label">GENERE</div>
          <div class="novita-genre-rows">
            ${genreRowsHtml}
          </div>
        </div>
        <div class="novita-drawer-two-col">
          <div class="novita-drawer-col novita-drawer-col-year">
            <div class="novita-drawer-label">ANNO</div>
            <div class="novita-col-rows">
              <div class="novita-chip-row">${yearPills}</div>
              <div class="novita-chip-row">${decadePills}</div>
              <div class="novita-year-range-row">
                <label class="novita-select-inline">Da
                  <select data-novita-adv="year-from" class="novita-pill-select" onchange="setNovitaAdvDraftYearRange()">${buildYearSelectOpts(d.yearFrom, true)}</select>
                </label>
                <label class="novita-select-inline">A
                  <select data-novita-adv="year-to" class="novita-pill-select" onchange="setNovitaAdvDraftYearRange()">${buildYearSelectOpts(d.yearTo, false)}</select>
                </label>
              </div>
            </div>
          </div>
          <div class="novita-drawer-col novita-drawer-col-country">
            <div class="novita-drawer-label">PAESE</div>
            <div class="novita-col-rows">
              <div class="novita-chip-row">${countryRow1Pills}</div>
              <div class="novita-chip-row">${countryRow2Pills}${extraSelectedPills}</div>
              <div class="novita-country-more-row">${countryMoreHtml}</div>
            </div>
          </div>
        </div>
      </div>
      <div class="novita-drawer-footer">
        <div class="novita-adv-footer-bar">
          <div class="novita-adv-footer-left">
            <div class="novita-footer-group">
              <span class="novita-drawer-label-inline">VALUTAZIONE</span>
              <label class="novita-select-inline">Da
                <select data-novita-adv="vote-min" class="novita-pill-select" onchange="setNovitaAdvDraftVoteRange()">${voteOpts(d.voteMin, 'Min')}</select>
              </label>
              <label class="novita-select-inline">a
                <select data-novita-adv="vote-max" class="novita-pill-select" onchange="setNovitaAdvDraftVoteRange()">${voteOpts(d.voteMax, 'Max')}</select>
              </label>
            </div>
            <span class="novita-footer-divider" aria-hidden="true"></span>
            <div class="novita-footer-group">
              <span class="novita-drawer-label-inline">DISTRIBUZIONE</span>
              <div class="novita-dist-segmented" role="group" aria-label="Filtro distribuzione">
                ${distBtn('both', 'Entrambe')}
                ${distBtn('it', 'In Italia')}
                ${distBtn('foreign', 'Fuori Italia')}
              </div>
            </div>
          </div>
          <div class="novita-adv-footer-actions">
            <button type="button" class="novita-adv-back-btn" onclick="backToNovitaTextSearch()">← Torna a Cerca</button>
            <button type="button" class="novita-adv-reset-btn" onclick="resetNovitaAdvancedDraft()">Azzera</button>
            <button type="button" class="novita-adv-submit-btn" onclick="submitNovitaAdvancedSearch()">Cerca</button>
          </div>
        </div>
      </div>
    </div>
  `;
}

function renderNovitaFilterBoxHtml(options = {}) {
  const presets = getNovitaPresets(novitaMediaType);

  const presetPillsHtml = presets.map(p => {
    const isActive = novitaViewKind === 'preset' && !novitaSimilarTo && !novitaDiscoverSearch && (novitaActivePreset === p.key || (!novitaActivePreset && p.key === 'latest'));
    return `<button type="button" class="novita-preset-pill${isActive ? ' active' : ''}" onclick="selectNovitaPreset('${p.key}')">${escHtml(p.label)}</button>`;
  }).join('');
  const favCount = getFavoriteCount(novitaMediaType);
  const favPillHtml = favCount > 0
    ? `<button type="button" class="novita-preset-pill is-favorites${novitaViewKind === 'favorites' ? ' active' : ''}" data-fav-pill-type="${escHtml(novitaMediaType)}" onclick="selectNovitaFavorites()"><span class="fav-pill-star" aria-hidden="true">★</span> Preferiti (${favCount})</button>`
    : '';

  const similarActiveCls = (novitaViewKind === 'similar' || Boolean(novitaSimilarTo)) ? ' active' : '';
  const searchActiveCls = (novitaViewKind === 'search' || novitaViewKind === 'advanced' || Boolean(novitaDiscoverSearch)) ? ' active' : '';
  const similarPlaceholder = novitaMediaType === 'anime'
    ? 'Parti da un anime che conosci…'
    : (novitaMediaType === 'tv'
      ? 'Parti da una serie TV che conosci…'
      : 'Parti da un film che conosci…');

  const discoverBarHtml = `
    <div class="novita-discover-bar">
      <div class="novita-presets-row" role="group" aria-label="Spunti rapidi">
        ${presetPillsHtml}${favPillHtml}
      </div>
      <span class="novita-bar-divider" aria-hidden="true"></span>
      <div class="novita-tools-row">
        <div class="novita-similar-wrap novita-similar-only-wrap">
          <button type="button" class="novita-tool-btn novita-tool-similar${similarActiveCls}" aria-haspopup="dialog" aria-expanded="${novitaSimilarOpen ? 'true' : 'false'}" onclick="toggleNovitaSimilarPopover(event)">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3l1.9 4.6L18.5 9.5l-4.6 1.9L12 16l-1.9-4.6L5.5 9.5l4.6-1.9L12 3z"></path><path d="M19 15l.9 2.1L22 18l-2.1.9L19 21l-.9-2.1L16 18l2.1-.9L19 15z"></path></svg>
            <span>Simili a…</span>
          </button>
        </div>
        <div class="novita-similar-wrap novita-search-wrap">
          <button type="button" class="novita-tool-btn novita-tool-search${searchActiveCls}" aria-haspopup="dialog" aria-expanded="${novitaSearchOpen ? 'true' : 'false'}" onclick="toggleNovitaSearchPopover(event)">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="11" cy="11" r="8"></circle><line x1="21" y1="21" x2="16.65" y2="16.65"></line></svg>
            <span>Cerca</span>
          </button>
        </div>
      </div>
    </div>
  `;

  const similarModalHtml = `
    <div class="novita-modal-backdrop novita-similar-modal${novitaSimilarOpen ? ' open' : ''}" role="dialog" aria-modal="true" aria-label="Simili a…" onmousedown="onNovitaModalBackdropMouseDown(event, 'similar')" onclick="onNovitaModalBackdropClick(event, 'similar')">
      <div class="novita-modal-card" onclick="event.stopPropagation()">
        <div class="novita-modal-header">
          <h3 class="novita-modal-title">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3l1.9 4.6L18.5 9.5l-4.6 1.9L12 16l-1.9-4.6L5.5 9.5l4.6-1.9L12 3z"></path><path d="M19 15l.9 2.1L22 18l-2.1.9L19 21l-.9-2.1L16 18l2.1-.9L19 15z"></path></svg>
            <span>SIMILI A…</span>
          </h3>
          <button type="button" class="novita-modal-close" aria-label="Chiudi" onclick="closeNovitaSimilarPopover(false)">×</button>
        </div>
        <div class="novita-modal-body">
          <input type="text" class="novita-similar-input" placeholder="${escHtml(similarPlaceholder)}" oninput="onNovitaSimilarInput(this.value)" autocomplete="off" />
          <div class="novita-similar-list"></div>
        </div>
      </div>
    </div>
  `;

  const searchModalHtml = `
    <div class="novita-modal-backdrop novita-search-modal${novitaSearchOpen ? ' open' : ''}" role="dialog" aria-modal="true" aria-label="Cerca in Sfoglia e vedi" onmousedown="onNovitaModalBackdropMouseDown(event, 'search')" onclick="onNovitaModalBackdropClick(event, 'search')">
      ${buildNovitaSearchModalCardHtml()}
    </div>
  `;

  return `
    ${discoverBarHtml}
    ${similarModalHtml}
    ${searchModalHtml}
  `;
}

function getNovitaFilterCountLabel() {
  if (novitaDistribution !== 'both') {
    const visible = getNovitaVisibleItems().length;
    const loaded = novitaLastItems.length;
    return `Mostrati ${visible} di ${loaded} risultati`;
  }
  if (novitaMode === 'filtered' || novitaMode === 'preset') {
    const tot = Number(novitaTotalResults || novitaLastItems.length);
    const baseLabel = `${tot.toLocaleString('it-IT')} ${tot === 1 ? 'titolo' : 'titoli'}`;
    return isNovitaShuffleActive() ? `${baseLabel} · ordine casuale` : baseLabel;
  }
  if (novitaLastItems.length === 0) return '0 titoli';
  if (isTvLikeMediaType(novitaMediaType)) {
    const shown = novitaLastItems.length;
    const tmdbTot = Number(novitaTmdbTotalResults || 0);
    if (novitaCapped && tmdbTot > shown) {
      return `${shown} titoli (su ${tmdbTot.toLocaleString('it-IT')} negli ultimi 30 gg) · ordinati per ultimo episodio`;
    }
    return `${shown} ${shown === 1 ? 'titolo' : 'titoli'} · ordinati per ultimo episodio`;
  }
  return `${novitaLastItems.length} titoli · ordinati per data di uscita`;
}

function evaluateNovitaDistributionForItem(item) {
  if (novitaDistribution === 'both') return true;
  const sig = getEnabledAutoServicesSignature();
  if (!sig || !item) return false;
  const explicitType = normalizeMediaType(item.media_type || novitaMediaType || 'movie');
  const norm = normalizzaDatiStreaming(item, explicitType);
  const cached = getCachedStreamingBadges(norm, sig);
  if (!cached.hit) return null; // unknown yet
  const entry = Array.isArray(cached.entry)
    ? { available: cached.entry, foreign_availability: [] }
    : (cached.entry || { available: [], foreign_availability: [] });
  const rawList = Array.isArray(entry.available) ? entry.available : [];
  const enabledAll = rawList.filter(b => b && isAllowedStreamingBadgeKey(String(b.key || '')) && isStreamingPlatformEnabled(b.key));
  const enabledIt = enabledAll.filter(b => !String(b.key || '').startsWith('tmdb_foreign_'));
  const enabledForeignCustom = enabledAll.filter(b => String(b.key || '').startsWith('tmdb_foreign_'));
  const foreignList = Array.isArray(entry.foreign_availability) ? entry.foreign_availability : [];
  if (novitaDistribution === 'it') return enabledIt.length > 0;
  if (novitaDistribution === 'foreign') return enabledIt.length === 0 && (foreignList.length > 0 || enabledForeignCustom.length > 0);
  return true;
}

function getNovitaVisibleItems() {
  if (novitaDistribution === 'both') return novitaLastItems;
  return novitaLastItems.filter(it => evaluateNovitaDistributionForItem(it) === true);
}

function buildNovitaMetaInnerHtml(f, options = {}) {
  const isTv = isTvLikeMediaType(f.media_type || novitaMediaType);
  const rows = [];
  if (isTv) {
    if (f.last_episode_air_date) {
      rows.push(`<div class="novita-card-meta-row"><strong>Ultimo episodio:</strong> ${escHtml(formatDateItalianLong(f.last_episode_air_date))}</div>`);
    }
    if (f.generi) {
      rows.push(`<div class="novita-card-meta-row"><strong>Genere:</strong> ${escHtml(f.generi)}</div>`);
    }
    const durTxt = formatRuntimeMinutes(f.durata_min);
    if (durTxt) {
      rows.push(`<div class="novita-card-meta-row"><strong>Durata:</strong> ${escHtml(durTxt)}</div>`);
    }
    if (f.paese) {
      rows.push(`<div class="novita-card-meta-row"><strong>Paese di produzione:</strong> ${escHtml(f.paese)}</div>`);
    }
  } else {
    if (f.release_date) {
      rows.push(`<div class="novita-card-meta-row"><strong>Data di uscita:</strong> ${escHtml(formatDateItalianLong(f.release_date))}</div>`);
    } else if (f.anno) {
      rows.push(`<div class="novita-card-meta-row"><strong>Data di uscita:</strong> ${escHtml(String(f.anno))}</div>`);
    }
    if (f.generi) {
      rows.push(`<div class="novita-card-meta-row"><strong>Genere:</strong> ${escHtml(f.generi)}</div>`);
    }
    if (f.regista) {
      rows.push(`<div class="novita-card-meta-row"><strong>Regista:</strong> ${escHtml(f.regista)}</div>`);
    }
    const durTxt = formatRuntimeMinutes(f.durata_min);
    if (durTxt) {
      rows.push(`<div class="novita-card-meta-row"><strong>Durata:</strong> ${escHtml(durTxt)}</div>`);
    }
    if (f.paese) {
      rows.push(`<div class="novita-card-meta-row"><strong>Paese di produzione:</strong> ${escHtml(f.paese)}</div>`);
    }
  }
  const seasonsBadgeNovita = isTv ? renderCardSeasonsBadgeHtml(f, options) : '';
  const metaHtml = rows.length ? `<div class="novita-card-meta-list">${rows.join('')}</div>` : '';
  const seasonsHtml = seasonsBadgeNovita ? `<div class="novita-card-seasons-row">${seasonsBadgeNovita}</div>` : '';
  return { rows, seasonsBadgeNovita, html: metaHtml + seasonsHtml };
}

function buildNovitaCardHtml(f, key, options = {}) {
  currentItemsMap[key] = f;
  const resolvedMtype = resolveItemMediaType(f, key);
  const isTv = isTvLikeMediaType(resolvedMtype);
  const tvId = isTv ? getNumericTvId(f) : null;
  const movieId = !isTv && f.id ? Number(f.id) : null;
  const favTmdbId = getItemTmdbId(f);
  const favCardAttr = favTmdbId ? ` data-fav-card-key="${escHtml(`${resolvedMtype}:${favTmdbId}`)}"` : '';
  const favStarHtml = renderFavoriteStarButtonHtml(f, key, false);
  const posterHtml = f.poster_url
    ? `<img class="unified-poster" src="${escHtml(f.poster_url)}" alt="${escHtml(f.titolo_it || '')}" loading="lazy" />`
    : '';
  const metaInfo = buildNovitaMetaInnerHtml(f, options);
  const overviewHtml = f.recensione
    ? `<div class="novita-card-synopsis"><strong>Sinossi:</strong> ${escHtml(f.recensione)}</div>`
    : '';
  const idAttr = tvId
    ? ` data-tv-id="${escHtml(tvId)}"`
    : (movieId ? ` data-movie-id="${escHtml(movieId)}"` : '');
  return `
      <article class="card unified-card novita-card" data-item-key="${escHtml(key)}"${idAttr}${favCardAttr} onclick="openCardFromList('${key}')">
        <div class="unified-card-layout">
          ${posterHtml}
          <div class="unified-card-main">
            <h2 class="film-title novita-card-title">${escHtml(f.titolo_it || '(Senza titolo)')}${favStarHtml ? `&#160;${favStarHtml}` : ''}</h2>
            <div class="novita-card-actions" onclick="event.stopPropagation()">${renderStreamingActionButtonsHtml(key, true)}</div>
            <div id="cardStream_${key}" onclick="event.stopPropagation()"></div>
            <div class="novita-meta-slot">${metaInfo.html}</div>
            ${overviewHtml}
          </div>
        </div>
      </article>
    `;
}

function updateNovitaFilterCountText() {
  const countEl = resultsEl ? resultsEl.querySelector('.novita-filter-count') : null;
  if (countEl) {
    countEl.textContent = getNovitaFilterCountLabel();
  }
  const subEl = resultsEl ? resultsEl.querySelector('.novita-view-subtitle') : null;
  if (subEl) {
    subEl.textContent = getNovitaViewCountText(false);
  }
  const noteEl = resultsEl ? resultsEl.querySelector('.novita-local-filter-note') : null;
  if (noteEl && novitaDistribution !== 'both') {
    noteEl.textContent = '· Filtro applicato sui risultati caricati';
  }
}

function applyTvSummaryToItem(item, summary) {
  if (!item || !summary) return;
  item.stagioni = summary.stagioni ?? item.stagioni ?? null;
  item.episodi = summary.episodi ?? item.episodi ?? null;
  if (Array.isArray(summary.seasons)) item.seasons = summary.seasons;
  if (summary.last_episode_air_date) item.last_episode_air_date = summary.last_episode_air_date;
  if (summary.durata_min != null && Number(summary.durata_min) > 0) item.durata_min = Number(summary.durata_min);
  if (summary.popularity != null) item.popularity = Number(summary.popularity) || item.popularity || 0;
  item.summary_cached = true;
}

function applyMovieSummaryToItem(item, summary) {
  if (!item || !summary) return;
  if (summary.regista) item.regista = summary.regista;
  if (summary.durata_min != null && Number(summary.durata_min) > 0) item.durata_min = Number(summary.durata_min);
  if (summary.paese) item.paese = summary.paese;
  if (summary.release_date && !item.release_date) item.release_date = summary.release_date;
  item.summary_cached = true;
}

function updateNovitaCardInPlace(item, itemId, isTv = true) {
  const selector = isTv
    ? `.card.unified-card[data-tv-id="${itemId}"]`
    : `.card.unified-card[data-movie-id="${itemId}"]`;
  const cardEl = resultsEl.querySelector(selector);
  if (!cardEl) return;
  const metaSlot = cardEl.querySelector('.novita-meta-slot');
  if (!metaSlot) return;
  const metaInfo = buildNovitaMetaInnerHtml(item, { skipAutoHydrate: true });
  metaSlot.innerHTML = metaInfo.html;
}

function sortNovitaItemsByLastEpisode(items) {
  return items.sort((a, b) => {
    const dA = String(a.last_episode_air_date || '');
    const dB = String(b.last_episode_air_date || '');
    if (dA !== dB) return dB.localeCompare(dA);
    return (Number(b.popularity || 0)) - (Number(a.popularity || 0));
  });
}

function sortNovitaItemsByMetric(items, metric) {
  return items.sort((a, b) => {
    const vA = Number((metric === 'seasons' ? a.stagioni : a.episodi) || 0);
    const vB = Number((metric === 'seasons' ? b.stagioni : b.episodi) || 0);
    if (vA !== vB) return vB - vA;
    const dA = String(a.last_episode_air_date || a.release_date || '');
    const dB = String(b.last_episode_air_date || b.release_date || '');
    return dB.localeCompare(dA);
  });
}

function reorderNovitaGridNodes() {
  const gridEl = resultsEl ? resultsEl.querySelector('.novita-cards-grid') : null;
  if (!gridEl) return;
  for (const item of novitaLastItems) {
    const isTv = isTvLikeMediaType(item.media_type || novitaMediaType);
    const itemId = isTv ? getNumericTvId(item) : (item.id ? Number(item.id) : null);
    if (!itemId) continue;
    const sel = isTv
      ? `.card.unified-card[data-tv-id="${itemId}"]`
      : `.card.unified-card[data-movie-id="${itemId}"]`;
    const cardEl = gridEl.querySelector(sel);
    if (cardEl && cardEl.parentElement === gridEl) {
      gridEl.appendChild(cardEl);
    }
  }
  observePendingStreamingBadges(resultsEl);
}

function renderNovitaView(items, options = {}) {
  novitaLastItems = Array.isArray(items) ? items : [];
  clearItemsMapByScope(`novita_${novitaMediaType}`);
  novitaNextKeyIdx = 0;

  if (novitaDistribution !== 'both' && novitaDistChecking && !novitaDistAppendMode) {
    resultsEl.innerHTML = renderNovitaFilterBoxHtml({ loading: true }) + renderMilkLoaderPlaceholderHtml({
      id: 'novitaDistEmptyLoader',
      size: 'lg',
      label: novitaDistLabel || 'Verifica piattaforme',
      percent: novitaDistPercent,
    });
    hydrateMilkLoaders(resultsEl);
    return;
  }

  let html = renderNovitaFilterBoxHtml() + renderNovitaViewHeaderHtml();

  const visibleItems = getNovitaVisibleItems();
  if (visibleItems.length === 0) {
    const emptyMsg = novitaSimilarTo
      ? 'Nessun titolo simile trovato su TMDB per questa selezione.'
      : (novitaDiscoverSearch
        ? 'Nessun titolo trovato su TMDB per questa ricerca.'
        : 'Nessun titolo trovato con i filtri selezionati.');
    resultsEl.innerHTML = html + `<div class="empty-msg">${emptyMsg}</div>`;
    hydrateMilkLoaders(resultsEl);
    return;
  }

  let cardsHtml = '';
  for (const f of visibleItems) {
    const key = `novita_${novitaMediaType}_` + (novitaNextKeyIdx++);
    cardsHtml += buildNovitaCardHtml(f, key, options);
  }
  html += `<div class="novita-cards-grid">${cardsHtml}</div>`;

  if (novitaViewKind !== 'favorites' && (novitaMode === 'filtered' || novitaMode === 'preset') && novitaHasMore) {
    const shown = novitaLastItems.length.toLocaleString('it-IT');
    const tot = Number(novitaTotalResults || 0).toLocaleString('it-IT');
    html += `
      <div id="novitaLoadMoreWrap" style="text-align:center;margin:18px 0 8px;">
        ${novitaLoadingMore
          ? renderMilkLoaderPlaceholderHtml({ size: 'sm', label: 'Caricamento altri titoli', percent: null })
          : `<button type="button" class="btn-std" id="novitaLoadMoreBtn" onclick="loadMoreNovita()">Carica altri risultati (${shown} / ${tot})</button>`}
      </div>
    `;
  }
  resultsEl.innerHTML = html;
  hydrateMilkLoaders(resultsEl);
  observePendingStreamingBadges(resultsEl);
}

async function fetchTvSummariesBatch(ids) {
  if (!Array.isArray(ids) || ids.length === 0) return {};
  try {
    const resp = await fetch(API_ENDPOINTS.tmdbTvSummaries, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ids }),
    });
    if (!resp.ok) return {};
    const data = await resp.json();
    return (data && data.ok && data.summaries && typeof data.summaries === 'object') ? data.summaries : {};
  } catch {
    return {};
  }
}

async function fetchMovieSummariesBatch(ids) {
  if (!Array.isArray(ids) || ids.length === 0) return {};
  try {
    const resp = await fetch(API_ENDPOINTS.tmdbMovieSummaries, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ids }),
    });
    if (!resp.ok) return {};
    const data = await resp.json();
    return (data && data.ok && data.summaries && typeof data.summaries === 'object') ? data.summaries : {};
  } catch {
    return {};
  }
}

async function hydrateNovitaMovieSummaries(reqId, missingIds) {
  if (!Array.isArray(missingIds) || missingIds.length === 0) return;
  const summaries = await fetchMovieSummariesBatch(missingIds);
  if (reqId !== novitaRequestId || searchSource !== 'novita' || novitaMediaType !== 'movie') return;
  for (const item of novitaLastItems) {
    const mid = item.id ? Number(item.id) : null;
    if (mid && summaries[mid]) {
      applyMovieSummaryToItem(item, summaries[mid]);
      updateNovitaCardInPlace(item, mid, false);
    }
  }
}

async function hydrateNovitaTvFilteredSummaries(reqId, reqMediaType, missingIds, reorderMetric = '') {
  if (Array.isArray(missingIds) && missingIds.length > 0) {
    const summaries = await fetchTvSummariesBatch(missingIds);
    if (reqId !== novitaRequestId || searchSource !== 'novita' || novitaMediaType !== reqMediaType) return;
    for (const item of novitaLastItems) {
      const tvId = getNumericTvId(item);
      if (tvId && summaries[tvId]) {
        applyTvSummaryToItem(item, summaries[tvId]);
        updateNovitaCardInPlace(item, tvId, true);
      }
    }
  }
  if (reorderMetric === 'seasons' || reorderMetric === 'episodes') {
    sortNovitaItemsByMetric(novitaLastItems, reorderMetric);
    reorderNovitaGridNodes();
  }
}

async function sortNovitaTvLoadedByMetric(metric) {
  const reqId = novitaRequestId;
  const reqMediaType = novitaMediaType;
  const missingIds = novitaLastItems
    .filter(it => !it.summary_cached && getNumericTvId(it))
    .map(it => getNumericTvId(it));
  if (missingIds.length > 0) {
    const summaries = await fetchTvSummariesBatch(missingIds);
    if (reqId !== novitaRequestId || searchSource !== 'novita' || novitaMediaType !== reqMediaType) return;
    for (const item of novitaLastItems) {
      const tvId = getNumericTvId(item);
      if (tvId && summaries[tvId]) {
        applyTvSummaryToItem(item, summaries[tvId]);
        updateNovitaCardInPlace(item, tvId, true);
      }
    }
  }
  sortNovitaItemsByMetric(novitaLastItems, metric);
  renderNovitaView(novitaLastItems, { skipAutoHydrate: true });
}

async function applyNovitaDistributionOnLoadedItems(opts = {}) {
  const isAppend = Boolean(opts && opts.append);
  const reqId = novitaRequestId;
  const reqMediaType = novitaMediaType;
  const reqDist = novitaDistribution;
  const reqViewKind = novitaViewKind;
  const sig = getEnabledAutoServicesSignature();
  const isStale = () => (
    reqId !== novitaRequestId
    || appMode !== 'discover'
    || searchSource !== 'novita'
    || novitaMediaType !== reqMediaType
    || novitaDistribution !== reqDist
    || novitaDistribution === 'both'
  );
  if (!sig) {
    novitaDistChecking = false;
    novitaDistPercent = null;
    novitaDistLabel = 'Verifica piattaforme';
    novitaDistAppendMode = false;
    renderNovitaView(novitaLastItems, { skipAutoHydrate: true });
    return;
  }

  const updateDistLoaderUI = (percentVal, labelVal) => {
    novitaDistPercent = percentVal;
    novitaDistLabel = labelVal;
    if (isAppend) {
      const moreWrap = resultsEl ? resultsEl.querySelector('#novitaLoadMoreWrap') : null;
      const moreLoader = getMilkLoaderForContainer(moreWrap);
      if (moreLoader) moreLoader.update({ percent: percentVal, label: labelVal });
      return;
    }
    const emp = resultsEl ? resultsEl.querySelector('#novitaDistEmptyLoader') : null;
    const empLoader = getMilkLoaderForContainer(emp);
    if (empLoader) {
      empLoader.update({ percent: percentVal, label: labelVal });
    } else {
      renderNovitaView(novitaLastItems, { skipAutoHydrate: true });
    }
  };

  const checkMissingItemsBatch = async (labelText) => {
    const missing = novitaLastItems.filter(it => evaluateNovitaDistributionForItem(it) === null);
    if (!missing.length) return;
    novitaDistChecking = true;
    novitaDistAppendMode = isAppend;
    updateDistLoaderUI(0, labelText);

    // Controlled concurrency (max 4 requests in flight) to avoid TMDB 429
    const totalMissing = missing.length;
    let completedMissing = 0;
    const syncDistProgress = () => {
      const pct = totalMissing > 0
        ? Math.min(99, Math.round((completedMissing / totalMissing) * 100))
        : null;
      updateDistLoaderUI(pct, labelText);
    };

    const queue = missing.slice();
    const workers = Array.from({ length: Math.min(STREAMING_BADGE_MAX_CONCURRENCY, queue.length) }, async () => {
      while (queue.length > 0) {
        if (isStale()) return;
        const item = queue.shift();
        const explicitType = normalizeMediaType(item.media_type || reqMediaType || 'movie');
        const norm = normalizzaDatiStreaming(item, explicitType);
        const cached = getCachedStreamingBadges(norm, sig);
        if (cached.hit) {
          completedMissing += 1;
          syncDistProgress();
          continue;
        }
        try {
          // Reuse the shared concurrency queue + in-flight map so visible cards & distribution filter never duplicate POSTs
          await enqueueStreamingBadgeFetch(norm, sig, { priority: 2, isSearchCard: false });
        } catch {
          // silent skip
        } finally {
          completedMissing += 1;
          syncDistProgress();
        }
      }
    });
    await Promise.all(workers);
  };

  const initialMissing = novitaLastItems.filter(it => evaluateNovitaDistributionForItem(it) === null);
  if (initialMissing.length > 0) {
    novitaDistChecking = true;
    novitaDistAppendMode = isAppend;
    if (!isAppend) {
      novitaDistPercent = 0;
      novitaDistLabel = 'Verifica piattaforme';
      renderNovitaView(novitaLastItems, { skipAutoHydrate: true });
    }
    await checkMissingItemsBatch('Verifica piattaforme');
    if (isStale()) return;
  }

  // Auto-extend up to 3 pages (60 titles) when page 1 produces 0 filtered matches for Fuori Italia / In Italia
  const MAX_DIST_AUTO_PAGES = 3;
  while (!isAppend && !isStale() && getNovitaVisibleItems().length === 0 && novitaHasMore && novitaPage < MAX_DIST_AUTO_PAGES) {
    const nextPage = novitaPage + 1;
    const totalScanPages = Math.min(MAX_DIST_AUTO_PAGES, Math.max(nextPage, Number(novitaTotalPages || MAX_DIST_AUTO_PAGES)));
    const pageLabel = `Verifica piattaforme (pag. ${nextPage}/${totalScanPages})`;
    novitaDistChecking = true;
    novitaDistAppendMode = false;
    updateDistLoaderUI(null, pageLabel);

    try {
      const params = reqViewKind === 'advanced'
        ? buildNovitaAdvancedQueryParams(reqMediaType, nextPage)
        : buildNovitaDiscoverQueryParams(reqMediaType, nextPage, { fast: false });
      const resp = await fetch(`${API_ENDPOINTS.tmdbNovita}?${params.toString()}`);
      if (!resp.ok || isStale()) break;
      const data = await resp.json();
      if (!data || data.error || isStale()) break;

      const newItems = Array.isArray(data.items) ? data.items : [];
      const existingIds = new Set(novitaLastItems.filter(it => it && it.id != null).map(it => String(it.id)));
      const appendOnly = newItems.filter(it => it == null || it.id == null || !existingIds.has(String(it.id)));
      novitaPage = Number(data.page || nextPage);
      novitaTotalPages = Number(data.total_pages || novitaTotalPages);
      novitaTotalResults = Number(data.total_results || novitaTotalResults);
      novitaHasMore = Boolean(data.has_more);
      if (!appendOnly.length) break;

      novitaLastItems = novitaLastItems.concat(appendOnly);
      if (isTvLikeMediaType(reqMediaType) && reqViewKind === 'advanced' && (novitaAdvancedSort === 'seasons' || novitaAdvancedSort === 'episodes')) {
        sortNovitaItemsByMetric(novitaLastItems, novitaAdvancedSort);
      }
      const extraMissingIds = Array.isArray(data.missing_summary_ids) ? data.missing_summary_ids : [];
      if (extraMissingIds.length > 0) {
        if (isTvLikeMediaType(reqMediaType)) {
          hydrateNovitaTvFilteredSummaries(reqId, reqMediaType, extraMissingIds, '');
        } else if (reqMediaType === 'movie') {
          hydrateNovitaMovieSummaries(reqId, extraMissingIds);
        }
      }

      await checkMissingItemsBatch(pageLabel);
      if (isStale()) return;
    } catch {
      break;
    }
  }

  if (isStale()) return;
  novitaDistChecking = false;
  novitaDistPercent = null;
  novitaDistLabel = 'Verifica piattaforme';
  novitaDistAppendMode = false;
  renderNovitaView(novitaLastItems, { skipAutoHydrate: true });
  saveCurrentDiscoverState(reqMediaType);
}

function buildNovitaDiscoverQueryParams(reqMediaType, targetPage, opts = {}) {
  const effectivePreset = novitaActivePreset || 'latest';
  const activeSort = normalizeNovitaUserSort();
  const hasCustomSort = Boolean(activeSort && activeSort !== 'preset');
  const params = new URLSearchParams();
  params.set('media_type', reqMediaType);
  params.set('page', String(targetPage));
  if (opts.fast) params.set('fast', '1');
  if (effectivePreset) params.set('preset', effectivePreset);
  if (hasCustomSort) params.set('sort_by', activeSort);
  if (novitaSelectedGenres.size > 0) params.set('genres', Array.from(novitaSelectedGenres).join(','));
  if (novitaYearFrom) params.set('year_from', novitaYearFrom);
  if (novitaYearTo) params.set('year_to', novitaYearTo);
  if (!novitaYearFrom && !novitaYearTo && novitaSelectedDecade) params.set('decade', novitaSelectedDecade);
  if (!novitaYearFrom && !novitaYearTo && !novitaSelectedDecade && novitaSelectedYears.size > 0) {
    params.set('years', Array.from(novitaSelectedYears).join(','));
  }
  if (novitaVoteMin) params.set('vote_min', novitaVoteMin);
  if (novitaVoteMax) params.set('vote_max', novitaVoteMax);
  if (novitaSelectedCountries.size > 0) params.set('countries', Array.from(novitaSelectedCountries).join(','));
  return params;
}

async function hydrateAndLoadMoreNovitaTv(reqId, reqMediaType, initialMissingIds, initialHasMore, initialTotalPages) {
  const isStale = () => (
    reqId !== novitaRequestId
    || searchSource !== 'novita'
    || novitaMediaType !== reqMediaType
    || (novitaActivePreset && novitaActivePreset !== 'latest')
    || (novitaUserSort && novitaUserSort !== 'preset')
    || Boolean(novitaSimilarTo)
    || Boolean(novitaDiscoverSearch)
  );
  const todayIso = new Date().toISOString().slice(0, 10);

  // 1) Hydrate missing summaries for page 1, update DOM in-place, and reorder once
  if (Array.isArray(initialMissingIds) && initialMissingIds.length > 0) {
    const summaries = await fetchTvSummariesBatch(initialMissingIds);
    if (isStale()) return;

    const validItems = [];
    const seenIds = new Set();
    for (const item of novitaLastItems) {
      const tvId = getNumericTvId(item);
      if (tvId && summaries[tvId]) {
        applyTvSummaryToItem(item, summaries[tvId]);
        const lastAir = String(item.last_episode_air_date || '').trim();
        if (!lastAir || lastAir > todayIso) {
          const cardEl = resultsEl.querySelector(`.card.unified-card[data-tv-id="${tvId}"]`);
          if (cardEl) cardEl.remove();
          continue;
        }
        updateNovitaCardInPlace(item, tvId, true);
      } else if (tvId && initialMissingIds.includes(Number(tvId))) {
        const cardEl = resultsEl.querySelector(`.card.unified-card[data-tv-id="${tvId}"]`);
        if (cardEl) cardEl.remove();
        continue;
      }
      if (tvId) seenIds.add(tvId);
      validItems.push(item);
    }

    sortNovitaItemsByLastEpisode(validItems);
    novitaLastItems = validItems;
    reorderNovitaGridNodes();
    updateNovitaFilterCountText();
    saveCurrentDiscoverState(reqMediaType);
  }

  // 2) Load pages 2 and 3 in background (preserving all manual filters) and keep global date sort
  if (!initialHasMore || initialTotalPages <= 1) return;
  const maxPage = Math.min(3, initialTotalPages);
  for (let p = 2; p <= maxPage; p++) {
    if (isStale()) return;
    try {
      const params = buildNovitaDiscoverQueryParams(reqMediaType, p, { fast: true });
      const resp = await fetch(`${API_ENDPOINTS.tmdbNovita}?${params.toString()}`);
      if (!resp.ok || isStale()) return;
      const data = await resp.json();
      if (!data || !data.ok || isStale()) return;

      const rawItems = Array.isArray(data.items) ? data.items : [];
      const missingIds = Array.isArray(data.missing_summary_ids) ? data.missing_summary_ids : [];
      let summaries = {};
      if (missingIds.length > 0) {
        summaries = await fetchTvSummariesBatch(missingIds);
        if (isStale()) return;
      }

      const existingIds = new Set(novitaLastItems.map(it => getNumericTvId(it)).filter(Boolean));
      const pageValid = [];
      for (const item of rawItems) {
        const tvId = getNumericTvId(item);
        if (tvId && existingIds.has(tvId)) continue;
        if (tvId && summaries[tvId]) {
          applyTvSummaryToItem(item, summaries[tvId]);
          const lastAir = String(item.last_episode_air_date || '').trim();
          if (!lastAir || lastAir > todayIso) continue;
        } else if (missingIds.includes(Number(tvId))) {
          continue;
        }
        if (tvId) existingIds.add(tvId);
        pageValid.push(item);
      }

      if (pageValid.length > 0) {
        const targetPaneEl = getDiscoverResultsEl(reqMediaType);
        const gridEl = targetPaneEl ? targetPaneEl.querySelector('.novita-cards-grid') : null;
        const frag = document.createElement('div');
        for (const item of pageValid) {
          const key = `novita_${reqMediaType}_` + (novitaNextKeyIdx++);
          frag.insertAdjacentHTML('beforeend', buildNovitaCardHtml(item, key, { skipAutoHydrate: true }));
          novitaLastItems.push(item);
        }
        if (gridEl) {
          while (frag.firstChild) {
            gridEl.appendChild(frag.firstChild);
          }
        }
        sortNovitaItemsByLastEpisode(novitaLastItems);
        reorderNovitaGridNodes();
        observePendingStreamingBadges(targetPaneEl);
        updateNovitaFilterCountText();
        saveCurrentDiscoverState(reqMediaType);
      }
      novitaPage = p;
      novitaHasMore = p < maxPage && Boolean(data.has_more);
      if (!data.has_more) break;
    } catch {
      break;
    }
  }
}

async function loadNovita(keepScroll = false, append = false) {
  if (appMode !== 'discover' || searchSource !== 'novita') return;
  const reqMediaType = novitaMediaType;
  const reqResultsEl = getDiscoverResultsEl(reqMediaType);
  const reqId = ++novitaRequestId;
  const targetPage = append ? (novitaPage + 1) : 1;
  const hasFilters = hasActiveNovitaFilters();
  const effectivePreset = novitaActivePreset || 'latest';
  const activeSort = normalizeNovitaUserSort();
  const hasCustomSort = Boolean(activeSort && activeSort !== 'preset');
  const isTvLatestFast = !append && isTvLikeMediaType(reqMediaType) && !hasCustomSort && effectivePreset === 'latest';
  const params = buildNovitaDiscoverQueryParams(reqMediaType, targetPage, { fast: isTvLatestFast });

  if (append) {
    novitaLoadingMore = true;
    const moreWrap = reqResultsEl.querySelector('#novitaLoadMoreWrap');
    const moreBtn = reqResultsEl.querySelector('#novitaLoadMoreBtn');
    if (moreWrap) {
      createMilkLoader(moreWrap, { size: 'sm', label: 'Caricamento altri titoli', percent: null });
    } else if (moreBtn) {
      moreBtn.disabled = true;
    }
  } else {
    novitaPage = 1;
    novitaHasMore = false;
    novitaTmdbTotalResults = 0;
    novitaCapped = false;
    novitaDistChecking = false;
    novitaDistPercent = null;
    novitaDistLabel = 'Verifica piattaforme';
    novitaDistAppendMode = false;
    const boxHtml = renderNovitaFilterBoxHtml({ loading: true });
    const loadingMsg = reqMediaType === 'anime'
      ? 'Caricamento anime'
      : (reqMediaType === 'tv' ? 'Caricamento serie TV' : 'Caricamento film');
    reqResultsEl.innerHTML = boxHtml + renderMilkLoaderPlaceholderHtml({ size: 'lg', label: loadingMsg, percent: null });
    hydrateMilkLoaders(reqResultsEl);
  }

  try {
    const resp = await fetch(`${API_ENDPOINTS.tmdbNovita}?${params.toString()}`);
    const data = await resp.json();
    if (reqId !== novitaRequestId || appMode !== 'discover' || searchSource !== 'novita' || reqMediaType !== novitaMediaType) return;
    if (!resp.ok || data.error) {
      if (data.missing_key) {
        renderMissingApiKeyPrompt('tmdb', data.error);
        return;
      }
      if (!append) {
        reqResultsEl.innerHTML = renderNovitaFilterBoxHtml() + renderNovitaViewHeaderHtml() + `<div class="error-msg">${escHtml(data.error || 'Errore caricamento novità')}</div>`;
      }
      return;
    }
    if (Array.isArray(data.genres) && data.genres.length > 0) {
      novitaGenresByType[reqMediaType] = data.genres;
      novitaGenresList = data.genres;
    }
    novitaMode = data.mode || (hasFilters ? 'filtered' : 'latest60');
    novitaSortBy = data.sort_by || '';
    let maxFetchedPage = Number(data.page || targetPage);
    novitaTotalPages = Number(data.total_pages || 1);
    novitaTotalResults = Number(data.total_results || 0);
    novitaTmdbTotalResults = Number(data.tmdb_total_results || 0);
    novitaCapped = Boolean(data.capped);
    let hasMoreNext = Boolean(data.has_more);

    let newItems = Array.isArray(data.items) ? data.items : [];
    let missingIds = Array.isArray(data.missing_summary_ids) ? data.missing_summary_ids.slice() : [];
    const shouldShuffleInitial = !append && isNovitaShuffleActive(effectivePreset, activeSort);

    if (shouldShuffleInitial && novitaTotalPages > 1) {
      const targetMaxInitialPage = Math.min(3, novitaTotalPages);
      const extraPageNums = [];
      for (let p = 2; p <= targetMaxInitialPage; p++) extraPageNums.push(p);

      const extraResults = await Promise.all(
        extraPageNums.map(async (p) => {
          try {
            const pParams = buildNovitaDiscoverQueryParams(reqMediaType, p, { fast: false });
            const pResp = await fetch(`${API_ENDPOINTS.tmdbNovita}?${pParams.toString()}`);
            if (!pResp.ok) return null;
            const pData = await pResp.json();
            if (!pData || !pData.ok) return null;
            return { page: p, data: pData };
          } catch {
            return null;
          }
        })
      );
      if (reqId !== novitaRequestId || appMode !== 'discover' || searchSource !== 'novita' || reqMediaType !== novitaMediaType) return;

      for (const extra of extraResults) {
        if (!extra || !extra.data) break;
        maxFetchedPage = extra.page;
        if (Array.isArray(extra.data.items) && extra.data.items.length > 0) {
          newItems = newItems.concat(extra.data.items);
        }
        if (Array.isArray(extra.data.missing_summary_ids) && extra.data.missing_summary_ids.length > 0) {
          missingIds = missingIds.concat(extra.data.missing_summary_ids);
        }
      }
      hasMoreNext = maxFetchedPage < novitaTotalPages;
    }

    // Deduplicate items by TMDB ID
    const seenNewIds = new Set();
    const dedupedNewItems = [];
    for (const it of newItems) {
      const idKey = (it && it.id != null) ? String(it.id) : null;
      if (idKey && seenNewIds.has(idKey)) continue;
      if (idKey) seenNewIds.add(idKey);
      dedupedNewItems.push(it);
    }

    const dedupedMissingIds = Array.from(new Set(missingIds));

    novitaPage = maxFetchedPage;
    novitaHasMore = hasMoreNext;

    let combined;
    if (append) {
      const existingIds = new Set(novitaLastItems.filter(it => it && it.id != null).map(it => String(it.id)));
      const appendOnly = dedupedNewItems.filter(it => it == null || it.id == null || !existingIds.has(String(it.id)));
      combined = novitaLastItems.concat(appendOnly);
    } else if (shouldShuffleInitial) {
      combined = shuffleNovitaItemsDeterministically(dedupedNewItems, reqMediaType, effectivePreset);
    } else {
      combined = dedupedNewItems;
    }
    novitaLoadingMore = false;

    if (isTvLikeMediaType(reqMediaType) && (activeSort === 'seasons' || activeSort === 'episodes')) {
      sortNovitaItemsByMetric(combined, activeSort);
    }

    if (novitaDistribution !== 'both') {
      novitaLastItems = combined;
      discoverStates[reqMediaType].initialized = true;
      saveCurrentDiscoverState(reqMediaType);
      if (!keepScroll && !append) window.scrollTo({ top: 0, behavior: 'smooth' });

      if (isTvLatestFast) {
        hydrateAndLoadMoreNovitaTv(reqId, reqMediaType, dedupedMissingIds, novitaHasMore, novitaTotalPages);
      } else if (isTvLikeMediaType(reqMediaType)) {
        hydrateNovitaTvFilteredSummaries(reqId, reqMediaType, dedupedMissingIds, (activeSort === 'seasons' || activeSort === 'episodes') ? activeSort : '');
      } else if (reqMediaType === 'movie' && dedupedMissingIds.length > 0) {
        hydrateNovitaMovieSummaries(reqId, dedupedMissingIds);
      }

      applyNovitaDistributionOnLoadedItems({ append });
    } else {
      renderNovitaView(combined, { skipAutoHydrate: true });
      discoverStates[reqMediaType].initialized = true;
      saveCurrentDiscoverState(reqMediaType);
      if (!keepScroll && !append) window.scrollTo({ top: 0, behavior: 'smooth' });

      if (isTvLatestFast) {
        hydrateAndLoadMoreNovitaTv(reqId, reqMediaType, dedupedMissingIds, novitaHasMore, novitaTotalPages);
      } else if (isTvLikeMediaType(reqMediaType)) {
        hydrateNovitaTvFilteredSummaries(reqId, reqMediaType, dedupedMissingIds, (activeSort === 'seasons' || activeSort === 'episodes') ? activeSort : '');
      } else if (reqMediaType === 'movie' && dedupedMissingIds.length > 0) {
        hydrateNovitaMovieSummaries(reqId, dedupedMissingIds);
      }
    }
  } catch (err) {
    novitaLoadingMore = false;
    if (reqId !== novitaRequestId || appMode !== 'discover' || searchSource !== 'novita' || reqMediaType !== novitaMediaType) return;
    if (!append) {
      reqResultsEl.innerHTML = renderNovitaFilterBoxHtml() + renderNovitaViewHeaderHtml() + `<div class="error-msg">Errore locale: ${escHtml(err.message)}</div>`;
    }
  }
}

form.addEventListener('submit', (e) => {
  e.preventDefault();
  if (searchSource === 'novita') {
    if (input.value.trim()) {
      exitNovitaToClassicSearch();
    } else {
      loadNovita(false);
      return;
    }
  }
  runSearch(false);
});

// ======================== SCHEDA FILM & WIKIPEDIA ========================
function getHighResPosterUrl(f) {
  if (!f) return '';
  if (f.poster_hd_url) return String(f.poster_hd_url);
  if (f.poster_path) return `https://image.tmdb.org/t/p/original${f.poster_path}`;
  if (f.poster_url) return String(f.poster_url).replace(/\/t\/p\/w\d+\//, '/t/p/original/');
  return '';
}

function renderModalPosterHtml(f) {
  if (!f || !f.poster_url) return '';
  const hdUrl = getHighResPosterUrl(f) || f.poster_url;
  const titleAttr = escHtml(f.titolo_it || 'Locandina');
  return `
    <div class="poster-zoom-wrap" onclick="openPosterLightbox(decodeURIComponent('${encodeURIComponent(hdUrl)}'), decodeURIComponent('${encodeURIComponent(f.titolo_it || '')}'))" title="Clicca per ingrandire la locandina" role="button" tabindex="0" onkeydown="if(event.key==='Enter'||event.key===' '){event.preventDefault();this.click();}">
      <img class="unified-poster-modal" src="${escHtml(f.poster_url)}" alt="${titleAttr}" />
      <span class="poster-zoom-badge" aria-hidden="true">🔍</span>
    </div>
  `;
}

function ensurePosterLightboxEl() {
  let el = document.getElementById('posterLightbox');
  if (el) return el;
  el = document.createElement('div');
  el.id = 'posterLightbox';
  el.className = 'poster-lightbox';
  el.innerHTML = `
    <button type="button" class="poster-lightbox-close" aria-label="Chiudi locandina" onclick="closePosterLightbox()">×</button>
    <img id="posterLightboxImg" class="poster-lightbox-img" src="" alt="" />
  `;
  el.addEventListener('click', (e) => {
    if (e.target === el) closePosterLightbox();
  });
  document.body.appendChild(el);
  return el;
}

function isPosterLightboxOpen() {
  const el = document.getElementById('posterLightbox');
  return Boolean(el && el.classList.contains('open'));
}

window.openPosterLightbox = function(imgUrl, altText = '') {
  if (!imgUrl) return;
  const el = ensurePosterLightboxEl();
  const img = document.getElementById('posterLightboxImg');
  if (img) {
    img.src = imgUrl;
    img.alt = altText || 'Locandina';
  }
  el.classList.add('open');
};

window.closePosterLightbox = function() {
  const el = document.getElementById('posterLightbox');
  if (!el) return;
  el.classList.remove('open');
  const img = document.getElementById('posterLightboxImg');
  if (img) img.src = '';
};

function renderTrailerButtonHtml(f, detailsLoaded = false) {
  const tr = f && f.trailer;
  if (tr && tr.url) {
    const lang = String(tr.lang || '').toLowerCase();
    let label = 'Guarda trailer';
    if (lang === 'it') {
      label = 'Guarda trailer (ITA)';
    } else if (lang === 'en') {
      label = 'Guarda trailer (EN)';
    } else if (lang) {
      label = `Guarda trailer (Lingua orig. - ${lang.toUpperCase()})`;
    }
    return `<a class="btn-trailer" href="${escHtml(tr.url)}" target="_blank" rel="noopener" title="${escHtml(tr.name || label)}">▶ ${escHtml(label)}</a>`;
  }
  if (detailsLoaded) {
    return '<span class="trailer-unavailable">Trailer non disponibile</span>';
  }
  return '';
}

function extractTmdbIdAndType(f) {
  if (!f) return null;
  const normType = normalizeMediaType(f.media_type, (typeof mediaType === 'string' && mediaType) ? mediaType : 'movie');
  const isTvLike = isTvLikeMediaType(normType);
  if (f.source === 'tmdb' && f.id) {
    return { id: String(f.id), mediaType: normType };
  }
  const url = String(f.tmdb_url || '');
  const m = url.match(/\/(movie|tv)\/(\d+)/);
  if (m) {
    const resolvedType = (m[1] === 'tv' && normType === 'anime') ? 'anime' : m[1];
    return { id: m[2], mediaType: resolvedType };
  }
  if (isTvLike && f.id && Array.isArray(f.sources) && f.sources.includes('tmdb')) {
    return { id: String(f.id), mediaType: normType };
  }
  return null;
}

function renderModalBackButtonHtml() {
  if (!modalHistory.length) return '';
  return `<button type="button" class="btn-modal-back" onclick="modalGoBack()">← Torna indietro</button>`;
}

function renderRecommendationsSectionHtml(itemKey) {
  return `<div id="modalRecsSection_${escHtml(itemKey)}"></div>`;
}

function loadRecommendationsForModal(itemKey, f) {
  const info = extractTmdbIdAndType(f);
  const slot = document.getElementById(`modalRecsSection_${itemKey}`);
  if (!info || !slot) return;
  if (!(appSettings.tmdb_api_key || '').trim() || isOffline) return;

  const cacheKey = `${info.mediaType}:${info.id}`;
  window._tmdbRecsCache = window._tmdbRecsCache || {};
  const renderRecs = (items) => {
    if (!Array.isArray(items) || !items.length || activeKey !== itemKey) return;
    const curSlot = document.getElementById(`modalRecsSection_${itemKey}`);
    if (!curSlot) return;
    const heading = info.mediaType === 'anime'
      ? 'Anime consigliati'
      : (info.mediaType === 'tv' ? 'Serie TV consigliate' : 'Titoli consigliati');
    const cards = items.map(rec => {
      const poster = rec.poster_url
        ? `<img class="rec-poster" src="${escHtml(rec.poster_url)}" alt="${escHtml(rec.titolo_it || '')}" loading="lazy" />`
        : `<div class="rec-poster-placeholder">Nessuna locandina</div>`;
      const voteHtml = rec.tmdb_vote
        ? `<span class="rec-vote-badge">★ ${Number(rec.tmdb_vote).toFixed(1)}</span>`
        : '';
      return `
        <button type="button" class="rec-card" onclick="openRecommendedItem(${Number(rec.id)}, '${escHtml(rec.media_type || info.mediaType)}')" title="${escHtml(rec.titolo_it || '')}">
          ${poster}
          <div class="rec-info">
            <div class="rec-title">${escHtml(rec.titolo_it || '')}</div>
            <div class="rec-meta"><span>${rec.anno ? escHtml(String(rec.anno)) : ''}</span>${voteHtml}</div>
          </div>
        </button>
      `;
    }).join('');
    curSlot.innerHTML = `
      <div class="rec-section">
        <h3 class="rec-section-title">${escHtml(heading)}</h3>
        <div class="rec-strip">${cards}</div>
      </div>
    `;
  };

  if (window._tmdbRecsCache[cacheKey]) {
    renderRecs(window._tmdbRecsCache[cacheKey]);
    return;
  }

  fetch(`${API_ENDPOINTS.tmdbRecommendations}?id=${encodeURIComponent(info.id)}&media_type=${encodeURIComponent(info.mediaType)}`)
    .then(r => r.json())
    .then(d => {
      if (!d || !d.ok || !Array.isArray(d.items)) return;
      window._tmdbRecsCache[cacheKey] = d.items;
      renderRecs(d.items);
    })
    .catch(() => {});
}

window.modalGoBack = function() {
  if (!modalHistory.length) return;
  const prev = modalHistory.pop();
  if (!prev) return;
  activeModalItem = null;
  activeModalItemKey = null;
  currentItemsMap[prev.key] = prev.item;
  renderModalView(prev.key);
};

window.openRecommendedItem = async function(newId, mtype) {
  const normType = normalizeMediaType(mtype);
  const isTvLike = isTvLikeMediaType(normType);
  const prevItem = activeKey ? getModalOrMapItem(activeKey, true) : null;
  if (activeKey && prevItem) {
    modalHistory.push({ key: activeKey, item: prevItem });
  }
  const newKey = `rec_${normType}_${newId}`;
  modalBody.innerHTML = renderMilkLoaderPlaceholderHtml({ size: 'md', label: 'Caricamento dettagli', percent: null });
  hydrateMilkLoaders(modalBody);
  modal.classList.add('open');
  modal.scrollTop = 0;

  try {
    const endpoint = isTvLike
      ? `${API_ENDPOINTS.tmdbTv}?id=${encodeURIComponent(newId)}`
      : `${API_ENDPOINTS.tmdbMovie}?id=${encodeURIComponent(newId)}&check_local=1`;
    const resp = await fetch(endpoint);
    const data = await resp.json();
    if (!resp.ok || !data.ok || !data.film) {
      modalBody.innerHTML = `<div class="error-msg">${escHtml((data && data.error) || 'Impossibile caricare la scheda selezionata.')}</div>`;
      return;
    }
    const film = data.film;
    const normRatings = Array.isArray(film.ratings) ? film.ratings.slice() : [];
    const hasImdbChip = normRatings.some(r => r && (r.source === 'imdb' || /imdb/i.test(String(r.label || ''))));
    if (!hasImdbChip && film.imdb_rating !== null && film.imdb_rating !== undefined && film.imdb_rating !== '') {
      const numRating = Number(film.imdb_rating);
      if (Number.isFinite(numRating)) {
        normRatings.push({
          source: 'imdb',
          label: 'IMDb',
          kind: 'score',
          display: `${numRating.toFixed(1)} / 10`,
          votes: film.imdb_votes || null,
        });
      }
    }
    const normReviews = Array.isArray(film.reviews) && film.reviews.length
      ? film.reviews
      : (film.recensione ? [{
          source: 'tmdb',
          label: 'Sinossi',
          text: String(film.recensione).trim(),
          url: film.tmdb_url || '',
        }] : []);
    currentItemsMap[newKey] = {
      ...film,
      source: 'unified',
      sources: ['tmdb'],
      media_type: normType,
      ratings: normRatings,
      reviews: normReviews,
      _tvDetailsLoaded: isTvLike,
      _movieDetailsLoaded: !isTvLike,
    };
    renderModalView(newKey);
  } catch (err) {
    modalBody.innerHTML = `<div class="error-msg">Errore caricamento scheda: ${escHtml(err.message)}</div>`;
  }
};

function renderModalCoreMetaHtml(f, isTvItem, resolvedMediaType = '') {
  const metaRows = [];
  const metaPills = [];
  if (isTvItem) {
    if (f.stagioni) {
      metaPills.push(`<span class="tv-seasons-pill">${escHtml(f.stagioni + (f.stagioni === 1 ? ' stagione' : ' stagioni'))}</span>`);
    }
    if (f.episodi) {
      metaPills.push(`<span class="tv-seasons-pill">${escHtml(f.episodi + ' episodi')}</span>`);
    }
  } else {
    const durTxt = formatRuntimeMinutes(f.durata_min);
    if (durTxt) {
      metaPills.push(`<span class="tv-seasons-pill">${escHtml(durTxt)}</span>`);
    }
  }
  if (metaPills.length) {
    metaRows.push(`<div class="modal-meta-pills">${metaPills.join('')}</div>`);
  }
  const normTitleIt = String(f.titolo_it || '').trim().toLowerCase();
  const normTitleOrig = String(f.titolo_orig || '').trim().toLowerCase();
  if (normTitleOrig && normTitleOrig !== normTitleIt) {
    metaRows.push(`<div class="novita-card-meta-row"><strong>Titolo originale:</strong> ${escHtml(f.titolo_orig)}</div>`);
  }
  if (f.paese) {
    metaRows.push(`<div class="novita-card-meta-row"><strong>Paese di produzione:</strong> ${escHtml(f.paese)}</div>`);
  }
  const yearVal = f.anno
    ? String(f.anno)
    : (f.release_date ? String(f.release_date).slice(0, 4) : '');
  if (yearVal) {
    metaRows.push(`<div class="novita-card-meta-row"><strong>Anno uscita:</strong> ${escHtml(yearVal)}</div>`);
  }
  if (f.generi) {
    metaRows.push(`<div class="novita-card-meta-row"><strong>Genere:</strong> ${escHtml(f.generi)}</div>`);
  }
  if (f.regista) {
    metaRows.push(`<div class="novita-card-meta-row"><strong>${isTvItem ? 'Creatori' : 'Regia'}:</strong> ${escHtml(f.regista)}</div>`);
  }
  const effectiveMediaType = normalizeMediaType(resolvedMediaType || resolveItemMediaType(f));
  if (f.cast && effectiveMediaType !== 'anime') {
    metaRows.push(`<div class="novita-card-meta-row"><strong>Cast:</strong> ${escHtml(f.cast)}</div>`);
  }
  return metaRows.length ? `<div class="modal-meta-list">${metaRows.join('')}</div>` : '';
}

function buildSameCreatorHeading(mtype, names) {
  const clean = Array.isArray(names) ? names.filter(Boolean) : [];
  const norm = normalizeMediaType(mtype);
  if (norm === 'anime') {
    if (clean.length === 1) return `Altri anime di ${clean[0]}`;
    if (clean.length === 2) return `Altri anime di ${clean[0]} e ${clean[1]}`;
    return 'Altri anime degli stessi creatori';
  }
  if (norm === 'tv') {
    if (clean.length === 1) return `Altre serie di ${clean[0]}`;
    if (clean.length === 2) return `Altre serie di ${clean[0]} e ${clean[1]}`;
    return 'Altre serie degli stessi creatori';
  }
  if (clean.length === 1) return `Altri titoli di ${clean[0]}`;
  if (clean.length === 2) return `Altri titoli di ${clean[0]} e ${clean[1]}`;
  return 'Altri titoli degli stessi registi';
}

function renderSameCreatorWorksIntoSlot(itemKey, cacheKey, payload, expanded = false) {
  if (activeKey !== itemKey) return;
  const slot = document.getElementById(`modalRecsSection_${itemKey}`);
  if (!slot) return;
  const items = Array.isArray(payload && payload.items) ? payload.items : [];
  if (!items.length) {
    slot.innerHTML = '';
    return;
  }
  const heading = buildSameCreatorHeading(payload.media_type, payload.heading_names);
  const INITIAL_LIMIT = 6;
  const showAll = Boolean(expanded) || items.length <= INITIAL_LIMIT;
  const visible = showAll ? items : items.slice(0, INITIAL_LIMIT);

  const cardsHtml = visible.map((it, idx) => {
    const poster = it.poster_url
      ? `<img class="rec-poster" src="${escHtml(it.poster_url)}" alt="${escHtml(it.titolo_it || '')}" loading="lazy" />`
      : `<div class="rec-poster-placeholder">Nessuna locandina</div>`;
    let ratingHtml = '';
    if (it.stelle !== null && it.stelle !== undefined && it.stelle !== '') {
      ratingHtml = `<span class="rec-vote-badge">${escHtml(formatStars(it.stelle))}</span>`;
    } else if (it.tmdb_vote) {
      ratingHtml = `<span class="rec-vote-badge">★ ${Number(it.tmdb_vote).toFixed(1)}</span>`;
    }
    const isLocal = Array.isArray(it.sources) && it.sources.includes('local');
    const srcPill = isLocal ? `<span class="rec-source-pill">Mereghetti</span>` : '';
    return `
      <button type="button" class="rec-card" onclick="openSameCreatorItem(${idx}, decodeURIComponent('${encodeURIComponent(cacheKey)}'))" title="${escHtml(it.titolo_it || '')}">
        ${poster}
        <div class="rec-info">
          <div class="rec-title">${escHtml(it.titolo_it || '')}</div>
          <div class="rec-meta"><span>${it.anno ? escHtml(String(it.anno)) : ''}</span>${ratingHtml}</div>
          ${srcPill}
        </div>
      </button>
    `;
  }).join('');

  const toggleBtnHtml = items.length > INITIAL_LIMIT
    ? `<button type="button" class="creator-works-toggle-btn" onclick="toggleSameCreatorWorks('${escHtml(itemKey)}', decodeURIComponent('${encodeURIComponent(cacheKey)}'), ${showAll ? 'false' : 'true'})">${showAll ? 'Riduci' : `Mostra tutti (${items.length})`}</button>`
    : '';

  slot.innerHTML = `
    <div class="rec-section">
      <div class="creator-section-header">
        <h3 class="rec-section-title">${escHtml(heading)}</h3>
        ${toggleBtnHtml}
      </div>
      <div class="creator-works-grid">${cardsHtml}</div>
    </div>
  `;
}

window.toggleSameCreatorWorks = function(itemKey, cacheKey, expand) {
  window._sameCreatorCache = window._sameCreatorCache || {};
  const cached = window._sameCreatorCache[cacheKey];
  if (!cached) return;
  renderSameCreatorWorksIntoSlot(itemKey, cacheKey, cached, Boolean(expand));
};

function loadSameCreatorWorksForModal(itemKey, f) {
  const slot = document.getElementById(`modalRecsSection_${itemKey}`);
  if (!slot || !f) return;

  const itemType = normalizeMediaType(f.media_type, (typeof mediaType === 'string' && mediaType) ? mediaType : 'movie');
  const isTv = isTvLikeMediaType(itemType);
  if (isTv) {
    // Wait until full TV/Anime details (with created_by / creator_ids) have loaded
    const creatorObjs = Array.isArray(f.creator_ids) ? f.creator_ids : [];
    if (!creatorObjs.length) {
      slot.innerHTML = '';
      return;
    }
    if (!(appSettings.tmdb_api_key || '').trim() || isOffline) {
      slot.innerHTML = '';
      return;
    }
    const pids = creatorObjs.map(c => c.id).filter(Boolean);
    const names = creatorObjs.map(c => c.name).filter(Boolean);
    const tmdbInfo = extractTmdbIdAndType(f);
    const exTmdb = tmdbInfo ? tmdbInfo.id : (f.id ? String(f.id) : '');
    const cacheKey = `${itemType}|${pids.join(',')}|${exTmdb}`;
    window._sameCreatorCache = window._sameCreatorCache || {};
    if (window._sameCreatorCache[cacheKey]) {
      renderSameCreatorWorksIntoSlot(itemKey, cacheKey, window._sameCreatorCache[cacheKey], false);
      return;
    }
    const qs = new URLSearchParams({
      media_type: itemType,
      person_ids: pids.join(','),
      names: names.join('|'),
      exclude_tmdb_id: exTmdb,
      exclude_title: String(f.titolo_it || ''),
      exclude_year: f.anno ? String(f.anno) : '',
    });
    fetch(`${API_ENDPOINTS.dictionarySameCreator}?${qs.toString()}`)
      .then(r => r.json())
      .then(d => {
        if (!d || !d.ok) return;
        window._sameCreatorCache[cacheKey] = d;
        renderSameCreatorWorksIntoSlot(itemKey, cacheKey, d, false);
      })
      .catch(() => {});
    return;
  }

  // Movie: use director_ids (when available) + regista names (also works offline with Mereghetti DB)
  const dirObjs = Array.isArray(f.director_ids) ? f.director_ids : [];
  const pids = dirObjs.map(d => d.id).filter(Boolean);
  const rawNames = f.regista ? [String(f.regista)] : dirObjs.map(d => d.name).filter(Boolean);
  if (!pids.length && !rawNames.length) {
    slot.innerHTML = '';
    return;
  }
  const tmdbInfo = extractTmdbIdAndType(f);
  const exTmdb = f.tmdb_id ? String(f.tmdb_id) : (tmdbInfo && tmdbInfo.mediaType === 'movie' ? String(tmdbInfo.id) : '');
  const exLocal = f.local_id ? String(f.local_id) : (f.local_film && f.local_film.id ? String(f.local_film.id) : (!exTmdb && f.id && (!f.source || f.source === 'local') ? String(f.id) : ''));
  const cacheKey = `movie|${pids.join(',')}|${rawNames.join('|').toLowerCase()}|${exTmdb}|${exLocal}`;
  window._sameCreatorCache = window._sameCreatorCache || {};
  if (window._sameCreatorCache[cacheKey]) {
    renderSameCreatorWorksIntoSlot(itemKey, cacheKey, window._sameCreatorCache[cacheKey], false);
    return;
  }
  const qs = new URLSearchParams({
    media_type: 'movie',
    names: rawNames.join('|'),
    exclude_title: String(f.titolo_it || ''),
  });
  if (pids.length) qs.set('person_ids', pids.join(','));
  if (exTmdb) qs.set('exclude_tmdb_id', exTmdb);
  if (exLocal) qs.set('exclude_local_id', exLocal);
  if (f.anno) qs.set('exclude_year', String(f.anno));

  fetch(`${API_ENDPOINTS.dictionarySameCreator}?${qs.toString()}`)
    .then(r => r.json())
    .then(d => {
      if (!d || !d.ok) return;
      window._sameCreatorCache[cacheKey] = d;
      renderSameCreatorWorksIntoSlot(itemKey, cacheKey, d, false);
    })
    .catch(() => {});
}

window.openSameCreatorItem = async function(idx, cacheKey) {
  const cached = window._sameCreatorCache && window._sameCreatorCache[cacheKey];
  const entry = cached && Array.isArray(cached.items) ? cached.items[idx] : null;
  if (!entry) return;
  modalHistory = [];
  const normType = normalizeMediaType(entry.media_type);
  const isTvLike = isTvLikeMediaType(normType);
  const newKey = `creator_${normType}_${entry.tmdb_id || entry.local_id || idx}`;
  modalBody.innerHTML = renderMilkLoaderPlaceholderHtml({ size: 'md', label: 'Caricamento dettagli', percent: null });
  hydrateMilkLoaders(modalBody);
  modal.classList.add('open');
  modal.scrollTop = 0;

  try {
    let tmdbFilm = null;
    let localFilm = null;

    if (entry.tmdb_id) {
      const endpoint = isTvLike
        ? `${API_ENDPOINTS.tmdbTv}?id=${encodeURIComponent(entry.tmdb_id)}`
        : `${API_ENDPOINTS.tmdbMovie}?id=${encodeURIComponent(entry.tmdb_id)}&check_local=1`;
      const resp = await fetch(endpoint);
      const data = await resp.json();
      if (resp.ok && data && data.ok && data.film) {
        tmdbFilm = data.film;
        if (tmdbFilm.local_film) localFilm = tmdbFilm.local_film;
      }
    }
    if (!localFilm && entry.local_id) {
      const resp = await fetch(`${API_ENDPOINTS.localFilm}?id=${encodeURIComponent(entry.local_id)}`);
      const data = await resp.json();
      if (resp.ok && data && data.ok && data.film) {
        localFilm = data.film;
      }
    }

    if (!tmdbFilm && !localFilm) {
      modalBody.innerHTML = `<div class="error-msg">Impossibile caricare la scheda selezionata.</div>`;
      return;
    }

    const base = tmdbFilm || localFilm;
    const sources = [];
    if (localFilm) sources.push('local');
    if (tmdbFilm) sources.push('tmdb');

    const ratings = [];
    if (localFilm && localFilm.stelle !== null && localFilm.stelle !== undefined && localFilm.stelle !== '') {
      ratings.push({
        source: 'local',
        label: 'Mereghetti',
        kind: 'stars',
        value: Number(localFilm.stelle),
        display: `${Number(localFilm.stelle).toFixed(1)}/4`,
      });
    }
    if (tmdbFilm && tmdbFilm.tmdb_vote !== null && tmdbFilm.tmdb_vote !== undefined && tmdbFilm.tmdb_vote !== '') {
      const cnt = Number(tmdbFilm.tmdb_vote_count || 0);
      ratings.push({
        source: 'tmdb',
        label: 'TMDB',
        kind: 'score',
        value: Number(tmdbFilm.tmdb_vote),
        count: cnt,
        display: `${Number(tmdbFilm.tmdb_vote).toFixed(1)}/10` + (cnt ? ` (${cnt.toLocaleString('it-IT')} voti)` : ''),
      });
    }
    const imdbRating = (localFilm && localFilm.imdb_rating) || (tmdbFilm && tmdbFilm.imdb_rating);
    const imdbVotes = (localFilm && localFilm.imdb_votes) || (tmdbFilm && tmdbFilm.imdb_votes);
    if (imdbRating !== null && imdbRating !== undefined && imdbRating !== '') {
      const numR = Number(imdbRating);
      if (Number.isFinite(numR)) {
        ratings.push({
          source: 'imdb',
          label: 'IMDb',
          kind: 'score',
          display: `${numR.toFixed(1)} / 10`,
          votes: imdbVotes || null,
        });
      }
    }

    const reviews = [];
    if (localFilm && String(localFilm.recensione || '').trim()) {
      reviews.push({
        source: 'local',
        label: 'Giudizio Mereghetti 2011',
        badge: 'Mereghetti',
        text: String(localFilm.recensione).trim(),
      });
    }
    if (tmdbFilm && String(tmdbFilm.recensione || '').trim()) {
      reviews.push({
        source: 'tmdb',
        label: 'Sinossi TMDB',
        badge: 'TMDB',
        text: String(tmdbFilm.recensione).trim(),
        url: tmdbFilm.tmdb_url || '',
      });
    }

    currentItemsMap[newKey] = {
      ...localFilm,
      ...tmdbFilm,
      id: (localFilm && localFilm.id) || (tmdbFilm && tmdbFilm.id),
      local_id: localFilm ? localFilm.id : null,
      tmdb_id: tmdbFilm ? tmdbFilm.id : null,
      local_film: localFilm || null,
      source: 'unified',
      sources,
      media_type: normType,
      titolo_it: (tmdbFilm && tmdbFilm.titolo_it) || (localFilm && localFilm.titolo_it) || '(Senza titolo)',
      titolo_orig: (tmdbFilm && tmdbFilm.titolo_orig) || (localFilm && localFilm.titolo_orig) || '',
      paese: (tmdbFilm && tmdbFilm.paese) || (localFilm && localFilm.paese) || '',
      anno: (tmdbFilm && tmdbFilm.anno) || (localFilm && localFilm.anno) || null,
      durata_min: (tmdbFilm && tmdbFilm.durata_min) || (localFilm && localFilm.durata_min) || null,
      generi: (tmdbFilm && tmdbFilm.generi) || '',
      regista: (tmdbFilm && tmdbFilm.regista) || (localFilm && localFilm.regista) || '',
      cast: (tmdbFilm && tmdbFilm.cast) || (localFilm && localFilm.cast) || '',
      stelle: localFilm ? localFilm.stelle : null,
      ratings,
      reviews,
      _tvDetailsLoaded: isTvLike,
      _movieDetailsLoaded: !isTvLike,
    };
    renderModalView(newKey);
  } catch (err) {
    modalBody.innerHTML = `<div class="error-msg">Errore caricamento scheda: ${escHtml(err.message)}</div>`;
  }
};

function renderSearchReviewLabel(rev) {
  const raw = String((rev && rev.label) || '').trim();
  const entry = getSourceEntry(rev && rev.source);
  const srcName = entry.short_label || entry.label || '';
  if (!raw) {
    return srcName ? `Sinossi ${srcName}` : 'Sinossi';
  }
  if (srcName && !raw.toLowerCase().includes(srcName.toLowerCase())) {
    return `${raw} ${srcName}`;
  }
  return raw;
}

function renderMereghettiReviewFooterHtml(itemKey) {
  return `
    <div class="dict-review-footer">
      <button type="button" class="btn-wiki dict-review-action" onclick="verifyWikipedia('${itemKey}')">Verifica su Wikipedia</button>
      <button type="button" class="btn-std dict-review-action" onclick="openLocalEditFromModal('${itemKey}')">Modifica recensione</button>
    </div>
  `;
}

function buildSingleSourceRatingsForModal(f, isTmdb, isOmdb) {
  const list = [];
  if (!isTmdb && !isOmdb && f.stelle !== null && f.stelle !== undefined && f.stelle !== '') {
    list.push({
      source: 'local',
      label: 'Mereghetti',
      kind: 'stars',
      value: Number(f.stelle),
      display: `${Number(f.stelle).toFixed(1)}/4`,
    });
  }
  if (isTmdb && f.tmdb_vote !== null && f.tmdb_vote !== undefined && f.tmdb_vote !== '') {
    const cnt = Number(f.tmdb_vote_count || 0);
    list.push({
      source: 'tmdb',
      label: 'TMDB',
      kind: 'score',
      value: Number(f.tmdb_vote),
      count: cnt,
      display: `${Number(f.tmdb_vote).toFixed(1)}/10`,
    });
  }
  if (isOmdb) {
    if (f.imdb_rating) {
      list.push({
        source: 'imdb',
        label: 'IMDb',
        kind: 'score',
        display: `${f.imdb_rating}/10`,
        votes: f.imdb_votes || null,
      });
    } else if (f.tmdb_vote !== null && f.tmdb_vote !== undefined && f.tmdb_vote !== '') {
      list.push({
        source: 'imdb',
        label: 'IMDb',
        kind: 'score',
        display: `${Number(f.tmdb_vote).toFixed(1)}/10`,
      });
    }
    if (f.rotten_tomatoes) {
      list.push({ source: 'omdb', label: 'Rotten Tomatoes', kind: 'score', display: String(f.rotten_tomatoes) });
    }
    if (f.metacritic) {
      list.push({ source: 'omdb', label: 'Metacritic', kind: 'score', display: String(f.metacritic) });
    }
  } else if (f.imdb_rating !== null && f.imdb_rating !== undefined && f.imdb_rating !== '') {
    const numR = Number(f.imdb_rating);
    if (Number.isFinite(numR)) {
      list.push({
        source: 'imdb',
        label: 'IMDb',
        kind: 'score',
        display: `${numR.toFixed(1)}/10`,
        votes: f.imdb_votes || null,
      });
    }
  }
  return list;
}

const WIKI_CRITICISM_COLLAPSE_THRESHOLD = 1050;
const WIKI_CRITICISM_PREVIEW_CHARS = 950;
let wikiCriticismModalToken = 0;
const wikiCriticismCacheBySig = new Map();
const wikiCriticismPromiseBySig = new Map();
const wikiCriticismExpandedBySig = new Set();

function getWikiCriticismItemInfo(f, itemKey) {
  if (!f || typeof f !== 'object') return null;
  const mediaType = resolveItemMediaType(f, itemKey);
  const title = String(f.titolo_it || '').trim();
  const origTitle = String(f.titolo_orig || '').trim();
  const year = f.anno ? String(f.anno).trim() : '';

  let wikiUrl = String(f.wiki_url || '').trim();
  if (!wikiUrl && Array.isArray(f.reviews)) {
    const wikiRev = f.reviews.find(r => r && r.source === 'wikipedia' && r.url && /it\.wikipedia\.org/i.test(String(r.url)));
    if (wikiRev) wikiUrl = String(wikiRev.url).trim();
  }
  if (wikiUrl && !/it\.wikipedia\.org/i.test(wikiUrl)) {
    wikiUrl = '';
  }

  let wikidataId = String(
    f.wikidata_id
    || (f.external_ids && f.external_ids.wikidata_id)
    || (f.source_entries && f.source_entries.wikipedia && f.source_entries.wikipedia.wikidata_id)
    || ''
  ).trim().toUpperCase();
  if (!/^Q\d+$/.test(wikidataId)) wikidataId = '';

  let tmdbId = '';
  const rawTmdbId = f.tmdb_id
    || (f.external_ids && f.external_ids.tmdb_id)
    || (f.source === 'tmdb' ? f.id : '');
  if (rawTmdbId && /^\d+$/.test(String(rawTmdbId).trim())) {
    tmdbId = String(rawTmdbId).trim();
  } else if (f.tmdb_url) {
    const tm = String(f.tmdb_url).match(/\/(?:movie|tv)\/(\d+)/);
    if (tm) tmdbId = tm[1];
  }

  if (!wikiUrl && !wikidataId && !tmdbId && !title && !origTitle) return null;
  const sig = `${mediaType}|${wikiUrl}|${wikidataId}|${tmdbId}|${title.toLowerCase()}|${origTitle.toLowerCase()}|${year}`;
  return { sig, mediaType, title, origTitle, year, wikiUrl, wikidataId, tmdbId };
}

function truncateWikiCriticismPreview(fullText, maxChars = WIKI_CRITICISM_PREVIEW_CHARS) {
  const txt = String(fullText || '').trim();
  if (txt.length <= maxChars) return txt;
  const slice = txt.slice(0, maxChars);
  const lastSentence = Math.max(slice.lastIndexOf('. '), slice.lastIndexOf('! '), slice.lastIndexOf('? '));
  if (lastSentence >= Math.floor(maxChars * 0.65)) {
    return `${slice.slice(0, lastSentence + 1).trim()} …`;
  }
  const lastSpace = slice.lastIndexOf(' ');
  return `${(lastSpace > 0 ? slice.slice(0, lastSpace) : slice).trim()}…`;
}

function renderWikiCriticismParagraphsHtml(text, q) {
  return String(text || '')
    .split(/\n{2,}/)
    .map(p => p.trim())
    .filter(Boolean)
    .map(p => `<p>${highlight(p, q)}</p>`)
    .join('');
}

function renderWikiCriticismBlockHtml(sig, data, q) {
  if (!data || !data.found || !String(data.text || '').trim()) return '';
  const fullText = String(data.text).trim();
  const isLong = fullText.length > WIKI_CRITICISM_COLLAPSE_THRESHOLD;
  const isExpanded = !isLong || wikiCriticismExpandedBySig.has(sig);
  const shownText = isExpanded ? fullText : truncateWikiCriticismPreview(fullText);
  const srcLink = data.section_url
    ? `<a href="${escHtml(data.section_url)}" target="_blank" rel="noopener noreferrer" style="margin-left:auto;font-size:0.78rem;font-weight:600;color:var(--ink-teal);">Apri fonte</a>`
    : '';
  const toggleHtml = isLong
    ? `<div class="wiki-criticism-toggle-row"><button type="button" class="wiki-criticism-toggle-btn" onclick="toggleWikiCriticismExpand()">${isExpanded ? 'Riduci' : 'Leggi tutta'}</button></div>`
    : '';
  return `
    <div class="unified-review-block wiki-criticism-block">
      <div class="unified-review-header"><span>Critica Wikipedia</span>${srcLink}</div>
      <div class="unified-review-text wiki-criticism-body">${renderWikiCriticismParagraphsHtml(shownText, q)}</div>
      ${toggleHtml}
    </div>
  `;
}

function fetchWikiCriticismForItem(info) {
  if (!info || !info.sig) return Promise.resolve(null);
  if (wikiCriticismCacheBySig.has(info.sig)) {
    return Promise.resolve(wikiCriticismCacheBySig.get(info.sig));
  }
  if (wikiCriticismPromiseBySig.has(info.sig)) {
    return wikiCriticismPromiseBySig.get(info.sig);
  }
  const params = new URLSearchParams();
  if (info.title) params.set('title', info.title);
  if (info.origTitle) params.set('orig_title', info.origTitle);
  if (info.year) params.set('year', info.year);
  if (info.mediaType) params.set('media_type', info.mediaType);
  if (info.wikiUrl) params.set('wiki_url', info.wikiUrl);
  if (info.wikidataId) params.set('wikidata_id', info.wikidataId);
  if (info.tmdbId) params.set('tmdb_id', info.tmdbId);

  const prom = fetch(`${API_ENDPOINTS.wikiCriticism}?${params.toString()}`)
    .then(r => (r.ok ? r.json() : null))
    .then(data => {
      if (data && data.ok === true) {
        wikiCriticismCacheBySig.set(info.sig, data);
        return data;
      }
      return null;
    })
    .catch(() => null)
    .finally(() => {
      wikiCriticismPromiseBySig.delete(info.sig);
    });

  wikiCriticismPromiseBySig.set(info.sig, prom);
  return prom;
}

function hydrateModalWikiCriticism(itemKey, f, token, q) {
  const info = getWikiCriticismItemInfo(f, itemKey);
  if (!info) return;
  if (wikiCriticismCacheBySig.has(info.sig)) {
    const cached = wikiCriticismCacheBySig.get(info.sig);
    const slot = document.getElementById('wikiCriticismSlot');
    if (slot && cached && cached.found && String(cached.text || '').trim()) {
      slot.innerHTML = renderWikiCriticismBlockHtml(info.sig, cached, q);
    }
    return;
  }
  fetchWikiCriticismForItem(info).then(data => {
    if (token !== wikiCriticismModalToken || activeKey !== itemKey) return;
    if (!modal || !modal.classList.contains('open')) return;
    const slot = document.getElementById('wikiCriticismSlot');
    if (!slot || !data || !data.found || !String(data.text || '').trim()) return;
    slot.innerHTML = renderWikiCriticismBlockHtml(info.sig, data, q);
  });
}

window.toggleWikiCriticismExpand = function() {
  if (!activeModalItem || !activeKey) return;
  const info = getWikiCriticismItemInfo(activeModalItem, activeKey);
  if (!info) return;
  const data = wikiCriticismCacheBySig.get(info.sig);
  if (!data || !data.found) return;
  if (wikiCriticismExpandedBySig.has(info.sig)) {
    wikiCriticismExpandedBySig.delete(info.sig);
  } else {
    wikiCriticismExpandedBySig.add(info.sig);
  }
  const slot = document.getElementById('wikiCriticismSlot');
  if (!slot) return;
  const q = input.value.trim() ? lastQuery : '';
  slot.innerHTML = renderWikiCriticismBlockHtml(info.sig, data, q);
};

function renderModalView(itemKey) {
  const f = getModalOrMapItem(itemKey, true);
  if (!f) return;
  activeKey = itemKey;
  activeModalItem = f;
  activeModalItemKey = itemKey;
  const modalToken = ++wikiCriticismModalToken;
  const resolvedMediaType = resolveItemMediaType(f, itemKey);
  const modalFavStarHtml = renderFavoriteStarButtonHtml(f, itemKey, true);
  const q = input.value.trim() ? lastQuery : '';
  const isTmdb = f.source === 'tmdb';
  const isOmdb = f.source === 'omdb';
  const isUnified = f.source === 'unified';
  const isWiki = f.source === 'wikipedia';
  const isDiscoverKey = /^(novita_(movie|tv|anime)_|rec_)/.test(String(itemKey || ''));
  const isSearchModal = (appMode !== 'discover') && !isDiscoverKey;
  const initialCritInfo = isSearchModal ? getWikiCriticismItemInfo(f, itemKey) : null;
  const initialCritData = (initialCritInfo && wikiCriticismCacheBySig.get(initialCritInfo.sig)) || null;
  const initialCritHtml = (initialCritInfo && initialCritData)
    ? renderWikiCriticismBlockHtml(initialCritInfo.sig, initialCritData, q)
    : '';
  const wikiCriticismSlotHtml = isSearchModal
    ? `<div id="wikiCriticismSlot" class="wiki-criticism-slot">${initialCritHtml}</div>`
    : '';

  if (isUnified || (appMode === 'discover' && isTmdb)) {
    const effectiveSources = (Array.isArray(f.sources) && f.sources.length)
      ? f.sources
      : (isTmdb ? ['tmdb'] : []);
    const isDiscoverOnly = (appMode === 'discover') && effectiveSources.length === 1 && effectiveSources[0] === 'tmdb';
    const badges = (isDiscoverOnly || isSearchModal) ? '' : effectiveSources.map(renderSourceBadge).join('');
    const posterHtml = renderModalPosterHtml(f);
    const isTvItem = isTvLikeMediaType(resolvedMediaType);
    const metaBlockHtml = renderModalCoreMetaHtml(f, isTvItem, resolvedMediaType);

    const effectiveReviews = (Array.isArray(f.reviews) && f.reviews.length)
      ? f.reviews
      : (isTmdb && String(f.recensione || '').trim()
          ? [{
              source: 'tmdb',
              label: isDiscoverOnly ? 'Sinossi' : 'Sinossi TMDB',
              text: String(f.recensione).trim(),
              url: f.tmdb_url || '',
            }]
          : []);

    const hasDubiousReview = effectiveReviews.some(rev => rev.dubious);
    const alertHtml = (f.local_match_status === 'dubious' && f.dubious_alert && !hasDubiousReview)
      ? `<div class="match-alert-dubious">⚠ ${escHtml(f.dubious_alert)}</div>`
      : '';

    const hasLocalReview = effectiveReviews.some(rev => rev && rev.source === 'local');
    const reviewsHtml = effectiveReviews.map(rev => {
      const revLink = rev.url
        ? `<a href="${escHtml(rev.url)}" target="_blank" rel="noopener" style="margin-left:auto;font-size:0.78rem;font-weight:600;color:var(--ink-teal);">Apri fonte</a>`
        : '';
      const revAlert = (rev.dubious && f.dubious_alert)
        ? `<div class="match-alert-dubious" style="margin:4px 0 6px;">⚠ ${escHtml(f.dubious_alert)}</div>`
        : '';
      const revBadge = (isSearchModal || (isDiscoverOnly && rev.source === 'tmdb')) ? '' : `${renderSourceBadge(rev.source)} `;
      const revLabel = isSearchModal
        ? renderSearchReviewLabel(rev)
        : ((isDiscoverOnly && rev.source === 'tmdb' && /^Sinossi\s*TMDB$/i.test(String(rev.label || '').trim()))
            ? 'Sinossi'
            : String(rev.label || ''));
      const revFooter = (isSearchModal && rev.source === 'local' && f.local_film)
        ? renderMereghettiReviewFooterHtml(itemKey)
        : '';
      return `
        <div class="unified-review-block">
          <div class="unified-review-header">${revBadge}<span>${escHtml(revLabel)}</span>${revLink}</div>
          ${revAlert}
          <div class="unified-review-text">${highlight(rev.text || '', q)}</div>
          ${revFooter}
        </div>
      `;
    }).join('');

    const emptyLocalReviewHtml = (isSearchModal && f.local_film && !hasLocalReview)
      ? `
        <div class="unified-review-block">
          <div class="unified-review-header"><span>Giudizio Mereghetti 2011</span></div>
          <div class="unified-review-text dict-review-empty">Nessuna recensione inserita nel database locale.</div>
          ${renderMereghettiReviewFooterHtml(itemKey)}
        </div>
      `
      : '';

    const webHtml = (Array.isArray(f.web_results) && f.web_results.length > 0)
      ? `<div class="unified-review-block">
           <div class="unified-review-header">${isSearchModal ? '' : `${renderSourceBadge('web')} `}<span>Approfondimenti Web</span></div>
           <ul class="unified-web-list">
             ${f.web_results.map(w => `<li><a href="${escHtml(w.url)}" target="_blank" rel="noopener">${escHtml(w.title || w.url)}</a>${w.snippet ? ` — ${escHtml(w.snippet)}` : ''}</li>`).join('')}
           </ul>
         </div>`
      : '';

    const extLinks = [];
    if (!isSearchModal) {
      if (!isDiscoverOnly && f.tmdb_url) extLinks.push(`<a class="btn-std" style="text-decoration:none;" href="${escHtml(f.tmdb_url)}" target="_blank" rel="noopener">TMDB</a>`);
      if (f.omdb_url) extLinks.push(`<a class="btn-std" style="text-decoration:none;" href="${escHtml(f.omdb_url)}" target="_blank" rel="noopener">IMDb</a>`);
      if (f.wiki_url) extLinks.push(`<a class="btn-std" style="text-decoration:none;" href="${escHtml(f.wiki_url)}" target="_blank" rel="noopener">Wikipedia</a>`);
      const hasImdbInRatings = Array.isArray(f.ratings) && f.ratings.some(r => r && (r.source === 'imdb' || /imdb/i.test(String(r.label || ''))));
      if (f.imdb_rating && !hasImdbInRatings) {
        const imdbDet = formatImdbBadgeHtml(f, true);
        if (imdbDet && !extLinks.some(l => l.includes('>IMDb<'))) {
          extLinks.push(imdbDet);
        }
      }
    }
    const detailsReady = Boolean(f._tvDetailsLoaded || f._movieDetailsLoaded || f.trailer);
    const trailerBtnHtml = renderTrailerButtonHtml(f, detailsReady);

    const backBtnHtml = renderModalBackButtonHtml();
    const localFilmBtnHtml = (!isSearchModal && f.local_film)
      ? `<button type="button" class="btn-wiki" onclick="openLocalFromUnified('${itemKey}')">Apri scheda Mereghetti (Verifica / Edit)</button>`
      : '';

    modalBody.innerHTML = `
      ${(backBtnHtml || localFilmBtnHtml) ? `<div class="modal-utility-actions">${backBtnHtml}${localFilmBtnHtml}</div>` : ''}
      <div class="modal-top-actions">
        ${renderStreamingFreeButtonHtml(itemKey, false)}
        ${trailerBtnHtml}
      </div>
      ${renderStreamingBadgesSlotHtml(itemKey, false)}
      <div id="streamingPanel" class="modal-streaming-feedback"></div>
      <div class="unified-card-layout" style="margin-bottom:10px;">
        ${posterHtml}
        <div class="unified-card-main">
          <h2 class="modal-title">${escHtml(f.titolo_it || '(Senza titolo)')}${modalFavStarHtml ? `&#160;${modalFavStarHtml}` : ''}</h2>
          ${metaBlockHtml}
          ${renderTvSeasonsBoxHtml(f)}
          ${badges ? `<div class="unified-badges-row" style="margin-top:8px;">${badges}</div>` : ''}
          ${alertHtml}
          ${renderDiscrepanciesHtml(f.discrepancies, { plainSources: isSearchModal })}
          ${renderUnifiedRatingsHtml(f.ratings, { hideTmdbBadge: isDiscoverOnly, layout: isSearchModal ? 'strip' : 'chips' })}
        </div>
      </div>
      ${(reviewsHtml || emptyLocalReviewHtml || webHtml || wikiCriticismSlotHtml) ? `<div class="unified-reviews-list">${reviewsHtml}${emptyLocalReviewHtml}${wikiCriticismSlotHtml}${webHtml}</div>` : ''}
      ${(isSearchModal && f.local_film) ? '<div id="wikiPanel"></div>' : ''}
      ${appMode !== 'discover' ? `<div class="modal-export-bar">
        <span style="font-size:0.8rem;font-weight:600;color:#475569;margin-right:2px;">Esporta scheda:</span>
        <button type="button" class="btn-std export-btn" onclick="exportSingleFilm('${itemKey}', 'xlsx')">Excel (.xlsx)</button>
        <button type="button" class="btn-std export-btn" onclick="exportSingleFilm('${itemKey}', 'pdf')">PDF (.pdf)</button>
        <button type="button" class="btn-std export-btn" onclick="exportSingleFilm('${itemKey}', 'docx')">Word (.docx)</button>
        <span id="exportSingleStatus" style="font-size:0.8rem;color:#475569;margin-left:auto;"></span>
      </div>` : ''}
      ${(!isSearchModal && extLinks.length) ? `<div class="modal-footer">
        ${extLinks.join(' ')}
        <span style="flex:1;"></span>
      </div>` : ''}
      ${renderRecommendationsSectionHtml(itemKey)}
    `;
    modal.classList.add('open');
    modal.scrollTop = 0;
    if (appMode === 'discover') {
      loadRecommendationsForModal(itemKey, f);
    } else {
      loadSameCreatorWorksForModal(itemKey, f);
      if (isSearchModal) hydrateModalWikiCriticism(itemKey, f, modalToken, q);
    }
    // Lazy-load full TV show details (seasons, episodes, creators, cast, trailer, HD poster)
    if (isTvItem && f.id && !f._tvDetailsLoaded) {
      f._tvDetailsLoaded = true;
      const tvIdStr = String(f.id);
      const cachedTv = tmdbTvDetailsCache.get(tvIdStr);
      const applyTvDetail = (det) => {
        if (!det || activeKey !== itemKey) return;
        const nextOverview = String(det.recensione || f.recensione || '').trim();
        const nextReviews = effectiveReviews.length
          ? effectiveReviews
          : (nextOverview
              ? [{
                  source: 'tmdb',
                  label: isDiscoverOnly ? 'Sinossi' : 'Sinossi TMDB',
                  text: nextOverview,
                  url: det.tmdb_url || f.tmdb_url || '',
                }]
              : []);
        const mergedTv = {
          ...f,
          ...det,
          media_type: resolvedMediaType,
          source: isUnified ? f.source : 'unified',
          sources: effectiveSources.length ? effectiveSources : ['tmdb'],
          ratings: Array.isArray(f.ratings) ? f.ratings : [],
          reviews: nextReviews,
          _tvDetailsLoaded: true,
        };
        currentItemsMap[itemKey] = mergedTv;
        activeModalItem = mergedTv;
        renderModalView(itemKey);
      };
      if (cachedTv && cachedTv.trailer !== undefined && Array.isArray(cachedTv.seasons) && cachedTv.cast) {
        applyTvDetail(cachedTv);
      } else {
        fetch(`${API_ENDPOINTS.tmdbTv}?id=${encodeURIComponent(tvIdStr)}`)
          .then(r => r.json())
          .then(d => {
            if (!d || !d.ok || !d.film) return;
            tmdbTvDetailsCache.set(tvIdStr, d.film);
            if (d.film.stagioni) updateTvSeasonsBadges(tvIdStr, d.film.stagioni);
            applyTvDetail(d.film);
          })
          .catch(() => {});
      }
    }
    // Lazy-load full movie details (trailer, HD poster, director_ids) when a TMDB movie id is present
    const tmdbMovieId = (!isTvItem && effectiveSources.includes('tmdb') && f.tmdb_url)
      ? (String(f.tmdb_url).match(/\/movie\/(\d+)/) || [])[1]
      : '';
    if (!isTvItem && tmdbMovieId && !f._movieDetailsLoaded && (!f.trailer || !f.cast || !Array.isArray(f.director_ids) || !f.director_ids.length)) {
      f._movieDetailsLoaded = true;
      fetch(`${API_ENDPOINTS.tmdbMovie}?id=${encodeURIComponent(tmdbMovieId)}`)
        .then(r => r.json())
        .then(d => {
          if (!d || !d.ok || !d.film || activeKey !== itemKey) return;
          const det = d.film;
          const nextOverview = String(det.recensione || f.recensione || '').trim();
          const nextReviews = effectiveReviews.length
            ? effectiveReviews
            : (nextOverview
                ? [{
                    source: 'tmdb',
                    label: isDiscoverOnly ? 'Sinossi' : 'Sinossi TMDB',
                    text: nextOverview,
                    url: det.tmdb_url || f.tmdb_url || '',
                  }]
                : []);
          const mergedMovie = {
            ...f,
            media_type: resolvedMediaType,
            source: isUnified ? f.source : 'unified',
            sources: effectiveSources.length ? effectiveSources : ['tmdb'],
            ratings: Array.isArray(f.ratings) ? f.ratings : [],
            reviews: nextReviews,
            titolo_orig: f.titolo_orig || det.titolo_orig || '',
            paese: f.paese || det.paese || '',
            durata_min: f.durata_min || det.durata_min || null,
            generi: f.generi || det.generi || '',
            regista: f.regista || det.regista || '',
            director_ids: (Array.isArray(det.director_ids) && det.director_ids.length) ? det.director_ids : (f.director_ids || []),
            cast: f.cast || det.cast || '',
            trailer: det.trailer || f.trailer || null,
            poster_path: det.poster_path || f.poster_path || '',
            poster_hd_url: det.poster_hd_url || f.poster_hd_url || '',
            _movieDetailsLoaded: true,
          };
          currentItemsMap[itemKey] = mergedMovie;
          activeModalItem = mergedMovie;
          renderModalView(itemKey);
        })
        .catch(() => {});
    }
    return;
  }

  if (isWiki) {
    const posterHtml = renderModalPosterHtml(f);
    const wikiLinkHtml = f.wiki_url
      ? `<a href="${escHtml(f.wiki_url)}" target="_blank" rel="noopener" style="margin-left:auto;font-size:0.78rem;font-weight:600;color:var(--ink-teal);">Apri fonte</a>`
      : '';
    const wikiBodyHtml = isSearchModal
      ? `<div class="unified-reviews-list">
           ${(f.extract || f.wiki_url) ? `<div class="unified-review-block">
             <div class="unified-review-header"><span>Scheda / Trama Wikipedia</span>${wikiLinkHtml}</div>
             ${f.extract ? `<div class="unified-review-text">${highlight(f.extract, q)}</div>` : ''}
           </div>` : ''}
           ${wikiCriticismSlotHtml}
         </div>`
      : '';
    modalBody.innerHTML = `
      ${isSearchModal ? '' : `<div class="unified-badges-row">${renderSourceBadge('wikipedia')}</div>`}
      <div class="unified-card-layout">
        ${posterHtml}
        <div class="unified-card-main">
          <h2 class="modal-title">${escHtml(f.titolo_it || '(Senza titolo)')}</h2>
          ${f.anno ? `<div class="modal-meta"><strong>Anno:</strong> ${escHtml(String(f.anno))}</div>` : ''}
          ${(!isSearchModal && f.extract) ? `<div class="modal-review" style="margin-top:10px;padding-top:10px;">${highlight(f.extract, q)}</div>` : ''}
        </div>
      </div>
      ${wikiBodyHtml}
      <div class="modal-export-bar">
        <span style="font-size:0.8rem;font-weight:600;color:#475569;margin-right:2px;">Esporta scheda:</span>
        <button type="button" class="btn-std export-btn" onclick="exportSingleFilm('${itemKey}', 'xlsx')">Excel (.xlsx)</button>
        <button type="button" class="btn-std export-btn" onclick="exportSingleFilm('${itemKey}', 'pdf')">PDF (.pdf)</button>
        <button type="button" class="btn-std export-btn" onclick="exportSingleFilm('${itemKey}', 'docx')">Word (.docx)</button>
        <span id="exportSingleStatus" style="font-size:0.8rem;color:#475569;margin-left:auto;"></span>
      </div>
      ${isSearchModal ? '' : `<div class="modal-footer">
        ${f.wiki_url ? `<a class="btn-std" style="text-decoration:none;" href="${escHtml(f.wiki_url)}" target="_blank" rel="noopener">Apri su Wikipedia</a>` : ''}
      </div>`}
    `;
    modal.classList.add('open');
    modal.scrollTop = 0;
    if (isSearchModal) hydrateModalWikiCriticism(itemKey, f, modalToken, q);
    return;
  }

  if (isTmdb || isOmdb) {
    const isTvTmdb = isTmdb && isTvLikeMediaType(resolvedMediaType);
    const posterHtml = renderModalPosterHtml(f);
    const metaBlockHtml = renderModalCoreMetaHtml(f, isTvTmdb, resolvedMediaType);
    const ratingText = isTmdb ? formatFilmRating(f, true) : (f.tmdb_vote ? `★ ${Number(f.tmdb_vote).toFixed(1)}/10 (IMDb)` : '');
    const sourceBadgeHtml = renderSourceBadge(isTmdb ? 'tmdb' : 'omdb');
    const extUrl = isTmdb ? (f.tmdb_url || 'https://www.themoviedb.org/') : (f.omdb_url || 'https://www.omdbapi.com/');
    const extLabel = isTmdb ? 'Apri su TMDB' : 'Apri su IMDb';
    const detailsReady = Boolean(f._tvDetailsLoaded || f._movieDetailsLoaded || f.trailer);
    const trailerBtnHtml = isTmdb ? renderTrailerButtonHtml(f, detailsReady) : '';
    const backBtnHtml = renderModalBackButtonHtml();
    const localFilmBtnHtml = (!isSearchModal && f.local_film)
      ? `<button type="button" class="btn-wiki" onclick="openLocalFromUnified('${itemKey}')">Apri scheda Mereghetti (Verifica / Edit)</button>`
      : '';
    const ratingsBlockHtml = isSearchModal
      ? renderUnifiedRatingsHtml(buildSingleSourceRatingsForModal(f, isTmdb, isOmdb), { layout: 'strip' })
      : (ratingText
          ? `<div class="modal-stars" style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;"><span>${escHtml(ratingText)}</span>${formatImdbBadgeHtml(f, true)}</div>`
          : (f.imdb_rating ? `<div class="modal-stars">${formatImdbBadgeHtml(f, true)}</div>` : ''));
    let reviewsSectionHtml = '';
    if (isSearchModal) {
      const blocks = [];
      if (f.local_film) {
        const localRec = String(f.local_film.recensione || '').trim();
        blocks.push(`
          <div class="unified-review-block">
            <div class="unified-review-header"><span>Giudizio Mereghetti 2011</span></div>
            ${localRec
              ? `<div class="unified-review-text">${highlight(localRec, q)}</div>`
              : `<div class="unified-review-text dict-review-empty">Nessuna recensione inserita nel database locale.</div>`}
            ${renderMereghettiReviewFooterHtml(itemKey)}
          </div>
        `);
      }
      if (f.recensione) {
        const sinossiTitle = isTmdb ? 'Sinossi TMDB' : 'Sinossi OMDb';
        const srcLink = extUrl
          ? `<a href="${escHtml(extUrl)}" target="_blank" rel="noopener" style="margin-left:auto;font-size:0.78rem;font-weight:600;color:var(--ink-teal);">Apri fonte</a>`
          : '';
        blocks.push(`
          <div class="unified-review-block">
            <div class="unified-review-header"><span>${sinossiTitle}</span>${srcLink}</div>
            <div class="unified-review-text">${highlight(f.recensione, q)}</div>
          </div>
        `);
      }
      if (blocks.length || wikiCriticismSlotHtml) {
        reviewsSectionHtml = `<div class="unified-reviews-list">${blocks.join('')}${wikiCriticismSlotHtml}</div>`;
      }
    } else if (f.recensione) {
      reviewsSectionHtml = `<div class="modal-review"><strong>Sinossi:</strong> ${highlight(f.recensione, q)}</div>`;
    }

    let html = `
      ${(backBtnHtml || localFilmBtnHtml) ? `<div class="modal-utility-actions">${backBtnHtml}${localFilmBtnHtml}</div>` : ''}
      <div class="modal-top-actions">
        ${renderStreamingFreeButtonHtml(itemKey, false)}
        ${trailerBtnHtml}
      </div>
      ${renderStreamingBadgesSlotHtml(itemKey, false)}
      <div id="streamingPanel" class="modal-streaming-feedback"></div>
      <div class="unified-card-layout" style="margin-bottom:10px;">
        ${posterHtml}
        <div class="unified-card-main">
          <h2 class="modal-title">${escHtml(f.titolo_it || '(Senza titolo)')}${modalFavStarHtml ? `&#160;${modalFavStarHtml}` : ''}</h2>
          ${metaBlockHtml}
          ${renderTvSeasonsBoxHtml(f)}
          ${isSearchModal ? '' : `<div class="unified-badges-row" style="margin-top:8px;">${sourceBadgeHtml}</div>`}
          ${ratingsBlockHtml}
        </div>
      </div>
      ${reviewsSectionHtml}
      ${(isSearchModal && f.local_film) ? '<div id="wikiPanel"></div>' : ''}
    `;

    html += `
      <div class="modal-export-bar">
        <span style="font-size:0.8rem;font-weight:600;color:#475569;margin-right:2px;">Esporta scheda:</span>
        <button type="button" class="btn-std export-btn" onclick="exportSingleFilm('${itemKey}', 'xlsx')">Excel (.xlsx)</button>
        <button type="button" class="btn-std export-btn" onclick="exportSingleFilm('${itemKey}', 'pdf')">PDF (.pdf)</button>
        <button type="button" class="btn-std export-btn" onclick="exportSingleFilm('${itemKey}', 'docx')">Word (.docx)</button>
        <span id="exportSingleStatus" style="font-size:0.82rem;color:#475569;margin-left:auto;"></span>
      </div>
      ${isSearchModal ? '' : `<div class="modal-footer">
        <a class="btn-std" style="text-decoration:none;" href="${escHtml(extUrl)}" target="_blank" rel="noopener">${extLabel}</a>
      </div>`}
      ${renderRecommendationsSectionHtml(itemKey)}
    `;
    modalBody.innerHTML = html;
    modal.classList.add('open');
    modal.scrollTop = 0;
    if (appMode === 'discover') {
      if (isTmdb) loadRecommendationsForModal(itemKey, f);
    } else {
      loadSameCreatorWorksForModal(itemKey, f);
      if (isSearchModal) hydrateModalWikiCriticism(itemKey, f, modalToken, q);
    }

    if (isTmdb && f.id && !f.trailer) {
      if (isTvTmdb && !f._tvDetailsLoaded) {
        f._tvDetailsLoaded = true;
        const tvIdStr = String(f.id);
        fetch(`${API_ENDPOINTS.tmdbTv}?id=${encodeURIComponent(tvIdStr)}`)
          .then(r => r.json())
          .then(d => {
            if (!d || !d.ok || !d.film) return;
            tmdbTvDetailsCache.set(tvIdStr, d.film);
            if (d.film.stagioni) updateTvSeasonsBadges(tvIdStr, d.film.stagioni);
            if (activeKey !== itemKey) return;
            const mergedTv = {
              ...f,
              ...d.film,
              media_type: resolveItemMediaType(f, itemKey),
              _tvDetailsLoaded: true,
            };
            currentItemsMap[itemKey] = mergedTv;
            activeModalItem = mergedTv;
            renderModalView(itemKey);
          })
          .catch(() => {});
      } else if (!isTvTmdb && !f._movieDetailsLoaded) {
        f._movieDetailsLoaded = true;
        fetch(`${API_ENDPOINTS.tmdbMovie}?id=${encodeURIComponent(f.id)}`)
          .then(r => r.json())
          .then(d => {
            if (!d || !d.ok || !d.film || activeKey !== itemKey) return;
            const mergedMovie = {
              ...f,
              ...d.film,
              media_type: resolveItemMediaType(f, itemKey),
              _movieDetailsLoaded: true,
            };
            currentItemsMap[itemKey] = mergedMovie;
            activeModalItem = mergedMovie;
            renderModalView(itemKey);
          })
          .catch(() => {});
      }
    }
    return;
  }

  const metaBlockHtml = renderModalCoreMetaHtml(f, false);
  const posterHtml = renderModalPosterHtml(f);

  let badgesHtml = '';
  if (f.editato || f.verificato) {
    badgesHtml += '<div class="status-badges">';
    if (f.editato) badgesHtml += '<span class="status-pill edited">Modificata manualmente</span>';
    if (f.verificato) badgesHtml += `<span class="status-pill verified">Info verificate con ${escHtml(f.verificato_fonte || 'Wikipedia')}</span>`;
    badgesHtml += '</div>';
  }

  const localRatingsHtml = isSearchModal
    ? renderUnifiedRatingsHtml(buildSingleSourceRatingsForModal(f, false, false), { layout: 'strip' })
    : ((f.stelle !== null && f.stelle !== undefined && f.stelle !== '')
        ? `<div class="modal-stars" style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;"><span>${formatStars(f.stelle)}</span>${formatImdbBadgeHtml(f, true)}</div>`
        : (f.imdb_rating ? `<div class="modal-stars">${formatImdbBadgeHtml(f, true)}</div>` : ''));

  let html = `
    <div class="modal-top-actions">
      ${renderStreamingFreeButtonHtml(itemKey, false)}
    </div>
    ${renderStreamingBadgesSlotHtml(itemKey, false)}
    <div id="streamingPanel" class="modal-streaming-feedback"></div>
    <div class="unified-card-layout" style="margin-bottom:10px;">
      ${posterHtml}
      <div class="unified-card-main">
        <h2 class="modal-title">${escHtml(f.titolo_it || '(Senza titolo)')}</h2>
        ${metaBlockHtml}
        ${isSearchModal ? '' : `<div class="unified-badges-row" style="margin-top:8px;">${renderSourceBadge('local')}</div>`}
        ${badgesHtml}
        ${localRatingsHtml}
      </div>
    </div>
  `;
  if (isSearchModal) {
    const recText = String(f.recensione || '').trim();
    html += `
      <div class="unified-reviews-list">
        <div class="unified-review-block">
          <div class="unified-review-header"><span>Giudizio Mereghetti 2011</span></div>
          ${recText
            ? `<div class="unified-review-text">${highlight(recText, q)}</div>`
            : `<div class="unified-review-text dict-review-empty">Nessuna recensione inserita nel database locale.</div>`}
          ${renderMereghettiReviewFooterHtml(itemKey)}
        </div>
        ${wikiCriticismSlotHtml}
      </div>
    `;
  } else if (f.recensione) {
    html += `<div class="modal-review">${highlight(f.recensione, q)}</div>`;
  }

  html += `
    <div id="wikiPanel"></div>
    <div class="modal-export-bar">
      <span style="font-size:0.8rem;font-weight:600;color:#475569;margin-right:2px;">Esporta scheda:</span>
      <button type="button" class="btn-std export-btn" onclick="exportSingleFilm('${itemKey}', 'xlsx')">Excel (.xlsx)</button>
      <button type="button" class="btn-std export-btn" onclick="exportSingleFilm('${itemKey}', 'pdf')">PDF (.pdf)</button>
      <button type="button" class="btn-std export-btn" onclick="exportSingleFilm('${itemKey}', 'docx')">Word (.docx)</button>
      <span id="exportSingleStatus" style="font-size:0.8rem;color:#475569;margin-left:auto;"></span>
    </div>
    ${isSearchModal ? '' : `<div class="modal-footer">
      <button type="button" class="btn-wiki" onclick="verifyWikipedia('${itemKey}')">Verifica su Wikipedia</button>
      <button type="button" class="btn-std" onclick="renderModalEdit('${itemKey}')">Edit</button>
    </div>`}
    ${renderRecommendationsSectionHtml(itemKey)}
  `;
  modalBody.innerHTML = html;
  modal.classList.add('open');
  modal.scrollTop = 0;
  if (appMode !== 'discover') {
    loadSameCreatorWorksForModal(itemKey, f);
    if (isSearchModal) hydrateModalWikiCriticism(itemKey, f, modalToken, q);
  }
}
window.openCardFromList = function(itemKey) {
  const sel = window.getSelection ? window.getSelection().toString().trim() : '';
  if (sel.length > 0) return;
  modalHistory = [];
  modalEditReturnContext = null;
  activeModalItem = null;
  activeModalItemKey = null;
  renderModalView(itemKey);
};
window.openModal = renderModalView;

function renderWikiPanel(itemKey) {
  const panel = document.getElementById('wikiPanel');
  const res = window._pendingWikiRes;
  if (!panel || !res) return;

  const comp = res.comparison || [];
  const diffs = res.diffs || [];
  const wdLink = res.wikidata_url ? ` &middot; <a href="${escHtml(res.wikidata_url)}" target="_blank" rel="noopener">Wikidata</a>` : '';

  const rowsHtml = comp.map(c => {
    if (c.status === 'diff') {
      const idx = diffs.findIndex(d => d.field === c.field);
      return `
        <div class="diff-row">
          <strong>${escHtml(c.label)}</strong>
          <div><small>DB:</small> ${escHtml(c.db_value ?? '(vuoto)')}</div>
          <div><small>${escHtml(res.source)}:</small> ${escHtml(c.online_value)}</div>
          <button type="button" class="btn-save" onclick="applyWikiField('${itemKey}', ${idx})">Accetta</button>
        </div>
      `;
    }
    const badge = c.status === 'missing'
      ? '<span style="color:#64748b;font-size:0.84rem;">Mancante online</span>'
      : c.status === 'accepted'
        ? '<span style="color:#16a34a;font-size:0.84rem;font-weight:700;">&#10003; Accettata</span>'
        : '<span style="color:#16a34a;font-size:0.84rem;font-weight:700;">&#10003; Uguale</span>';
    return `
      <div class="diff-row">
        <strong>${escHtml(c.label)}</strong>
        <div><small>DB:</small> ${escHtml(c.db_value ?? '(vuoto)')}</div>
        <div><small>Online:</small> ${escHtml(c.online_value ?? '(mancante)')}</div>
        ${badge}
      </div>
    `;
  }).join('');

  const acceptAllBtn = diffs.length > 0
    ? `<button type="button" class="btn-save" onclick="applyAllWiki('${itemKey}')">Accetta tutte</button>`
    : '';

  panel.innerHTML = `
    <div class="sub-panel">
      <h3>Confronto DB vs ${escHtml(res.source)} (<a href="${escHtml(res.url)}" target="_blank" rel="noopener">Wikipedia</a>${wdLink})</h3>
      <p style="font-size:0.85rem;color:#475569;margin:0 0 8px;">Nota: recensione e stelle restano sempre invariate.</p>
      ${rowsHtml}
      <div class="modal-footer" style="margin-top:10px;padding-top:10px;">
        <button type="button" class="btn-cancel" onclick="closeWikiPanel()">Chiudi</button>
        ${acceptAllBtn}
      </div>
    </div>
  `;
}

window.closeWikiPanel = function() {
  window._pendingWikiRes = null;
  const panel = document.getElementById('wikiPanel');
  if (panel) panel.innerHTML = '';
};

window.verifyWikipedia = async function(itemKey) {
  const f = currentItemsMap[itemKey];
  if (!f) return;
  const localTarget = f.local_film || f;
  const panel = document.getElementById('wikiPanel');
  if (!panel) return;
  panel.innerHTML = `<div class="sub-panel">${renderMilkLoaderPlaceholderHtml({ size: 'md', label: 'Verifica Wikipedia', percent: null })}</div>`;
  hydrateMilkLoaders(panel);

  try {
    const resp = await fetch('/api/verify-wiki', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ id: localTarget.id }),
    });
    const res = await resp.json();
    if (!res.ok || res.offline) {
      panel.innerHTML = `<div class="sub-panel"><strong>Offline / Errore:</strong> ${escHtml(res.message || res.error || 'Impossibile verificare.')}</div>`;
      return;
    }
    if (!res.found) {
      panel.innerHTML = `<div class="sub-panel">${escHtml(res.message || 'Pagina non trovata.')}</div>`;
      return;
    }

    window._pendingWikiRes = res;
    if ((res.diffs || []).length === 0) {
      if (res.film) {
        if (f.local_film) syncLocalFilmIntoUnified(itemKey, res.film);
        else currentItemsMap[itemKey] = res.film;
      }
      renderModalView(itemKey);
    }
    renderWikiPanel(itemKey);
  } catch (err) {
    panel.innerHTML = `<div class="sub-panel">Errore di rete: ${escHtml(err.message)}</div>`;
  }
};

window.applyWikiField = async function(itemKey, diffIdx) {
  const f = currentItemsMap[itemKey];
  const res = window._pendingWikiRes;
  if (!f || !res || !res.diffs[diffIdx]) return;
  const localTarget = f.local_film || f;
  const d = res.diffs[diffIdx];
  const payload = { ...localTarget, [d.field]: d.online_value };
  const r = await fetch('/api/update', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  const data = await r.json();
  if (data.ok && data.film) {
    if (f.local_film) syncLocalFilmIntoUnified(itemKey, data.film);
    else currentItemsMap[itemKey] = data.film;
    const compItem = (res.comparison || []).find(c => c.field === d.field);
    if (compItem) {
      compItem.status = 'accepted';
      compItem.db_value = d.online_value;
    }
    res.diffs.splice(diffIdx, 1);
    if (res.diffs.length === 0) {
      const vr = await fetch('/api/mark-verified', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ id: localTarget.id, fonte: res.source }),
      });
      const vdata = await vr.json();
      if (vdata.film) {
        if (f.local_film) syncLocalFilmIntoUnified(itemKey, vdata.film);
        else currentItemsMap[itemKey] = vdata.film;
      }
    }
    renderModalView(itemKey);
    renderWikiPanel(itemKey);
    runSearch(true);
  }
};

window.applyAllWiki = async function(itemKey) {
  const f = currentItemsMap[itemKey];
  const res = window._pendingWikiRes;
  if (!f || !res) return;
  const localTarget = f.local_film || f;
  const payload = { ...localTarget };
  for (const d of res.diffs) {
    payload[d.field] = d.online_value;
  }
  const r = await fetch('/api/update', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  const data = await r.json();
  if (data.ok && data.film) {
    const vr = await fetch('/api/mark-verified', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ id: localTarget.id, fonte: res.source }),
    });
    const vdata = await vr.json();
    const finalLocal = vdata.film || data.film;
    if (f.local_film) syncLocalFilmIntoUnified(itemKey, finalLocal);
    else currentItemsMap[itemKey] = finalLocal;
    for (const c of (res.comparison || [])) {
      if (c.status === 'diff') {
        c.status = 'accepted';
        c.db_value = c.online_value;
      }
    }
    res.diffs = [];
    renderModalView(itemKey);
    renderWikiPanel(itemKey);
    runSearch(true);
  }
};

// ======================== EDIT & AI VERIFICA ASSISTITA ========================
window.cancelFilmEdit = function(itemKey) {
  const ctx = modalEditReturnContext;
  modalEditReturnContext = null;
  if (ctx && ctx.localKey === itemKey && ctx.parentKey && currentItemsMap[ctx.parentKey]) {
    renderModalView(ctx.parentKey);
    return;
  }
  renderModalView(itemKey);
};

window.renderModalEdit = function(itemKey) {
  const f = currentItemsMap[itemKey];
  if (!f) return;
  const starOpts = ['', '0.5', '1.0', '1.5', '2.0', '2.5', '3.0', '3.5', '4.0']
    .map(v => {
      const sel = (v === '' && (f.stelle === null || f.stelle === undefined)) || (v !== '' && Number(f.stelle) === Number(v)) ? 'selected' : '';
      return `<option value="${v}" ${sel}>${v === '' ? 'Nessuno' : v + ' ★'}</option>`;
    }).join('');

  modalBody.innerHTML = `
    <h2 class="modal-title">Modifica scheda Mereghetti</h2>
    <div id="editAiPanel"></div>
    <div class="edit-grid">
      <div class="edit-field full"><label for="ed_titolo_it">Titolo italiano</label><input id="ed_titolo_it" type="text" value="${escHtml(f.titolo_it)}" /></div>
      <div class="edit-field full"><label for="ed_titolo_orig">Titolo originale</label><input id="ed_titolo_orig" type="text" value="${escHtml(f.titolo_orig)}" /></div>
      <div class="edit-field"><label for="ed_stelle">Valutazione (stelle)</label><select id="ed_stelle">${starOpts}</select></div>
      <div class="edit-field"><label for="ed_anno">Anno</label><input id="ed_anno" type="number" value="${escHtml(f.anno)}" /></div>
      <div class="edit-field"><label for="ed_durata_min">Durata (minuti)</label><input id="ed_durata_min" type="number" value="${escHtml(f.durata_min)}" /></div>
      <div class="edit-field"><label for="ed_colore">Colore</label><input id="ed_colore" type="text" value="${escHtml(f.colore)}" placeholder="col o b/n" /></div>
      <div class="edit-field"><label for="ed_paese">Paese</label><input id="ed_paese" type="text" value="${escHtml(f.paese)}" /></div>
      <div class="edit-field full"><label for="ed_regista">Regista</label><input id="ed_regista" type="text" value="${escHtml(f.regista)}" /></div>
      <div class="edit-field full"><label for="ed_cast">Cast (separato da virgole)</label><input id="ed_cast" type="text" value="${escHtml(f.cast)}" /></div>
      <div class="edit-field full"><label for="ed_recensione">Recensione</label><textarea id="ed_recensione">${escHtml(f.recensione)}</textarea></div>
    </div>
    <div class="modal-footer">
      <span id="saveStatus" class="save-status"></span>
      <button type="button" class="btn-cancel" onclick="cancelFilmEdit('${itemKey}')">Annulla</button>
      <button type="button" class="btn-save" onclick="saveFilmEdit('${itemKey}')">Salva</button>
    </div>
  `;
};

window.saveFilmEdit = async function(itemKey) {
  const f = currentItemsMap[itemKey];
  if (!f) return;
  const statusEl = document.getElementById('saveStatus');
  const payload = {
    id: f.id,
    titolo_it: document.getElementById('ed_titolo_it').value.trim(),
    titolo_orig: document.getElementById('ed_titolo_orig').value.trim(),
    stelle: document.getElementById('ed_stelle').value === '' ? null : Number(document.getElementById('ed_stelle').value),
    anno: document.getElementById('ed_anno').value.trim() === '' ? null : Number(document.getElementById('ed_anno').value.trim()),
    durata_min: document.getElementById('ed_durata_min').value.trim() === '' ? null : Number(document.getElementById('ed_durata_min').value.trim()),
    colore: document.getElementById('ed_colore').value.trim(),
    paese: document.getElementById('ed_paese').value.trim(),
    regista: document.getElementById('ed_regista').value.trim(),
    cast: document.getElementById('ed_cast').value.trim(),
    recensione: document.getElementById('ed_recensione').value.trim(),
  };

  try {
    const resp = await fetch('/api/update', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const data = await resp.json();
    if (!resp.ok || !data.ok) {
      statusEl.className = 'save-status err';
      statusEl.textContent = 'Errore: ' + (data.error || resp.status);
      return;
    }
    const updatedLocal = data.film || { ...f, ...payload, editato: 1 };
    currentItemsMap[itemKey] = updatedLocal;
    const ctx = modalEditReturnContext;
    modalEditReturnContext = null;
    if (ctx && ctx.localKey === itemKey && ctx.parentKey && currentItemsMap[ctx.parentKey]) {
      syncLocalFilmIntoUnified(ctx.parentKey, updatedLocal);
      renderModalView(ctx.parentKey);
    } else {
      renderModalView(itemKey);
    }
    runSearch(true);
  } catch (err) {
    statusEl.className = 'save-status err';
    statusEl.textContent = 'Errore di rete: ' + err.message;
  }
};

async function persistAppSettings() {
  await fetch('/api/settings', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(appSettings),
  });
}

function formatImdbLastUpdated(isoStr) {
  if (!isoStr) return '';
  const dt = new Date(isoStr);
  if (Number.isNaN(dt.getTime())) return String(isoStr).slice(0, 16).replace('T', ' ');
  const datePart = dt.toLocaleDateString('it-IT', { day: '2-digit', month: '2-digit', year: 'numeric' });
  const timePart = dt.toLocaleTimeString('it-IT', { hour: '2-digit', minute: '2-digit' });
  return `${datePart} alle ${timePart}`;
}

const EYE_ICON_SHOW_SVG = '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"></path><circle cx="12" cy="12" r="3"></circle></svg>';
const EYE_ICON_HIDE_SVG = '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94"></path><path d="M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19"></path><line x1="1" y1="1" x2="23" y2="23"></line></svg>';

window.toggleApiKeyVisibility = function(inputId, btn) {
  const inp = document.getElementById(inputId);
  if (!inp) return;
  const showing = inp.type === 'text';
  inp.type = showing ? 'password' : 'text';
  if (btn) {
    const nextVisible = !showing;
    btn.setAttribute('data-visible', nextVisible ? 'true' : 'false');
    const lbl = nextVisible ? 'Nascondi API Key' : 'Mostra API Key';
    btn.setAttribute('aria-label', lbl);
    btn.setAttribute('title', lbl);
    btn.innerHTML = nextVisible ? EYE_ICON_HIDE_SVG : EYE_ICON_SHOW_SVG;
  }
};

function renderApiKeyInputWithEyeHtml(inputId, value, placeholderText, onInputAttr = '') {
  return `
    <div class="api-key-input-wrap">
      <input id="${inputId}" type="password" value="${escHtml(value || '')}" placeholder="${escHtml(placeholderText)}"${onInputAttr ? ` oninput="${onInputAttr}"` : ''} />
      <button type="button" class="btn-toggle-eye" data-visible="false" aria-label="Mostra API Key" title="Mostra API Key" onclick="toggleApiKeyVisibility('${escHtml(inputId)}', this)">${EYE_ICON_SHOW_SVG}</button>
    </div>
  `;
}

function getApiKeyMeta(kind) {
  if (kind === 'tmdb') {
    return { title: 'TMDB', keyField: 'tmdb_api_key', settingsInputId: 'setTmdb' };
  }
  if (kind === 'youtube') {
    return { title: 'YouTube Data API v3', keyField: 'youtube_api_key', settingsInputId: 'setYoutube' };
  }
  return { title: 'OMDb', keyField: 'omdb_api_key', settingsInputId: 'setOmdb' };
}

function renderApiKeyCardHtml(kind, context = 'settings') {
  const isTmdb = kind === 'tmdb';
  const isYoutube = kind === 'youtube';
  const meta = getApiKeyMeta(kind);
  const title = meta.title;
  const keyField = meta.keyField;
  const currentKey = String(appSettings[keyField] || '').trim();
  const inputId = context === 'home' ? `homeApiKey_${kind}` : (context === 'streaming' ? `streamApiKey_${kind}` : meta.settingsInputId);
  const statusId = `apiKeyStatus_${context}_${kind}`;
  const labelText = isTmdb
    ? 'TMDB API Key (ricerca live TMDB e metadati)'
    : isYoutube
      ? 'YouTube Data API v3 Key (ricerca video ufficiali su YouTube)'
      : 'OMDb API Key (ricerca live OMDb e verifica metadati)';
  const placeholderText = isTmdb
    ? 'Inserisci API Key v3 TMDB'
    : isYoutube
      ? 'Inserisci API Key YouTube Data v3'
      : 'Inserisci API Key OMDb';

  const guideHtml = isTmdb
    ? `
      <div class="tmdb-guide-box">
        <div class="tmdb-guide-title">Come ottenere gratuitamente la API Key di TMDB</div>
        <ol class="tmdb-guide-list">
          <li><strong>Crea un account:</strong> vai su <a href="https://www.themoviedb.org/" target="_blank" rel="noopener">https://www.themoviedb.org/</a>, clicca su <em>Registrati</em> e conferma la tua email.</li>
          <li><strong>Apri le impostazioni:</strong> clicca sul tuo avatar in alto a destra e seleziona <em>Impostazioni</em>.</li>
          <li><strong>Vai alla sezione API:</strong> nel menu a sinistra clicca su <em>API</em>.</li>
          <li><strong>Richiedi la chiave:</strong> clicca su <em>Crea</em> (o <em>Richiedi una chiave</em>) e scegli l'opzione <em>Developer</em> (uso personale/non commerciale).</li>
          <li><strong>Compila il modulo:</strong> accetta i termini, indica <em>Desktop Application</em> / <em>Personal Project</em>, inserisci <code>Mestolo 2011</code> come nome app, <code>http://localhost</code> come URL e una breve descrizione.</li>
          <li><strong>Copia la chiave:</strong> copia la <strong>API Key</strong> (32 caratteri, non il Read Access Token) e incollala nel campo qui sopra.</li>
        </ol>
      </div>
    `
    : isYoutube
      ? `
      <div class="tmdb-guide-box">
        <div class="tmdb-guide-title">Come ottenere la API Key di YouTube Data API v3</div>
        <ol class="tmdb-guide-list">
          <li><strong>Apri Google Cloud Console:</strong> vai su <a href="https://console.cloud.google.com/" target="_blank" rel="noopener">https://console.cloud.google.com/</a> e accedi.</li>
          <li><strong>Seleziona o crea un progetto:</strong> dal menu in alto scegli un progetto esistente o creane uno nuovo.</li>
          <li><strong>Abilita l'API:</strong> vai in <em>API e servizi → Libreria</em>, cerca <strong>YouTube Data API v3</strong> e premi <em>Abilita</em>.</li>
          <li><strong>Crea la chiave:</strong> vai in <em>API e servizi → Credenziali</em> e clicca <strong>Crea credenziali → Chiave API</strong>.</li>
          <li><strong>Incolla la chiave:</strong> copia la chiave generata e incollala nel campo qui sopra.</li>
        </ol>
      </div>
      `
      : `
      <div class="tmdb-guide-box">
        <div class="tmdb-guide-title">Come ottenere gratuitamente la API Key di OMDb (~1.000 richieste/giorno)</div>
        <ol class="tmdb-guide-list">
          <li><strong>Apri il sito ufficiale OMDb:</strong> vai su <a href="https://www.omdbapi.com/apikey.aspx" target="_blank" rel="noopener">https://www.omdbapi.com/apikey.aspx</a>.</li>
          <li><strong>Scegli il piano gratuito:</strong> seleziona <strong>FREE! (1,000 daily limit)</strong>.</li>
          <li><strong>Compila i dati:</strong> inserisci la tua email, nome/cognome e una breve descrizione d'uso personale (es. <em>Personal movie dictionary app</em>).</li>
          <li><strong>Conferma via email:</strong> apri l'email ricevuta da OMDb e clicca sul link di attivazione.</li>
          <li><strong>Incolla la chiave:</strong> copia la API Key ricevuta nell'email e incollala nel campo qui sopra.</li>
        </ol>
      </div>
    `;

  // Saved key -> NO link or info button; empty key -> guide box directly open (no link)
  const guideBlockHtml = currentKey ? '' : guideHtml;

  const saveBtnId = `saveKeyBtn_${context}_${kind}`;
  const saveBtnHtml = currentKey
    ? `<button type="button" id="${saveBtnId}" class="btn-save" style="display:none;" onclick="saveApiKeyFromCard('${kind}', '${inputId}', '${context}')">Aggiorna chiave ${title}</button>`
    : `<button type="button" id="${saveBtnId}" class="btn-save" onclick="saveApiKeyFromCard('${kind}', '${inputId}', '${context}')">Salva chiave ${title}</button>`;

  const panelCls = context === 'streaming' ? 'sub-panel streaming-nested-card' : 'sub-panel';
  return `
    <div class="${panelCls}">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:8px;">
        <h3 style="margin:0;">${title}</h3>
        <span class="role-badge ${currentKey ? 'role-ok' : ''}">${currentKey ? 'Chiave configurata' : 'Non configurata'}</span>
      </div>
      <div class="edit-field">
        <label for="${inputId}">${labelText}</label>
        ${renderApiKeyInputWithEyeHtml(inputId, appSettings[keyField] || '', placeholderText, `onApiKeyInputChange('${kind}', '${context}', this.value)`)}
      </div>
      <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:10px;align-items:center;">
        ${saveBtnHtml}
        ${currentKey ? `<button type="button" class="btn-danger" onclick="removeApiKeyFromCard('${kind}', '${context}')">Rimuovi chiave</button>` : ''}
      </div>
      <div id="${statusId}" style="margin-top:8px;font-size:0.84rem;color:#334155;"></div>
      ${guideBlockHtml}
    </div>
  `;
}

window.toggleApiKeyGuide = function(context, kind) {
  const el = document.getElementById(`apiKeyGuide_${context}_${kind}`);
  if (!el) return;
  el.style.display = (el.style.display === 'none' || !el.style.display) ? 'block' : 'none';
};

window.onApiKeyInputChange = function(kind, context, val) {
  const { keyField } = getApiKeyMeta(kind);
  const saved = String(appSettings[keyField] || '').trim();
  const btn = document.getElementById(`saveKeyBtn_${context}_${kind}`);
  if (!btn) return;
  if (!saved) {
    btn.style.display = 'inline-block';
    return;
  }
  const trimmed = String(val || '').trim();
  btn.style.display = (trimmed && trimmed !== saved) ? 'inline-block' : 'none';
};

window.saveApiKeyFromCard = async function(kind, inputId, context = 'settings') {
  const { keyField, title: label } = getApiKeyMeta(kind);
  const inp = document.getElementById(inputId);
  const val = inp ? inp.value.trim() : '';
  appSettings[keyField] = val;
  await persistAppSettings();
  if (kind === 'youtube') streamingAutoBadgesCache.clear();
  syncSourceButtonsAndFilters();

  if (context === 'settings') {
    window.openAiSettings('databases');
    const st = document.getElementById(`apiKeyStatus_settings_${kind}`);
    if (st) st.innerHTML = `<span style="color:#15803d;font-weight:600;">Chiave ${label} salvata nel file di configurazione.</span>`;
    return;
  }
  if (context === 'streaming') {
    window.openAiSettings('streaming');
    const st = document.getElementById(`apiKeyStatus_streaming_${kind}`);
    if (st) st.innerHTML = `<span style="color:#15803d;font-weight:600;">Chiave ${label} salvata.</span>`;
    return;
  }

  if (val) {
    if (kind === 'tmdb') ensureTmdbGenresLoaded();
    const applied = dictAdvAppliedByMedia[mediaType];
    if (applied) {
      runSearch(false, { fromAdvanced: true });
    } else if (input.value.trim()) {
      runSearch(false);
    } else {
      resultsEl.innerHTML = `<div class="empty-msg">Chiave API ${label} salvata! Inserisci un titolo per cercare su ${label}.</div>`;
    }
  } else {
    renderMissingApiKeyPrompt(kind);
  }
};

window.removeApiKeyFromCard = async function(kind, context = 'settings') {
  const { keyField } = getApiKeyMeta(kind);
  appSettings[keyField] = '';
  await persistAppSettings();
  if (kind === 'youtube') refreshAllVisibleStreamingBadges();
  syncSourceButtonsAndFilters();
  if (context === 'settings') {
    window.openAiSettings('databases');
  } else if (context === 'streaming') {
    window.openAiSettings('streaming');
  } else {
    renderMissingApiKeyPrompt(kind);
  }
};

function renderMissingApiKeyPrompt(kind, customError = '') {
  const label = kind === 'tmdb' ? 'TMDB' : 'OMDb';
  const msg = customError || `Per accedere al database ${label} è necessario inserire la relativa chiave API.`;
  resultsEl.innerHTML = `
    <div class="error-msg" style="margin-bottom:14px;">${escHtml(msg)}</div>
    ${renderApiKeyCardHtml(kind, 'home')}
  `;
}

window.startImdbSync = async function() {
  const btn = document.getElementById('imdbSyncBtn');
  const stEl = document.getElementById('imdbSyncStatus');
  if (btn) btn.disabled = true;
  lastImdbSyncMessage = '';
  lastImdbSyncPercent = null;
  if (stEl) {
    stEl.classList.add('settings-loader-status');
    createMilkLoader(stEl, { size: 'md', label: 'Sincronizzazione IMDb', percent: null });
  }
  const jobId = 'imdb-' + Date.now();
  imdbSyncJob = { jobId, done: false };
  try {
    const resp = await fetch('/api/imdb/sync', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ job_id: jobId }),
    });
    const res = await resp.json();
    if (!resp.ok || !res.ok) {
      lastImdbSyncMessage = res.error || 'Errore avvio sync IMDb.';
      lastImdbSyncPercent = null;
      if (stEl) {
        const prev = getMilkLoaderForContainer(stEl);
        if (prev) prev.destroy();
        stEl.classList.remove('settings-loader-status');
        stEl.textContent = lastImdbSyncMessage;
      }
      if (btn) btn.disabled = false;
      imdbSyncJob = null;
      return;
    }
    const timer = setInterval(async () => {
      try {
        const pr = await fetch('/api/imdb/sync-progress?job_id=' + encodeURIComponent(jobId));
        const pd = await pr.json();
        const rawPct = pd && pd.percent !== undefined && pd.percent !== null ? Number(pd.percent) : null;
        lastImdbSyncPercent = (typeof rawPct === 'number' && Number.isFinite(rawPct)) ? rawPct : null;
        lastImdbSyncMessage = pd.message || '';
        const curEl = document.getElementById('imdbSyncStatus');
        if (pd.done) {
          clearInterval(timer);
          imdbSyncJob = null;
          lastImdbSyncPercent = null;
          if (curEl) {
            const prev = getMilkLoaderForContainer(curEl);
            if (prev) prev.destroy();
            curEl.classList.remove('settings-loader-status');
            curEl.textContent = lastImdbSyncMessage;
          }
          const sr = await fetch('/api/imdb/status');
          const sd = await sr.json();
          if (sd && sd.ok) {
            imdbStatus = sd;
            syncSourceButtonsAndFilters();
          }
          if (activeSettingsTab === 'databases') window.openAiSettings('databases');
        } else if (curEl) {
          curEl.classList.add('settings-loader-status');
          const existing = getMilkLoaderForContainer(curEl);
          if (existing) {
            existing.update({ percent: lastImdbSyncPercent, label: 'Sincronizzazione IMDb' });
          } else {
            createMilkLoader(curEl, { size: 'md', label: 'Sincronizzazione IMDb', percent: lastImdbSyncPercent });
          }
        }
      } catch { /* retry on next tick */ }
    }, 1000);
  } catch (err) {
    lastImdbSyncMessage = 'Errore: ' + err.message;
    lastImdbSyncPercent = null;
    if (stEl) {
      const prev = getMilkLoaderForContainer(stEl);
      if (prev) prev.destroy();
      stEl.classList.remove('settings-loader-status');
      stEl.textContent = lastImdbSyncMessage;
    }
    if (btn) btn.disabled = false;
    imdbSyncJob = null;
  }
};

const DEFAULT_STREAMING_HUB_URL = 'https://www.streaming-community.meme/';
const DEFAULT_STREAMING_CHANNELS_URL = 'https://raw.githubusercontent.com/Stream4me/addon/master/channels.json';
const DEFAULT_ACTIVE_FREE_KEYS = [
  'streamingcommunity',
  'cineblog001',
  'ilgeniodellostreaming_cam',
  'altadefinizione01',
];
const DEFAULT_ACTIVE_ANIME_KEYS = [
  'streamingcommunity',
  'animeunity',
  'animesaturn',
  'animeforce',
  'animeworld',
];
const KNOWN_STREAMING_LABELS = {
  streamingcommunity: 'StreamingCommunity',
  cineblog001: 'Cineblog01',
  cb01: 'CB01',
  ilgeniodellostreaming_cam: 'IlGenioDelloStreaming',
  altadefinizione01: 'Altadefinizione',
  altadefinizione: 'Altadefinizione',
  guardaserie: 'GuardaSerie',
  eurostreaming: 'Eurostreaming',
  serietvsubita: 'SerieTVSubITA',
  tantifilm: 'TantiFilm',
  filmsenzalimiti: 'FilmSenzaLimiti',
  casacinema: 'CasaCinema',
  italiastreaming: 'ItaliaStreaming',
  filmpolo: 'FilmPolo',
  toonitalia: 'ToonItalia',
  animeunity: 'AnimeUnity',
  animesaturn: 'AnimeSaturn',
  animeforce: 'AnimeForce',
  animeworld: 'AnimeWorld',
  aniplay: 'AniPlay',
  dreamsub: 'DreamSub',
  cb01anime: 'CB01 Anime',
  animealtadefinizione: 'AnimeAltaDefinizione',
};

function formatStreamSourceLabel(key, customSources = null) {
  const k = String(key || '').trim();
  const low = k.toLowerCase();
  const customs = Array.isArray(customSources)
    ? customSources
    : (Array.isArray(appSettings.streaming_anime_custom_sources) ? appSettings.streaming_anime_custom_sources : []);
  const customHit = customs.find(c => c && String(c.id || '').trim().toLowerCase() === low);
  if (customHit && customHit.name) return String(customHit.name).trim();
  if (KNOWN_STREAMING_LABELS[low]) return KNOWN_STREAMING_LABELS[low];
  return k.replace(/[_-]+/g, ' ').replace(/\b\w/g, c => c.toUpperCase());
}

function formatStreamingJsonUpdated(isoStr) {
  const raw = String(isoStr || '').trim();
  if (!raw) return 'Mai aggiornato';
  const d = new Date(raw);
  if (Number.isNaN(d.getTime())) return 'Mai aggiornato';
  const pad = (n) => String(n).padStart(2, '0');
  return `${pad(d.getDate())}/${pad(d.getMonth() + 1)}/${d.getFullYear()} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

const EXCLUDED_FREE_JSON_TOKENS = [
  'streamingcommunity',
  'raiplay',
  'youtube',
  'arte',
  'mediaset',
  'pluto',
  'rakuten',
  'chili',
  'plex',
  'archive',
  'netflix',
  'prime',
  'disney',
  'appletv',
  'apple_tv',
  'paramount',
  'crunchyroll',
  'mubi',
  'infinity',
  'nowtv',
  'now_tv',
  'skygo',
  'sky_go',
];

function isExcludedFreeJsonKey(key) {
  const low = String(key || '').trim().toLowerCase();
  if (!low) return true;
  return EXCLUDED_FREE_JSON_TOKENS.some(tok => low.includes(tok));
}

function getDynamicFallbackDomainsObject() {
  const raw = (appSettings.streaming_fallback_domains && typeof appSettings.streaming_fallback_domains === 'object')
    ? appSettings.streaming_fallback_domains
    : {};
  const out = {};
  for (const [k, v] of Object.entries(raw)) {
    const key = String(k || '').trim();
    const val = String(v || '').trim();
    if (isExcludedFreeJsonKey(key) || !val) continue;
    out[key] = val;
  }
  return out;
}

function getStreamingFreeEnabledMap() {
  const raw = (appSettings.streaming_enabled_domains && typeof appSettings.streaming_enabled_domains === 'object')
    ? appSettings.streaming_enabled_domains
    : {};
  const hasSaved = Object.keys(raw).length > 0;
  const out = {};
  if (hasSaved) {
    for (const [k, v] of Object.entries(raw)) {
      const key = String(k || '').trim();
      if (!key) continue;
      if (key !== 'streamingcommunity' && isExcludedFreeJsonKey(key)) continue;
      out[key] = v === true;
    }
    if (!Object.prototype.hasOwnProperty.call(out, 'streamingcommunity')) {
      out.streamingcommunity = true;
    }
    return out;
  }
  for (const k of DEFAULT_ACTIVE_FREE_KEYS) {
    out[k] = true;
  }
  return out;
}

function getStreamingFreeOrder(domains, enabledMap) {
  const rawOrder = Array.isArray(appSettings.streaming_domain_order) ? appSettings.streaming_domain_order : [];
  const enabled = enabledMap || getStreamingFreeEnabledMap();
  const ordered = [];
  const seen = new Set();

  for (const rawK of rawOrder) {
    const k = String(rawK || '').trim();
    if (!k || seen.has(k)) continue;
    if (k !== 'streamingcommunity' && isExcludedFreeJsonKey(k)) continue;
    if (enabled[k] === true) {
      ordered.push(k);
      seen.add(k);
    }
  }
  if (enabled.streamingcommunity === true && !seen.has('streamingcommunity')) {
    ordered.unshift('streamingcommunity');
    seen.add('streamingcommunity');
  }
  for (const k of DEFAULT_ACTIVE_FREE_KEYS) {
    if (enabled[k] === true && !seen.has(k)) {
      ordered.push(k);
      seen.add(k);
    }
  }
  for (const k of Object.keys(enabled)) {
    if (enabled[k] === true && !seen.has(k)) {
      if (k === 'streamingcommunity' || !isExcludedFreeJsonKey(k)) {
        ordered.push(k);
        seen.add(k);
      }
    }
  }
  return ordered;
}

function renderSimplifiedActiveStreamingHtml(activeOrder) {
  const list = Array.isArray(activeOrder) ? activeOrder : [];
  if (!list.length) {
    return `<div style="font-size:0.8rem;color:#64748b;">Nessun servizio streaming free attivo. Apri <strong>Opzioni avanzate</strong> per attivarne almeno uno.</div>`;
  }
  return list.map((key, idx) => {
    const label = formatStreamSourceLabel(key);
    const isFirst = idx === 0;
    const isLast = idx === list.length - 1;
    return `
      <div class="streaming-active-item" data-stream-key="${escHtml(key)}">
        <span class="streaming-rank-pill">#${idx + 1}</span>
        <span style="flex:1;font-size:0.85rem;font-weight:700;color:var(--ink-teal-dark);">${escHtml(label)}</span>
        <span class="streaming-move-btns">
          <button type="button" class="btn-move-order" title="Sposta su" ${isFirst ? 'disabled' : ''} onclick="moveActiveStreamingService('${escHtml(key)}', -1)">↑</button>
          <button type="button" class="btn-move-order" title="Sposta giù" ${isLast ? 'disabled' : ''} onclick="moveActiveStreamingService('${escHtml(key)}', 1)">↓</button>
        </span>
      </div>
    `;
  }).join('');
}

function renderAdvancedDomainRowsHtml(domains, enabledMap, hubUrl) {
  const scChecked = enabledMap.streamingcommunity === true;
  const rows = [];

  rows.push(`
    <div class="streaming-domain-item" data-stream-key="streamingcommunity">
      <label style="display:flex;align-items:center;gap:6px;min-width:165px;font-size:0.82rem;font-weight:700;color:var(--ink-teal-dark);cursor:pointer;">
        <input type="checkbox" class="cfg-stream-dom-toggle" data-key="streamingcommunity" ${scChecked ? 'checked' : ''} onchange="syncSimplifiedStreamingFromAdvanced()" />
        <span>StreamingCommunity</span>
      </label>
      <input id="cfgStreamHubUrl" type="url" value="${escHtml(hubUrl || DEFAULT_STREAMING_HUB_URL)}" placeholder="${escHtml(DEFAULT_STREAMING_HUB_URL)}" oninput="syncSharedHubUrlInputs('free')" style="flex:1;min-width:180px;padding:5px 9px;border-radius:8px;border:1px solid var(--border-mid);font-size:0.8rem;background:#ffffff;color:var(--ink-teal-dark);" />
    </div>
  `);

  const mergedDomains = {};
  for (const defKey of DEFAULT_ACTIVE_FREE_KEYS) {
    if (defKey !== 'streamingcommunity') {
      mergedDomains[defKey] = String((domains && domains[defKey]) || '').trim();
    }
  }
  for (const [k, v] of Object.entries(domains || {})) {
    const key = String(k || '').trim();
    const val = String(v || '').trim();
    if (isExcludedFreeJsonKey(key) || !val) continue;
    mergedDomains[key] = val;
  }

  for (const [key, urlVal] of Object.entries(mergedDomains)) {
    const isChecked = enabledMap[key] === true;
    const label = formatStreamSourceLabel(key);
    rows.push(`
      <div class="streaming-domain-item" data-stream-key="${escHtml(key)}">
        <label style="display:flex;align-items:center;gap:6px;min-width:165px;font-size:0.82rem;font-weight:600;color:var(--ink-teal-dark);cursor:pointer;">
          <input type="checkbox" class="cfg-stream-dom-toggle" data-key="${escHtml(key)}" ${isChecked ? 'checked' : ''} onchange="syncSimplifiedStreamingFromAdvanced()" />
          <span>${escHtml(label)}</span>
        </label>
        <input type="url" class="cfg-stream-dom-url" data-key="${escHtml(key)}" value="${escHtml(urlVal)}" placeholder="Scaricato automaticamente dal JSON" style="flex:1;min-width:180px;padding:5px 9px;border-radius:8px;border:1px solid var(--border-mid);font-size:0.8rem;background:#ffffff;color:var(--ink-teal-dark);" />
      </div>
    `);
  }

  return rows.join('');
}

window.moveActiveStreamingService = function(key, delta) {
  const listEl = document.getElementById('cfgStreamActiveList');
  if (!listEl) return;
  const keys = Array.from(listEl.querySelectorAll('.streaming-active-item'))
    .map(r => String(r.getAttribute('data-stream-key') || '').trim())
    .filter(Boolean);
  const idx = keys.indexOf(key);
  if (idx < 0) return;
  const targetIdx = idx + delta;
  if (targetIdx < 0 || targetIdx >= keys.length) return;
  const [moved] = keys.splice(idx, 1);
  keys.splice(targetIdx, 0, moved);
  listEl.innerHTML = renderSimplifiedActiveStreamingHtml(keys);
};

window.syncSimplifiedStreamingFromAdvanced = function() {
  const activeListEl = document.getElementById('cfgStreamActiveList');
  if (!activeListEl) return;
  const currentOrder = Array.from(activeListEl.querySelectorAll('.streaming-active-item'))
    .map(r => String(r.getAttribute('data-stream-key') || '').trim())
    .filter(Boolean);

  const checkedKeys = [];
  const checkedSet = new Set();
  document.querySelectorAll('#cfgStreamDynamicList .cfg-stream-dom-toggle').forEach(inp => {
    const k = String(inp.getAttribute('data-key') || '').trim();
    if (k && inp.checked) {
      checkedKeys.push(k);
      checkedSet.add(k);
    }
  });

  const nextOrder = currentOrder.filter(k => checkedSet.has(k));
  for (const k of checkedKeys) {
    if (!nextOrder.includes(k)) {
      nextOrder.push(k);
    }
  }
  activeListEl.innerHTML = renderSimplifiedActiveStreamingHtml(nextOrder);
};

function getAnimeCustomSourcesList() {
  const raw = Array.isArray(appSettings.streaming_anime_custom_sources)
    ? appSettings.streaming_anime_custom_sources
    : [];
  const out = [];
  const seen = new Set();
  for (const item of raw) {
    if (!item || typeof item !== 'object') continue;
    const id = String(item.id || '').trim();
    const url = String(item.url || '').trim();
    if (!id || !url || seen.has(id)) continue;
    seen.add(id);
    out.push({
      id,
      name: String(item.name || '').trim() || id,
      url,
      search_path: String(item.search_path || '').trim(),
    });
  }
  return out;
}

function getAnimeFallbackOverridesObject() {
  const raw = (appSettings.streaming_anime_fallback_domains && typeof appSettings.streaming_anime_fallback_domains === 'object')
    ? appSettings.streaming_anime_fallback_domains
    : {};
  const out = {};
  for (const [k, v] of Object.entries(raw)) {
    const key = String(k || '').trim();
    const val = String(v || '').trim();
    if (!key || !val || isExcludedFreeJsonKey(key)) continue;
    out[key] = val;
  }
  return out;
}

function getStreamingAnimeEnabledMap(customSources = null) {
  const raw = (appSettings.streaming_anime_enabled_domains && typeof appSettings.streaming_anime_enabled_domains === 'object')
    ? appSettings.streaming_anime_enabled_domains
    : {};
  const customs = Array.isArray(customSources) ? customSources : getAnimeCustomSourcesList();
  const customIds = new Set(customs.map(c => c.id));
  const hasSaved = Object.keys(raw).length > 0;
  const out = {};
  if (hasSaved) {
    for (const [k, v] of Object.entries(raw)) {
      const key = String(k || '').trim();
      if (!key) continue;
      if (key !== 'streamingcommunity' && !customIds.has(key) && isExcludedFreeJsonKey(key)) continue;
      out[key] = v === true;
    }
    return out;
  }
  for (const k of DEFAULT_ACTIVE_ANIME_KEYS) {
    out[k] = true;
  }
  return out;
}

function getStreamingAnimeOrder(domains, enabledMap, customSources = null) {
  const rawOrder = Array.isArray(appSettings.streaming_anime_domain_order) ? appSettings.streaming_anime_domain_order : [];
  const customs = Array.isArray(customSources) ? customSources : getAnimeCustomSourcesList();
  const customIds = new Set(customs.map(c => c.id));
  const enabled = enabledMap || getStreamingAnimeEnabledMap(customs);
  const ordered = [];
  const seen = new Set();

  const isAllowed = (k) => k === 'streamingcommunity' || customIds.has(k) || !isExcludedFreeJsonKey(k);

  for (const rawK of rawOrder) {
    const k = String(rawK || '').trim();
    if (!k || seen.has(k) || !isAllowed(k)) continue;
    if (enabled[k] === true) {
      ordered.push(k);
      seen.add(k);
    }
  }
  for (const k of DEFAULT_ACTIVE_ANIME_KEYS) {
    if (enabled[k] === true && !seen.has(k)) {
      ordered.push(k);
      seen.add(k);
    }
  }
  for (const k of Object.keys(enabled)) {
    if (enabled[k] === true && !seen.has(k) && isAllowed(k)) {
      ordered.push(k);
      seen.add(k);
    }
  }
  return ordered;
}

function renderSimplifiedActiveAnimeStreamingHtml(activeOrder, customSources = null) {
  const list = Array.isArray(activeOrder) ? activeOrder : [];
  const customs = Array.isArray(customSources) ? customSources : getAnimeCustomSourcesList();
  if (!list.length) {
    return `<div style="font-size:0.8rem;color:#64748b;">Nessuna fonte streaming anime attiva. Apri <strong>Opzioni avanzate</strong> per attivarne almeno una.</div>`;
  }
  return list.map((key, idx) => {
    const label = formatStreamSourceLabel(key, customs);
    const isFirst = idx === 0;
    const isLast = idx === list.length - 1;
    return `
      <div class="streaming-active-item" data-anime-stream-key="${escHtml(key)}">
        <span class="streaming-rank-pill">#${idx + 1}</span>
        <span style="flex:1;font-size:0.85rem;font-weight:700;color:var(--ink-teal-dark);">${escHtml(label)}</span>
        <span class="streaming-move-btns">
          <button type="button" class="btn-move-order" title="Sposta su" ${isFirst ? 'disabled' : ''} onclick="moveActiveAnimeStreamingService('${escHtml(key)}', -1)">↑</button>
          <button type="button" class="btn-move-order" title="Sposta giù" ${isLast ? 'disabled' : ''} onclick="moveActiveAnimeStreamingService('${escHtml(key)}', 1)">↓</button>
        </span>
      </div>
    `;
  }).join('');
}

function renderAnimeCustomRowHtml(src, isChecked) {
  const searchBadge = src.search_path
    ? `<span class="streaming-custom-badge" title="Percorso ricerca">${escHtml(src.search_path)}</span>`
    : '';
  return `
    <div class="streaming-domain-item streaming-custom-anime-item" data-anime-stream-key="${escHtml(src.id)}" data-custom-anime="1" data-custom-name="${escHtml(src.name)}" data-custom-search="${escHtml(src.search_path || '')}">
      <label style="display:flex;align-items:center;gap:6px;min-width:165px;font-size:0.82rem;font-weight:600;color:var(--ink-teal-dark);cursor:pointer;">
        <input type="checkbox" class="cfg-anime-dom-toggle" data-key="${escHtml(src.id)}" ${isChecked ? 'checked' : ''} onchange="syncSimplifiedAnimeStreamingFromAdvanced()" />
        <span>${escHtml(src.name)}</span>
        <span class="streaming-custom-badge">Custom</span>
      </label>
      <input type="url" class="cfg-anime-dom-url" data-key="${escHtml(src.id)}" value="${escHtml(src.url)}" placeholder="https://..." style="flex:1;min-width:160px;padding:5px 9px;border-radius:8px;border:1px solid var(--border-mid);font-size:0.8rem;background:#ffffff;color:var(--ink-teal-dark);" />
      ${searchBadge}
      <button type="button" class="btn-remove-custom-source" title="Rimuovi fonte custom" onclick="removeAnimeCustomSource('${escHtml(src.id)}')">✕</button>
    </div>
  `;
}

function renderAdvancedAnimeDomainRowsHtml(sharedDomains, animeOverrides, enabledMap, hubUrl, customSources = null) {
  const scChecked = enabledMap.streamingcommunity === true;
  const rows = [];
  const customs = Array.isArray(customSources) ? customSources : getAnimeCustomSourcesList();
  const overrides = (animeOverrides && typeof animeOverrides === 'object') ? animeOverrides : {};
  const shared = (sharedDomains && typeof sharedDomains === 'object') ? sharedDomains : {};

  rows.push(`
    <div class="streaming-domain-item" data-anime-stream-key="streamingcommunity">
      <label style="display:flex;align-items:center;gap:6px;min-width:165px;font-size:0.82rem;font-weight:700;color:var(--ink-teal-dark);cursor:pointer;">
        <input type="checkbox" class="cfg-anime-dom-toggle" data-key="streamingcommunity" ${scChecked ? 'checked' : ''} onchange="syncSimplifiedAnimeStreamingFromAdvanced()" />
        <span>StreamingCommunity</span>
      </label>
      <input id="cfgStreamAnimeHubUrl" type="url" value="${escHtml(hubUrl || DEFAULT_STREAMING_HUB_URL)}" placeholder="${escHtml(DEFAULT_STREAMING_HUB_URL)}" oninput="syncSharedHubUrlInputs('anime')" style="flex:1;min-width:180px;padding:5px 9px;border-radius:8px;border:1px solid var(--border-mid);font-size:0.8rem;background:#ffffff;color:var(--ink-teal-dark);" />
    </div>
  `);

  const mergedDomains = {};
  for (const defKey of DEFAULT_ACTIVE_ANIME_KEYS) {
    if (defKey !== 'streamingcommunity') {
      mergedDomains[defKey] = String(overrides[defKey] || shared[defKey] || '').trim();
    }
  }
  for (const [k, v] of Object.entries(shared)) {
    const key = String(k || '').trim();
    const val = String(v || '').trim();
    if (!key || isExcludedFreeJsonKey(key) || !val) continue;
    if (!Object.prototype.hasOwnProperty.call(mergedDomains, key)) {
      mergedDomains[key] = String(overrides[key] || val).trim();
    }
  }
  for (const [k, v] of Object.entries(overrides)) {
    const key = String(k || '').trim();
    const val = String(v || '').trim();
    if (!key || isExcludedFreeJsonKey(key) || !val) continue;
    mergedDomains[key] = val;
  }

  for (const [key, urlVal] of Object.entries(mergedDomains)) {
    const isChecked = enabledMap[key] === true;
    const label = formatStreamSourceLabel(key, customs);
    rows.push(`
      <div class="streaming-domain-item" data-anime-stream-key="${escHtml(key)}">
        <label style="display:flex;align-items:center;gap:6px;min-width:165px;font-size:0.82rem;font-weight:600;color:var(--ink-teal-dark);cursor:pointer;">
          <input type="checkbox" class="cfg-anime-dom-toggle" data-key="${escHtml(key)}" ${isChecked ? 'checked' : ''} onchange="syncSimplifiedAnimeStreamingFromAdvanced()" />
          <span>${escHtml(label)}</span>
        </label>
        <input type="url" class="cfg-anime-dom-url" data-key="${escHtml(key)}" value="${escHtml(urlVal)}" placeholder="Scaricato automaticamente dal JSON" style="flex:1;min-width:180px;padding:5px 9px;border-radius:8px;border:1px solid var(--border-mid);font-size:0.8rem;background:#ffffff;color:var(--ink-teal-dark);" />
      </div>
    `);
  }

  for (const src of customs) {
    const isChecked = enabledMap[src.id] === true;
    rows.push(renderAnimeCustomRowHtml(src, isChecked));
  }

  return rows.join('');
}

window.syncSharedHubUrlInputs = function(source) {
  const freeEl = document.getElementById('cfgStreamHubUrl');
  const animeEl = document.getElementById('cfgStreamAnimeHubUrl');
  if (source === 'anime' && animeEl && freeEl) {
    freeEl.value = animeEl.value;
  } else if (source === 'free' && freeEl && animeEl) {
    animeEl.value = freeEl.value;
  }
};

function readCurrentUiAnimeCustomSources() {
  const out = [];
  document.querySelectorAll('#cfgStreamAnimeDynamicList .streaming-custom-anime-item').forEach(row => {
    const id = String(row.getAttribute('data-anime-stream-key') || '').trim();
    const name = String(row.getAttribute('data-custom-name') || '').trim();
    const searchPath = String(row.getAttribute('data-custom-search') || '').trim();
    const urlInp = row.querySelector('.cfg-anime-dom-url');
    const url = (urlInp ? urlInp.value : '').trim();
    if (id && url) {
      out.push({ id, name: name || id, url, search_path: searchPath });
    }
  });
  return out;
}

window.moveActiveAnimeStreamingService = function(key, delta) {
  const listEl = document.getElementById('cfgStreamAnimeActiveList');
  if (!listEl) return;
  const keys = Array.from(listEl.querySelectorAll('.streaming-active-item'))
    .map(r => String(r.getAttribute('data-anime-stream-key') || '').trim())
    .filter(Boolean);
  const idx = keys.indexOf(key);
  if (idx < 0) return;
  const targetIdx = idx + delta;
  if (targetIdx < 0 || targetIdx >= keys.length) return;
  const [moved] = keys.splice(idx, 1);
  keys.splice(targetIdx, 0, moved);
  listEl.innerHTML = renderSimplifiedActiveAnimeStreamingHtml(keys, readCurrentUiAnimeCustomSources());
};

window.syncSimplifiedAnimeStreamingFromAdvanced = function() {
  const activeListEl = document.getElementById('cfgStreamAnimeActiveList');
  if (!activeListEl) return;
  const currentOrder = Array.from(activeListEl.querySelectorAll('.streaming-active-item'))
    .map(r => String(r.getAttribute('data-anime-stream-key') || '').trim())
    .filter(Boolean);

  const checkedKeys = [];
  const checkedSet = new Set();
  document.querySelectorAll('#cfgStreamAnimeDynamicList .cfg-anime-dom-toggle').forEach(inp => {
    const k = String(inp.getAttribute('data-key') || '').trim();
    if (k && inp.checked) {
      checkedKeys.push(k);
      checkedSet.add(k);
    }
  });

  const nextOrder = currentOrder.filter(k => checkedSet.has(k));
  for (const k of checkedKeys) {
    if (!nextOrder.includes(k)) {
      nextOrder.push(k);
    }
  }
  activeListEl.innerHTML = renderSimplifiedActiveAnimeStreamingHtml(nextOrder, readCurrentUiAnimeCustomSources());
};

window.addAnimeCustomSource = function() {
  const nameEl = document.getElementById('cfgAnimeCustomName');
  const urlEl = document.getElementById('cfgAnimeCustomUrl');
  const searchEl = document.getElementById('cfgAnimeCustomSearchPath');
  const errEl = document.getElementById('cfgAnimeCustomErr');
  const listEl = document.getElementById('cfgStreamAnimeDynamicList');
  if (!urlEl || !listEl) return;

  const setErr = (msg) => {
    if (errEl) errEl.textContent = msg || '';
  };
  setErr('');

  const rawUrl = (urlEl.value || '').trim();
  const rawName = (nameEl ? nameEl.value : '').trim();
  const rawSearch = (searchEl ? searchEl.value : '').trim();
  if (!rawUrl || !/^https?:\/\//i.test(rawUrl)) {
    setErr('Inserisci un URL valido che inizi con http:// o https://.');
    return;
  }
  let parsed;
  try {
    parsed = new URL(rawUrl);
  } catch {
    setErr('URL non valido.');
    return;
  }
  if (/streaming-community\.meme$/i.test(parsed.hostname)) {
    setErr('StreamingCommunity è già gestito tramite il ponte .meme.');
    return;
  }
  if (rawSearch && !rawSearch.includes('{q}')) {
    setErr('Il percorso di ricerca opzionale deve contenere {q} (es. ?s={q}).');
    return;
  }

  const cleanUrl = `${parsed.protocol}//${parsed.host}${parsed.pathname === '/' ? '' : parsed.pathname.replace(/\/+$/, '')}`;
  const displayName = rawName || parsed.hostname.replace(/^www\./i, '');
  const slug = displayName.toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 24) || 'site';
  const existingKeys = new Set(
    Array.from(listEl.querySelectorAll('.streaming-domain-item'))
      .map(r => String(r.getAttribute('data-anime-stream-key') || '').trim().toLowerCase())
      .filter(Boolean)
  );
  let safeId = `custom_anime_${slug}`;
  let suffix = 2;
  while (existingKeys.has(safeId)) {
    safeId = `custom_anime_${slug}_${suffix++}`;
  }

  const newSrc = { id: safeId, name: displayName, url: cleanUrl, search_path: rawSearch };
  listEl.insertAdjacentHTML('beforeend', renderAnimeCustomRowHtml(newSrc, true));
  if (nameEl) nameEl.value = '';
  urlEl.value = '';
  if (searchEl) searchEl.value = '';
  window.syncSimplifiedAnimeStreamingFromAdvanced();
};

window.removeAnimeCustomSource = function(id) {
  const safeId = String(id || '').trim();
  if (!safeId) return;
  const listEl = document.getElementById('cfgStreamAnimeDynamicList');
  if (listEl) {
    listEl.querySelectorAll('.streaming-custom-anime-item').forEach(row => {
      if (String(row.getAttribute('data-anime-stream-key') || '').trim() === safeId) {
        row.remove();
      }
    });
  }
  if (Array.isArray(appSettings.streaming_anime_custom_sources)) {
    appSettings.streaming_anime_custom_sources = appSettings.streaming_anime_custom_sources.filter(
      c => c && String(c.id || '').trim() !== safeId
    );
  }
  if (Array.isArray(appSettings.streaming_anime_domain_order)) {
    appSettings.streaming_anime_domain_order = appSettings.streaming_anime_domain_order.filter(
      k => String(k || '').trim() !== safeId
    );
  }
  if (appSettings.streaming_anime_enabled_domains && typeof appSettings.streaming_anime_enabled_domains === 'object') {
    delete appSettings.streaming_anime_enabled_domains[safeId];
  }
  window.syncSimplifiedAnimeStreamingFromAdvanced();
};

let tmdbProvidersCatalogCache = null; // { it_providers: [], foreign_providers: [] }
let tmdbProvidersCatalogLoading = false;

const BUILTIN_PAID_TMDB_IDS = new Set([8, 1796, 119, 9, 10, 337, 39, 439, 29, 350, 2, 531, 1853, 283, 11, 110, 359]);

function getEnabledFreeOfficialLabelsFromSettings() {
  const freeMap = (appSettings.streaming_free_official && typeof appSettings.streaming_free_official === 'object')
    ? appSettings.streaming_free_official
    : {};
  const labels = [];
  for (const s of OFFICIAL_FREE_PLATFORMS) {
    const enabled = s.key === 'raiplay'
      ? (appSettings.streaming_raiplay_enabled !== false && freeMap.raiplay !== false)
      : freeMap[s.key] === true;
    if (enabled) labels.push(s.label);
  }
  if (appSettings.streaming_archive_enabled !== false) labels.push('Internet Archive');
  if (appSettings.streaming_arte_enabled === true) labels.push('ARTE.tv');
  const hasYtKey = Boolean(String(appSettings.youtube_api_key || '').trim());
  const ytEnabled = hasYtKey && appSettings.streaming_youtube_enabled === true;
  if (ytEnabled) labels.push('YouTube');
  return { labels, ytEnabled };
}

function renderSimplifiedFreeOfficialHtml(labels, ytEnabled) {
  const chips = (labels || []).length
    ? labels.map(lbl => `<span class="streaming-readonly-chip">${escHtml(lbl)}</span>`).join('')
    : `<span style="font-size:0.8rem;color:#64748b;">Nessuna piattaforma gratuita ufficiale abilitata.</span>`;
  const ytNote = ytEnabled
    ? ''
    : `<div class="streaming-inline-disclaimer">YouTube non abilitato. Abilita in impostazioni avanzate.</div>`;
  return `<div class="streaming-readonly-list">${chips}</div>${ytNote}`;
}

function getEnabledPaidLabelsFromSettings() {
  const subs = (appSettings.streaming_paid_subscriptions && typeof appSettings.streaming_paid_subscriptions === 'object')
    ? appSettings.streaming_paid_subscriptions
    : {};
  const labels = [];
  for (const s of PAID_STREAMING_SERVICES) {
    if (subs[s.key] === true) labels.push(s.label);
  }
  for (const p of getExtraItProvidersList()) {
    labels.push(p.provider_name);
  }
  for (const p of getForeignProvidersList()) {
    labels.push(p.provider_name);
  }
  return labels;
}

function renderSimplifiedPaidHtml(labels) {
  if (!labels || !labels.length) {
    return `<div style="font-size:0.8rem;color:#64748b;margin-bottom:8px;">Nessun servizio in abbonamento attivo.</div>`;
  }
  return `<div class="streaming-readonly-list">${labels.map(lbl => `<span class="streaming-readonly-chip">${escHtml(lbl)}</span>`).join('')}</div>`;
}

window.syncSimplifiedFreeOfficialFromAdvanced = function() {
  const box = document.getElementById('cfgFreeOfficialActiveList');
  if (!box) return;
  const labels = [];
  document.querySelectorAll('.cfg-free-official-toggle').forEach(inp => {
    if (inp.checked) {
      const lbl = inp.getAttribute('data-label') || inp.getAttribute('data-key') || '';
      if (lbl) labels.push(lbl);
    }
  });
  if (document.getElementById('cfgStreamArchiveEnabled')?.checked) labels.push('Internet Archive');
  if (document.getElementById('cfgStreamArteEnabled')?.checked) labels.push('ARTE.tv');
  const hasYtKey = Boolean(String(appSettings.youtube_api_key || '').trim());
  const ytEl = document.getElementById('cfgStreamYoutubeEnabled');
  const ytEnabled = Boolean(hasYtKey && ytEl && ytEl.checked);
  if (ytEnabled) labels.push('YouTube');
  box.innerHTML = renderSimplifiedFreeOfficialHtml(labels, ytEnabled);
};

window.syncSimplifiedPaidFromAdvanced = function() {
  const box = document.getElementById('cfgPaidActiveList');
  if (!box) return;
  const labels = [];
  document.querySelectorAll('.cfg-paid-sub-toggle').forEach(inp => {
    if (inp.checked) {
      const lbl = inp.getAttribute('data-label') || inp.getAttribute('data-key') || '';
      if (lbl) labels.push(lbl);
    }
  });
  document.querySelectorAll('.cfg-tmdb-it-toggle').forEach(inp => {
    if (inp.checked) {
      const lbl = inp.getAttribute('data-name') || '';
      if (lbl) labels.push(lbl);
    }
  });
  document.querySelectorAll('.cfg-tmdb-foreign-toggle').forEach(inp => {
    if (inp.checked) {
      const lbl = inp.getAttribute('data-name') || '';
      if (lbl) labels.push(lbl);
    }
  });
  box.innerHTML = renderSimplifiedPaidHtml(labels);
};

function renderExtraItProvidersGridHtml() {
  const savedExtra = getExtraItProvidersList();
  const savedIds = new Set(savedExtra.map(p => p.provider_id));
  const catalogIt = (tmdbProvidersCatalogCache && Array.isArray(tmdbProvidersCatalogCache.it_providers))
    ? tmdbProvidersCatalogCache.it_providers
    : [];
  const merged = new Map();
  for (const p of catalogIt) {
    if (!BUILTIN_PAID_TMDB_IDS.has(p.provider_id)) {
      merged.set(p.provider_id, p);
    }
  }
  for (const p of savedExtra) {
    if (!BUILTIN_PAID_TMDB_IDS.has(p.provider_id) && !merged.has(p.provider_id)) {
      merged.set(p.provider_id, p);
    }
  }
  if (!merged.size) {
    if (tmdbProvidersCatalogLoading) {
      return renderMilkLoaderPlaceholderHtml({ size: 'sm', layout: 'inline', label: 'Caricamento piattaforme', percent: null });
    }
    if (!String(appSettings.tmdb_api_key || '').trim()) {
      return '';
    }
    return `<div style="font-size:0.78rem;color:#64748b;">Nessun provider aggiuntivo disponibile dal catalogo TMDB IT.</div>`;
  }
  const items = Array.from(merged.values()).sort((a, b) => String(a.provider_name).localeCompare(String(b.provider_name)));
  return `
    <div style="font-size:0.78rem;font-weight:700;color:var(--ink-teal-dark);margin:10px 0 6px;">Altri provider TMDB IT:</div>
    <div class="streaming-subs-grid">
      ${items.map(p => `
        <label class="streaming-sub-chip">
          <input type="checkbox" class="cfg-tmdb-it-toggle" data-pid="${p.provider_id}" data-name="${escHtml(p.provider_name)}" ${savedIds.has(p.provider_id) ? 'checked' : ''} onchange="syncSimplifiedPaidFromAdvanced()" />
          <span>${escHtml(p.provider_name)}</span>
        </label>
      `).join('')}
    </div>
  `;
}

function renderForeignProvidersSectionHtml() {
  const savedForeign = getForeignProvidersList();
  const savedIds = new Set(savedForeign.map(p => p.provider_id));
  const catalogForeign = (tmdbProvidersCatalogCache && Array.isArray(tmdbProvidersCatalogCache.foreign_providers))
    ? tmdbProvidersCatalogCache.foreign_providers
    : [];
  const availableOptions = catalogForeign.filter(p => !savedIds.has(p.provider_id));

  const chipsHtml = savedForeign.length
    ? `<div class="streaming-subs-grid" style="margin-bottom:8px;">
        ${savedForeign.map(p => `
          <label class="streaming-sub-chip">
            <input type="checkbox" class="cfg-tmdb-foreign-toggle" data-pid="${p.provider_id}" data-name="${escHtml(p.provider_name)}" checked onchange="syncSimplifiedPaidFromAdvanced()" />
            <span>${escHtml(p.provider_name)}</span>
          </label>
        `).join('')}
      </div>`
    : '';

  const optionsHtml = availableOptions.length
    ? availableOptions.map(p => `<option value="${p.provider_id}" data-name="${escHtml(p.provider_name)}">${escHtml(p.provider_name)}</option>`).join('')
    : '';

  let adderHtml = '';
  if (!String(appSettings.tmdb_api_key || '').trim()) {
    adderHtml = '';
  } else if (tmdbProvidersCatalogLoading && !catalogForeign.length) {
    adderHtml = `<div style="margin-top:8px;">${renderMilkLoaderPlaceholderHtml({ size: 'sm', layout: 'inline', label: 'Caricamento piattaforme', percent: null })}</div>`;
  } else if (availableOptions.length) {
    adderHtml = `
      <div class="streaming-foreign-adder">
        <select id="cfgForeignProviderSelect" aria-label="Scegli una piattaforma estera">
          <option value="">Seleziona piattaforma estera (TMDB)...</option>
          ${optionsHtml}
        </select>
        <button type="button" class="btn-std" onclick="addForeignProviderFromSelect()">+ Aggiungi altra piattaforma (non IT)</button>
      </div>
    `;
  }

  return `
    <div style="margin-top:10px;">
      <div style="font-size:0.78rem;font-weight:700;color:var(--ink-teal-dark);margin-bottom:6px;">Piattaforme estere (non IT):</div>
      <div id="cfgForeignSelectedList">${chipsHtml}</div>
      ${adderHtml}
    </div>
  `;
}

window.addForeignProviderFromSelect = function() {
  const sel = document.getElementById('cfgForeignProviderSelect');
  if (!sel || !sel.value) return;
  const pid = Number(sel.value);
  const opt = sel.options[sel.selectedIndex];
  const pname = opt ? String(opt.getAttribute('data-name') || opt.textContent || '').trim() : '';
  if (!Number.isInteger(pid) || !pname) return;

  const listEl = document.getElementById('cfgForeignSelectedList');
  if (listEl) {
    const existing = listEl.querySelector(`.cfg-tmdb-foreign-toggle[data-pid="${pid}"]`);
    if (existing) {
      existing.checked = true;
    } else {
      let grid = listEl.querySelector('.streaming-subs-grid');
      if (!grid) {
        grid = document.createElement('div');
        grid.className = 'streaming-subs-grid';
        grid.style.marginBottom = '8px';
        listEl.appendChild(grid);
      }
      const label = document.createElement('label');
      label.className = 'streaming-sub-chip';
      label.innerHTML = `<input type="checkbox" class="cfg-tmdb-foreign-toggle" data-pid="${pid}" data-name="${escHtml(pname)}" checked onchange="syncSimplifiedPaidFromAdvanced()" /><span>${escHtml(pname)}</span>`;
      grid.appendChild(label);
    }
  }
  if (opt) opt.remove();
  sel.value = '';
  window.syncSimplifiedPaidFromAdvanced();
};

async function ensureTmdbProvidersCatalogLoaded() {
  if (tmdbProvidersCatalogCache || tmdbProvidersCatalogLoading) return;
  if (!String(appSettings.tmdb_api_key || '').trim()) return;
  tmdbProvidersCatalogLoading = true;
  try {
    const resp = await fetch(API_ENDPOINTS.tmdbWatchProvidersCatalog || '/api/tmdb/watch-providers-catalog');
    const data = await resp.json();
    if (resp.ok && data && data.ok) {
      tmdbProvidersCatalogCache = {
        it_providers: Array.isArray(data.it_providers) ? data.it_providers : [],
        foreign_providers: Array.isArray(data.foreign_providers) ? data.foreign_providers : [],
      };
    }
  } catch {
    // ignore network error; fallback to builtin list
  } finally {
    tmdbProvidersCatalogLoading = false;
    const itBox = document.getElementById('cfgExtraItProvidersContainer');
    const frBox = document.getElementById('cfgForeignProvidersContainer');
    if (itBox) itBox.innerHTML = renderExtraItProvidersGridHtml();
    if (frBox) frBox.innerHTML = renderForeignProvidersSectionHtml();
  }
}

function renderStreamingSettingsPanelHtml() {
  const hubUrl = String(appSettings.streaming_hub_url || DEFAULT_STREAMING_HUB_URL);
  const channelsUrl = String(appSettings.streaming_channels_url || DEFAULT_STREAMING_CHANNELS_URL);
  const channelsUpdatedLabel = formatStreamingJsonUpdated(appSettings.streaming_channels_last_updated);
  const fallbackEnabled = appSettings.streaming_fallback_enabled !== false;
  const archiveEnabled = appSettings.streaming_archive_enabled !== false;
  const arteEnabled = appSettings.streaming_arte_enabled === true;
  const domains = getDynamicFallbackDomainsObject();
  const enabledMap = getStreamingFreeEnabledMap();
  const activeOrder = getStreamingFreeOrder(domains, enabledMap);
  const animeOverrides = getAnimeFallbackOverridesObject();
  const animeCustomSources = getAnimeCustomSourcesList();
  const animeEnabledMap = getStreamingAnimeEnabledMap(animeCustomSources);
  const animeActiveOrder = getStreamingAnimeOrder(domains, animeEnabledMap, animeCustomSources);
  const freeMap = (appSettings.streaming_free_official && typeof appSettings.streaming_free_official === 'object')
    ? appSettings.streaming_free_official
    : {};
  const subs = (appSettings.streaming_paid_subscriptions && typeof appSettings.streaming_paid_subscriptions === 'object')
    ? appSettings.streaming_paid_subscriptions
    : {};
  const ytKey = String(appSettings.youtube_api_key || '').trim();
  const hasYtKey = Boolean(ytKey);
  const ytChecked = hasYtKey && appSettings.streaming_youtube_enabled === true;

  const { labels: freeActiveLabels, ytEnabled: freeYtEnabled } = getEnabledFreeOfficialLabelsFromSettings();
  const paidActiveLabels = getEnabledPaidLabelsFromSettings();

  const freeOfficialGridHtml = OFFICIAL_FREE_PLATFORMS.map(s => {
    const isChecked = s.key === 'raiplay'
      ? (appSettings.streaming_raiplay_enabled !== false && freeMap.raiplay !== false)
      : freeMap[s.key] === true;
    return `
      <label class="streaming-sub-chip">
        <input type="checkbox" class="cfg-free-official-toggle" data-key="${escHtml(s.key)}" data-label="${escHtml(s.label)}" ${isChecked ? 'checked' : ''} onchange="syncSimplifiedFreeOfficialFromAdvanced()" />
        <span>${escHtml(s.label)}</span>
      </label>
    `;
  }).join('');

  const paidGridHtml = PAID_STREAMING_SERVICES.map(s => `
    <label class="streaming-sub-chip">
      <input type="checkbox" class="cfg-paid-sub-toggle" data-key="${escHtml(s.key)}" data-label="${escHtml(s.label)}" ${subs[s.key] === true ? 'checked' : ''} onchange="syncSimplifiedPaidFromAdvanced()" />
      <span>${escHtml(s.label)}</span>
    </label>
  `).join('');

  return `
    <div class="sub-panel">
      <h3>Gestione streaming</h3>

      <div class="streaming-subsection">
        <div class="streaming-subsection-title">Streaming free film e serie TV (non ufficiali)</div>
        <div style="font-size:0.78rem;color:#475569;margin:0 0 8px;">
          Servizi attivi provati a scalare dal #1 in giù (riordina con ↑ / ↓):
        </div>
        <div id="cfgStreamActiveList" class="streaming-active-list">
          ${renderSimplifiedActiveStreamingHtml(activeOrder)}
        </div>

        <details id="cfgStreamAdvancedDetails" class="streaming-advanced-details">
          <summary>Opzioni avanzate</summary>
          <div class="streaming-advanced-body">
            <div class="streaming-advanced-header">
              <span style="font-size:0.78rem;font-weight:700;color:var(--ink-teal-dark);">
                Attiva o modifica i singoli siti (esclusi RaiPlay, YouTube, ARTE.tv e piattaforme ufficiali)
              </span>
              <button type="button" class="btn-outline-cream" onclick="resetStreamingDefaults()">Ripristina predefiniti</button>
            </div>
            <div id="cfgStreamDynamicList" class="streaming-domain-list">
              ${renderAdvancedDomainRowsHtml(domains, enabledMap, hubUrl)}
            </div>
          </div>
        </details>
      </div>

      <div class="streaming-subsection">
        <div class="streaming-subsection-title">Streaming free anime (non ufficiali)</div>
        <div style="font-size:0.78rem;color:#475569;margin:0 0 8px;">
          Fonti attive selezionate in ordine dal #1 in giù (riordina con ↑ / ↓):
        </div>
        <div id="cfgStreamAnimeActiveList" class="streaming-active-list">
          ${renderSimplifiedActiveAnimeStreamingHtml(animeActiveOrder, animeCustomSources)}
        </div>

        <details id="cfgStreamAnimeAdvancedDetails" class="streaming-advanced-details">
          <summary>Opzioni avanzate</summary>
          <div class="streaming-advanced-body">
            <div class="streaming-advanced-header">
              <span style="font-size:0.78rem;font-weight:700;color:var(--ink-teal-dark);">
                Attiva o modifica i singoli siti anime (incluse eventuali chiavi da <code>channels.json</code>)
              </span>
              <button type="button" class="btn-outline-cream" onclick="resetAnimeStreamingDefaults()">Ripristina predefiniti</button>
            </div>
            <div id="cfgStreamAnimeDynamicList" class="streaming-domain-list">
              ${renderAdvancedAnimeDomainRowsHtml(domains, animeOverrides, animeEnabledMap, hubUrl, animeCustomSources)}
            </div>
            <div class="streaming-custom-adder">
              <input id="cfgAnimeCustomName" type="text" placeholder="Nome fonte (es. MioAnime)" style="flex:1;min-width:120px;" />
              <input id="cfgAnimeCustomUrl" type="url" placeholder="https://esempio.org" style="flex:1.4;min-width:160px;" />
              <input id="cfgAnimeCustomSearchPath" type="text" placeholder="Ricerca opz. (es. ?s={q})" style="flex:1;min-width:130px;" />
              <button type="button" class="btn-std" onclick="addAnimeCustomSource()">+ Aggiungi fonte</button>
            </div>
            <div id="cfgAnimeCustomErr" style="font-size:0.76rem;color:#991b1b;margin-top:4px;"></div>
          </div>
        </details>
      </div>

      <details id="cfgStreamSharedJsonDetails" class="streaming-advanced-details streaming-shared-json-details">
        <summary>Sorgente domini remota condivisa (channels.json)</summary>
        <div class="streaming-advanced-body">
          <div style="margin-bottom:10px;">
            <label for="cfgStreamChannelsUrl" style="display:block;font-size:0.82rem;font-weight:700;color:var(--ink-teal-dark);margin-bottom:4px;">URL JSON remoto domini (Stream4Me)</label>
            <input id="cfgStreamChannelsUrl" type="url" value="${escHtml(channelsUrl)}" style="width:100%;padding:7px 10px;border-radius:8px;border:1px solid var(--border-mid);font-size:0.84rem;background:#ffffff;color:var(--ink-teal-dark);" />
          </div>
          <label style="display:flex;align-items:center;gap:8px;font-size:0.82rem;color:var(--ink-teal-dark);margin-bottom:10px;cursor:pointer;">
            <input type="checkbox" id="cfgStreamFallbackEnabled" ${fallbackEnabled ? 'checked' : ''} />
            Abilita fallback automatico sui siti del JSON remoto (Film, Serie TV e Anime)
          </label>
          <div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;">
            <button type="button" class="btn-std" id="btnRefreshStreamJson" onclick="refreshStreamingJsonNow()">Aggiorna dal JSON ora</button>
            <span id="cfgStreamJsonLastUpdated" class="streaming-json-updated">Ultimo aggiornamento: ${escHtml(channelsUpdatedLabel)}</span>
          </div>
        </div>
      </details>

      <div class="streaming-subsection">
        <div class="streaming-subsection-title">Piattaforme gratuite ufficiali</div>
        <div id="cfgFreeOfficialActiveList">
          ${renderSimplifiedFreeOfficialHtml(freeActiveLabels, freeYtEnabled)}
        </div>

        <details id="cfgFreeOfficialAdvancedDetails" class="streaming-advanced-details">
          <summary>Opzioni avanzate</summary>
          <div class="streaming-advanced-body">
            <div style="font-size:0.78rem;color:#475569;margin:0 0 8px;">
              Via TMDB (<code>results.IT</code> in <code>free</code> / <code>ads</code>):
            </div>
            <div class="streaming-subs-grid" style="margin-bottom:12px;">
              ${freeOfficialGridHtml}
            </div>
            <div style="font-size:0.78rem;color:#475569;margin:0 0 8px;">
              Via API dedicate:
            </div>
            <div class="streaming-subs-grid" style="margin-bottom:10px;">
              <label class="streaming-sub-chip">
                <input type="checkbox" id="cfgStreamArchiveEnabled" ${archiveEnabled ? 'checked' : ''} onchange="syncSimplifiedFreeOfficialFromAdvanced()" />
                <span>Internet Archive</span>
              </label>
              <label class="streaming-sub-chip">
                <input type="checkbox" id="cfgStreamArteEnabled" ${arteEnabled ? 'checked' : ''} onchange="syncSimplifiedFreeOfficialFromAdvanced()" />
                <span>ARTE.tv</span>
              </label>
              <label class="streaming-sub-chip" title="${hasYtKey ? 'Abilita ricerca video ufficiali su YouTube' : 'Inserisci prima la API Key YouTube qui sotto'}">
                <input type="checkbox" id="cfgStreamYoutubeEnabled" ${ytChecked ? 'checked' : ''} ${hasYtKey ? '' : 'disabled'} onchange="syncSimplifiedFreeOfficialFromAdvanced()" />
                <span>YouTube</span>
              </label>
            </div>
            ${renderApiKeyCardHtml('youtube', 'streaming')}
          </div>
        </details>
      </div>

      <div class="streaming-subsection">
        <div class="streaming-subsection-title">Servizi in abbonamento</div>
        <div id="cfgPaidActiveList">
          ${renderSimplifiedPaidHtml(paidActiveLabels)}
        </div>

        <details id="cfgPaidAdvancedDetails" class="streaming-advanced-details" ontoggle="if (this.open) ensureTmdbProvidersCatalogLoaded()">
          <summary>Opzioni avanzate</summary>
          <div class="streaming-advanced-body">
            <div class="streaming-subs-grid">
              ${paidGridHtml}
            </div>
            <div id="cfgExtraItProvidersContainer">${renderExtraItProvidersGridHtml()}</div>
            <div id="cfgForeignProvidersContainer">${renderForeignProvidersSectionHtml()}</div>
            ${String(appSettings.tmdb_api_key || '').trim() ? '' : `<div style="font-size:0.78rem;color:#64748b;margin-top:8px;">Configura una API Key TMDB in <strong>Gestione database</strong> per caricare tutti i provider italiani e le piattaforme estere (non IT).</div>`}
          </div>
        </details>
      </div>

      <div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;">
        <button type="button" class="btn-save" style="margin-left:auto;" onclick="saveStreamingSettings()">Salva impostazioni streaming</button>
      </div>
      <div id="streamingSettingsMsg" style="font-size:0.82rem;margin-top:8px;color:#475569;"></div>
    </div>
  `;
}

window.saveStreamingSettings = async function() {
  const msgEl = document.getElementById('streamingSettingsMsg');
  const hubUrl = (document.getElementById('cfgStreamHubUrl')?.value || '').trim() || DEFAULT_STREAMING_HUB_URL;
  const channelsUrl = (document.getElementById('cfgStreamChannelsUrl')?.value || '').trim() || DEFAULT_STREAMING_CHANNELS_URL;
  const fallbackEnabled = Boolean(document.getElementById('cfgStreamFallbackEnabled')?.checked);
  const archiveEnabled = Boolean(document.getElementById('cfgStreamArchiveEnabled')?.checked);
  const arteEnabled = Boolean(document.getElementById('cfgStreamArteEnabled')?.checked);
  const prevYtKey = String(appSettings.youtube_api_key || '').trim();
  const nextYtKey = (document.getElementById('streamApiKey_youtube')?.value ?? prevYtKey).trim();
  const ytEnabledEl = document.getElementById('cfgStreamYoutubeEnabled');
  const youtubeEnabled = Boolean(nextYtKey && (ytEnabledEl ? ytEnabledEl.checked : appSettings.streaming_youtube_enabled === true));

  const domains = {};
  const enabledDomains = {};
  document.querySelectorAll('#cfgStreamDynamicList .streaming-domain-item').forEach(row => {
    const key = String(row.getAttribute('data-stream-key') || '').trim();
    if (!key) return;
    if (key !== 'streamingcommunity' && isExcludedFreeJsonKey(key)) return;
    const toggleInp = row.querySelector('.cfg-stream-dom-toggle');
    enabledDomains[key] = toggleInp ? Boolean(toggleInp.checked) : false;
    if (key !== 'streamingcommunity') {
      const urlInp = row.querySelector('.cfg-stream-dom-url');
      const val = (urlInp ? urlInp.value : '').trim();
      if (val) domains[key] = val;
    }
  });

  const domainOrder = Array.from(document.querySelectorAll('#cfgStreamActiveList .streaming-active-item'))
    .map(r => String(r.getAttribute('data-stream-key') || '').trim())
    .filter(k => k && enabledDomains[k] === true);

  const animeEnabledDomains = {};
  const animeOverrides = {};
  const animeCustomSources = [];
  document.querySelectorAll('#cfgStreamAnimeDynamicList .streaming-domain-item').forEach(row => {
    const key = String(row.getAttribute('data-anime-stream-key') || '').trim();
    if (!key) return;
    const isCustom = row.getAttribute('data-custom-anime') === '1';
    if (!isCustom && key !== 'streamingcommunity' && isExcludedFreeJsonKey(key)) return;
    const toggleInp = row.querySelector('.cfg-anime-dom-toggle');
    animeEnabledDomains[key] = toggleInp ? Boolean(toggleInp.checked) : false;
    if (isCustom) {
      const urlInp = row.querySelector('.cfg-anime-dom-url');
      const val = (urlInp ? urlInp.value : '').trim();
      const name = String(row.getAttribute('data-custom-name') || '').trim() || key;
      const searchPath = String(row.getAttribute('data-custom-search') || '').trim();
      if (val) {
        animeCustomSources.push({ id: key, name, url: val, search_path: searchPath });
      }
    } else if (key !== 'streamingcommunity') {
      const urlInp = row.querySelector('.cfg-anime-dom-url');
      const val = (urlInp ? urlInp.value : '').trim();
      const sharedVal = String(domains[key] || '').trim();
      // Save only explicit manual overrides that differ from shared channels.json
      if (val && val !== sharedVal) {
        animeOverrides[key] = val;
      }
    }
  });

  const animeDomainOrder = Array.from(document.querySelectorAll('#cfgStreamAnimeActiveList .streaming-active-item'))
    .map(r => String(r.getAttribute('data-anime-stream-key') || '').trim())
    .filter(k => k && animeEnabledDomains[k] === true);

  const freeOfficial = {};
  document.querySelectorAll('.cfg-free-official-toggle').forEach(inp => {
    const key = String(inp.getAttribute('data-key') || '').trim();
    if (key) freeOfficial[key] = Boolean(inp.checked);
  });
  const raiplayEnabled = freeOfficial.raiplay !== false;

  const paidSubs = {};
  document.querySelectorAll('.cfg-paid-sub-toggle').forEach(inp => {
    const key = String(inp.getAttribute('data-key') || '').trim();
    if (key) paidSubs[key] = Boolean(inp.checked);
  });

  const extraItProviders = [];
  document.querySelectorAll('.cfg-tmdb-it-toggle').forEach(inp => {
    if (!inp.checked) return;
    const pid = Number(inp.getAttribute('data-pid'));
    const pname = String(inp.getAttribute('data-name') || '').trim();
    if (Number.isInteger(pid) && pname) {
      extraItProviders.push({ provider_id: pid, provider_name: pname });
    }
  });

  const foreignProviders = [];
  document.querySelectorAll('.cfg-tmdb-foreign-toggle').forEach(inp => {
    if (!inp.checked) return;
    const pid = Number(inp.getAttribute('data-pid'));
    const pname = String(inp.getAttribute('data-name') || '').trim();
    if (Number.isInteger(pid) && pname) {
      foreignProviders.push({ provider_id: pid, provider_name: pname });
    }
  });

  const prevSig = getEnabledAutoServicesSignature();
  const nextSettings = {
    ...appSettings,
    youtube_api_key: nextYtKey,
    streaming_hub_url: hubUrl,
    streaming_channels_url: channelsUrl,
    streaming_fallback_enabled: fallbackEnabled,
    streaming_raiplay_enabled: raiplayEnabled,
    streaming_archive_enabled: archiveEnabled,
    streaming_arte_enabled: arteEnabled,
    streaming_youtube_enabled: youtubeEnabled,
    streaming_free_official: freeOfficial,
    streaming_fallback_domains: domains,
    streaming_domain_order: domainOrder,
    streaming_enabled_domains: enabledDomains,
    streaming_anime_fallback_domains: animeOverrides,
    streaming_anime_domain_order: animeDomainOrder,
    streaming_anime_enabled_domains: animeEnabledDomains,
    streaming_anime_custom_sources: animeCustomSources,
    streaming_paid_subscriptions: paidSubs,
    streaming_tmdb_it_providers: extraItProviders,
    streaming_foreign_providers: foreignProviders,
  };
  try {
    const resp = await fetch(API_ENDPOINTS.settings, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(nextSettings),
    });
    const data = await resp.json();
    if (!resp.ok || !data.ok) {
      if (msgEl) { msgEl.style.color = '#991b1b'; msgEl.textContent = (data && data.error) || 'Errore nel salvataggio.'; }
      return;
    }
    appSettings = data.settings || nextSettings;
    const nextSig = getEnabledAutoServicesSignature();
    if (nextYtKey !== prevYtKey || nextSig !== prevSig) {
      streamingAutoBadgesCache.clear();
    }
    // Filter cached badges in place or re-observe visible slots when probe signature changed
    refreshAllVisibleStreamingBadges();
    if (msgEl) { msgEl.style.color = '#166534'; msgEl.textContent = 'Impostazioni streaming salvate.'; }
  } catch (err) {
    if (msgEl) { msgEl.style.color = '#991b1b'; msgEl.textContent = `Errore salvataggio: ${err.message}`; }
  }
};

window.refreshStreamingJsonNow = async function() {
  const msgEl = document.getElementById('streamingSettingsMsg');
  const btn = document.getElementById('btnRefreshStreamJson');
  const listEl = document.getElementById('cfgStreamDynamicList');
  const animeListEl = document.getElementById('cfgStreamAnimeDynamicList');
  const tsEl = document.getElementById('cfgStreamJsonLastUpdated');
  const hubUrl = (document.getElementById('cfgStreamHubUrl')?.value || '').trim() || DEFAULT_STREAMING_HUB_URL;
  const channelsUrl = (document.getElementById('cfgStreamChannelsUrl')?.value || '').trim() || DEFAULT_STREAMING_CHANNELS_URL;

  // Preserve current checkbox state & manual anime overrides/custom sources in the UI
  const prevSharedDomains = getDynamicFallbackDomainsObject();
  const uiEnabled = {};
  document.querySelectorAll('#cfgStreamDynamicList .cfg-stream-dom-toggle').forEach(inp => {
    const k = String(inp.getAttribute('data-key') || '').trim();
    if (k) uiEnabled[k] = Boolean(inp.checked);
  });
  const effectiveEnabled = Object.keys(uiEnabled).length ? uiEnabled : getStreamingFreeEnabledMap();

  const uiAnimeEnabled = {};
  const uiAnimeOverrides = {};
  document.querySelectorAll('#cfgStreamAnimeDynamicList .streaming-domain-item').forEach(row => {
    const k = String(row.getAttribute('data-anime-stream-key') || '').trim();
    if (!k) return;
    const isCustom = row.getAttribute('data-custom-anime') === '1';
    const toggleInp = row.querySelector('.cfg-anime-dom-toggle');
    if (toggleInp) uiAnimeEnabled[k] = Boolean(toggleInp.checked);
    if (!isCustom && k !== 'streamingcommunity') {
      const urlInp = row.querySelector('.cfg-anime-dom-url');
      const val = (urlInp ? urlInp.value : '').trim();
      const prevSharedVal = String(prevSharedDomains[k] || '').trim();
      if (val && val !== prevSharedVal) {
        uiAnimeOverrides[k] = val;
      }
    }
  });
  const uiAnimeCustomSources = readCurrentUiAnimeCustomSources();
  const effectiveAnimeEnabled = Object.keys(uiAnimeEnabled).length
    ? uiAnimeEnabled
    : getStreamingAnimeEnabledMap(uiAnimeCustomSources);

  if (btn) btn.disabled = true;
  if (msgEl) {
    msgEl.style.color = '';
    createMilkLoader(msgEl, { size: 'sm', layout: 'inline', label: 'Aggiornamento fonti', percent: null });
  }
  try {
    const resp = await fetch(API_ENDPOINTS.streamingRefreshJson, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ channels_url: channelsUrl }),
    });
    const data = await resp.json();
    if (!resp.ok || !data.ok) {
      if (msgEl) { msgEl.style.color = '#991b1b'; msgEl.textContent = `Errore: ${(data && data.error) || 'impossibile scaricare il JSON remoto.'}`; }
      return;
    }
    if (data.settings) appSettings = data.settings;
    if (data.updated_at) {
      appSettings.streaming_channels_last_updated = String(data.updated_at);
    }
    if (tsEl) {
      tsEl.textContent = `Ultimo aggiornamento: ${formatStreamingJsonUpdated(appSettings.streaming_channels_last_updated)}`;
    }
    const domains = data.domains || {};
    if (listEl) {
      listEl.innerHTML = renderAdvancedDomainRowsHtml(domains, effectiveEnabled, hubUrl);
    }
    if (animeListEl) {
      animeListEl.innerHTML = renderAdvancedAnimeDomainRowsHtml(
        domains,
        uiAnimeOverrides,
        effectiveAnimeEnabled,
        hubUrl,
        uiAnimeCustomSources
      );
    }
    window.syncSimplifiedStreamingFromAdvanced();
    window.syncSimplifiedAnimeStreamingFromAdvanced();
    if (msgEl) { msgEl.style.color = '#166534'; msgEl.textContent = data.message || 'Domini aggiornati correttamente.'; }
  } catch (err) {
    if (msgEl) { msgEl.style.color = '#991b1b'; msgEl.textContent = `Errore di rete: ${err.message}`; }
  } finally {
    if (btn) btn.disabled = false;
  }
};

window.resetStreamingDefaults = function() {
  const hubEl = document.getElementById('cfgStreamHubUrl');
  const animeHubEl = document.getElementById('cfgStreamAnimeHubUrl');
  const listEl = document.getElementById('cfgStreamDynamicList');
  const activeEl = document.getElementById('cfgStreamActiveList');
  if (hubEl) hubEl.value = DEFAULT_STREAMING_HUB_URL;
  if (animeHubEl) animeHubEl.value = DEFAULT_STREAMING_HUB_URL;
  const defaultEnabled = {};
  for (const k of DEFAULT_ACTIVE_FREE_KEYS) defaultEnabled[k] = true;
  appSettings.streaming_domain_order = [...DEFAULT_ACTIVE_FREE_KEYS];
  appSettings.streaming_enabled_domains = { ...defaultEnabled };
  if (activeEl) {
    activeEl.innerHTML = renderSimplifiedActiveStreamingHtml(DEFAULT_ACTIVE_FREE_KEYS);
  }
  const sharedDomains = getDynamicFallbackDomainsObject();
  if (listEl) {
    listEl.innerHTML = renderAdvancedDomainRowsHtml(sharedDomains, defaultEnabled, DEFAULT_STREAMING_HUB_URL);
  }
  const msgEl = document.getElementById('streamingSettingsMsg');
  if (msgEl) {
    msgEl.style.color = '#0f5f5a';
    msgEl.textContent = 'Predefiniti Film e Serie TV ripristinati. Premi "Salva impostazioni streaming" per confermare.';
  }
};

window.resetAnimeStreamingDefaults = function() {
  const listEl = document.getElementById('cfgStreamAnimeDynamicList');
  const activeEl = document.getElementById('cfgStreamAnimeActiveList');
  const errEl = document.getElementById('cfgAnimeCustomErr');
  const currentHubUrl = (document.getElementById('cfgStreamHubUrl')?.value || '').trim()
    || String(appSettings.streaming_hub_url || DEFAULT_STREAMING_HUB_URL);
  const defaultAnimeEnabled = {};
  for (const k of DEFAULT_ACTIVE_ANIME_KEYS) defaultAnimeEnabled[k] = true;
  appSettings.streaming_anime_domain_order = [...DEFAULT_ACTIVE_ANIME_KEYS];
  appSettings.streaming_anime_enabled_domains = { ...defaultAnimeEnabled };
  appSettings.streaming_anime_fallback_domains = {};
  appSettings.streaming_anime_custom_sources = [];
  if (errEl) errEl.textContent = '';
  if (activeEl) {
    activeEl.innerHTML = renderSimplifiedActiveAnimeStreamingHtml(DEFAULT_ACTIVE_ANIME_KEYS, []);
  }
  const sharedDomains = getDynamicFallbackDomainsObject();
  if (listEl) {
    listEl.innerHTML = renderAdvancedAnimeDomainRowsHtml(sharedDomains, {}, defaultAnimeEnabled, currentHubUrl, []);
  }
  const msgEl = document.getElementById('streamingSettingsMsg');
  if (msgEl) {
    msgEl.style.color = '#0f5f5a';
    msgEl.textContent = 'Predefiniti Anime ripristinati. Premi "Salva impostazioni streaming" per confermare.';
  }
};

window.openAiSettings = function(tabName = activeSettingsTab || 'updates') {
  activeSettingsTab = tabName === 'ai' ? 'updates' : tabName;
  const updStatusText = lastUpdateCheck
    ? (lastUpdateCheck.update_available
        ? `Disponibile v${escHtml(lastUpdateCheck.latest_version)}`
        : escHtml(lastUpdateCheck.message || 'Aggiornato'))
    : 'Controllo automatico attivo all\'avvio.';
  const sslDiagText = lastUpdateCheck && lastUpdateCheck.ssl_info
    ? `<p style="font-size:0.78rem;color:#64748b;margin:4px 0 10px;">Diagnostica SSL CA: <code>${escHtml(lastUpdateCheck.ssl_info.source || 'n/d')}</code></p>`
    : '';

  let tabBody = '';
  if (activeSettingsTab === 'databases') {
    const hasTmdb = Boolean((appSettings.tmdb_api_key || '').trim()) || searchSource === 'tmdb';
    const hasOmdb = Boolean((appSettings.omdb_api_key || '').trim()) || searchSource === 'omdb';
    const formattedImdbDate = formatImdbLastUpdated(imdbStatus.last_updated);
    const imdbSum = (imdbStatus.last_summary && typeof imdbStatus.last_summary === 'object') ? imdbStatus.last_summary : null;
    const imdbSummaryText = (imdbSum && ('inserted' in imdbSum || 'updated' in imdbSum || 'unchanged' in imdbSum))
      ? `Riepilogo: ${Number(imdbSum.inserted || 0).toLocaleString('it-IT')} nuovi · ${Number(imdbSum.updated || 0).toLocaleString('it-IT')} aggiornati · ${Number(imdbSum.unchanged || 0).toLocaleString('it-IT')} invariati (saltati)`
      : '';
    tabBody = `
      <div class="sub-panel">
        <h3>Elenco dei database in uso</h3>
        <div class="provider-row">
          <div>
            <strong>Mereghetti 2011</strong>
            <div style="font-size:0.8rem;color:#475569;">Database locale principale (<code>mereghetti_full.db</code>)</div>
          </div>
          <span class="role-badge role-ok">Attivo</span>
        </div>
        <div class="provider-row" style="flex-wrap:wrap;">
          <div style="flex:1;min-width:0;">
            <strong>IMDb Non-Commercial Datasets</strong>
            <div style="font-size:0.8rem;color:#475569;">
              ${imdbStatus.available
                ? `Indicizzati ${Number(imdbStatus.count || 0).toLocaleString('it-IT')} film (${escHtml(String(imdbStatus.size_mb || 0))} MB)`
                : 'Non ancora scaricato (database separato <code>imdb_titles.db</code>)'}
            </div>
            ${formattedImdbDate ? `<div style="font-size:0.79rem;color:#0f5f5a;font-weight:600;margin-top:2px;">Ultimo aggiornamento: ${escHtml(formattedImdbDate)}</div>` : ''}
            ${imdbSummaryText ? `<div style="font-size:0.77rem;color:#475569;margin-top:2px;">${escHtml(imdbSummaryText)}</div>` : ''}
            <div style="font-size:0.74rem;color:#64748b;margin-top:3px;">Information courtesy of IMDb (<a href="https://www.imdb.com" target="_blank" rel="noopener">https://www.imdb.com</a>). Used with permission.</div>
          </div>
          <button type="button" id="imdbSyncBtn" class="btn-outline-cream" ${imdbSyncJob ? 'disabled' : ''} onclick="startImdbSync()">Aggiorna IMDb Datasets</button>
          <div id="imdbSyncStatus" class="${imdbSyncJob ? 'settings-loader-status' : ''}" style="flex-basis:100%;font-size:0.78rem;color:#0f5f5a;margin-top:6px;font-weight:600;">${imdbSyncJob
            ? renderMilkLoaderPlaceholderHtml({ size: 'md', label: 'Sincronizzazione IMDb', percent: lastImdbSyncPercent })
            : escHtml(lastImdbSyncMessage)}</div>
        </div>
        ${hasTmdb ? `
        <div class="provider-row">
          <div>
            <strong>TMDB</strong>
            <div style="font-size:0.8rem;color:#475569;">Sorgente live The Movie Database</div>
          </div>
          <span class="role-badge role-installed">Configurato</span>
        </div>
        ` : ''}
        ${hasOmdb ? `
        <div class="provider-row">
          <div>
            <strong>OMDb</strong>
            <div style="font-size:0.8rem;color:#475569;">Sorgente live Open Movie Database</div>
            <div style="font-size:0.78rem;margin-top:3px;color:${omdbQuotaStatus.rate_limited ? '#92400e' : '#64748b'};font-weight:${omdbQuotaStatus.rate_limited ? '600' : '400'};">
              OMDb oggi: ${Number(omdbQuotaStatus.count || 0)} / ${Number(omdbQuotaStatus.limit || 1000).toLocaleString('it-IT')} richieste${omdbQuotaStatus.rate_limited ? ' — limite raggiunto, pausa fino a mezzanotte UTC' : ''}
            </div>
          </div>
          <span class="role-badge ${omdbQuotaStatus.rate_limited ? 'role-best' : 'role-installed'}">${omdbQuotaStatus.rate_limited ? 'In pausa (limite)' : 'Configurato'}</span>
        </div>
        ` : ''}
      </div>
      ${renderApiKeyCardHtml('tmdb', 'settings')}
      ${renderApiKeyCardHtml('omdb', 'settings')}
      <div class="modal-footer">
        <button type="button" class="btn-save" onclick="saveSettingsModal()">Salva impostazioni</button>
      </div>
    `;
  } else if (activeSettingsTab === 'streaming') {
    tabBody = renderStreamingSettingsPanelHtml();
  } else if (activeSettingsTab === 'info') {
    tabBody = `
      <div class="sub-panel" style="background:#fdf8eb;border:1.5px solid var(--ink-teal-border);user-select:text;-webkit-user-select:text;">
        <div class="brand" style="font-size:2.85rem;margin:0 0 12px;">${escHtml(currentAppDisplayName)}${isBetaApp ? ' <span class="beta-badge" style="font-size:0.72rem;transform:none;vertical-align:middle;">β BETA</span>' : ''}</div>
        <p style="font-size:0.95rem;line-height:1.6;color:var(--ink-teal-dark);margin:0 0 12px;">
          Questo è un programma amatoriale per un circolo ristrettissimo di amici e appassionati. Non funziona bene, è improvvisato, il Mereghetti è quello del 2011 perchè è quello che abbiamo, ed è stata fatta una scansione e un OCR da 4 soldi. Questo è quanto.
        </p>
        <p style="font-size:0.95rem;line-height:1.6;color:var(--ink-teal-dark);margin:0;">
          <strong>Attenzione Internet Archive:</strong> il database di Archive è caotico e confuso, funziona molto bene con titoli di film vecchi (tipo anni '30) ma sulle cose recenti gli utenti di Internet Archive hanno caricato video improbabili catalogandoli come titoli di film noti... immaginate le conseguenze.
        </p>
      </div>
    `;
  } else if (activeSettingsTab === 'updates') {
    tabBody = `
      <div class="sub-panel">
        <h3>Aggiornamenti ${escHtml(currentAppDisplayName)} (v${escHtml(currentAppVersion)})</h3>
        <p style="font-size:0.9rem;margin:0 0 10px;"><strong>Ultimo stato:</strong> <span id="updateCheckStatus">${updStatusText}</span></p>
        <div id="updateCheckLoader" class="settings-loader-status"></div>
        ${sslDiagText}
        <button type="button" class="btn-std" onclick="manualCheckUpdates()">Controlla ora</button>
        ${lastUpdateCheck && lastUpdateCheck.update_available ? `<button type="button" class="btn-save" style="margin-left:8px;" onclick="showUpdateModal(lastUpdateCheck)">Aggiorna a v${escHtml(lastUpdateCheck.latest_version)}</button>` : ''}
      </div>
    `;
  } else {
    tabBody = `
      <div class="sub-panel">
        <h3>Disinstalla</h3>
        <p style="font-size:0.88rem;color:#475569;margin:0 0 10px;">
          Avvia la rimozione di <strong>${escHtml(currentAppDisplayName)}</strong> dal sistema (uninstaller su Windows / spostamento nel Cestino su macOS).
        </p>
        <label style="display:flex;gap:8px;align-items:center;margin-bottom:12px;font-size:0.92rem;">
          <input type="checkbox" id="uninstallKeepDb" />
          Mantieni il database locale modificato (<code>mereghetti_full.db</code>)
        </label>
        <div id="uninstallConfirmBox">
          <button type="button" class="btn-danger" onclick="promptUninstallConfirm()">Disinstalla ${escHtml(currentAppDisplayName)}</button>
        </div>
      </div>
    `;
  }

  modalBody.innerHTML = `
    <h2 class="modal-title">Impostazioni</h2>
    <div class="tabs-row">
      <button type="button" class="tab-btn ${activeSettingsTab === 'updates' ? 'active' : ''}" onclick="openAiSettings('updates')">Aggiornamenti</button>
      <button type="button" class="tab-btn ${activeSettingsTab === 'databases' ? 'active' : ''}" onclick="openAiSettings('databases')">Gestione database</button>
      <button type="button" class="tab-btn ${activeSettingsTab === 'streaming' ? 'active' : ''}" onclick="openAiSettings('streaming')">Gestione streaming</button>
      <button type="button" class="tab-btn ${activeSettingsTab === 'system' ? 'active' : ''}" onclick="openAiSettings('system')">Disinstalla</button>
      <button type="button" class="tab-btn ${activeSettingsTab === 'info' ? 'active' : ''}" onclick="openAiSettings('info')">Info</button>
    </div>
    ${tabBody}
  `;
  modal.classList.add('open');
  hydrateMilkLoaders(modalBody);
  if (activeSettingsTab === 'streaming' && !Object.keys(getDynamicFallbackDomainsObject()).length) {
    window.refreshStreamingJsonNow();
  }
};
window.toggleTmdbGuide = function() {
  const box = document.getElementById('tmdbGuideBox');
  if (!box) return;
  box.style.display = (box.style.display === 'none' || !box.style.display) ? 'block' : 'none';
};

aiSettingsBtn.addEventListener('click', () => window.openAiSettings('updates'));

window.promptUninstallConfirm = function() {
  const keepDb = document.getElementById('uninstallKeepDb')?.checked || false;
  const box = document.getElementById('uninstallConfirmBox');
  const note = keepDb
    ? 'Il tuo database locale <strong>mereghetti_full.db verrà conservato</strong>.'
    : '<strong>Attenzione:</strong> verranno rimossi anche i dati locali e le modifiche al database.';
  box.innerHTML = `
    <p style="font-size:0.9rem;color:#b91c1c;margin:0 0 10px;">Confermi la disinstallazione di Mestolo 2011? ${note}</p>
    <button type="button" class="btn-cancel" onclick="openAiSettings('system')">Annulla</button>
    <button type="button" class="btn-danger" style="margin-left:8px;" onclick="executeUninstall(${keepDb})">Conferma disinstallazione</button>
  `;
};

window.executeUninstall = async function(keepDb) {
  const box = document.getElementById('uninstallConfirmBox');
  createMilkLoader(box, { size: 'sm', layout: 'inline', label: 'Avvio disinstallazione', percent: null });
  try {
    const resp = await fetch('/api/app/uninstall', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ keep_db: keepDb }),
    });
    const data = await resp.json();
    box.innerHTML = `<p style="font-size:0.9rem;">${escHtml(data.message || 'Operazione completata.')}</p>`;
  } catch (err) {
    box.innerHTML = `<p style="font-size:0.9rem;color:#b91c1c;">Errore: ${escHtml(err.message)}</p>`;
  }
};

window.saveSettingsModal = async () => {
  const tmdbEl = document.getElementById('setTmdb');
  if (tmdbEl) appSettings.tmdb_api_key = tmdbEl.value.trim();
  const omdbEl = document.getElementById('setOmdb');
  if (omdbEl) appSettings.omdb_api_key = omdbEl.value.trim();
  const webEl = document.getElementById('setAllowWebSearch');
  if (webEl) appSettings.allow_ai_web_search = Boolean(webEl.checked);
  await fetch('/api/settings', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(appSettings) });
  syncSourceButtonsAndFilters();
  closeModal();
};

// ======================== AUTO-UPDATE & STARTUP (LAZY-START) ========================
let stagedUpdateVersion = '';

function showUpdateBanner(info) {
  window._pendingUpdateInfo = info;
  const banner = document.getElementById('updateBanner');
  if (!banner) return;
  if (stagedUpdateVersion && stagedUpdateVersion === info.latest_version) {
    banner.innerHTML = `
      <div>
        <strong>Aggiornamento v${escHtml(info.latest_version)} pronto</strong>
        <span style="color:#cbd5e1;font-size:0.88rem;margin-left:6px;">Verrà installato automaticamente quando chiudi l'app (senza riaprire).</span>
      </div>
      <div class="update-banner-actions">
        <button type="button" class="btn-save" onclick="showUpdateModal(window._pendingUpdateInfo)">Opzioni</button>
      </div>
    `;
    banner.style.display = 'flex';
    return;
  }
  banner.innerHTML = `
    <div>
      <strong>Nuova versione disponibile: v${escHtml(info.latest_version)}</strong>
      <span style="color:#cbd5e1;font-size:0.88rem;margin-left:6px;">(attuale v${escHtml(info.current_version)} &middot; il DB locale resta intatto)</span>
    </div>
    <div class="update-banner-actions">
      <button type="button" class="btn-save" onclick="showUpdateModal(window._pendingUpdateInfo)">Installa subito / alla chiusura</button>
      <button type="button" class="btn-link" onclick="document.getElementById('updateBanner').style.display='none'">Ricordamelo dopo</button>
    </div>
  `;
  banner.style.display = 'flex';
}

function showUpdateModal(info) {
  window._pendingUpdateInfo = info;
  const isStaged = Boolean(stagedUpdateVersion && stagedUpdateVersion === info.latest_version);
  modalBody.innerHTML = `
    <h2 class="modal-title">Aggiornamento disponibile (v${escHtml(info.latest_version)})</h2>
    <p style="color:#475569;font-size:0.94rem;">
      Versione attuale: <strong>v${escHtml(info.current_version)}</strong> &rarr; Nuova: <strong>v${escHtml(info.latest_version)}</strong>
    </p>
    <div class="sub-panel">
      <p style="margin:0;font-size:0.9rem;">
        Verranno aggiornati solo i binari e le risorse dell'app. Il tuo database locale (<code>mereghetti_full.db</code>) e le tue modifiche <strong>non verranno toccati</strong>.
      </p>
    </div>
    <div id="updateInstallStatus" style="margin-top:10px;font-size:0.9rem;color:#334155;">${isStaged ? '<span style="color:#15803d;font-weight:600;">Pacchetto già scaricato e pronto: verrà installato alla chiusura dell\'app (senza riaprire).</span>' : ''}</div>
    <div id="updateModalFooter" class="modal-footer">
      <button type="button" id="laterUpdateBtn" class="btn-cancel" onclick="closeModal()">Più tardi</button>
      <button type="button" id="stageExitUpdateBtn" class="btn-std" ${isStaged ? 'disabled' : ''} onclick="stageUpdateOnExit()">Installa alla chiusura (senza riaprire)</button>
      <button type="button" id="installUpdateBtn" class="btn-save" onclick="installAppUpdate(true)">Aggiorna e riavvia ora</button>
      <button type="button" id="cancelUpdateBtn" class="btn-stop" style="display:none;" onclick="cancelAppUpdate()">Annulla aggiornamento</button>
    </div>
  `;
  modal.classList.add('open');
}

function getUpdateLoaderLabel(message) {
  const txt = String(message || '').toLowerCase();
  if (txt.includes('verifica') || txt.includes('sha')) return 'Verifica integrità';
  if (txt.includes('installaz') || txt.includes('avviat')) return 'Installazione aggiornamento';
  if (txt.includes('annull')) return 'Annullamento aggiornamento';
  return 'Download aggiornamento';
}

function setUpdateModalDownloadingUI(isDownloading, keepStagedDisabled = false) {
  const laterBtn = document.getElementById('laterUpdateBtn');
  const stageBtn = document.getElementById('stageExitUpdateBtn');
  const installBtn = document.getElementById('installUpdateBtn');
  const cancelBtn = document.getElementById('cancelUpdateBtn');
  if (laterBtn) laterBtn.style.display = isDownloading ? 'none' : '';
  if (stageBtn) {
    stageBtn.style.display = isDownloading ? 'none' : '';
    stageBtn.disabled = Boolean(isDownloading || keepStagedDisabled);
  }
  if (installBtn) {
    installBtn.style.display = isDownloading ? 'none' : '';
    installBtn.disabled = Boolean(isDownloading);
  }
  if (cancelBtn) {
    cancelBtn.style.display = isDownloading ? '' : 'none';
    cancelBtn.disabled = false;
  }
}

window.cancelAppUpdate = async function() {
  const cancelBtn = document.getElementById('cancelUpdateBtn');
  const st = document.getElementById('updateInstallStatus');
  if (cancelBtn) cancelBtn.disabled = true;
  if (st) {
    st.classList.add('settings-loader-status');
    const existing = getMilkLoaderForContainer(st);
    if (existing) {
      existing.update({ percent: null, label: 'Annullamento aggiornamento' });
    } else {
      createMilkLoader(st, { size: 'md', label: 'Annullamento aggiornamento', percent: null });
    }
  }
  try {
    await fetch('/api/app-update/cancel', { method: 'POST' });
  } catch { /* ignore transient error; backend loop will abort or fail */ }
};

async function _runUpdateDownloadCall(endpoint, bodyObj, statusEl, btnsToDisable, onSuccess) {
  const info = window._pendingUpdateInfo;
  const isStagedNow = Boolean(info && stagedUpdateVersion && stagedUpdateVersion === info.latest_version);
  btnsToDisable.forEach(b => { if (b) b.disabled = true; });
  setUpdateModalDownloadingUI(true, isStagedNow);
  if (statusEl) statusEl.classList.add('settings-loader-status');
  let updateLoader = statusEl
    ? createMilkLoader(statusEl, { size: 'md', label: 'Download aggiornamento', percent: 0 })
    : null;

  let polling = true;
  const pollTimer = setInterval(async () => {
    if (!polling) return;
    try {
      const pr = await fetch('/api/app-update/progress');
      const p = await pr.json();
      if (!polling) return;
      if (p && statusEl) {
        statusEl.classList.add('settings-loader-status');
        const rawPct = p.percent !== undefined && p.percent !== null ? Number(p.percent) : null;
        const pct = (typeof rawPct === 'number' && Number.isFinite(rawPct)) ? rawPct : null;
        const lbl = getUpdateLoaderLabel(p.message);
        if (!updateLoader || !updateLoader.root.isConnected) {
          updateLoader = createMilkLoader(statusEl, { size: 'md', label: lbl, percent: pct });
        } else {
          updateLoader.update({ percent: pct, label: lbl });
        }
      }
    } catch { /* ignore transient poll error */ }
  }, 250);

  try {
    const resp = await fetch(endpoint, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(bodyObj),
    });
    const data = await resp.json();
    polling = false;
    clearInterval(pollTimer);
    if (!resp.ok || !data.ok) {
      setUpdateModalDownloadingUI(false, isStagedNow);
      if (statusEl) {
        const prev = getMilkLoaderForContainer(statusEl);
        if (prev) prev.destroy();
        statusEl.classList.remove('settings-loader-status');
        statusEl.textContent = data && data.cancelled
          ? 'Aggiornamento annullato.'
          : ('Errore aggiornamento: ' + (data.error || resp.status));
      }
      return;
    }
    onSuccess(data);
  } catch (err) {
    polling = false;
    clearInterval(pollTimer);
    setUpdateModalDownloadingUI(false, isStagedNow);
    if (statusEl) {
      const prev = getMilkLoaderForContainer(statusEl);
      if (prev) prev.destroy();
      statusEl.classList.remove('settings-loader-status');
      statusEl.textContent = 'Errore: ' + err.message;
    }
  }
}

window.installAppUpdate = async function(relaunch = true) {
  const info = window._pendingUpdateInfo;
  if (!info) return;
  const st = document.getElementById('updateInstallStatus');
  const btn = document.getElementById('installUpdateBtn');
  const stageBtn = document.getElementById('stageExitUpdateBtn');
  await _runUpdateDownloadCall(
    '/api/app-update/install',
    { download_url: info.download_url, sha256: info.sha256, relaunch: Boolean(relaunch) },
    st,
    [btn, stageBtn],
    () => {
      const cancelBtn = document.getElementById('cancelUpdateBtn');
      if (cancelBtn) cancelBtn.style.display = 'none';
      if (st) {
        st.classList.add('settings-loader-status');
        const existing = getMilkLoaderForContainer(st);
        const finalLabel = relaunch ? 'Riavvio app' : 'Chiusura app';
        if (existing) {
          existing.update({ percent: 100, label: finalLabel });
        } else {
          createMilkLoader(st, { size: 'md', label: finalLabel, percent: 100 });
        }
      }
    },
  );
};

window.stageUpdateOnExit = async function() {
  const info = window._pendingUpdateInfo;
  if (!info) return;
  const st = document.getElementById('updateInstallStatus');
  const btn = document.getElementById('installUpdateBtn');
  const stageBtn = document.getElementById('stageExitUpdateBtn');
  await _runUpdateDownloadCall(
    '/api/app-update/stage-on-exit',
    { download_url: info.download_url, sha256: info.sha256 },
    st,
    [btn, stageBtn],
    () => {
      stagedUpdateVersion = info.latest_version || '';
      setUpdateModalDownloadingUI(false, true);
      if (st) {
        const prev = getMilkLoaderForContainer(st);
        if (prev) prev.destroy();
        st.classList.remove('settings-loader-status');
        st.innerHTML = '<span style="color:#15803d;font-weight:600;">Aggiornamento scaricato e pronto! Verrà installato alla chiusura dell\'app (senza riaprire).</span>';
      }
      showUpdateBanner(info);
    },
  );
};

window.manualCheckUpdates = async function() {
  const st = document.getElementById('updateCheckStatus');
  const loaderEl = document.getElementById('updateCheckLoader');
  if (loaderEl) {
    createMilkLoader(loaderEl, { size: 'md', label: 'Controllo aggiornamenti', percent: null });
  } else if (st) {
    createMilkLoader(st, { size: 'sm', layout: 'inline', label: 'Controllo aggiornamenti', percent: null });
  }
  try {
    const resp = await fetch('/api/app-update/check');
    const data = await resp.json();
    lastUpdateCheck = data;
    if (loaderEl) {
      const prev = getMilkLoaderForContainer(loaderEl);
      if (prev) prev.destroy();
      loaderEl.innerHTML = '';
    }
    if (data.update_available) {
      showUpdateBanner(data);
      showUpdateModal(data);
    } else if (st) {
      st.textContent = data.message || 'Nessun aggiornamento disponibile.';
    }
  } catch (err) {
    lastUpdateCheck = { ok: false, update_available: false, message: 'Errore: ' + err.message };
    if (loaderEl) {
      const prev = getMilkLoaderForContainer(loaderEl);
      if (prev) prev.destroy();
      loaderEl.innerHTML = '';
    }
    if (st) st.textContent = lastUpdateCheck.message;
  }
};

function runBackgroundUpdateCheck() {
  fetch('/api/app-update/check')
    .then(r => r.json())
    .then(u => {
      lastUpdateCheck = u;
      if (u && u.update_available) {
        showUpdateBanner(u);
      }
    })
    .catch(err => {
      lastUpdateCheck = { ok: false, update_available: false, message: String(err) };
      console.warn('Background update check skipped:', err);
    });
}

startupReadyPromise = (async function initApp() {
  try {
    const resp = await fetch('/api/startup');
    const data = await resp.json();
    currentAppVersion = data.app_version || currentAppVersion;
    isBetaApp = Boolean(data.is_beta);
    currentAppDisplayName = data.app_display_name || (isBetaApp ? 'Mestolo 2011 Beta' : 'Mestolo 2011');
    if (isBetaApp) {
      document.body.classList.add('is-beta');
      document.title = `${currentAppDisplayName} (v${currentAppVersion})`;
      const badgeEl = document.getElementById('betaBadge');
      if (badgeEl) badgeEl.style.display = 'inline-block';
    }
    appSettings = { ...appSettings, ...(data.settings || {}) };
    if (typeof data.offline === 'boolean') isOffline = data.offline;
    if (data.omdb_quota) omdbQuotaStatus = { ...omdbQuotaStatus, ...data.omdb_quota };
    if (data.search_sources) applySearchSourceRegistry(data.search_sources);
    settingsLoadedFromServer = true;
    syncSourceButtonsAndFilters();
    loadFavoritesFromServer();
    if (data.imdb_status) imdbStatus = data.imdb_status;
    updateImdbStaleBanner();
    runBackgroundUpdateCheck();
    setInterval(runBackgroundUpdateCheck, 10 * 60 * 1000);
  } catch (err) {
    console.error('Startup error:', err);
  }
})();
