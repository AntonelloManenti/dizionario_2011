const form = document.getElementById('searchForm');
const input = document.getElementById('q');
const resultsEl = document.getElementById('results');
const heroEl = document.getElementById('hero');
const advToggle = document.getElementById('advToggle');
const advPanel = document.getElementById('advPanel');
const resetBtn = document.getElementById('resetBtn');
const mainAskAiBtn = document.getElementById('mainAskAiBtn');
const aiSettingsBtn = document.getElementById('aiSettingsBtn');
const modal = document.getElementById('modal');
const modalBody = document.getElementById('modalBody');
const modalClose = document.getElementById('modalClose');

let currentItemsMap = {};
let activeKey = null;
let lastQuery = '';
let currentAppVersion = '0.1.0';
let lastUpdateCheck = null;
let activeAiController = null;
let activeAiRequestId = null;
let activeSettingsTab = 'updates';
let activeInstallJob = null;
let ignoreBackdropClickUntil = 0;
let modalBackdropMouseDown = false;
let appSettings = {
  wizard_completed: false,
  providers: [],
  ignored_local_models: [],
  fallback_order: [],
  sql_provider_id: '',
  text_provider_id: '',
  local_engines: { colibri_url: '' },
  context_length: 0,
  tmdb_api_key: '',
  omdb_api_key: '',
  allow_ai_web_search: false,
};
let hardwareInfo = null;
let localEnginesStatus = [];
let runningOllamaModels = [];
let pendingChatConfirm = null;
let chatHistory = [];
let chatFilmContext = null;

function escHtml(s) {
  return String(s ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function formatProviderLabel(name, model) {
  const n = String(name || '').trim();
  const m = String(model || '').trim();
  if (!m) return n;
  if (n && n.toLowerCase().includes(m.toLowerCase())) return n;
  return n ? `${n} (${m})` : m;
}

function renderSafeMarkdown(md) {
  const safe = escHtml(md || '');
  const codeSpans = [];
  const text = safe.replace(/`([^`\n]+)`/g, (_, code) => {
    const idx = codeSpans.length;
    codeSpans.push(`<code class="md-inline">${code}</code>`);
    return `\u0000CODE${idx}\u0000`;
  });

  const formatInline = (line) => line
    .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
    .replace(/(^|[^\*])\*([^\*\n]+?)\*(?!\*)/g, '$1<em>$2</em>')
    .replace(/\u0000CODE(\d+)\u0000/g, (_, i) => codeSpans[Number(i)]);

  const lines = text.split(/\r?\n/);
  const out = [];
  let inList = false;

  for (const rawLine of lines) {
    const bullet = rawLine.match(/^\s*(?:\*|-|•)\s+(.+)$/);
    if (bullet) {
      if (!inList) {
        out.push('<ul class="md-list">');
        inList = true;
      }
      out.push(`<li>${formatInline(bullet[1])}</li>`);
      continue;
    }
    if (inList) {
      out.push('</ul>');
      inList = false;
    }
    const heading = rawLine.match(/^\s*#{1,3}\s+(.+)$/);
    if (heading) {
      out.push(`<div class="md-h">${formatInline(heading[1])}</div>`);
    } else if (rawLine.trim() === '') {
      out.push('<div class="md-gap"></div>');
    } else {
      out.push(`<div>${formatInline(rawLine)}</div>`);
    }
  }
  if (inList) out.push('</ul>');
  return out.join('');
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

let searchSource = 'local';
let tmdbGenresLoaded = false;

async function ensureTmdbGenresLoaded() {
  if (tmdbGenresLoaded) return;
  const sel = document.getElementById('tmdbGenre');
  if (!sel) return;
  try {
    const resp = await fetch('/api/tmdb/genres');
    const data = await resp.json();
    if (data.ok && Array.isArray(data.genres) && data.genres.length > 0) {
      const prev = sel.value;
      sel.innerHTML = '<option value="">Tutti i generi</option>' +
        data.genres.map(g => `<option value="${escHtml(g.id)}">${escHtml(g.name)}</option>`).join('');
      sel.value = prev;
      tmdbGenresLoaded = true;
    }
  } catch { /* fallback static genres already present */ }
}

window.setSearchSource = function(src) {
  searchSource = (src === 'tmdb') ? 'tmdb' : (src === 'omdb' ? 'omdb' : 'local');
  const localBtn = document.getElementById('sourceLocalBtn');
  const tmdbBtn = document.getElementById('sourceTmdbBtn');
  const omdbBtn = document.getElementById('sourceOmdbBtn');
  if (localBtn) localBtn.classList.toggle('active', searchSource === 'local');
  if (tmdbBtn) tmdbBtn.classList.toggle('active', searchSource === 'tmdb');
  if (omdbBtn) omdbBtn.classList.toggle('active', searchSource === 'omdb');

  const localFilters = document.getElementById('advLocalFilters');
  const tmdbFilters = document.getElementById('advTmdbFilters');
  if (localFilters) localFilters.style.display = (searchSource === 'local') ? '' : 'none';
  if (tmdbFilters) tmdbFilters.style.display = (searchSource === 'tmdb') ? '' : 'none';

  if (searchSource === 'tmdb') {
    ensureTmdbGenresLoaded();
    if (!(appSettings.tmdb_api_key || '').trim()) {
      renderMissingApiKeyPrompt('tmdb');
      return;
    }
  } else if (searchSource === 'omdb') {
    if (!(appSettings.omdb_api_key || '').trim()) {
      renderMissingApiKeyPrompt('omdb');
      return;
    }
  }

  if (input.value.trim() || (searchSource === 'tmdb' && hasActiveTmdbFilters())) {
    runSearch(false);
  } else {
    resultsEl.innerHTML = '';
  }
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
    return `<button type="button" class="tag-link" onclick="quickSearch('${mode}', decodeURIComponent('${enc}'))">${highlight(part, q)}</button>`;
  }).join(' ');
}

function closeModal() {
  modal.classList.remove('open');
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
document.addEventListener('keydown', (e) => { if (e.key === 'Escape') closeModal(); });

function hasActiveTmdbFilters() {
  const tmdbIds = ['tmdbYearMin', 'tmdbYearMax', 'tmdbGenre', 'tmdbCountry', 'tmdbVoteMin', 'tmdbPerson', 'tmdbDurMin', 'tmdbDurMax'];
  return tmdbIds.some(id => {
    const el = document.getElementById(id);
    return el && String(el.value || '').trim() !== '';
  });
}

function resetFiltersOnly() {
  ['starsMin', 'starsMax', 'yearMin', 'yearMax', 'durMin', 'durMax', 'colore', 'paese',
   'tmdbYearMin', 'tmdbYearMax', 'tmdbGenre', 'tmdbCountry', 'tmdbVoteMin', 'tmdbPerson', 'tmdbDurMin', 'tmdbDurMax']
    .forEach(id => {
      const el = document.getElementById(id);
      if (el) el.value = '';
    });
}

window.quickSearch = function(mode, value) {
  closeModal();
  resetFiltersOnly();
  const cbs = document.querySelectorAll('input[name="fields"]');
  if (mode === 'person') {
    input.value = value;
    cbs.forEach(cb => cb.checked = (cb.value === 'regista' || cb.value === 'cast'));
  } else if (mode === 'year') {
    input.value = '';
    document.getElementById('yearMin').value = value;
    document.getElementById('yearMax').value = value;
    cbs.forEach(cb => cb.checked = true);
  } else if (mode === 'country') {
    input.value = '';
    document.getElementById('paese').value = value;
    cbs.forEach(cb => cb.checked = true);
  } else if (mode === 'color') {
    input.value = '';
    document.getElementById('colore').value = String(value).toLowerCase().startsWith('b') ? 'b/n' : 'col';
    cbs.forEach(cb => cb.checked = true);
  }
  updateAdvToggleVisibility();
  runSearch(false);
};

function updateAdvToggleVisibility() {
  const hasText = input.value.trim().length > 0;
  advToggle.style.display = hasText ? '' : 'none';
  if (!hasText && advPanel.classList.contains('open')) {
    advPanel.classList.remove('open');
    advToggle.textContent = 'Filtri avanzati ▾';
  }
}

advToggle.addEventListener('click', () => {
  const open = advPanel.classList.toggle('open');
  advToggle.textContent = open ? 'Filtri avanzati ▴' : 'Filtri avanzati ▾';
});

input.addEventListener('input', () => {
  if (!input.value.trim()) lastQuery = '';
  updateAdvToggleVisibility();
});

const applyFiltersBtn = document.getElementById('applyFiltersBtn');
const advFilterHint = document.getElementById('advFilterHint');

function setFiltersDirty(dirty) {
  if (applyFiltersBtn) applyFiltersBtn.disabled = !dirty;
  if (advFilterHint) {
    advFilterHint.classList.toggle('dirty', !!dirty);
    advFilterHint.textContent = dirty
      ? 'Ci sono modifiche ai filtri non ancora applicate: premi «Applica filtri»'
      : 'Modifica i filtri e premi «Applica filtri» per aggiornare i risultati';
  }
}

if (advPanel) {
  advPanel.querySelectorAll('input, select').forEach(el => {
    const evt = (el.tagName === 'SELECT' || el.type === 'checkbox') ? 'change' : 'input';
    el.addEventListener(evt, () => setFiltersDirty(true));
  });
}

if (applyFiltersBtn) {
  applyFiltersBtn.addEventListener('click', () => runSearch(false));
}

resetBtn.addEventListener('click', () => {
  input.value = '';
  lastQuery = '';
  resetFiltersOnly();
  document.querySelectorAll('input[name="fields"]').forEach(cb => cb.checked = true);
  resultsEl.innerHTML = '';
  heroEl.classList.remove('compact');
  updateAdvToggleVisibility();
  setFiltersDirty(false);
});

setFiltersDirty(false);
updateAdvToggleVisibility();

let lastSearchEndpoint = '/api/search?';
let lastSearchParamsStr = '';
let lastSearchGroups = [];
let lastSearchSource = 'local';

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

    cardsHtml += `<article class="card" style="border-left-color:${g.color}" onclick="openCardFromList('${key}')">`;
    cardsHtml += `<div class="card-top"><h2 class="film-title">${escHtml(f.titolo_it || '(Senza titolo)')}</h2><div class="stars">${formatFilmRating(f)}</div></div>`;
    if (metaParts.length) cardsHtml += `<div class="meta">${metaParts.join(' &middot; ')}</div>`;
    if (f.regista) cardsHtml += `<div class="meta"><strong>Regia:</strong> ${escHtml(f.regista)}</div>`;
    cardsHtml += `</article>`;
  }
  return cardsHtml;
}

function buildSectionInnerHtml(g, itemCounterObj) {
  const isTruncated = Boolean(g.truncated);
  let inner = '';
  if (isTruncated) {
    const limitText = (g.total_count && g.total_count > g.items.length)
      ? `Trovati ${g.total_count} risultati totali: visualizzabili i primi ${g.items.length}.`
      : `Trovati più risultati: visualizzabili i primi ${g.items.length}.`;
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
  btnEl.textContent = 'Caricamento...';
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
      btnEl.disabled = false;
      btnEl.textContent = 'Mostra tutti';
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
    }
  } catch (err) {
    btnEl.disabled = false;
    btnEl.textContent = 'Mostra tutti';
  }
};

async function performExportRequest(payload, statusElId) {
  const st = statusElId ? document.getElementById(statusElId) : null;
  if (st) st.textContent = 'Generazione file...';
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
  let groupsToExport = lastSearchGroups;
  const hasTruncated = lastSearchGroups.some(g => Boolean(g.truncated));
  if (hasTruncated) {
    const st = document.getElementById('exportListStatus');
    if (st) st.textContent = 'Caricamento risultati completi...';
    try {
      const p = new URLSearchParams(lastSearchParamsStr);
      p.set('show_all', '1');
      const resp = await fetch(lastSearchEndpoint + p.toString());
      const data = await resp.json();
      if (resp.ok && data.groups && data.groups.length > 0) {
        groupsToExport = data.groups;
      }
    } catch { /* fallback to current groups */ }
  }
  await performExportRequest(
    { format: fmt, mode: 'list', query: lastQuery, groups: groupsToExport },
    'exportListStatus',
  );
};

window.exportSingleFilm = async function(itemKey, fmt) {
  const film = currentItemsMap[itemKey];
  if (!film) return;
  await performExportRequest(
    { format: fmt, mode: 'single', film },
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

async function runSearch(keepScroll = false) {
  const q = input.value.trim();
  lastQuery = q;
  setFiltersDirty(false);

  if (searchSource === 'tmdb' && !(appSettings.tmdb_api_key || '').trim()) {
    renderMissingApiKeyPrompt('tmdb');
    return;
  }
  if (searchSource === 'omdb' && !(appSettings.omdb_api_key || '').trim()) {
    renderMissingApiKeyPrompt('omdb');
    return;
  }

  if (searchSource === 'tmdb' && !q && !hasActiveTmdbFilters()) {
    resultsEl.innerHTML = '<div class="empty-msg">Inserisci un titolo, un regista o un attore, oppure usa i Filtri avanzati per cercare su TMDB.</div>';
    return;
  }
  if (searchSource === 'omdb' && !q) {
    resultsEl.innerHTML = '<div class="empty-msg">Inserisci il titolo di un film per cercare su OMDb.</div>';
    return;
  }

  const params = new URLSearchParams();
  if (q) params.set('q', q);

  const checkedFields = Array.from(document.querySelectorAll('input[name="fields"]:checked')).map(cb => cb.value);

  if (searchSource === 'local') {
    const ids = [
      ['stars_min', 'starsMin'], ['stars_max', 'starsMax'],
      ['year_min', 'yearMin'], ['year_max', 'yearMax'],
      ['dur_min', 'durMin'], ['dur_max', 'durMax'],
      ['colore', 'colore'], ['paese', 'paese'],
    ];
    for (const [paramName, elId] of ids) {
      const v = document.getElementById(elId).value.trim();
      if (v) params.set(paramName, v);
    }

    if (checkedFields.length > 0) params.set('fields', checkedFields.join(','));
  } else if (searchSource === 'tmdb') {
    const tmdbIds = [
      ['year_min', 'tmdbYearMin'], ['year_max', 'tmdbYearMax'],
      ['genre', 'tmdbGenre'], ['country', 'tmdbCountry'],
      ['vote_min', 'tmdbVoteMin'], ['person', 'tmdbPerson'],
      ['dur_min', 'tmdbDurMin'], ['dur_max', 'tmdbDurMax'],
    ];
    for (const [paramName, elId] of tmdbIds) {
      const el = document.getElementById(elId);
      const v = el ? el.value.trim() : '';
      if (v) params.set(paramName, v);
    }
    if (checkedFields.length > 0) params.set('fields', checkedFields.join(','));
  } else {
    if (checkedFields.length > 0) params.set('fields', checkedFields.join(','));
  }

  heroEl.classList.add('compact');
  currentItemsMap = {};

  if (searchSource === 'tmdb') {
    resultsEl.innerHTML = '<div class="empty-msg">Ricerca su TMDB in corso...</div>';
  } else if (searchSource === 'omdb') {
    resultsEl.innerHTML = '<div class="empty-msg">Ricerca su OMDb in corso...</div>';
  }

  const queryHeaderHtml = q
    ? `<div class="results-query-header">Stai cercando: "${escHtml(q)}"</div>`
    : `<div class="results-query-header">Stai cercando: (solo filtri avanzati)</div>`;

  try {
    const endpoint = searchSource === 'tmdb'
      ? '/api/tmdb/search?'
      : (searchSource === 'omdb' ? '/api/omdb/search?' : '/api/search?');
    const resp = await fetch(endpoint + params.toString());
    const data = await resp.json();
    if (!resp.ok || data.error) {
      if (data.missing_key && (searchSource === 'tmdb' || searchSource === 'omdb')) {
        renderMissingApiKeyPrompt(searchSource, data.error);
        return;
      }
      resultsEl.innerHTML = `${queryHeaderHtml}<div class="error-msg">${escHtml(data.error || 'Errore ricerca')}</div>`;
      return;
    }
    if (!data.groups || data.groups.length === 0) {
      lastSearchGroups = [];
      resultsEl.innerHTML = `${queryHeaderHtml}<div class="empty-msg">Nessun risultato trovato.</div>`;
      return;
    }

    lastSearchEndpoint = endpoint;
    lastSearchParamsStr = params.toString();
    lastSearchSource = searchSource;
    lastSearchGroups = data.groups;

    const exportBarHtml = `
      <div class="export-bar">
        <span class="export-bar-label">Esporta elenco:</span>
        <button type="button" class="btn-std export-btn" onclick="exportResults('xlsx')">Excel (.xlsx)</button>
        <button type="button" class="btn-std export-btn" onclick="exportResults('pdf')">PDF (.pdf)</button>
        <button type="button" class="btn-std export-btn" onclick="exportResults('docx')">Word (.docx)</button>
        <span id="exportListStatus" class="export-status"></span>
      </div>
    `;

    let html = queryHeaderHtml + exportBarHtml;
    const counterObj = { count: 0 };
    for (const g of data.groups) {
      const isTruncated = Boolean(g.truncated);
      const countBadge = isTruncated ? `${g.items.length}+` : String(g.items.length);
      html += `<div class="section" data-field="${escHtml(g.field)}">`;
      html += `<button type="button" class="section-header" aria-expanded="false" onclick="toggleResultSection(this)">`
        + `<span class="section-chevron">▸</span>`
        + `<span class="section-title">${escHtml(g.label)}</span>`
        + `<span class="badge" style="background:${g.color}">${countBadge}</span>`
        + `<span class="section-toggle-hint">Mostra</span>`
        + `</button>`;
      html += `<div class="section-body">`;
      html += buildSectionInnerHtml(g, counterObj);
      html += `</div>`;
      html += `</div>`;
    }
    resultsEl.innerHTML = html;
    if (!keepScroll) window.scrollTo({ top: 0, behavior: 'smooth' });
  } catch (err) {
    resultsEl.innerHTML = `${queryHeaderHtml}<div class="error-msg">Errore locale: ${escHtml(err.message)}</div>`;
  }
}

form.addEventListener('submit', (e) => {
  e.preventDefault();
  runSearch(false);
});

// ======================== SCHEDA FILM & WIKIPEDIA ========================
function renderModalView(itemKey) {
  const f = currentItemsMap[itemKey];
  if (!f) return;
  activeKey = itemKey;
  const q = input.value.trim() ? lastQuery : '';
  const isTmdb = f.source === 'tmdb';
  const isOmdb = f.source === 'omdb';

  if (isTmdb || isOmdb) {
    const metaChips = [];
    if (f.titolo_orig) metaChips.push(`<span>${highlight(f.titolo_orig, q)}</span>`);
    if (f.paese) metaChips.push(`<span>${highlight(f.paese, q)}</span>`);
    if (f.anno) metaChips.push(`<span>${highlight(String(f.anno), q)}</span>`);
    if (f.durata_min) metaChips.push(`<span>${escHtml(f.durata_min + "'")}</span>`);

    const ratingText = isTmdb ? formatFilmRating(f, true) : (f.tmdb_vote ? `★ ${Number(f.tmdb_vote).toFixed(1)}/10 (IMDb)` : '');
    const sourceBadge = isTmdb ? 'Fonte: TMDB (Live)' : 'Fonte: OMDb (Live)';
    const extUrl = isTmdb ? (f.tmdb_url || 'https://www.themoviedb.org/') : (f.omdb_url || 'https://www.omdbapi.com/');
    const extLabel = isTmdb ? 'Apri su TMDB' : 'Apri su IMDb';
    let html = `
      <div class="modal-top-actions">
        <button type="button" class="btn-ai" onclick="openAiChat('${itemKey}')">Chiedi a AI</button>
      </div>
      <div class="status-badges"><span class="status-pill">${sourceBadge}</span></div>
      <h2 class="modal-title">${highlight(f.titolo_it || '(Senza titolo)', q)}</h2>
    `;
    if (ratingText) html += `<div class="modal-stars">${escHtml(ratingText)}</div>`;
    if (metaChips.length) html += `<div class="modal-meta">${metaChips.join(' &middot; ')}</div>`;
    if (f.regista) html += `<div class="modal-meta"><strong>Regia:</strong> ${highlight(f.regista, q)}</div>`;
    if (f.cast) html += `<div class="modal-meta"><strong>Cast:</strong> ${highlight(f.cast, q)}</div>`;
    if (f.recensione) html += `<div class="modal-review"><strong>Sinossi:</strong> ${highlight(f.recensione, q)}</div>`;

    html += `
      <div class="modal-footer">
        <a class="btn-std" style="text-decoration:none;" href="${escHtml(extUrl)}" target="_blank" rel="noopener">${extLabel}</a>
        <button type="button" class="btn-std export-btn" onclick="exportSingleFilm('${itemKey}', 'xlsx')">Excel (.xlsx)</button>
        <button type="button" class="btn-std export-btn" onclick="exportSingleFilm('${itemKey}', 'pdf')">PDF (.pdf)</button>
        <button type="button" class="btn-std export-btn" onclick="exportSingleFilm('${itemKey}', 'docx')">Word (.docx)</button>
        <span id="exportSingleStatus" style="font-size:0.82rem;color:#475569;margin-left:auto;"></span>
      </div>
    `;
    modalBody.innerHTML = html;
    modal.classList.add('open');
    modal.scrollTop = 0;
    return;
  }

  const metaChips = [];
  if (f.titolo_orig) metaChips.push(`<span>${highlight(f.titolo_orig, q)}</span>`);
  if (f.paese) metaChips.push(`<button type="button" class="tag-link" onclick="quickSearch('country', decodeURIComponent('${encodeURIComponent(f.paese)}'))">${highlight(f.paese, q)}</button>`);
  if (f.anno) metaChips.push(`<button type="button" class="tag-link" onclick="quickSearch('year', '${escHtml(f.anno)}')">${highlight(String(f.anno), q)}</button>`);
  if (f.colore) metaChips.push(`<button type="button" class="tag-link" onclick="quickSearch('color', '${escHtml(f.colore)}')">${escHtml(f.colore)}</button>`);
  if (f.durata_min) metaChips.push(`<span>${escHtml(f.durata_min + "'")}</span>`);

  let badgesHtml = '';
  if (f.editato || f.verificato) {
    badgesHtml += '<div class="status-badges">';
    if (f.editato) badgesHtml += '<span class="status-pill edited">Modificata manualmente</span>';
    if (f.verificato) badgesHtml += `<span class="status-pill verified">Info verificate con ${escHtml(f.verificato_fonte || 'Wikipedia')}</span>`;
    badgesHtml += '</div>';
  }

  let html = `
    <div class="modal-top-actions">
      <button type="button" class="btn-ai" onclick="openAiChat('${itemKey}')">Chiedi a AI</button>
    </div>
    <h2 class="modal-title">${highlight(f.titolo_it || '(Senza titolo)', q)}</h2>
  `;
  if (f.stelle !== null && f.stelle !== undefined && f.stelle !== '') {
    html += `<div class="modal-stars">${formatStars(f.stelle)}</div>`;
  }
  html += badgesHtml;
  if (metaChips.length) html += `<div class="modal-meta">${metaChips.join(' &middot; ')}</div>`;
  if (f.regista) html += `<div class="modal-meta"><strong>Regia:</strong> ${buildClickableChips(f.regista, 'person', q)}</div>`;
  if (f.cast) html += `<div class="modal-meta"><strong>Cast:</strong> ${buildClickableChips(f.cast, 'person', q)}</div>`;
  if (f.recensione) html += `<div class="modal-review">${highlight(f.recensione, q)}</div>`;

  html += `
    <div id="wikiPanel"></div>
    <div class="modal-footer">
      <button type="button" class="btn-std" onclick="verifyWikipedia('${itemKey}')">Verifica su Wikipedia</button>
      <button type="button" class="btn-std" onclick="renderModalEdit('${itemKey}')">Edit</button>
      <button type="button" class="btn-std export-btn" onclick="exportSingleFilm('${itemKey}', 'xlsx')">Excel (.xlsx)</button>
      <button type="button" class="btn-std export-btn" onclick="exportSingleFilm('${itemKey}', 'pdf')">PDF (.pdf)</button>
      <button type="button" class="btn-std export-btn" onclick="exportSingleFilm('${itemKey}', 'docx')">Word (.docx)</button>
      <span id="exportSingleStatus" style="font-size:0.82rem;color:#475569;margin-left:auto;"></span>
    </div>
  `;
  modalBody.innerHTML = html;
  modal.classList.add('open');
  modal.scrollTop = 0;
}
window.openCardFromList = function(itemKey) {
  const sel = window.getSelection ? window.getSelection().toString().trim() : '';
  if (sel.length > 0) return;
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
  const panel = document.getElementById('wikiPanel');
  panel.innerHTML = `<div class="sub-panel">Controllo su Wikipedia/Wikidata in corso (senza AI)...</div>`;

  try {
    const resp = await fetch('/api/verify-wiki', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ id: f.id }),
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
      if (res.film) currentItemsMap[itemKey] = res.film;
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
  const d = res.diffs[diffIdx];
  const payload = { ...f, [d.field]: d.online_value };
  const r = await fetch('/api/update', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  const data = await r.json();
  if (data.ok && data.film) {
    currentItemsMap[itemKey] = data.film;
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
        body: JSON.stringify({ id: f.id, fonte: res.source }),
      });
      const vdata = await vr.json();
      if (vdata.film) currentItemsMap[itemKey] = vdata.film;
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
  const payload = { ...f };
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
      body: JSON.stringify({ id: f.id, fonte: res.source }),
    });
    const vdata = await vr.json();
    currentItemsMap[itemKey] = vdata.film || data.film;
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
window.renderModalEdit = function(itemKey) {
  const f = currentItemsMap[itemKey];
  if (!f) return;
  const starOpts = ['', '0.5', '1.0', '1.5', '2.0', '2.5', '3.0', '3.5', '4.0']
    .map(v => {
      const sel = (v === '' && (f.stelle === null || f.stelle === undefined)) || (v !== '' && Number(f.stelle) === Number(v)) ? 'selected' : '';
      return `<option value="${v}" ${sel}>${v === '' ? 'Nessuno' : v + ' ★'}</option>`;
    }).join('');

  modalBody.innerHTML = `
    <div class="modal-top-actions">
      <button type="button" class="btn-ai" onclick="startEditAiVerify('${itemKey}')">Chiedi a AI (Verifica online)</button>
    </div>
    <h2 class="modal-title">Modifica scheda</h2>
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
      <button type="button" class="btn-cancel" onclick="renderModalView('${itemKey}')">Annulla</button>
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
    currentItemsMap[itemKey] = data.film || { ...f, ...payload, editato: 1 };
    renderModalView(itemKey);
    runSearch(true);
  } catch (err) {
    statusEl.className = 'save-status err';
    statusEl.textContent = 'Errore di rete: ' + err.message;
  }
};

function getEnabledProviders() {
  return (appSettings.providers || []).filter(p => p.enabled !== false);
}

window.startEditAiVerify = function(itemKey) {
  const panel = document.getElementById('editAiPanel');
  const providers = getEnabledProviders();
  if (providers.length === 0) {
    panel.innerHTML = `<div class="sub-panel">Nessun provider AI abilitato. Configuralo in <strong>Impostazioni</strong>.</div>`;
    return;
  }
  const opts = providers.map(p => `<option value="${escHtml(p.id)}">${escHtml(formatProviderLabel(p.name, p.model))}</option>`).join('');
  panel.innerHTML = `
    <div class="sub-panel">
      <h3>Verifica assistita online con AI</h3>
      <p style="font-size:0.86rem;color:#475569;margin:0 0 10px;">
        Le <strong>stelle</strong> sono sempre bloccate e non verranno mai modificate.
      </p>
      <div class="edit-field" style="margin-bottom:8px;">
        <label for="verifyProviderSel">Scegli provider AI</label>
        <select id="verifyProviderSel">${opts}</select>
      </div>
      <label style="font-size:0.88rem;display:flex;gap:6px;align-items:center;margin-bottom:10px;">
        <input type="checkbox" id="verifyOcrCheck" /> Controlla anche eventuali refusi OCR nella recensione
      </label>
      <button type="button" class="btn-ai" onclick="runEditAiVerify('${itemKey}')">Avvia verifica fonti + AI</button>
      <div id="verifyLiveBox" style="margin-top:10px;"></div>
    </div>
  `;
};

window.stopActiveAiRequest = async function(mode) {
  if (activeAiController) {
    activeAiController.abort();
    activeAiController = null;
  }
  const reqId = activeAiRequestId;
  activeAiRequestId = null;
  if (reqId) {
    fetch('/api/ai/cancel', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ request_id: reqId }),
    }).catch(() => {});
  }
  if (mode === 'verify') {
    const stopBtn = document.getElementById('verifyStopBtn');
    if (stopBtn) stopBtn.remove();
    const st = document.getElementById('verifyAiStatusRow');
    if (st) st.innerHTML = `<span>Analisi AI:</span><strong>Richiesta interrotta dall'utente.</strong>`;
  }
};

window.runEditAiVerify = async function(itemKey) {
  const f = currentItemsMap[itemKey];
  if (!f) return;
  const providerId = document.getElementById('verifyProviderSel').value;
  const checkOcr = document.getElementById('verifyOcrCheck').checked;
  const liveBox = document.getElementById('verifyLiveBox');

  if (activeAiController) activeAiController.abort();
  activeAiController = new AbortController();
  activeAiRequestId = 'verify-' + Date.now();
  const signal = activeAiController.signal;

  liveBox.innerHTML = `
    <div class="live-log-item"><span>Stato rete:</span><strong>Interrogazione fonti online in corso...</strong></div>
    <div class="live-log-item"><span>Wikipedia IT / Wikidata:</span><span>in corso...</span></div>
  `;

  try {
    const srcResp = await fetch('/api/ai/verify-sources', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ film: f }),
      signal,
    });
    const srcData = await srcResp.json();
    const netLabel = srcData.online ? 'Online' : 'Offline / Nessuna risposta';
    let logsHtml = `<div class="live-log-item"><span>Stato rete:</span><strong>${netLabel}</strong></div>`;
    for (const s of (srcData.sources || [])) {
      const link = s.url ? ` (<a href="${escHtml(s.url)}" target="_blank" rel="noopener">link</a>)` : '';
      logsHtml += `<div class="live-log-item"><span>${escHtml(s.source)}${link}</span><strong>${escHtml(s.status)}</strong></div>`;
    }
    const aiRowHtml = `<div id="verifyAiStatusRow" class="live-log-item" style="align-items:center;"><span>Analisi AI in corso...</span><button type="button" id="verifyStopBtn" class="btn-stop" onclick="stopActiveAiRequest('verify')">Interrompi</button></div>`;
    liveBox.innerHTML = logsHtml + aiRowHtml;

    const aiResp = await fetch('/api/ai/verify-propose', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        provider_id: providerId,
        film: f,
        collected: srcData.collected || {},
        check_ocr_typos: checkOcr,
        request_id: activeAiRequestId,
      }),
      signal,
    });
    const aiData = await aiResp.json();
    activeAiController = null;
    activeAiRequestId = null;

    if (aiData.cancelled) {
      liveBox.innerHTML = logsHtml + `<div class="live-log-item"><span>Analisi AI:</span><strong>Richiesta interrotta dall'utente.</strong></div>`;
      return;
    }
    if (!aiData.ok) {
      liveBox.innerHTML = logsHtml + `<div class="error-msg" style="color:#b91c1c;background:#fee2e2;">${escHtml(aiData.error)}</div>`;
      return;
    }

    const fbNote = aiData.used_fallback
      ? `<p style="font-size:0.84rem;color:var(--accent-primary);">Fallback attivato: ha risposto <strong>${escHtml(aiData.used_provider_name)}</strong> (${escHtml(aiData.used_model)})</p>`
      : `<p style="font-size:0.84rem;color:#475569;">Modello: <strong>${escHtml(aiData.used_provider_name)}</strong></p>`;

    const props = aiData.proposals || {};
    const keys = Object.keys(props);
    if (keys.length === 0) {
      liveBox.innerHTML = logsHtml + `<div class="live-log-item"><span>Analisi AI:</span><strong>completata</strong></div>` + fbNote + `<p>Nessuna correzione proposta rispetto ai dati attuali.</p>`;
      return;
    }

    window._aiProposals = props;
    const diffHtml = keys.map(k => `
      <div class="diff-row" style="grid-template-columns:110px 1fr 1fr;">
        <strong>${escHtml(k)}</strong>
        <div><small>Attuale:</small> ${escHtml(f[k] ?? '(vuoto)')}</div>
        <div class="edit-field"><input type="text" data-ai-field="${escHtml(k)}" value="${escHtml(props[k])}" /></div>
      </div>
    `).join('');

    liveBox.innerHTML = logsHtml + `<div class="live-log-item"><span>Analisi AI:</span><strong>completata</strong></div>` + fbNote + `
      <div style="margin-top:10px;">
        <strong>Proposte revisionabili (stelle escluse):</strong>
        ${diffHtml}
        <div class="modal-footer" style="margin-top:10px;padding-top:10px;">
          <button type="button" class="btn-cancel" onclick="document.getElementById('editAiPanel').innerHTML=''">Rifiuta tutto</button>
          <button type="button" class="btn-save" onclick="applyAiProposalsToForm()">Accetta e applica al form</button>
        </div>
      </div>
    `;
  } catch (err) {
    activeAiController = null;
    activeAiRequestId = null;
    if (err && err.name === 'AbortError') {
      const stopBtn = document.getElementById('verifyStopBtn');
      if (stopBtn) stopBtn.remove();
      const st = document.getElementById('verifyAiStatusRow');
      if (st) st.innerHTML = `<span>Analisi AI:</span><strong>Richiesta interrotta dall'utente.</strong>`;
      return;
    }
    liveBox.innerHTML = `<div class="error-msg">Errore: ${escHtml(err.message)}</div>`;
  }
};

window.applyAiProposalsToForm = function() {
  const inputs = document.querySelectorAll('[data-ai-field]');
  inputs.forEach(el => {
    const field = el.getAttribute('data-ai-field');
    if (field === 'stelle') return; // Tassativo: mai toccare le stelle
    const target = document.getElementById('ed_' + field);
    if (target) target.value = el.value;
  });
  document.getElementById('editAiPanel').innerHTML = '<div class="sub-panel">Proposte applicate al form (stelle intatte). Premi <strong>Salva</strong> per confermare su DB.</div>';
};

// ======================== AI CHAT (LAZY-START + 2 RUOLI + CONFERMA) ========================
function isProviderEnabledForRole(p, roleKey) {
  if (!p) return false;
  if (roleKey === 'sql' && p.enabled_sql !== undefined) return Boolean(p.enabled_sql);
  if (roleKey === 'text' && p.enabled_text !== undefined) return Boolean(p.enabled_text);
  return p.enabled !== false;
}

function getProvidersForRole(role) {
  const all = appSettings.providers || [];
  const matching = all.filter(p => {
    if (!isProviderEnabledForRole(p, role)) return false;
    const r = (p.role || 'both').toLowerCase();
    return r === role || r === 'both';
  });
  return matching.length > 0 ? matching : getEnabledProviders();
}

window.unloadRunningOllamaModels = async function(modelName = '') {
  const st = document.getElementById('ramUnloadStatus');
  if (st) st.textContent = 'Scaricamento modelli dalla RAM in corso...';
  try {
    const resp = await fetch('/api/ai/local-model/unload', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ model: modelName }),
    });
    const res = await resp.json();
    if (Array.isArray(res.running_ollama_models)) runningOllamaModels = res.running_ollama_models;
    if (res.hardware) hardwareInfo = res.hardware;
    window.openAiSettings('ai');
    const st2 = document.getElementById('ramUnloadStatus');
    if (st2) {
      st2.innerHTML = res.ok
        ? '<span style="color:#15803d;font-weight:600;">Modelli scaricati dalla RAM!</span>'
        : `<span style="color:#b91c1c;">${escHtml((res.errors || []).join(', ') || 'Errore')}</span>`;
    }
  } catch (err) {
    if (st) st.innerHTML = `<span style="color:#b91c1c;">Errore: ${escHtml(err.message)}</span>`;
  }
};

function renderHardwareSummaryHtml(hwData) {
  if (!hwData || !hwData.hardware) return '';
  const hw = hwData.hardware;
  const gate = hwData.gate || { passed: true };
  const rec = hwData.recommendation || {};
  const cons = rec.constraints || {};
  const ramStr = hw.total_ram_gb ? `${hw.total_ram_gb} GB (disp. ${hw.available_ram_gb || 0} GB)` : 'n/d';
  const gateBadge = gate.passed
    ? `<span class="role-badge role-ok">Hardware idoneo · ${escHtml(rec.profile_label || '')}</span>`
    : `<span class="role-badge role-err">Hardware insufficiente</span>`;
  const gateMsg = !gate.passed
    ? `<div class="error-msg" style="margin-top:8px;color:#b91c1c;background:#fee2e2;">${escHtml(gate.reason)}</div>`
    : (gate.warning ? `<p style="font-size:0.82rem;color:#b45309;margin:6px 0 0;">${escHtml(gate.warning)}</p>` : '');
  const consNote = gate.passed && cons.compact_schema
    ? `<p style="font-size:0.8rem;color:#475569;margin:4px 0 0;">Vincoli automatici CPU/8 GB: max ${cons.max_model_size_gb} GB/modello · Context ${cons.context_length} token · Schema compatto (2 tabelle).</p>`
    : (gate.passed ? `<p style="font-size:0.8rem;color:#475569;margin:4px 0 0;">Context consigliato: ${cons.context_length || 4096} token.</p>` : '');

  const ollamaReachable = (localEnginesStatus || []).some(e => e.id === 'ollama' && e.reachable);
  const runningHtml = runningOllamaModels.length > 0
    ? runningOllamaModels.map(m => `<span class="role-badge role-warn">${escHtml(m.name)}${m.size_gb ? ` (~${m.size_gb} GB)` : ''}</span>`).join(' ')
    : '<span style="font-size:0.8rem;color:#64748b;">Nessuno</span>';
  const ramBarHtml = (ollamaReachable || runningOllamaModels.length > 0) ? `
    <div style="margin-top:8px;padding-top:8px;border-top:1px solid var(--border-light);display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
      <div style="font-size:0.82rem;color:#334155;display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
        <strong>Modelli caricati in RAM (Ollama):</strong> ${runningHtml}
      </div>
      <button type="button" class="btn-std" onclick="unloadRunningOllamaModels()">Ferma modelli in RAM</button>
    </div>
    <div id="ramUnloadStatus" style="margin-top:4px;font-size:0.8rem;"></div>
  ` : '';

  return `
    <div class="sub-panel">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
        <h3 style="margin:0;">Analisi Hardware</h3>
        ${gateBadge}
      </div>
      <p style="font-size:0.84rem;color:#334155;margin:6px 0 0;">
        <strong>OS:</strong> ${escHtml(hw.os)} (${escHtml(hw.arch)}) &middot;
        <strong>RAM:</strong> ${escHtml(ramStr)} &middot;
        <strong>CPU/GPU:</strong> ${escHtml(hw.cpu_cores)} core · ${escHtml(hw.gpu_name)}
      </p>
      ${consNote}
      ${gateMsg}
      ${ramBarHtml}
    </div>
  `;
}

window.openAiChat = function(itemKey = null) {
  chatFilmContext = itemKey ? currentItemsMap[itemKey] : null;
  chatHistory = [];
  pendingChatConfirm = null;
  const sqlProviders = getProvidersForRole('sql');
  const textProviders = getProvidersForRole('text');

  let selectorHtml = '';
  if (sqlProviders.length === 0 && textProviders.length === 0) {
    selectorHtml = `<div class="sub-panel">Nessun provider AI abilitato. Configuralo prima in <strong>Impostazioni</strong>.</div>`;
  } else {
    const activeSqlId = appSettings.sql_provider_id || (sqlProviders[0] && sqlProviders[0].id) || '';
    const activeTextId = appSettings.text_provider_id || (textProviders[0] && textProviders[0].id) || '';
    const sqlOpts = sqlProviders.map(p => `<option value="${escHtml(p.id)}" ${p.id === activeSqlId ? 'selected' : ''}>${escHtml(formatProviderLabel(p.name, p.model))}</option>`).join('');
    const textOpts = textProviders.map(p => `<option value="${escHtml(p.id)}" ${p.id === activeTextId ? 'selected' : ''}>${escHtml(formatProviderLabel(p.name, p.model))}</option>`).join('');
    selectorHtml = `
      <div class="edit-grid" style="margin-bottom:10px;">
        <div class="edit-field">
          <label for="chatSqlProviderSel">Modello SQL (riformulazione + query)</label>
          <select id="chatSqlProviderSel">${sqlOpts}</select>
        </div>
        <div class="edit-field">
          <label for="chatTextProviderSel">Modello Analisi del testo (risposta)</label>
          <select id="chatTextProviderSel">${textOpts}</select>
        </div>
      </div>
    `;
  }

  const ctxLabel = chatFilmContext
    ? `<p style="font-size:0.88rem;color:#475569;margin:0 0 8px;">Contesto scheda: <strong>${escHtml(chatFilmContext.titolo_it)}</strong> (${escHtml(chatFilmContext.anno || '')})</p>`
    : `<p style="font-size:0.88rem;color:#475569;margin:0 0 8px;">Accesso in sola lettura a <code>mereghetti_full.db</code> (riformulazione + conferma prima della query).</p>`;

  modalBody.innerHTML = `
    <h2 class="modal-title">Chiedi a AI</h2>
    ${ctxLabel}
    ${selectorHtml}
    <div id="chatMessages" class="chat-box" style="display:none;"></div>
    <div id="chatStatusBar" class="chat-status-bar" style="display:none;"></div>
    <div class="edit-field" style="display:flex;flex-direction:row;gap:8px;">
      <input id="chatInput" type="text" placeholder="Fai una domanda sui film o chiedi un confronto..." onkeydown="if(event.key==='Enter')sendAiChat()" />
      <button type="button" class="btn-ai" onclick="sendAiChat()">Invia</button>
    </div>
  `;
  modal.classList.add('open');
};

mainAskAiBtn.addEventListener('click', () => window.openAiChat(null));

window.sendAiChat = async function() {
  const inp = document.getElementById('chatInput');
  const box = document.getElementById('chatMessages');
  const statusBar = document.getElementById('chatStatusBar');
  const sqlSel = document.getElementById('chatSqlProviderSel');
  const textSel = document.getElementById('chatTextProviderSel');
  const text = inp.value.trim();
  if (!text || !sqlSel || !textSel) return;

  if (activeAiController) activeAiController.abort();
  activeAiController = new AbortController();
  activeAiRequestId = 'ref-' + Date.now();
  const signal = activeAiController.signal;

  inp.value = '';
  box.style.display = 'flex';
  chatHistory.push({ role: 'user', content: text });
  box.innerHTML += `<div class="chat-msg user">${escHtml(text)}</div>`;
  box.scrollTop = box.scrollHeight;

  if (statusBar) {
    statusBar.style.display = 'flex';
    statusBar.innerHTML = `<span id="chatStatusText">Interpretazione e riformulazione con Modello SQL...</span><button type="button" class="btn-stop" onclick="stopActiveAiRequest('chat')">Interrompi</button>`;
  }

  try {
    const resp = await fetch('/api/ai/chat-reformulate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        sql_provider_id: sqlSel.value,
        question: text,
        film_id: (chatFilmContext && chatFilmContext.source !== 'tmdb') ? chatFilmContext.id : null,
        request_id: activeAiRequestId,
      }),
      signal,
    });
    const data = await resp.json();
    activeAiController = null;
    activeAiRequestId = null;
    if (statusBar) {
      statusBar.style.display = 'none';
      statusBar.innerHTML = '';
    }

    if (data.cancelled) {
      chatHistory.pop();
      box.innerHTML += `<div class="chat-msg ai"><em>Richiesta interrotta dall'utente.</em></div>`;
      box.scrollTop = box.scrollHeight;
      return;
    }

    const reformulated = (data.ok && data.reformulation) ? data.reformulation : text;
    pendingChatConfirm = {
      originalQuestion: text,
      reformulatedQuestion: reformulated,
      sqlProviderId: sqlSel.value,
      textProviderId: textSel.value,
    };

    const existingCard = document.getElementById('chatConfirmCard');
    if (existingCard) existingCard.remove();

    const confirmEl = document.createElement('div');
    confirmEl.id = 'chatConfirmCard';
    confirmEl.className = 'chat-msg ai chat-confirm-card';
    confirmEl.innerHTML = `
      <div style="font-size:0.84rem;font-weight:700;color:var(--accent-primary);margin-bottom:4px;">Conferma interpretazione (Modello SQL)</div>
      <div id="chatReformulatedDisplay" style="font-size:0.92rem;color:#0f172a;margin-bottom:8px;">${escHtml(reformulated)}</div>
      <textarea id="chatReformulatedEdit" rows="2" style="display:none;width:100%;margin-bottom:8px;padding:6px;border:1px solid var(--border-mid);border-radius:6px;">${escHtml(reformulated)}</textarea>
      <div style="display:flex;gap:8px;flex-wrap:wrap;">
        <button type="button" class="btn-save" onclick="confirmAndExecuteChat()">Conferma ed esegui</button>
        <button type="button" class="btn-std" onclick="editChatReformulation()">Modifica</button>
        <button type="button" class="btn-cancel" onclick="cancelChatReformulation()">Annulla</button>
      </div>
    `;
    box.appendChild(confirmEl);
    box.scrollTop = box.scrollHeight;
  } catch (err) {
    activeAiController = null;
    activeAiRequestId = null;
    if (statusBar) {
      statusBar.style.display = 'none';
      statusBar.innerHTML = '';
    }
    const replyEl = document.createElement('div');
    replyEl.className = 'chat-msg ai';
    if (err && err.name === 'AbortError') {
      chatHistory.pop();
      replyEl.innerHTML = `<em>Richiesta interrotta dall'utente.</em>`;
    } else {
      replyEl.textContent = 'Errore di rete: ' + err.message;
    }
    box.appendChild(replyEl);
    box.scrollTop = box.scrollHeight;
  }
};

window.editChatReformulation = function() {
  const disp = document.getElementById('chatReformulatedDisplay');
  const ed = document.getElementById('chatReformulatedEdit');
  if (disp && ed) {
    disp.style.display = 'none';
    ed.style.display = 'block';
    ed.focus();
  }
};

window.cancelChatReformulation = function() {
  const card = document.getElementById('chatConfirmCard');
  if (card) card.remove();
  if (pendingChatConfirm) {
    chatHistory.pop();
    pendingChatConfirm = null;
  }
  const box = document.getElementById('chatMessages');
  if (box) {
    box.innerHTML += `<div class="chat-msg ai"><em>Ricerca annullata dall'utente.</em></div>`;
    box.scrollTop = box.scrollHeight;
  }
};

window.confirmAndExecuteChat = async function() {
  if (!pendingChatConfirm) return;
  const box = document.getElementById('chatMessages');
  const statusBar = document.getElementById('chatStatusBar');
  const ed = document.getElementById('chatReformulatedEdit');
  const finalQuestion = (ed && ed.style.display !== 'none' ? ed.value.trim() : pendingChatConfirm.reformulatedQuestion) || pendingChatConfirm.originalQuestion;
  const { sqlProviderId, textProviderId } = pendingChatConfirm;
  pendingChatConfirm = null;

  const card = document.getElementById('chatConfirmCard');
  if (card) card.remove();

  if (activeAiController) activeAiController.abort();
  activeAiController = new AbortController();
  activeAiRequestId = 'chat-' + Date.now();
  const signal = activeAiController.signal;

  if (statusBar) {
    statusBar.style.display = 'flex';
    statusBar.innerHTML = `<span id="chatStatusText">Generazione query SQLite (sola lettura)...</span><button type="button" class="btn-stop" onclick="stopActiveAiRequest('chat')">Interrompi</button>`;
  }

  let polling = true;
  const pollTimer = setInterval(async () => {
    if (!polling || !activeAiRequestId) return;
    try {
      const pr = await fetch('/api/ai/chat-progress?request_id=' + encodeURIComponent(activeAiRequestId));
      const pd = await pr.json();
      const stEl = document.getElementById('chatStatusText');
      if (polling && stEl && pd && pd.step) {
        stEl.textContent = pd.step;
      }
    } catch { /* ignore transient poll error */ }
  }, 300);

  const hideStatus = () => {
    polling = false;
    clearInterval(pollTimer);
    if (statusBar) {
      statusBar.style.display = 'none';
      statusBar.innerHTML = '';
    }
  };

  try {
    const resp = await fetch('/api/ai/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        sql_provider_id: sqlProviderId,
        text_provider_id: textProviderId,
        confirmed_question: finalQuestion,
        messages: chatHistory,
        film_id: (chatFilmContext && chatFilmContext.source !== 'tmdb') ? chatFilmContext.id : null,
        search_source: searchSource,
        tmdb_film: (chatFilmContext && chatFilmContext.source === 'tmdb') ? chatFilmContext : null,
        request_id: activeAiRequestId,
      }),
      signal,
    });
    const data = await resp.json();
    activeAiController = null;
    activeAiRequestId = null;
    hideStatus();

    const replyEl = document.createElement('div');
    replyEl.className = 'chat-msg ai';
    if (data.cancelled) {
      chatHistory.pop();
      replyEl.innerHTML = `<em>Richiesta interrotta dall'utente.</em>`;
      box.appendChild(replyEl);
      box.scrollTop = box.scrollHeight;
      return;
    }
    if (!data.ok) {
      replyEl.textContent = 'Errore: ' + (data.error || 'Impossibile rispondere');
      box.appendChild(replyEl);
      box.scrollTop = box.scrollHeight;
      return;
    }
    chatHistory.push({ role: 'assistant', content: data.text });
    const usedLabel = formatProviderLabel(data.used_provider_name, data.used_model);
    const sqlUsedNote = data.used_sql_model ? `SQL: ${data.used_sql_model} → Analisi: ` : '';
    const fb = data.used_fallback
      ? `Fallback da ${data.fallback_from} → ${usedLabel}`
      : `${sqlUsedNote}${usedLabel}`;
    const dbCount = Number(data.db_context_count ?? 0);
    const tmdbCount = Number(data.tmdb_context_count ?? 0);
    const dbNote = data.db_context_summary
      ? `Contesto: ${data.db_context_summary}`
      : `Basato su ${dbCount} ${dbCount === 1 ? 'scheda' : 'schede'} di mereghetti_full.db`;
    const tmdbNote = tmdbCount > 0 ? ` &middot; TMDB: ${tmdbCount} risultati` : '';
    const webSources = Array.isArray(data.web_sources) ? data.web_sources : [];
    const webHtml = webSources.length > 0
      ? `<div class="chat-meta" style="margin-top:6px;"><strong>Fonti Web:</strong> ${webSources.map(s => `<a href="${escHtml(s.url)}" target="_blank" rel="noopener">${escHtml(s.title || s.url)}</a>`).join(' &middot; ')}</div>`
      : '';
    const sqlHtml = data.executed_sql
      ? `<details class="sql-details"><summary>Query eseguita (${dbCount} righe)</summary><code class="sql-code">${escHtml(data.executed_sql)}</code></details>`
      : '';
    replyEl.innerHTML = `<div class="md-body">${renderSafeMarkdown(data.text)}</div><div class="chat-meta">${escHtml(dbNote)}${tmdbNote} &middot; ${escHtml(fb)}</div>${webHtml}${sqlHtml}`;
    box.appendChild(replyEl);
    box.scrollTop = box.scrollHeight;
  } catch (err) {
    activeAiController = null;
    activeAiRequestId = null;
    hideStatus();
    const replyEl = document.createElement('div');
    replyEl.className = 'chat-msg ai';
    if (err && err.name === 'AbortError') {
      chatHistory.pop();
      replyEl.innerHTML = `<em>Richiesta interrotta dall'utente.</em>`;
    } else {
      replyEl.textContent = 'Errore di rete: ' + err.message;
    }
    box.appendChild(replyEl);
    box.scrollTop = box.scrollHeight;
  }
};

// ======================== WIZARD & IMPOSTAZIONI AI ========================
function isCatalogModelInstalled(catalogModel) {
  if (!catalogModel) return false;
  const cid = String(catalogModel.id || '').toLowerCase();
  const ctag = String(catalogModel.ollama_tag || '').toLowerCase();
  const cgguf = String(catalogModel.gguf_file || '').toLowerCase();
  return (appSettings.providers || []).some(p => {
    if (p.kind !== 'local') return false;
    const pm = String(p.model || '').toLowerCase();
    if (!pm) return false;
    if (cid && (pm === cid || pm.startsWith(cid + '-'))) return true;
    if (ctag && pm === ctag) return true;
    if (cgguf && pm.includes(cgguf)) return true;
    return false;
  });
}

function renderInstallStatusBoxHtml() {
  if (!activeInstallJob) return '';
  const j = activeInstallJob;
  if (j.done && !j.ok) {
    return `<div style="padding:8px 12px;border-radius:8px;background:#fee2e2;border:1px solid #fca5a5;color:#b91c1c;">${escHtml(j.error || j.message || 'Errore installazione')}</div>`;
  }
  const barHtml = (j.percent !== null && j.percent !== undefined)
    ? `<div style="margin-top:6px;width:100%;height:8px;background:#e2e8f0;border-radius:999px;overflow:hidden;"><div style="width:${Math.max(0, Math.min(100, Number(j.percent)))}%;height:100%;background:var(--accent-primary);transition:width 0.2s ease;"></div></div>`
    : '';
  const bg = j.done && j.ok ? '#dcfce7' : '#f1f5f9';
  const border = j.done && j.ok ? '#86efac' : '#cbd5e1';
  const color = j.done && j.ok ? '#166534' : '#0f172a';
  return `<div style="padding:8px 12px;border-radius:8px;background:${bg};border:1px solid ${border};color:${color};font-weight:600;">${escHtml(j.message)}${barHtml}</div>`;
}

function renderDetectedModelsHtml(enginesHtml, colibriUrl) {
  const allProviders = appSettings.providers || [];
  const localModels = allProviders.filter(p => p.kind === 'local');
  const cloudModels = allProviders.filter(p => p.kind !== 'local');

  const localListHtml = localModels.length
    ? localModels.map(p => `<span class="role-badge role-installed">${escHtml(formatProviderLabel(p.name, p.model))}</span>`).join(' ')
    : '<span style="font-size:0.84rem;color:#64748b;">Nessun modello locale rilevato.</span>';
  const cloudListHtml = cloudModels.length
    ? cloudModels.map(p => `<span class="role-badge role-ok">${escHtml(formatProviderLabel(p.name, p.model))}</span>`).join(' ')
    : '<span style="font-size:0.84rem;color:#64748b;">Nessun provider cloud configurato.</span>';

  return `
    <div class="sub-panel">
      <h3>Modelli attualmente rilevati</h3>
      <div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:8px;">${enginesHtml || '<small>Premi Rilancia scansione per verificare.</small>'}</div>
      <div style="margin-bottom:8px;">
        <div style="font-size:0.82rem;font-weight:700;color:#334155;margin-bottom:4px;">Modelli locali installati sul PC:</div>
        <div style="display:flex;gap:6px;flex-wrap:wrap;">${localListHtml}</div>
      </div>
      <div style="margin-bottom:10px;">
        <div style="font-size:0.82rem;font-weight:700;color:#334155;margin-bottom:4px;">Provider Cloud con chiave configurata:</div>
        <div style="display:flex;gap:6px;flex-wrap:wrap;">${cloudListHtml}</div>
      </div>
      <div class="edit-grid" style="margin-bottom:8px;">
        <div class="edit-field">
          <label for="setColibriUrl">Endpoint Colibri (opzionale)</label>
          <input id="setColibriUrl" type="text" value="${escHtml(colibriUrl)}" placeholder="http://127.0.0.1:8000" />
        </div>
        <div class="edit-field">
          <label for="setContextLen">Context Length (0 = auto hardware)</label>
          <input id="setContextLen" type="number" min="0" step="512" value="${escHtml(appSettings.context_length || 0)}" />
        </div>
      </div>
      <button type="button" class="btn-std" onclick="rescanLocalModels()">Rilancia scansione</button>
    </div>
  `;
}

function renderCurrentSetupSummaryHtml() {
  const allProviders = appSettings.providers || [];
  const buildRoleSummary = (roleKey, label, activeIdKey) => {
    const enabled = allProviders.filter(p => {
      if (!isProviderEnabledForRole(p, roleKey)) return false;
      const r = (p.role || 'both').toLowerCase();
      return r === roleKey || r === 'both';
    });
    const configuredId = String(appSettings[activeIdKey] || '').trim();
    const primary = (configuredId && enabled.find(p => p.id === configuredId)) || enabled[0] || null;
    const fallbacks = primary ? enabled.filter(p => p.id !== primary.id) : [];

    const primaryText = primary
      ? `<strong>${escHtml(formatProviderLabel(primary.name, primary.model))}</strong> <small>(${primary.kind === 'local' ? 'Locale' : 'Cloud'})</small>${!configuredId ? ' <small style="color:#64748b;">(auto)</small>' : ''}`
      : '<span style="color:#b91c1c;">Nessuno attivo</span>';
    const fbHtml = fallbacks.length
      ? fallbacks.map((p, i) => `<span class="role-badge role-fallback">Fallback #${i + 1}: ${escHtml(formatProviderLabel(p.name, p.model))}</span>`).join(' ')
      : '<span style="font-size:0.82rem;color:#64748b;">Nessuno (opzionale)</span>';

    return `
      <div class="provider-row" style="flex-direction:column;align-items:flex-start;gap:4px;">
        <div style="font-size:0.9rem;"><strong>${escHtml(label)}</strong></div>
        <div style="font-size:0.84rem;color:#1e293b;">Modello principale attivo: ${primaryText}</div>
        <div style="font-size:0.84rem;color:#334155;display:flex;gap:6px;flex-wrap:wrap;align-items:center;">
          <span>Fallback attivi:</span> ${fbHtml}
        </div>
      </div>
    `;
  };

  return `
    <div class="sub-panel">
      <h3>Attuale configurazione di setup (riepilogo attivo)</h3>
      ${buildRoleSummary('sql', 'SQL (riformulazione + generazione query)', 'sql_provider_id')}
      ${buildRoleSummary('text', 'Analisi del testo (riassunto e risposta)', 'text_provider_id')}
      <p style="font-size:0.8rem;color:#475569;margin:8px 0 0;">
        Nota: i modelli di fallback/consigliati attivi <strong>non sono obbligatori</strong> — entrano in funzione automaticamente <strong>solo</strong> se il modello principale non risponde o va in errore.
      </p>
    </div>
  `;
}

function getSetupJudgment(m, primary, gatePassed) {
  if (!gatePassed || !m.fits_hardware) return { label: 'Non usare', cls: 'role-err' };
  if (primary && m.id === primary.id) return { label: 'Consigliato come principale', cls: 'role-best' };
  return { label: 'Consigliato', cls: 'role-ok' };
}

function renderRecommendedSetupHtml(hwData, engines) {
  const gate = (hwData && hwData.gate) || { passed: true };
  if (!gate.passed) {
    return `
      <div id="setupAssistantPanel" class="sub-panel">
        <h3>Setup consigliato</h3>
        <p style="font-size:0.88rem;color:#b91c1c;margin:0;">
          Il sistema non raggiunge i requisiti minimi per l'AI locale. Puoi comunque usare provider <strong>Cloud</strong> oppure la ricerca deterministica integrata.
        </p>
      </div>
    `;
  }
  const rec = (hwData && hwData.recommendation) || {};
  const allAlts = Array.isArray(rec.alternatives) ? rec.alternatives : [];
  const ollamaReachable = (engines || []).some(e => e.id === 'ollama' && e.reachable);
  const busy = Boolean(activeInstallJob && !activeInstallJob.done);

  const renderRoleList = (roleKey, primary, alt) => {
    const seen = new Set();
    const list = [];
    [primary, alt, ...allAlts.filter(m => m.role === roleKey)].forEach(m => {
      if (m && m.id && !seen.has(m.id)) {
        seen.add(m.id);
        list.push(m);
      }
    });
    if (!list.length) {
      return '<p style="font-size:0.84rem;color:#475569;margin:4px 0 8px;">Nessun modello locale disponibile per questo hardware.</p>';
    }
    return list.map(m => {
      const installed = isCatalogModelInstalled(m);
      const j = getSetupJudgment(m, primary, gate.passed);
      const statusBadge = installed
        ? '<span class="role-badge role-installed">Già installato</span>'
        : '<span class="role-badge">Non installato</span>';
      const judgmentBadge = `<span class="role-badge ${j.cls}">${j.label}</span>`;
      const installBtn = (!installed && j.label !== 'Non usare')
        ? (ollamaReachable
            ? `<button type="button" class="btn-ai" ${busy ? 'disabled' : ''} onclick="installLocalModel('ollama', '${escHtml(m.ollama_tag)}', '${escHtml(m.role)}')">Installa con Ollama</button>`
            : (m.gguf_repo && m.gguf_file
                ? `<button type="button" class="btn-std" ${busy ? 'disabled' : ''} onclick="installLocalModel('llama_cpp', '${escHtml(m.ollama_tag)}', '${escHtml(m.role)}', 'https://huggingface.co/${escHtml(m.gguf_repo)}/resolve/main/${escHtml(m.gguf_file)}', '${escHtml(m.gguf_file)}')">Scarica GGUF</button>`
                : ''))
        : '';
      return `
        <div class="provider-row">
          <div>
            <strong>${escHtml(m.label)}</strong>
            <small>(${escHtml(m.quant || '')}, ~${escHtml(m.size_gb)} GB)</small>
            ${m.note ? `<div style="font-size:0.78rem;color:#475569;">${escHtml(m.note)}</div>` : ''}
          </div>
          <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
            ${statusBadge}
            ${judgmentBadge}
            ${installBtn}
          </div>
        </div>
      `;
    }).join('');
  };

  return `
    <div id="setupAssistantPanel" class="sub-panel">
      <h3>Setup consigliato</h3>
      <div id="localInstallStatus" style="margin:0 0 10px;font-size:0.84rem;color:#334155;">${renderInstallStatusBoxHtml()}</div>
      <h4 style="margin:6px 0;font-size:0.92rem;color:#1e293b;">SQL (riformulazione + generazione query)</h4>
      ${renderRoleList('sql', rec.sql_primary, rec.sql_alternative)}
      <h4 style="margin:12px 0 6px;font-size:0.92rem;color:#1e293b;">Analisi del testo (riassunto e risposta)</h4>
      ${renderRoleList('text', rec.text_primary, rec.text_alternative)}
      <div style="margin-top:12px;padding-top:10px;border-top:1px solid var(--border-light);display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;">
        <span style="font-size:0.8rem;color:#475569;">Installa gli eventuali modelli mancanti e imposta automaticamente principale + primo fallback per SQL e Analisi.</span>
        <button type="button" class="btn-ai" ${busy ? 'disabled' : ''} onclick="applyRecommendedSetup()">Applica setup consigliato automatico</button>
      </div>
    </div>
  `;
}

function renderSetupAssistantHtml(hwData, engines) {
  return renderRecommendedSetupHtml(hwData, engines);
}

function showStartupWizard(discoveredModels, hwData = hardwareInfo, engines = localEnginesStatus) {
  const gatePassed = !hwData || !hwData.gate || hwData.gate.passed;
  const localHtml = !gatePassed
    ? ''
    : (discoveredModels.length
      ? `
        <div class="sub-panel">
          <h3>Modelli locali trovati</h3>
          <label style="display:flex;gap:6px;align-items:center;margin-bottom:8px;font-weight:700;">
            <input type="checkbox" id="wizSelectAll" checked onchange="document.querySelectorAll('.wiz-local-cb').forEach(c=>c.checked=this.checked)" /> Seleziona tutti
          </label>
          ${discoveredModels.map((m, i) => `
            <label style="display:flex;gap:8px;align-items:center;margin-bottom:4px;">
              <input type="checkbox" class="wiz-local-cb" data-idx="${i}" checked />
              ${escHtml(m.name)}
              <span class="role-badge">${escHtml((m.role || 'both') === 'sql' ? 'SQL' : (m.role === 'text' ? 'Analisi' : 'SQL + Analisi'))}</span>
            </label>
          `).join('')}
        </div>
      `
      : renderSetupAssistantHtml(hwData, engines));

  window._wizDiscovered = discoveredModels;
  modalBody.innerHTML = `
    <h2 class="modal-title">Configurazione iniziale AI</h2>
    <p style="color:#475569;font-size:0.92rem;">I modelli locali non vengono avviati all'apertura dell'app (solo on demand).</p>
    ${renderHardwareSummaryHtml(hwData)}
    ${localHtml}
    <div class="sub-panel">
      <h3>Provider Cloud (opzionale)</h3>
      <div class="edit-grid">
        <div class="edit-field"><label>Tipo</label><select id="wizCloudEngine"><option value="openai_compat">OpenAI / Compatibile</option><option value="gemini">Google Gemini</option><option value="anthropic">Anthropic Claude</option></select></div>
        <div class="edit-field"><label>Nome</label><input id="wizCloudName" type="text" placeholder="es. Gemini Cloud" /></div>
        <div class="edit-field"><label>Modello</label><input id="wizCloudModel" type="text" placeholder="es. gpt-4o-mini / gemini-2.5-flash" /></div>
        <div class="edit-field"><label>API Key</label><input id="wizCloudKey" type="password" placeholder="sk-..." /></div>
        <div class="edit-field full"><label>Endpoint (opzionale)</label><input id="wizCloudEndpoint" type="text" placeholder="https://api.openai.com" /></div>
      </div>
    </div>
    <div class="sub-panel">
      <h3>Chiavi opzionali metadati (TMDB / OMDb)</h3>
      <div class="edit-grid">
        <div class="edit-field"><label>TMDB API Key</label><input id="wizTmdb" type="password" value="${escHtml(appSettings.tmdb_api_key)}" /></div>
        <div class="edit-field"><label>OMDb API Key</label><input id="wizOmdb" type="password" value="${escHtml(appSettings.omdb_api_key)}" /></div>
      </div>
    </div>
    <div class="modal-footer">
      <button type="button" class="btn-cancel" onclick="skipWizard()">Salta AI locale</button>
      <button type="button" class="btn-save" onclick="saveWizard()">Salva configurazione</button>
    </div>
  `;
  modal.classList.add('open');
}

window.skipWizard = async function() {
  appSettings.wizard_completed = true;
  await fetch('/api/settings', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(appSettings),
  });
  closeModal();
};

window.saveWizard = async function() {
  const providers = [];
  const discovered = window._wizDiscovered || [];
  document.querySelectorAll('.wiz-local-cb').forEach(cb => {
    const idx = Number(cb.getAttribute('data-idx'));
    const m = discovered[idx];
    if (cb.checked && m) providers.push({ ...m, enabled: true });
  });

  const cModel = document.getElementById('wizCloudModel').value.trim();
  const cKey = document.getElementById('wizCloudKey').value.trim();
  if (cModel && cKey) {
    const engine = document.getElementById('wizCloudEngine').value;
    const name = document.getElementById('wizCloudName').value.trim() || `${engine} (${cModel})`;
    providers.push({
      id: `cloud:${engine}:${Date.now()}`,
      name,
      kind: 'cloud',
      engine,
      endpoint: document.getElementById('wizCloudEndpoint').value.trim(),
      api_key: cKey,
      model: cModel,
      enabled: true,
    });
  }

  appSettings.wizard_completed = true;
  appSettings.providers = providers;
  appSettings.fallback_order = providers.map(p => p.id);
  appSettings.tmdb_api_key = document.getElementById('wizTmdb').value.trim();
  appSettings.omdb_api_key = document.getElementById('wizOmdb').value.trim();

  await fetch('/api/settings', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(appSettings),
  });
  closeModal();
};

function showNewLocalModelsPrompt(newModels) {
  window._newLocalModels = newModels;
  modalBody.innerHTML = `
    <h2 class="modal-title">Nuovi modelli AI locali rilevati</h2>
    <p style="color:#475569;font-size:0.92rem;">Seleziona i nuovi modelli da abilitare o ignora quelli che non vuoi aggiungere.</p>
    <div class="sub-panel">
      ${newModels.map((m, i) => `
        <label style="display:flex;gap:8px;align-items:center;margin-bottom:6px;">
          <input type="checkbox" class="new-local-cb" data-idx="${i}" checked /> ${escHtml(m.name)}
        </label>
      `).join('')}
    </div>
    <div class="modal-footer">
      <button type="button" class="btn-cancel" onclick="ignoreAllNewModels()">Ignora tutti</button>
      <button type="button" class="btn-save" onclick="acceptNewLocalModels()">Conferma</button>
    </div>
  `;
  modal.classList.add('open');
}

window.ignoreAllNewModels = async function() {
  const list = window._newLocalModels || [];
  appSettings.ignored_local_models = Array.from(new Set([...(appSettings.ignored_local_models || []), ...list.map(m => m.id)]));
  await fetch('/api/settings', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(appSettings) });
  closeModal();
};

window.acceptNewLocalModels = async function() {
  const list = window._newLocalModels || [];
  document.querySelectorAll('.new-local-cb').forEach(cb => {
    const m = list[Number(cb.getAttribute('data-idx'))];
    if (!m) return;
    if (cb.checked) {
      appSettings.providers.push({ ...m, enabled: true });
      appSettings.fallback_order.push(m.id);
    } else {
      appSettings.ignored_local_models.push(m.id);
    }
  });
  await fetch('/api/settings', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(appSettings) });
  closeModal();
};

function renderRoleProvidersSection(roleKey, title, activeIdKey) {
  const allProviders = appSettings.providers || [];
  const roleProviders = allProviders
    .map((p, idx) => ({ p, idx }))
    .filter(({ p }) => {
      const r = (p.role || 'both').toLowerCase();
      return r === roleKey || r === 'both';
    });
  const activeId = appSettings[activeIdKey] || '';
  const enabledRoleProviders = roleProviders.filter(({ p }) => isProviderEnabledForRole(p, roleKey));
  const primaryOpts = [
    `<option value="" ${!activeId ? 'selected' : ''}>Non specificato (automatico)</option>`,
    ...enabledRoleProviders.map(({ p }) =>
      `<option value="${escHtml(p.id)}" ${p.id === activeId ? 'selected' : ''}>${escHtml(formatProviderLabel(p.name, p.model))}</option>`
    ),
  ].join('');

  let fbCounter = 0;
  const rowsHtml = roleProviders.map(({ p, idx }) => {
    const isEnabled = isProviderEnabledForRole(p, roleKey);
    const isPrimary = Boolean(activeId && activeId === p.id && isEnabled);
    const isFallback = Boolean(isEnabled && !isPrimary);
    const fbNum = isFallback ? (++fbCounter) : 0;
    const isLocal = p.kind === 'local';

    const stateBadge = isEnabled
      ? '<span class="role-badge role-ok">Attivo</span>'
      : '<span class="role-badge">Disattivo</span>';
    const roleBadge = isPrimary
      ? '<span class="role-badge role-best">★ Principale</span>'
      : (isFallback ? `<span class="role-badge role-fallback">Fallback #${fbNum}</span>` : '');

    return `
      <div class="provider-row" style="${isEnabled ? '' : 'opacity:0.68;'}">
        <label style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;cursor:pointer;">
          <input type="checkbox" ${isEnabled ? 'checked' : ''} onchange="toggleProvider(${idx}, this.checked, '${escHtml(roleKey)}')" />
          <small style="color:#475569;font-weight:600;">Usa nell'app</small>
          <strong>${escHtml(p.name)}</strong> <small>(${isLocal ? 'Locale' : 'Cloud'} &middot; ${escHtml(p.model)})</small>
          ${stateBadge}
          ${roleBadge}
        </label>
        <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;">
          ${isEnabled && !isPrimary ? `<button type="button" class="btn-std" onclick="activateRoleProvider('${activeIdKey}', '${escHtml(p.id)}')">★ Imposta principale</button>` : ''}
          ${isPrimary ? `<button type="button" class="btn-std" onclick="activateRoleProvider('${activeIdKey}', '')">Rimuovi principale</button>` : ''}
          ${isEnabled ? `<button type="button" class="btn-std" title="Sposta su" onclick="moveProvider(${idx}, -1)">▲</button><button type="button" class="btn-std" title="Sposta giù" onclick="moveProvider(${idx}, 1)">▼</button>` : ''}
          ${isLocal
            ? `<button type="button" class="btn-danger" onclick="promptUninstallLocalProvider(${idx}, '${escHtml(roleKey)}')">🗑 Disinstalla dal PC</button>`
            : `<button type="button" class="btn-danger" onclick="removeProvider(${idx})">Rimuovi chiave</button>`}
        </div>
        <div id="confirmUninstall_${escHtml(roleKey)}_${idx}" style="display:none;width:100%;margin-top:6px;padding:8px 10px;border-radius:8px;background:#fef2f2;border:1px solid #fecaca;"></div>
      </div>
    `;
  }).join('') || `<p style="font-size:0.86rem;color:#475569;">Nessun modello installato o cloud assegnato a questa categoria.</p>`;

  return `
    <div style="margin-top:10px;padding-top:10px;border-top:1px solid var(--border-light);">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:8px;">
        <h4 style="margin:0;font-size:0.95rem;color:#1e293b;">${escHtml(title)}</h4>
        <div style="display:flex;align-items:center;gap:6px;">
          <label for="primarySel_${escHtml(roleKey)}" style="font-size:0.82rem;color:#475569;font-weight:600;">Modello principale:</label>
          <select id="primarySel_${escHtml(roleKey)}" style="padding:4px 8px;border-radius:6px;border:1px solid var(--border-mid);font-size:0.84rem;" onchange="activateRoleProvider('${activeIdKey}', this.value)">
            ${primaryOpts}
          </select>
        </div>
      </div>
      ${rowsHtml}
    </div>
  `;
}

function renderModelManagementHtml() {
  return `
    <div class="sub-panel">
      <h3>Gestione dei modelli</h3>
      <p style="font-size:0.82rem;color:#475569;margin:0 0 6px;">
        Spunta <strong>Usa nell'app</strong> per attivare o disattivare un modello (disattivarlo <strong>non cancella nulla dal PC</strong>). Scegli 1 solo modello principale per categoria e ordina gli altri attivi come fallback.
      </p>
      ${renderRoleProvidersSection('sql', 'Modelli per SQL', 'sql_provider_id')}
      ${renderRoleProvidersSection('text', 'Modelli per Analisi del testo', 'text_provider_id')}
    </div>
  `;
}

window.activateRoleProvider = (activeIdKey, providerId) => {
  appSettings[activeIdKey] = providerId;
  window.openAiSettings('ai');
};

window.installLocalModel = async (mode, modelTag, role = 'both', ggufUrl = '', filename = '') => {
  const st = document.getElementById('localInstallStatus');
  const panel = document.getElementById('setupAssistantPanel');
  const setBtnsDisabled = (disabled) => {
    if (!panel) return;
    panel.querySelectorAll('button').forEach(b => { b.disabled = disabled; });
  };
  const renderProgress = (msg, pct) => {
    if (!st) return;
    const barHtml = (pct !== null && pct !== undefined)
      ? `<div style="margin-top:6px;width:100%;height:8px;background:#e2e8f0;border-radius:999px;overflow:hidden;"><div style="width:${Math.max(0, Math.min(100, Number(pct)))}%;height:100%;background:var(--accent-primary);transition:width 0.2s ease;"></div></div>`
      : '';
    st.innerHTML = `<div style="padding:8px 12px;border-radius:8px;background:#f1f5f9;border:1px solid #cbd5e1;color:#0f172a;font-weight:600;">${escHtml(msg)}${barHtml}</div>`;
  };

  const jobId = 'inst-' + Date.now();
  activeInstallJob = { jobId, message: `Avvio download di ${modelTag || filename}...`, percent: 0, done: false, ok: true, error: '' };
  setBtnsDisabled(true);
  renderProgress(activeInstallJob.message, 0);
  try {
    const resp = await fetch('/api/ai/local-model/install', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ mode, model: modelTag, gguf_url: ggufUrl, filename, role, job_id: jobId }),
    });
    const res = await resp.json();
    if (!resp.ok || !res.ok) {
      activeInstallJob = { jobId, message: res.error || 'Errore installazione', percent: null, done: true, ok: false, error: res.error || 'Errore installazione' };
      setBtnsDisabled(false);
      if (st) st.innerHTML = renderInstallStatusBoxHtml();
      return;
    }

    if (res.started) {
      await new Promise((resolve) => {
        const timer = setInterval(async () => {
          try {
            const pr = await fetch('/api/ai/local-model/progress?job_id=' + encodeURIComponent(jobId));
            const pd = await pr.json();
            activeInstallJob = { jobId, message: pd.message || '', percent: pd.percent, done: Boolean(pd.done), ok: Boolean(pd.ok), error: pd.error || '' };
            if (pd.done) {
              clearInterval(timer);
              if (pd.ok) {
                renderProgress(pd.message || 'Installazione completata! Aggiornamento modelli locali...', 100);
                await window.rescanLocalModels();
              } else {
                setBtnsDisabled(false);
                const curSt = document.getElementById('localInstallStatus');
                if (curSt) curSt.innerHTML = renderInstallStatusBoxHtml();
              }
              resolve();
              return;
            }
            if (pd.message) {
              const curSt = document.getElementById('localInstallStatus');
              if (curSt) curSt.innerHTML = renderInstallStatusBoxHtml();
            }
          } catch { /* ignore transient poll error */ }
        }, 500);
      });
      return;
    }

    activeInstallJob = { jobId, message: 'Installazione completata!', percent: 100, done: true, ok: true, error: '' };
    if (st) st.innerHTML = renderInstallStatusBoxHtml();
    await window.rescanLocalModels();
  } catch (err) {
    activeInstallJob = { jobId, message: err.message, percent: null, done: true, ok: false, error: err.message };
    setBtnsDisabled(false);
    if (st) st.innerHTML = renderInstallStatusBoxHtml();
  }
};

function findProviderForCatalogModel(catalogModel) {
  if (!catalogModel) return null;
  const cid = String(catalogModel.id || '').toLowerCase();
  const ctag = String(catalogModel.ollama_tag || '').toLowerCase();
  const cgguf = String(catalogModel.gguf_file || '').toLowerCase();
  return (appSettings.providers || []).find(p => {
    if (p.kind !== 'local') return false;
    const pm = String(p.model || '').toLowerCase();
    if (!pm) return false;
    if (cid && (pm === cid || pm.startsWith(cid + '-'))) return true;
    if (ctag && pm === ctag) return true;
    if (cgguf && pm.includes(cgguf)) return true;
    return false;
  }) || null;
}

window.applyRecommendedSetup = async function() {
  const rec = (hardwareInfo && hardwareInfo.recommendation) || {};
  const gate = (hardwareInfo && hardwareInfo.gate) || { passed: true };
  if (!gate.passed) return;
  const ollamaReachable = (localEnginesStatus || []).some(e => e.id === 'ollama' && e.reachable);
  const targets = [rec.sql_primary, rec.sql_alternative, rec.text_primary, rec.text_alternative].filter(Boolean);

  for (const m of targets) {
    if (!isCatalogModelInstalled(m)) {
      if (ollamaReachable) {
        await window.installLocalModel('ollama', m.ollama_tag, m.role);
      } else if (m.gguf_repo && m.gguf_file) {
        const url = `https://huggingface.co/${m.gguf_repo}/resolve/main/${m.gguf_file}`;
        await window.installLocalModel('llama_cpp', m.ollama_tag, m.role, url, m.gguf_file);
      }
    }
  }

  const sqlP = findProviderForCatalogModel(rec.sql_primary);
  const sqlA = findProviderForCatalogModel(rec.sql_alternative);
  const txtP = findProviderForCatalogModel(rec.text_primary);
  const txtA = findProviderForCatalogModel(rec.text_alternative);

  [sqlP, sqlA].forEach(p => { if (p) { p.enabled_sql = true; p.enabled = true; } });
  [txtP, txtA].forEach(p => { if (p) { p.enabled_text = true; p.enabled = true; } });
  if (sqlP) appSettings.sql_provider_id = sqlP.id;
  if (txtP) appSettings.text_provider_id = txtP.id;
  appSettings.fallback_order = appSettings.providers.map(p => p.id);
  await persistAppSettings();
  window.openAiSettings('ai');
};

window.promptUninstallLocalProvider = function(idx, roleKey) {
  const p = appSettings.providers[idx];
  const box = document.getElementById(`confirmUninstall_${roleKey}_${idx}`);
  if (!p || !box) return;
  box.style.display = 'block';
  box.innerHTML = `
    <div style="font-size:0.84rem;color:#991b1b;margin-bottom:6px;">
      Eliminare definitivamente i file di <strong>${escHtml(p.model || p.name)}</strong> dal disco del PC?
    </div>
    <div style="display:flex;gap:6px;flex-wrap:wrap;">
      <button type="button" class="btn-cancel" onclick="document.getElementById('confirmUninstall_${escHtml(roleKey)}_${idx}').style.display='none'">Annulla</button>
      <button type="button" class="btn-danger" onclick="uninstallLocalProvider(${idx})">Conferma eliminazione dal PC</button>
    </div>
  `;
};

window.installSelectedCatalogModel = (mode) => {
  const sel = document.getElementById('installAltModelSel');
  if (!sel) return;
  const opt = sel.options[sel.selectedIndex];
  const tag = sel.value;
  const role = opt.getAttribute('data-role') || 'both';
  if (mode === 'ollama') {
    window.installLocalModel('ollama', tag, role);
    return;
  }
  const repo = opt.getAttribute('data-gguf-repo');
  const file = opt.getAttribute('data-gguf-file');
  if (!repo || !file) {
    const st = document.getElementById('localInstallStatus');
    if (st) st.innerHTML = `<span style="color:#b45309;">Per questo modello usa Ollama oppure LM Studio.</span>`;
    return;
  }
  const url = `https://huggingface.co/${repo}/resolve/main/${file}`;
  window.installLocalModel('llama_cpp', tag, role, url, file);
};

window.uninstallLocalProvider = async (idx) => {
  const p = appSettings.providers[idx];
  if (!p) return;
  if (p.engine === 'ollama' || p.engine === 'llama_cpp') {
    await fetch('/api/ai/local-model/remove', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ engine: p.engine, model: p.model, endpoint: p.endpoint }),
    }).catch(() => {});
  }
  window.removeProvider(idx);
};

async function persistAppSettings() {
  await fetch('/api/settings', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(appSettings),
  });
}

function renderApiKeyCardHtml(kind, context = 'settings') {
  const isTmdb = kind === 'tmdb';
  const title = isTmdb ? 'TMDB' : 'OMDb';
  const keyField = isTmdb ? 'tmdb_api_key' : 'omdb_api_key';
  const currentKey = String(appSettings[keyField] || '').trim();
  const inputId = context === 'home' ? `homeApiKey_${kind}` : (isTmdb ? 'setTmdb' : 'setOmdb');
  const statusId = `apiKeyStatus_${context}_${kind}`;
  const labelText = isTmdb
    ? 'TMDB API Key (ricerca live TMDB e metadati)'
    : 'OMDb API Key (ricerca live OMDb e verifica metadati)';
  const placeholderText = isTmdb ? 'Inserisci API Key v3 TMDB' : 'Inserisci API Key OMDb';

  const guideHtml = isTmdb
    ? `
      <div class="tmdb-guide-box">
        <div class="tmdb-guide-title">Come ottenere gratuitamente la API Key di TMDB</div>
        <ol class="tmdb-guide-list">
          <li><strong>Crea un account:</strong> vai su <a href="https://www.themoviedb.org/" target="_blank" rel="noopener">https://www.themoviedb.org/</a>, clicca su <em>Registrati</em> e conferma la tua email.</li>
          <li><strong>Apri le impostazioni:</strong> clicca sul tuo avatar in alto a destra e seleziona <em>Impostazioni</em>.</li>
          <li><strong>Vai alla sezione API:</strong> nel menu a sinistra clicca su <em>API</em>.</li>
          <li><strong>Richiedi la chiave:</strong> clicca su <em>Crea</em> (o <em>Richiedi una chiave</em>) e scegli l'opzione <em>Developer</em> (uso personale/non commerciale).</li>
          <li><strong>Compila il modulo:</strong> accetta i termini, indica <em>Desktop Application</em> / <em>Personal Project</em>, inserisci <code>Il mestolo 2011</code> come nome app, <code>http://localhost</code> come URL e una breve descrizione.</li>
          <li><strong>Copia la chiave:</strong> copia la <strong>API Key</strong> (32 caratteri, non il Read Access Token) e incollala nel campo qui sopra.</li>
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

  return `
    <div class="sub-panel">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:8px;">
        <h3 style="margin:0;">${title}</h3>
        <span class="role-badge ${currentKey ? 'role-ok' : ''}">${currentKey ? 'Chiave configurata' : 'Non configurata'}</span>
      </div>
      <div class="edit-field">
        <label for="${inputId}">${labelText}</label>
        <input id="${inputId}" type="password" value="${escHtml(appSettings[keyField] || '')}" placeholder="${placeholderText}" />
      </div>
      <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:10px;align-items:center;">
        <button type="button" class="btn-save" onclick="saveApiKeyFromCard('${kind}', '${inputId}', '${context}')">Salva chiave ${title}</button>
        ${currentKey ? `<button type="button" class="btn-danger" onclick="removeApiKeyFromCard('${kind}', '${context}')">Rimuovi chiave</button>` : ''}
      </div>
      <div id="${statusId}" style="margin-top:8px;font-size:0.84rem;color:#334155;"></div>
      ${guideHtml}
    </div>
  `;
}

window.saveApiKeyFromCard = async function(kind, inputId, context = 'settings') {
  const keyField = kind === 'tmdb' ? 'tmdb_api_key' : 'omdb_api_key';
  const label = kind === 'tmdb' ? 'TMDB' : 'OMDb';
  const inp = document.getElementById(inputId);
  const val = inp ? inp.value.trim() : '';
  appSettings[keyField] = val;
  await persistAppSettings();

  if (context === 'settings') {
    window.openAiSettings('databases');
    const st = document.getElementById(`apiKeyStatus_settings_${kind}`);
    if (st) st.innerHTML = `<span style="color:#15803d;font-weight:600;">Chiave ${label} salvata nel file di configurazione.</span>`;
    return;
  }

  if (val) {
    if (kind === 'tmdb') ensureTmdbGenresLoaded();
    if (input.value.trim() || (kind === 'tmdb' && hasActiveTmdbFilters())) {
      runSearch(false);
    } else {
      resultsEl.innerHTML = `<div class="empty-msg">Chiave API ${label} salvata! Inserisci un titolo per cercare su ${label}.</div>`;
    }
  } else {
    renderMissingApiKeyPrompt(kind);
  }
};

window.removeApiKeyFromCard = async function(kind, context = 'settings') {
  const keyField = kind === 'tmdb' ? 'tmdb_api_key' : 'omdb_api_key';
  appSettings[keyField] = '';
  await persistAppSettings();
  if (context === 'settings') {
    window.openAiSettings('databases');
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

window.openAiSettings = function(tabName = activeSettingsTab || 'updates') {
  activeSettingsTab = tabName;
  const enginesHtml = (localEnginesStatus || []).map(e =>
    `<span class="role-badge ${e.reachable ? 'role-ok' : ''}">${escHtml(e.label)}: ${e.reachable ? `${e.model_count} modelli` : 'non rilevato'}</span>`
  ).join(' ');
  const colibriUrl = (appSettings.local_engines && appSettings.local_engines.colibri_url) || '';

  const updStatusText = lastUpdateCheck
    ? (lastUpdateCheck.update_available
        ? `Disponibile v${escHtml(lastUpdateCheck.latest_version)}`
        : escHtml(lastUpdateCheck.message || 'Aggiornato'))
    : 'Controllo automatico attivo all\'avvio.';
  const sslDiagText = lastUpdateCheck && lastUpdateCheck.ssl_info
    ? `<p style="font-size:0.78rem;color:#64748b;margin:4px 0 10px;">Diagnostica SSL CA: <code>${escHtml(lastUpdateCheck.ssl_info.source || 'n/d')}</code></p>`
    : '';

  let tabBody = '';
  if (activeSettingsTab === 'ai') {
    tabBody = `
      ${renderHardwareSummaryHtml(hardwareInfo)}
      ${renderDetectedModelsHtml(enginesHtml, colibriUrl)}
      ${renderCurrentSetupSummaryHtml()}
      ${renderRecommendedSetupHtml(hardwareInfo, localEnginesStatus)}
      ${renderModelManagementHtml()}
      <div class="sub-panel">
        <h3>Aggiungi provider (Cloud o Locale)</h3>
        <div class="edit-grid">
          <div class="edit-field">
            <label for="addCloudPreset">Provider</label>
            <select id="addCloudPreset">
              <option value="gemini">Gemini (Google)</option>
              <option value="openai">ChatGPT (OpenAI)</option>
              <option value="anthropic">Claude (Anthropic)</option>
            </select>
          </div>
          <div class="edit-field">
            <label for="addCloudKey">API Key</label>
            <input id="addCloudKey" type="password" placeholder="Incolla qui la tua API Key..." />
          </div>
        </div>
        <button type="button" id="addCloudBtn" class="btn-ai" style="margin-top:10px;" onclick="addProviderFromSettings()">Rileva modelli e aggiungi</button>
        <div id="cloudAddStatus" style="margin-top:8px;font-size:0.86rem;color:#475569;"></div>

        <details id="advProviderDetails" class="adv-provider-details">
          <summary>Avanzate / Modello locale (Ollama, LM Studio, Colibri, llama.cpp)</summary>
          <div class="edit-grid" style="margin-top:10px;">
            <div class="edit-field"><label>Tipo</label><select id="addKind"><option value="local">Locale</option><option value="cloud">Cloud</option></select></div>
            <div class="edit-field"><label>Motore</label><select id="addEngine"><option value="ollama">Ollama</option><option value="openai_compat">OpenAI / LM Studio / Colibri</option><option value="llama_cpp">Standalone llama.cpp (GGUF)</option><option value="gemini">Google Gemini</option><option value="anthropic">Anthropic</option></select></div>
            <div class="edit-field"><label>Ruolo</label><select id="addRole"><option value="both">Entrambi (SQL + Analisi)</option><option value="sql">Solo SQL</option><option value="text">Solo Analisi del testo</option></select></div>
            <div class="edit-field"><label>Nome</label><input id="addName" type="text" placeholder="es. Ollama Qwen2.5-Coder" /></div>
            <div class="edit-field"><label>Modello</label><input id="addModel" type="text" placeholder="es. qwen2.5-coder:3b" /></div>
            <div class="edit-field"><label>Endpoint URL / Percorso GGUF</label><input id="addEndpoint" type="text" placeholder="http://127.0.0.1:11434" /></div>
            <div class="edit-field"><label>API Key (opz. per locali)</label><input id="addKey" type="password" /></div>
          </div>
          <button type="button" class="btn-ai" style="margin-top:10px;" onclick="addAdvancedProviderFromSettings()">Aggiungi modello avanzato / locale</button>
        </details>
      </div>
      <div class="modal-footer">
        <button type="button" class="btn-save" onclick="saveSettingsModal()">Salva impostazioni</button>
      </div>
    `;
  } else if (activeSettingsTab === 'databases') {
    const hasTmdb = Boolean((appSettings.tmdb_api_key || '').trim()) || searchSource === 'tmdb';
    const hasOmdb = Boolean((appSettings.omdb_api_key || '').trim()) || searchSource === 'omdb';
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
          </div>
          <span class="role-badge role-installed">Configurato</span>
        </div>
        ` : ''}
      </div>
      ${renderApiKeyCardHtml('tmdb', 'settings')}
      ${renderApiKeyCardHtml('omdb', 'settings')}
      <div class="sub-panel">
        <label style="display:flex;gap:8px;align-items:center;font-size:0.9rem;color:#1e293b;cursor:pointer;">
          <input type="checkbox" id="setAllowWebSearch" ${appSettings.allow_ai_web_search ? 'checked' : ''} />
          Consenti all'AI di cercare su internet (Google Search / Web Search nativo)
        </label>
      </div>
      <div class="modal-footer">
        <button type="button" class="btn-save" onclick="saveSettingsModal()">Salva impostazioni</button>
      </div>
    `;
  } else if (activeSettingsTab === 'updates') {
    tabBody = `
      <div class="sub-panel">
        <h3>Aggiornamenti Il mestolo 2011 (v${escHtml(currentAppVersion)})</h3>
        <p style="font-size:0.86rem;color:#475569;margin:0 0 10px;">
          Controllo automatico all'avvio tramite GitHub Releases (aggiorna solo i binari, preservando <code>mereghetti_full.db</code>).
        </p>
        <p style="font-size:0.9rem;margin:0 0 10px;"><strong>Ultimo stato:</strong> <span id="updateCheckStatus">${updStatusText}</span></p>
        ${sslDiagText}
        <button type="button" class="btn-std" onclick="manualCheckUpdates()">Controlla ora</button>
        ${lastUpdateCheck && lastUpdateCheck.update_available ? `<button type="button" class="btn-save" style="margin-left:8px;" onclick="showUpdateModal(lastUpdateCheck)">Aggiorna a v${escHtml(lastUpdateCheck.latest_version)}</button>` : ''}
      </div>
    `;
  } else {
    tabBody = `
      <div class="sub-panel">
        <h3>Sistema / Disinstallazione</h3>
        <p style="font-size:0.88rem;color:#475569;margin:0 0 10px;">
          Avvia la rimozione di <strong>Il mestolo 2011</strong> dal sistema (uninstaller su Windows / spostamento nel Cestino su macOS).
        </p>
        <label style="display:flex;gap:8px;align-items:center;margin-bottom:12px;font-size:0.92rem;">
          <input type="checkbox" id="uninstallKeepDb" />
          Mantieni il database locale modificato (<code>mereghetti_full.db</code>)
        </label>
        <div id="uninstallConfirmBox">
          <button type="button" class="btn-danger" onclick="promptUninstallConfirm()">Disinstalla Il mestolo 2011</button>
        </div>
      </div>
    `;
  }

  modalBody.innerHTML = `
    <h2 class="modal-title">Impostazioni</h2>
    <div class="tabs-row">
      <button type="button" class="tab-btn ${activeSettingsTab === 'updates' ? 'active' : ''}" onclick="openAiSettings('updates')">Aggiornamenti</button>
      <button type="button" class="tab-btn ${activeSettingsTab === 'ai' ? 'active' : ''}" onclick="openAiSettings('ai')">AI &amp; Provider</button>
      <button type="button" class="tab-btn ${activeSettingsTab === 'databases' ? 'active' : ''}" onclick="openAiSettings('databases')">Gestione database</button>
      <button type="button" class="tab-btn ${activeSettingsTab === 'system' ? 'active' : ''}" onclick="openAiSettings('system')">Sistema / Disinstalla</button>
    </div>
    ${tabBody}
  `;
  modal.classList.add('open');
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
    <p style="font-size:0.9rem;color:#b91c1c;margin:0 0 10px;">Confermi la disinstallazione di Il mestolo 2011? ${note}</p>
    <button type="button" class="btn-cancel" onclick="openAiSettings('system')">Annulla</button>
    <button type="button" class="btn-danger" style="margin-left:8px;" onclick="executeUninstall(${keepDb})">Conferma disinstallazione</button>
  `;
};

window.executeUninstall = async function(keepDb) {
  const box = document.getElementById('uninstallConfirmBox');
  box.innerHTML = '<p style="font-size:0.9rem;">Avvio disinstallazione in corso...</p>';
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

window.toggleProvider = (idx, val, roleKey = '') => {
  const p = appSettings.providers[idx];
  if (!p) return;
  if (roleKey === 'sql') {
    if (p.enabled_text === undefined) p.enabled_text = (p.enabled !== false);
    p.enabled_sql = val;
    p.enabled = Boolean(p.enabled_sql || p.enabled_text);
    if (!val && appSettings.sql_provider_id === p.id) appSettings.sql_provider_id = '';
  } else if (roleKey === 'text') {
    if (p.enabled_sql === undefined) p.enabled_sql = (p.enabled !== false);
    p.enabled_text = val;
    p.enabled = Boolean(p.enabled_sql || p.enabled_text);
    if (!val && appSettings.text_provider_id === p.id) appSettings.text_provider_id = '';
  } else {
    p.enabled = val;
    if (!val) {
      if (appSettings.sql_provider_id === p.id) appSettings.sql_provider_id = '';
      if (appSettings.text_provider_id === p.id) appSettings.text_provider_id = '';
    }
  }
  window.openAiSettings('ai');
};
window.removeProvider = (idx) => {
  const removed = appSettings.providers.splice(idx, 1)[0];
  if (removed) {
    appSettings.fallback_order = (appSettings.fallback_order || []).filter(id => id !== removed.id);
    if (appSettings.sql_provider_id === removed.id) appSettings.sql_provider_id = '';
    if (appSettings.text_provider_id === removed.id) appSettings.text_provider_id = '';
  }
  window.openAiSettings();
};
window.moveProvider = (idx, delta) => {
  const target = idx + delta;
  if (target < 0 || target >= appSettings.providers.length) return;
  const arr = appSettings.providers;
  [arr[idx], arr[target]] = [arr[target], arr[idx]];
  appSettings.fallback_order = arr.map(p => p.id);
  window.openAiSettings();
};
const CLOUD_PROVIDER_PRESETS = {
  gemini: {
    name: 'Gemini (Google)',
    engine: 'gemini',
    endpoint: 'https://generativelanguage.googleapis.com',
    model: 'gemini-4-hydrogen',
  },
  openai: {
    name: 'ChatGPT (OpenAI)',
    engine: 'openai_compat',
    endpoint: 'https://api.openai.com',
    model: 'gpt-4.1',
  },
  anthropic: {
    name: 'Claude (Anthropic)',
    engine: 'anthropic',
    endpoint: 'https://api.anthropic.com',
    model: 'claude-sonnet-4-20250514',
  },
};

window.addProviderFromSettings = async () => {
  const presetKey = document.getElementById('addCloudPreset')?.value || 'gemini';
  const apiKey = document.getElementById('addCloudKey')?.value.trim() || '';
  const statusEl = document.getElementById('cloudAddStatus');
  const btn = document.getElementById('addCloudBtn');
  if (!apiKey) {
    if (statusEl) statusEl.innerHTML = '<span style="color:#b91c1c;">Incolla prima la tua API Key.</span>';
    return;
  }

  if (btn) btn.disabled = true;
  if (statusEl) statusEl.textContent = 'Verifica API Key e rilevamento automatico modelli in corso...';

  const fallbackPreset = CLOUD_PROVIDER_PRESETS[presetKey] || CLOUD_PROVIDER_PRESETS.gemini;
  let modelsToAdd = [fallbackPreset.model];
  let meta = fallbackPreset;

  try {
    const resp = await fetch('/api/ai/discover-cloud', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ preset: presetKey, api_key: apiKey }),
    });
    const res = await resp.json();
    if (!resp.ok || !res.ok) {
      if (btn) btn.disabled = false;
      if (statusEl) statusEl.innerHTML = `<span style="color:#b91c1c;">${escHtml(res.error || 'API Key non valida.')}</span>`;
      return;
    }
    meta = {
      name: res.name || fallbackPreset.name,
      engine: res.engine || fallbackPreset.engine,
      endpoint: res.endpoint || fallbackPreset.endpoint,
    };
    const detected = Array.isArray(res.models) ? res.models : [];
    if (detected.length > 0) {
      const primary = detected[0];
      const secondary = detected.find(m => m !== primary && /flash|mini|haiku/i.test(m));
      modelsToAdd = secondary ? [primary, secondary] : [primary];
    }
  } catch {
    // Offline fallback: use preset default
  } finally {
    if (btn) btn.disabled = false;
  }

  const ts = Date.now();
  modelsToAdd.forEach((modelName, idx) => {
    const id = `cloud:${meta.engine}:${modelName}:${ts + idx}`;
    appSettings.providers.push({
      id,
      name: `${meta.name}`,
      kind: 'cloud',
      engine: meta.engine,
      endpoint: meta.endpoint,
      api_key: apiKey,
      model: modelName,
      enabled: true,
    });
    appSettings.fallback_order.push(id);
  });

  window.openAiSettings();
};

window.addAdvancedProviderFromSettings = () => {
  const model = document.getElementById('addModel').value.trim();
  if (!model) return;
  const kind = document.getElementById('addKind').value;
  const engine = document.getElementById('addEngine').value;
  const role = document.getElementById('addRole')?.value || 'both';
  const name = document.getElementById('addName').value.trim() || `${engine} (${model})`;
  const id = `${kind}:${engine}:${model}:${Date.now()}`;
  appSettings.providers.push({
    id, name, kind, engine, role,
    endpoint: document.getElementById('addEndpoint').value.trim(),
    api_key: document.getElementById('addKey').value.trim(),
    model, enabled: true,
  });
  appSettings.fallback_order.push(id);
  window.openAiSettings();
};
window.rescanLocalModels = async () => {
  const colUrl = document.getElementById('setColibriUrl')?.value.trim();
  if (colUrl !== undefined) {
    appSettings.local_engines = { ...(appSettings.local_engines || {}), colibri_url: colUrl };
    await fetch('/api/settings', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(appSettings) });
  }
  const r = await fetch('/api/ai/discover');
  const d = await r.json();
  if (d.engines) localEnginesStatus = d.engines;
  if (Array.isArray(d.running_ollama_models)) runningOllamaModels = d.running_ollama_models;
  if (d.hardware) hardwareInfo = d.hardware;
  const existingIds = new Set(appSettings.providers.map(p => p.id));
  for (const m of (d.discovered || [])) {
    if (!existingIds.has(m.id)) {
      appSettings.providers.push({ ...m, enabled: true });
      appSettings.fallback_order.push(m.id);
    }
  }
  window.openAiSettings();
};
window.saveSettingsModal = async () => {
  const tmdbEl = document.getElementById('setTmdb');
  if (tmdbEl) appSettings.tmdb_api_key = tmdbEl.value.trim();
  const omdbEl = document.getElementById('setOmdb');
  if (omdbEl) appSettings.omdb_api_key = omdbEl.value.trim();
  const webEl = document.getElementById('setAllowWebSearch');
  if (webEl) appSettings.allow_ai_web_search = Boolean(webEl.checked);
  const colUrl = document.getElementById('setColibriUrl')?.value.trim();
  if (colUrl !== undefined) {
    appSettings.local_engines = { ...(appSettings.local_engines || {}), colibri_url: colUrl };
  }
  const ctxEl = document.getElementById('setContextLen');
  if (ctxEl) {
    const ctxVal = Number(ctxEl.value || 0);
    appSettings.context_length = Number.isFinite(ctxVal) && ctxVal >= 0 ? ctxVal : 0;
  }
  appSettings.fallback_order = appSettings.providers.map(p => p.id);
  await fetch('/api/settings', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(appSettings) });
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
    <div id="updateInstallStatus" style="margin-top:10px;font-size:0.9rem;color:#334155;">
      ${isStaged ? '<span style="color:#15803d;font-weight:600;">Pacchetto già scaricato e pronto: verrà installato alla chiusura dell\'app (senza riaprire).</span>' : ''}
    </div>
    <div class="modal-footer">
      <button type="button" class="btn-cancel" onclick="closeModal()">Più tardi</button>
      <button type="button" id="stageExitUpdateBtn" class="btn-std" ${isStaged ? 'disabled' : ''} onclick="stageUpdateOnExit()">Installa alla chiusura (senza riaprire)</button>
      <button type="button" id="installUpdateBtn" class="btn-save" onclick="installAppUpdate(true)">Aggiorna e riavvia ora</button>
    </div>
  `;
  modal.classList.add('open');
}

function renderUpdateProgressHtml(pct, message) {
  const safePct = Math.max(0, Math.min(100, Number(pct) || 0));
  return `
    <div>${escHtml(message)}</div>
    <div class="update-progress-track">
      <div class="update-progress-fill" style="width:${safePct}%"></div>
    </div>
  `;
}

async function _runUpdateDownloadCall(endpoint, bodyObj, statusEl, btnsToDisable, onSuccess) {
  btnsToDisable.forEach(b => { if (b) b.disabled = true; });
  if (statusEl) statusEl.innerHTML = renderUpdateProgressHtml(0, 'Connessione al server di aggiornamento...');

  let polling = true;
  const pollTimer = setInterval(async () => {
    if (!polling) return;
    try {
      const pr = await fetch('/api/app-update/progress');
      const p = await pr.json();
      if (!polling) return;
      if (p && p.message && statusEl) {
        statusEl.innerHTML = renderUpdateProgressHtml(p.percent || 0, p.message);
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
      btnsToDisable.forEach(b => { if (b) b.disabled = false; });
      if (statusEl) statusEl.textContent = 'Errore aggiornamento: ' + (data.error || resp.status);
      return;
    }
    onSuccess(data);
  } catch (err) {
    polling = false;
    clearInterval(pollTimer);
    btnsToDisable.forEach(b => { if (b) b.disabled = false; });
    if (statusEl) statusEl.textContent = 'Errore: ' + err.message;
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
      if (st) st.innerHTML = renderUpdateProgressHtml(100, relaunch ? 'Installazione avviata (100%), riavvio in corso...' : 'Installazione avviata (100%), chiusura in corso...');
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
      if (btn) btn.disabled = false;
      if (st) {
        st.innerHTML = '<span style="color:#15803d;font-weight:600;">Aggiornamento scaricato e pronto! Verrà installato alla chiusura dell\'app (senza riaprire).</span>';
      }
      showUpdateBanner(info);
    },
  );
};

window.manualCheckUpdates = async function() {
  const st = document.getElementById('updateCheckStatus');
  if (st) st.textContent = 'Controllo in corso...';
  try {
    const resp = await fetch('/api/app-update/check');
    const data = await resp.json();
    lastUpdateCheck = data;
    if (data.update_available) {
      showUpdateBanner(data);
      showUpdateModal(data);
    } else if (st) {
      st.textContent = data.message || 'Nessun aggiornamento disponibile.';
    }
  } catch (err) {
    lastUpdateCheck = { ok: false, update_available: false, message: 'Errore: ' + err.message };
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

(async function initApp() {
  try {
    const resp = await fetch('/api/startup');
    const data = await resp.json();
    currentAppVersion = data.app_version || currentAppVersion;
    appSettings = data.settings || appSettings;
    hardwareInfo = data.hardware || null;
    localEnginesStatus = data.local_engines_status || [];
    runningOllamaModels = data.running_ollama_models || [];
    if (!data.wizard_completed) {
      showStartupWizard(data.discovered_local_models || [], hardwareInfo, localEnginesStatus);
    } else if (data.new_local_models && data.new_local_models.length > 0) {
      showNewLocalModelsPrompt(data.new_local_models);
    }
    runBackgroundUpdateCheck();
    setInterval(runBackgroundUpdateCheck, 10 * 60 * 1000);
  } catch (err) {
    console.error('Startup error:', err);
  }
})();
