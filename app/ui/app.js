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
let discoveredLocalModels = [];
let runningOllamaModels = [];
let liveRamInfo = null;
let ramMonitorTimer = null;
let isAiChatOpen = false;
let isLoadingModelsInRam = false;
let loadingRamModelNames = [];
let setupCustomMode = false;
let customSetupSelection = {};
let customSetupActive = false;
let customSetupModelState = {};
let activeInstallJobs = {};
let pendingChatConfirm = null;
let chatHistory = [];
let chatRenderedHtml = '';
let chatIsThinking = false;
let chatStatusText = '';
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

function showRamToast(message, tone = 'info', autoHideMs = 0) {
  let banner = document.getElementById('ramToastBanner');
  if (!banner) {
    banner = document.createElement('div');
    banner.id = 'ramToastBanner';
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
  if (window._ramToastTimer) clearTimeout(window._ramToastTimer);
  if (autoHideMs > 0) {
    window._ramToastTimer = setTimeout(() => {
      if (banner) banner.style.display = 'none';
    }, autoHideMs);
  }
}

window.showDownloadCloseWarning = function() {
  showRamToast(
    'Download del modello in corso: l\'app resterà aperta per completarlo. Non spegnere il PC, verrai avvisato al termine!',
    'warn',
    8000,
  );
};

window.showDownloadFinishedNotice = function() {
  showRamToast(
    '✅ Scaricamento del modello completato! Ora puoi chiudere l\'app in sicurezza.',
    'ok',
    8000,
  );
};

window.addEventListener('beforeunload', (e) => {
  if (activeInstallJob && !activeInstallJob.done) {
    e.preventDefault();
    e.returnValue = 'Download del modello in corso: non chiudere o spegnere il PC finché non è completato.';
    return e.returnValue;
  }
});

function stopRamMonitor() {
  if (ramMonitorTimer) {
    clearInterval(ramMonitorTimer);
    ramMonitorTimer = null;
  }
}

async function refreshLiveRamInfo() {
  try {
    const resp = await fetch('/api/system/ram');
    if (!resp.ok) return;
    const data = await resp.json();
    liveRamInfo = data;
    if (Array.isArray(data.running_ollama_models)) {
      runningOllamaModels = data.running_ollama_models;
    }
    const hwPanel = document.getElementById('liveRamPanel');
    if (hwPanel) hwPanel.innerHTML = renderLiveRamInnerHtml();
    const chatMonitor = document.getElementById('chatRamMonitor');
    if (chatMonitor) chatMonitor.innerHTML = renderChatRamMonitorInnerHtml();
    if (!isLoadingModelsInRam && isAiChatOpen) {
      window.updateChatActivationPrompt();
    }
  } catch { /* ignore transient poll error */ }
}

function startRamMonitor() {
  stopRamMonitor();
  refreshLiveRamInfo();
  ramMonitorTimer = setInterval(refreshLiveRamInfo, 3000);
}

function closeModal() {
  stopRamMonitor();
  isAiChatOpen = false;
  customSetupActive = false;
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
      resultsEl.innerHTML = `<div class="error-msg">${escHtml(data.error || 'Errore ricerca')}</div>`;
      return;
    }
    if (!data.groups || data.groups.length === 0) {
      lastSearchGroups = [];
      resultsEl.innerHTML = `<div class="empty-msg">Nessun risultato trovato.</div>`;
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

    let html = exportBarHtml;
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
    <div class="modal-export-bar">
      <span style="font-size:0.8rem;font-weight:600;color:#475569;margin-right:2px;">Esporta scheda:</span>
      <button type="button" class="btn-std export-btn" onclick="exportSingleFilm('${itemKey}', 'xlsx')">Excel (.xlsx)</button>
      <button type="button" class="btn-std export-btn" onclick="exportSingleFilm('${itemKey}', 'pdf')">PDF (.pdf)</button>
      <button type="button" class="btn-std export-btn" onclick="exportSingleFilm('${itemKey}', 'docx')">Word (.docx)</button>
      <span id="exportSingleStatus" style="font-size:0.8rem;color:#475569;margin-left:auto;"></span>
    </div>
    <div class="modal-footer">
      <button type="button" class="btn-wiki" onclick="verifyWikipedia('${itemKey}')">Verifica su Wikipedia</button>
      <button type="button" class="btn-std" onclick="renderModalEdit('${itemKey}')">Edit</button>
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
    const isCloudWithKey = p.kind === 'cloud' && Boolean(String(p.api_key || '').trim());
    if (isCloudWithKey) return true;
    if (!isProviderEnabledForRole(p, role)) return false;
    const r = (p.role || 'both').toLowerCase();
    return r === role || r === 'both';
  });
  return matching.length > 0 ? matching : getEnabledProviders();
}

function isOllamaModelInRam(modelTag) {
  const tag = String(modelTag || '').trim().toLowerCase();
  if (!tag) return false;
  return (runningOllamaModels || []).some(m => String(m.name || '').trim().toLowerCase() === tag);
}

function getEffectiveRamStats() {
  if (liveRamInfo && liveRamInfo.total_ram_gb) return liveRamInfo;
  const hw = (hardwareInfo && hardwareInfo.hardware) || {};
  const total = Number(hw.total_ram_gb || 0);
  const avail = Number(hw.available_ram_gb || 0);
  const used = Math.max(0, Number((total - avail).toFixed(2)));
  const pct = total > 0 ? Number(((used / total) * 100).toFixed(1)) : 0;
  return { total_ram_gb: total, available_ram_gb: avail, used_ram_gb: used, used_ram_percent: pct };
}

function renderLiveRamInnerHtml() {
  const ram = getEffectiveRamStats();
  const total = Number(ram.total_ram_gb || 0);
  const used = Number(ram.used_ram_gb || 0);
  const avail = Number(ram.available_ram_gb || 0);
  const pct = Number(ram.used_ram_percent || 0);
  const barColor = pct >= 90 ? '#dc2626' : (pct >= 75 ? '#d97706' : 'var(--accent-primary)');
  const ollamaReachable = (localEnginesStatus || []).some(e => e.id === 'ollama' && e.reachable);
  const runningChips = runningOllamaModels.length > 0
    ? runningOllamaModels.map(m => `
        <span style="display:inline-flex;align-items:center;gap:6px;padding:3px 8px;border-radius:999px;background:#fffbeb;border:1px solid #fcd34d;color:#92400e;font-size:0.8rem;font-weight:700;">
          ⚡ ${escHtml(m.name)}${m.size_gb ? ` (~${m.size_gb} GB)` : ''}
          <button type="button" class="btn-danger" style="padding:1px 6px;font-size:0.74rem;" title="Sgancia dalla RAM" onclick="unloadRunningOllamaModels('${escHtml(m.name)}')">✕ Sgancia</button>
        </span>
      `).join(' ')
    : '<span style="font-size:0.82rem;color:#166534;font-weight:600;">💤 Nessun modello locale caricato in RAM (0 GB occupati)</span>';
  const loadingHtml = isLoadingModelsInRam
    ? `<div style="margin-top:6px;padding:6px 10px;border-radius:6px;background:#fffbeb;border:1px solid #fcd34d;color:#92400e;font-size:0.82rem;font-weight:600;">⏳ Caricamento in RAM in corso: ${escHtml(loadingRamModelNames.join(', ') || 'modello locale')}...</div>`
    : '';
  const modelsCtrl = (ollamaReachable || runningOllamaModels.length > 0) ? `
    <div style="margin-top:8px;padding:10px 12px;border-radius:8px;background:${runningOllamaModels.length > 0 ? '#fffbeb' : '#f0fdf4'};border:1px solid ${runningOllamaModels.length > 0 ? '#fcd34d' : '#bbf7d0'};display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
      <div style="font-size:0.82rem;color:#334155;display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
        <strong>Stato modelli locali in RAM:</strong> ${runningChips}
      </div>
      <div style="display:flex;gap:6px;flex-wrap:wrap;">
        ${runningOllamaModels.length > 0 ? `<button type="button" class="btn-danger" onclick="unloadRunningOllamaModels()">Sgancia tutti dalla RAM</button>` : ''}
      </div>
    </div>
    ${loadingHtml}
    <div id="ramUnloadStatus" style="margin-top:4px;font-size:0.8rem;"></div>
  ` : '';
  const ramUsageBar = total > 0 ? `
    <div style="margin-top:8px;padding:8px 10px;border-radius:8px;background:#f8fafc;border:1px solid var(--border-light);">
      <div style="display:flex;justify-content:space-between;align-items:center;font-size:0.82rem;color:#1e293b;margin-bottom:4px;">
        <strong>Utilizzo RAM PC (live)</strong>
        <span><strong>${used.toFixed(2)} / ${total.toFixed(2)} GB (${pct.toFixed(1)}%)</strong> &middot; Libera: ${avail.toFixed(2)} GB</span>
      </div>
      <div style="width:100%;height:8px;background:#e2e8f0;border-radius:999px;overflow:hidden;">
        <div style="width:${Math.max(0, Math.min(100, pct))}%;height:100%;background:${barColor};transition:width 0.3s ease;"></div>
      </div>
    </div>
  ` : '';
  return `${modelsCtrl}${ramUsageBar}`;
}

function getChatContextStats() {
  const totalChars = (chatHistory || []).reduce((acc, m) => acc + String(m.content || '').length, 0);
  const overhead = (chatHistory && chatHistory.length > 0) ? 350 : 0;
  const usedTokens = overhead + Math.round(totalChars / 3.8);
  const textSel = document.getElementById('chatTextProviderSel');
  const selId = textSel ? textSel.value : appSettings.text_provider_id;
  const prov = (appSettings.providers || []).find(p => p.id === selId);
  let maxTokens = Number(appSettings.context_length || 0);
  if (!maxTokens) {
    if (prov && prov.kind === 'cloud') {
      maxTokens = 128000;
    } else {
      maxTokens = Number((hardwareInfo && hardwareInfo.recommendation && hardwareInfo.recommendation.constraints && hardwareInfo.recommendation.constraints.context_length) || 2048);
    }
  }
  const pct = maxTokens > 0 ? Math.min(100, Number(((usedTokens / maxTokens) * 100).toFixed(1))) : 0;
  return { usedTokens, maxTokens, pct };
}

function renderChatRamMonitorInnerHtml() {
  const ram = getEffectiveRamStats();
  const total = Number(ram.total_ram_gb || 0);
  const used = Number(ram.used_ram_gb || 0);
  const pct = Number(ram.used_ram_percent || 0);
  const runningText = runningOllamaModels.length > 0
    ? runningOllamaModels.map(m => `${escHtml(m.name)}${m.size_gb ? ` (~${m.size_gb} GB)` : ''}`).join(', ')
    : 'Nessuno (spenti)';
  const loadingNotice = isLoadingModelsInRam
    ? `<span style="color:#b45309;font-weight:700;margin-left:8px;">⏳ Caricamento in RAM: ${escHtml(loadingRamModelNames.join(', '))}...</span>`
    : '';
  const ctx = getChatContextStats();
  const ctxColor = ctx.pct >= 90 ? '#dc2626' : (ctx.pct >= 70 ? '#b45309' : 'var(--text)');
  return `
    <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;font-size:0.8rem;color:#334155;">
      <span><strong>RAM PC:</strong> ${total > 0 ? `${used.toFixed(2)} / ${total.toFixed(2)} GB (${pct.toFixed(1)}%)` : 'n/d'}</span>
      <span style="color:${ctxColor};"><strong>Contesto:</strong> ~${ctx.usedTokens} / ${ctx.maxTokens} token (${ctx.pct.toFixed(1)}%)</span>
      <span><strong>Modelli in RAM:</strong> ${runningText}${loadingNotice}</span>
    </div>
  `;
}

window.loadOllamaModelsInRam = async function(modelTags, context = 'settings') {
  const tags = (Array.isArray(modelTags) ? modelTags : [modelTags]).map(t => String(t || '').trim()).filter(Boolean);
  if (!tags.length) return { ok: true, loaded: [] };
  isLoadingModelsInRam = true;
  loadingRamModelNames = tags;
  const hwPanel = document.getElementById('liveRamPanel');
  if (hwPanel) hwPanel.innerHTML = renderLiveRamInnerHtml();
  const chatMonitor = document.getElementById('chatRamMonitor');
  if (chatMonitor) chatMonitor.innerHTML = renderChatRamMonitorInnerHtml();
  const st = document.getElementById('ramUnloadStatus');
  if (st) st.innerHTML = `<span style="color:#b45309;font-weight:600;">⏳ Caricamento in RAM in corso: ${escHtml(tags.join(', '))}...</span>`;

  try {
    const resp = await fetch('/api/ai/local-model/load', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ models: tags }),
    });
    const res = await resp.json();
    if (Array.isArray(res.running_ollama_models)) runningOllamaModels = res.running_ollama_models;
    if (res.ram) liveRamInfo = { ...res.ram, running_ollama_models: runningOllamaModels };
    isLoadingModelsInRam = false;
    loadingRamModelNames = [];
    if (context === 'settings') {
      window.openAiSettings('ai');
      const st2 = document.getElementById('ramUnloadStatus');
      if (st2) {
        st2.innerHTML = res.ok
          ? `<span style="color:#15803d;font-weight:600;">Modelli caricati in RAM: ${escHtml((res.loaded || tags).join(', '))}</span>`
          : `<span style="color:#b91c1c;">${escHtml((res.errors || []).join(', ') || 'Errore caricamento')}</span>`;
      }
    } else {
      const chatMonitor2 = document.getElementById('chatRamMonitor');
      if (chatMonitor2) chatMonitor2.innerHTML = renderChatRamMonitorInnerHtml();
    }
    return res;
  } catch (err) {
    isLoadingModelsInRam = false;
    loadingRamModelNames = [];
    if (st) st.innerHTML = `<span style="color:#b91c1c;">Errore: ${escHtml(err.message)}</span>`;
    return { ok: false, error: err.message };
  }
};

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
    await refreshLiveRamInfo();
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
      <div id="liveRamPanel">${renderLiveRamInnerHtml()}</div>
    </div>
  `;
}

function getSelectedChatLocalOllamaModels() {
  const sqlSel = document.getElementById('chatSqlProviderSel');
  const textSel = document.getElementById('chatTextProviderSel');
  const ids = [sqlSel ? sqlSel.value : '', textSel ? textSel.value : ''].filter(Boolean);
  const tags = [];
  const seen = new Set();
  ids.forEach(id => {
    const p = (appSettings.providers || []).find(x => x.id === id);
    if (p && p.kind === 'local' && p.engine === 'ollama' && p.model && !seen.has(p.model)) {
      seen.add(p.model);
      tags.push(p.model);
    }
  });
  return tags;
}

window.activateChatLocalModels = async function() {
  const promptEl = document.getElementById('chatActivationPrompt');
  const tags = getSelectedChatLocalOllamaModels().filter(t => !isOllamaModelInRam(t));
  if (!tags.length) {
    window.updateChatActivationPrompt();
    return;
  }
  isLoadingModelsInRam = true;
  loadingRamModelNames = tags;
  const renderLoadProgress = (idx, curTag, pct, statusText) => {
    if (!promptEl) return;
    promptEl.style.display = 'block';
    promptEl.style.background = '#fffbeb';
    promptEl.style.borderColor = '#fcd34d';
    promptEl.innerHTML = `
      <div style="font-size:0.86rem;font-weight:600;color:#92400e;margin-bottom:6px;">
        ⏳ ${escHtml(statusText)} (${idx}/${tags.length}) — ${pct}%
      </div>
      <div style="width:100%;height:8px;background:#e2e8f0;border-radius:999px;overflow:hidden;margin-bottom:6px;">
        <div style="width:${Math.max(0, Math.min(100, pct))}%;height:100%;background:var(--accent-primary);transition:width 0.25s ease;"></div>
      </div>
      <div style="font-size:0.78rem;color:#78350f;">Modello in caricamento: <strong>${escHtml(curTag)}</strong></div>
    `;
    const chatMonitor = document.getElementById('chatRamMonitor');
    if (chatMonitor) chatMonitor.innerHTML = renderChatRamMonitorInnerHtml();
  };

  const errors = [];
  for (let i = 0; i < tags.length; i++) {
    const tag = tags[i];
    const startPct = Math.round((i / tags.length) * 100);
    renderLoadProgress(i + 1, tag, startPct, `Caricamento in RAM di ${tag}...`);
    const res = await window.loadOllamaModelsInRam([tag], 'chat');
    isLoadingModelsInRam = true;
    if (!res || !res.ok) {
      errors.push((res && res.errors && res.errors.join(', ')) || (res && res.error) || `Errore su ${tag}`);
    }
    const donePct = Math.round(((i + 1) / tags.length) * 100);
    renderLoadProgress(i + 1, tag, donePct, errors.length ? `Errore caricamento ${tag}` : `Caricato ${tag} in RAM`);
  }

  isLoadingModelsInRam = false;
  loadingRamModelNames = [];
  await refreshLiveRamInfo();
  if (errors.length && promptEl) {
    promptEl.style.background = '#fee2e2';
    promptEl.style.borderColor = '#fca5a5';
    promptEl.innerHTML = `<div style="color:#b91c1c;font-weight:600;">Errore attivazione: ${escHtml(errors.join(' | '))}</div>`;
    return;
  }
  window.updateChatActivationPrompt();
};

function renderChatWebStatusBtnHtml() {
  const enabled = Boolean(appSettings.allow_ai_web_search);
  return enabled
    ? `<button type="button" id="chatWebStatusBtn" class="btn-save" onclick="toggleChatWebSearchSetting()">Ricerca Web abilitata</button>`
    : `<button type="button" id="chatWebStatusBtn" class="btn-danger" onclick="toggleChatWebSearchSetting()">Motore disabilitato a ricerca su web</button>`;
}

window.toggleChatWebSearchSetting = async function(forceState = null) {
  const next = forceState === null ? !Boolean(appSettings.allow_ai_web_search) : Boolean(forceState);
  appSettings.allow_ai_web_search = next;
  const cb = document.getElementById('chatSrcWeb');
  if (cb) cb.checked = next;
  const btn = document.getElementById('chatWebStatusBtn');
  if (btn) btn.outerHTML = renderChatWebStatusBtnHtml();
  await persistAppSettings();
};

function isPrimaryForRole(p, roleKey) {
  if (!p) return false;
  const activeIdKey = roleKey === 'sql' ? 'sql_provider_id' : 'text_provider_id';
  return Boolean(appSettings[activeIdKey] && appSettings[activeIdKey] === p.id);
}

function getKindShortLabel(p) {
  return (p && p.kind === 'cloud') ? 'cloud' : 'locale';
}

function formatChatDropdownLabel(p, roleKey) {
  const base = formatProviderLabel(p.name, p.model);
  const kindLabel = getKindShortLabel(p);
  if (isPrimaryForRole(p, roleKey)) {
    return `${base} — Principale (${kindLabel})`;
  }
  return `${base} (${kindLabel})`;
}

function renderChatSelectedTagHtml(providerId, roleKey) {
  const p = (appSettings.providers || []).find(x => x.id === providerId);
  if (!p) return '';
  const kindLabel = getKindShortLabel(p);
  if (isPrimaryForRole(p, roleKey)) {
    return `<strong>Principale</strong> (${kindLabel})`;
  }
  return `(${kindLabel})`;
}

function normModelKey(val) {
  return String(val || '').trim().toLowerCase();
}

function getActiveDownloadForModel(modelIdOrTag, ggufFile = '') {
  const keys = [normModelKey(modelIdOrTag), normModelKey(ggufFile)].filter(Boolean);
  for (const job of Object.values(activeInstallJobs || {})) {
    if (!job || job.done) continue;
    const jk = normModelKey(job.modelTag);
    const jf = normModelKey(job.filename);
    if (keys.some(k => k && (k === jk || k === jf || (jk && k.startsWith(jk)) || (k && jk && jk.startsWith(k))))) {
      return job;
    }
  }
  return null;
}

function getDownloadingAssignedModels() {
  const list = [];
  const seen = new Set();
  const addEntry = (label, percent, finishedNeedsRestart = false) => {
    const key = normModelKey(label);
    if (!key || seen.has(key)) return;
    seen.add(key);
    list.push({ label, percent, finishedNeedsRestart });
  };

  // Check active downloads matching assigned SQL / Text / pending custom models
  const sqlSel = document.getElementById('chatSqlProviderSel');
  const textSel = document.getElementById('chatTextProviderSel');
  const selectedIds = [
    sqlSel ? sqlSel.value : appSettings.sql_provider_id,
    textSel ? textSel.value : appSettings.text_provider_id,
  ].filter(Boolean);

  for (const job of Object.values(activeInstallJobs || {})) {
    if (!job || job.done) continue;
    const jobTag = normModelKey(job.modelTag || job.filename);
    const isPendingAssigned = Boolean(
      appSettings.pending_custom_models &&
      Object.keys(appSettings.pending_custom_models).some(k => {
        const nk = normModelKey(k);
        return nk && jobTag && (nk === jobTag || nk.includes(jobTag) || jobTag.includes(nk));
      })
    );
    const isSelectedProv = selectedIds.some(id => {
      const p = (appSettings.providers || []).find(x => x.id === id);
      if (!p || p.kind !== 'local') return false;
      const pm = normModelKey(p.model);
      return pm && jobTag && (pm === jobTag || pm.includes(jobTag) || jobTag.includes(pm));
    });
    if (isPendingAssigned || isSelectedProv || job.assigned) {
      addEntry(job.modelLabel || job.modelTag || job.filename || 'modello locale', job.percent, false);
    }
  }

  // Also check pending_custom_models not yet installed/detected
  const pendingMap = appSettings.pending_custom_models || {};
  Object.entries(pendingMap).forEach(([modelKey, info]) => {
    if (!info || !info.assignment || info.assignment === 'none') return;
    const isDetected = (discoveredLocalModels || []).some(d => {
      const dm = normModelKey(d.model);
      const nk = normModelKey(modelKey);
      return dm && nk && (dm === nk || dm.startsWith(nk + '-') || (info.ollama_tag && dm === normModelKey(info.ollama_tag)));
    });
    if (isDetected) return;
    const dl = getActiveDownloadForModel(info.ollama_tag || modelKey, info.gguf_file || '');
    if (dl) {
      addEntry(info.label || modelKey, dl.percent, false);
    } else {
      addEntry(info.label || modelKey, null, true);
    }
  });
  return list;
}

function updateHomeDownloadBanner() {
  const banner = document.getElementById('downloadStatusBanner');
  if (!banner) return;
  const active = Object.values(activeInstallJobs || {}).filter(j => j && !j.done);
  if (!active.length) {
    banner.style.display = 'none';
    banner.innerHTML = '';
    return;
  }
  const latest = active[active.length - 1];
  const pct = (latest.percent !== null && latest.percent !== undefined) ? Math.max(0, Math.min(100, Number(latest.percent))) : null;
  const pctText = pct !== null ? `${pct}%` : 'in corso...';
  const countNote = active.length > 1 ? ` (${active.length} download attivi)` : '';
  const trackHtml = pct !== null
    ? `<div class="download-status-track"><div class="download-status-fill" style="width:${pct}%"></div></div>`
    : '';
  banner.style.display = 'flex';
  banner.innerHTML = `
    <span>Download modello locale: <strong>${escHtml(latest.modelLabel || latest.modelTag || latest.filename || 'modello')}</strong> — ${escHtml(pctText)}${countNote}</span>
    <div style="display:flex;align-items:center;gap:8px;">
      ${trackHtml}
      <button type="button" class="btn-danger" style="padding:2px 8px;font-size:0.74rem;" onclick="cancelLocalModelInstall('${escHtml(latest.jobId || '')}')">Ferma</button>
    </div>
  `;
}

window.updateChatActivationPrompt = function() {
  const promptEl = document.getElementById('chatActivationPrompt');
  const sendBtn = document.getElementById('chatSendBtn');
  const sqlSel = document.getElementById('chatSqlProviderSel');
  const textSel = document.getElementById('chatTextProviderSel');
  const sqlTagEl = document.getElementById('chatSqlSelectedTag');
  const textTagEl = document.getElementById('chatTextSelectedTag');
  if (sqlTagEl && sqlSel) sqlTagEl.innerHTML = renderChatSelectedTagHtml(sqlSel.value, 'sql');
  if (textTagEl && textSel) textTagEl.innerHTML = renderChatSelectedTagHtml(textSel.value, 'text');
  if (!promptEl) return;

  const downloadingAssigned = getDownloadingAssignedModels();
  if (downloadingAssigned.length > 0) {
    if (sendBtn) sendBtn.disabled = true;
    const stillDownloading = downloadingAssigned.filter(x => !x.finishedNeedsRestart);
    const needsRestart = downloadingAssigned.filter(x => x.finishedNeedsRestart);
    const parts = [];
    if (stillDownloading.length > 0) {
      const names = stillDownloading.map(x => `${escHtml(x.label)}${x.percent !== null && x.percent !== undefined ? ` (${x.percent}%)` : ''}`).join(', ');
      parts.push(`<strong>Download in corso per modelli assegnati:</strong> ${names}. Attendi il completamento prima di inviare richieste.`);
    }
    if (needsRestart.length > 0) {
      const names = needsRestart.map(x => escHtml(x.label)).join(', ');
      parts.push(`<strong>Modelli assegnati non ancora rilevati dal motore locale:</strong> ${names}. Se il download è terminato e il motore locale (Ollama / LM Studio) richiede un riavvio del PC per rilevarli, riavvia il PC o rilancia il motore.`);
    }
    promptEl.style.display = 'block';
    promptEl.style.background = '#fffbeb';
    promptEl.style.borderColor = '#fcd34d';
    promptEl.innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
        <span style="font-size:0.84rem;color:#92400e;">${parts.join('<br/>')}</span>
        <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;">
          <button type="button" class="btn-std" onclick="openAiSettings('ai')">Impostazioni AI &amp; Provider</button>
          ${renderChatWebStatusBtnHtml()}
        </div>
      </div>
    `;
    return;
  }

  if (sendBtn) sendBtn.disabled = false;
  const selectedTags = getSelectedChatLocalOllamaModels();
  const missingInRam = selectedTags.filter(t => !isOllamaModelInRam(t));
  promptEl.style.display = 'block';
  if (selectedTags.length > 0 && !missingInRam.length) {
    promptEl.style.background = '#dcfce7';
    promptEl.style.borderColor = '#86efac';
    promptEl.innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
        <span style="font-size:0.84rem;color:#166534;font-weight:600;">✅ Modelli in RAM: ${escHtml(selectedTags.join(', '))}</span>
        <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;">
          <button type="button" class="btn-std" onclick="openAiSettings('ai')">Impostazioni AI &amp; Provider</button>
          ${renderChatWebStatusBtnHtml()}
        </div>
      </div>
    `;
    return;
  }
  promptEl.style.background = 'var(--surface-soft)';
  promptEl.style.borderColor = 'var(--border-light)';
  const ramNote = selectedTags.length > 0
    ? `Modelli locali pronti all'avvio automatico su richiesta (${escHtml(selectedTags.join(', '))}).`
    : 'Modalità Cloud attiva (0 GB RAM locale usata).';
  promptEl.innerHTML = `
    <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
      <span style="font-size:0.84rem;color:var(--text);">${ramNote}</span>
      <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;">
        <button type="button" class="btn-std" onclick="openAiSettings('ai')">Impostazioni AI &amp; Provider</button>
        ${renderChatWebStatusBtnHtml()}
      </div>
    </div>
  `;
};

window.onChatProviderChanged = async function() {
  const newTags = getSelectedChatLocalOllamaModels();
  const toUnload = (runningOllamaModels || [])
    .map(m => m.name)
    .filter(name => !newTags.some(t => t.toLowerCase() === String(name || '').toLowerCase()));
  const promptEl = document.getElementById('chatActivationPrompt');

  if (toUnload.length > 0) {
    if (promptEl) {
      promptEl.style.display = 'block';
      promptEl.innerHTML = `<div style="font-weight:600;color:#92400e;">⏳ Spegnimento modelli precedenti dalla RAM: <strong>${escHtml(toUnload.join(', '))}</strong>...</div>`;
    }
    for (const mName of toUnload) {
      try {
        const resp = await fetch('/api/ai/local-model/unload', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ model: mName }),
        });
        const res = await resp.json();
        if (Array.isArray(res.running_ollama_models)) runningOllamaModels = res.running_ollama_models;
      } catch { /* ignore */ }
    }
    await refreshLiveRamInfo();
    const toLoad = newTags.filter(t => !isOllamaModelInRam(t));
    if (toLoad.length > 0) {
      await window.activateChatLocalModels();
      return;
    }
  }
  window.updateChatActivationPrompt();
};

function appendChatHtml(htmlChunk) {
  chatRenderedHtml += htmlChunk;
  const box = document.getElementById('chatMessages');
  if (box) {
    box.style.display = 'flex';
    box.innerHTML = chatRenderedHtml;
    box.scrollTop = box.scrollHeight;
  }
  const mon = document.getElementById('chatRamMonitor');
  if (mon) mon.innerHTML = renderChatRamMonitorInnerHtml();
}

window.endAiChatConversation = function() {
  if (activeAiController) {
    window.stopActiveAiRequest('chat');
  }
  chatHistory = [];
  chatRenderedHtml = '';
  chatIsThinking = false;
  chatStatusText = '';
  pendingChatConfirm = null;
  const box = document.getElementById('chatMessages');
  if (box) {
    box.innerHTML = '';
    box.style.display = 'none';
  }
  const sb = document.getElementById('chatStatusBar');
  if (sb) {
    sb.style.display = 'none';
    sb.innerHTML = '';
  }
  const mon = document.getElementById('chatRamMonitor');
  if (mon) mon.innerHTML = renderChatRamMonitorInnerHtml();
};

window.openAiChat = function(itemKey = null) {
  isAiChatOpen = true;
  if (itemKey) {
    const newCtx = currentItemsMap[itemKey] || null;
    if (!chatFilmContext || (newCtx && newCtx.id !== chatFilmContext.id)) {
      chatFilmContext = newCtx;
    }
  }
  pendingChatConfirm = null;
  const sqlProviders = getProvidersForRole('sql');
  const textProviders = getProvidersForRole('text');

  const hasProviders = sqlProviders.length > 0 || textProviders.length > 0;
  let selectorHtml = '';
  if (!hasProviders) {
    selectorHtml = `
      <div class="sub-panel" style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;">
        <span>Nessun provider AI abilitato. Configuralo prima in <strong>Impostazioni</strong>.</span>
        <button type="button" class="btn-ai" onclick="openAiSettings('ai')">Apri Impostazioni</button>
      </div>
    `;
  } else {
    const activeSqlId = appSettings.sql_provider_id || (sqlProviders[0] && sqlProviders[0].id) || '';
    const activeTextId = appSettings.text_provider_id || (textProviders[0] && textProviders[0].id) || '';
    const sqlOpts = sqlProviders.map(p => {
      const isPrim = isPrimaryForRole(p, 'sql');
      return `<option value="${escHtml(p.id)}" ${p.id === activeSqlId ? 'selected' : ''} ${isPrim ? 'style="font-weight:700;"' : ''}>${escHtml(formatChatDropdownLabel(p, 'sql'))}</option>`;
    }).join('');
    const textOpts = textProviders.map(p => {
      const isPrim = isPrimaryForRole(p, 'text');
      return `<option value="${escHtml(p.id)}" ${p.id === activeTextId ? 'selected' : ''} ${isPrim ? 'style="font-weight:700;"' : ''}>${escHtml(formatChatDropdownLabel(p, 'text'))}</option>`;
    }).join('');
    selectorHtml = `
      <div class="edit-grid" style="margin-bottom:10px;">
        <div class="edit-field">
          <label for="chatSqlProviderSel">Modello SQL (ricerca)</label>
          <select id="chatSqlProviderSel" onchange="onChatProviderChanged()">${sqlOpts}</select>
          <div id="chatSqlSelectedTag" class="chat-selected-tag">${renderChatSelectedTagHtml(activeSqlId, 'sql')}</div>
        </div>
        <div class="edit-field">
          <label for="chatTextProviderSel">Modello Analisi del testo (risposta)</label>
          <select id="chatTextProviderSel" onchange="onChatProviderChanged()">${textOpts}</select>
          <div id="chatTextSelectedTag" class="chat-selected-tag">${renderChatSelectedTagHtml(activeTextId, 'text')}</div>
        </div>
      </div>
    `;
  }

  const hasTmdb = Boolean((appSettings.tmdb_api_key || '').trim());
  const hasOmdb = Boolean((appSettings.omdb_api_key || '').trim());
  const chatSourcesHtml = hasProviders ? `
    <div style="margin-bottom:8px;padding:7px 10px;border-radius:8px;background:var(--surface-soft);border:1px solid var(--border-light);display:flex;gap:12px;flex-wrap:wrap;align-items:center;font-size:0.82rem;">
      <strong style="color:var(--text);">Sorgenti da interrogare:</strong>
      <label style="display:inline-flex;align-items:center;gap:5px;cursor:pointer;"><input type="checkbox" id="chatSrcMereghetti" checked /> Mereghetti 2011 (fatto male)</label>
      ${hasTmdb ? `<label style="display:inline-flex;align-items:center;gap:5px;cursor:pointer;"><input type="checkbox" id="chatSrcTmdb" /> TMDB</label>` : ''}
      ${hasOmdb ? `<label style="display:inline-flex;align-items:center;gap:5px;cursor:pointer;"><input type="checkbox" id="chatSrcOmdb" /> OMDb</label>` : ''}
      <label style="display:inline-flex;align-items:center;gap:5px;cursor:pointer;"><input type="checkbox" id="chatSrcWeb" ${appSettings.allow_ai_web_search ? 'checked' : ''} onchange="toggleChatWebSearchSetting(this.checked)" /> Ricerca Web online</label>
    </div>
  ` : '';

  const chatBoxInputHtml = hasProviders ? `
    <div id="chatMessages" class="chat-box" style="display:${chatRenderedHtml ? 'flex' : 'none'};">${chatRenderedHtml}</div>
    <div id="chatStatusBar" class="chat-status-bar" style="display:${chatIsThinking ? 'flex' : 'none'};">
      ${chatIsThinking ? `<span id="chatStatusText">${escHtml(chatStatusText || 'Elaborazione in corso...')}</span><button type="button" class="btn-stop" onclick="stopActiveAiRequest('chat')">Interrompi</button>` : ''}
    </div>
    ${chatSourcesHtml}
    <div class="edit-field" style="display:flex;flex-direction:row;gap:8px;">
      <input id="chatInput" type="text" placeholder="Fai una domanda sui film o chiedi un confronto..." onkeydown="if(event.key==='Enter')sendAiChat()" />
      <button type="button" id="chatSendBtn" class="btn-ai" onclick="sendAiChat()">Invia</button>
    </div>
  ` : '';

  const ctxLabel = chatFilmContext
    ? `<p style="font-size:0.88rem;color:#475569;margin:0 0 8px;">Contesto scheda: <strong>${escHtml(chatFilmContext.titolo_it)}</strong> (${escHtml(chatFilmContext.anno || '')})</p>`
    : `<p style="font-size:0.88rem;color:#475569;margin:0 0 8px;">Accesso in sola lettura ai database selezionati.</p>`;

  modalBody.innerHTML = `
    <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;padding-right:38px;">
      <h2 class="modal-title" style="margin:0 0 4px;">Chiedi a AI</h2>
      ${hasProviders ? `<button type="button" class="btn-danger" onclick="endAiChatConversation()">Termina conversazione</button>` : ''}
    </div>
    ${ctxLabel}
    <div id="chatRamMonitor" style="margin-bottom:10px;padding:8px 10px;border-radius:8px;background:#f8fafc;border:1px solid var(--border-light);">${renderChatRamMonitorInnerHtml()}</div>
    ${selectorHtml}
    <div id="chatActivationPrompt" style="display:none;margin-bottom:10px;padding:10px 12px;border-radius:8px;background:#fffbeb;border:1px solid #fcd34d;"></div>
    ${chatBoxInputHtml}
  `;
  modal.classList.add('open');
  const boxEl = document.getElementById('chatMessages');
  if (boxEl && chatRenderedHtml) boxEl.scrollTop = boxEl.scrollHeight;
  window.updateChatActivationPrompt();
  startRamMonitor();
};

mainAskAiBtn.addEventListener('click', () => window.openAiChat(null));

window.sendAiChat = async function() {
  const inp = document.getElementById('chatInput');
  const box = document.getElementById('chatMessages');
  const statusBar = document.getElementById('chatStatusBar');
  const sqlSel = document.getElementById('chatSqlProviderSel');
  const textSel = document.getElementById('chatTextProviderSel');
  const text = inp ? inp.value.trim() : '';
  if (!text || !sqlSel || !textSel) return;

  const downloadingAssigned = getDownloadingAssignedModels();
  if (downloadingAssigned.length > 0) {
    window.updateChatActivationPrompt();
    const names = downloadingAssigned.map(x => `${x.label}${x.percent !== null && x.percent !== undefined ? ` (${x.percent}%)` : ''}`).join(', ');
    appendChatHtml(`<div class="chat-msg ai"><em>Impossibile eseguire la richiesta: i seguenti modelli assegnati sono ancora in scaricamento o non ancora rilevati dal motore locale: <strong>${escHtml(names)}</strong>.</em></div>`);
    return;
  }

  const chatSources = [];
  if (document.getElementById('chatSrcMereghetti')?.checked) chatSources.push('mereghetti');
  if (document.getElementById('chatSrcTmdb')?.checked) chatSources.push('tmdb');
  if (document.getElementById('chatSrcOmdb')?.checked) chatSources.push('omdb');
  const chatWebSearch = Boolean(document.getElementById('chatSrcWeb')?.checked);
  if (!chatSources.length && !chatWebSearch) chatSources.push('mereghetti');

  if (activeAiController) activeAiController.abort();
  activeAiController = new AbortController();
  activeAiRequestId = 'ref-' + Date.now();
  const signal = activeAiController.signal;

  inp.value = '';
  chatHistory.push({ role: 'user', content: text });
  appendChatHtml(`<div class="chat-msg user">${escHtml(text)}</div>`);

  chatIsThinking = true;
  chatStatusText = 'Fase 1: Analisi richiesta (Orchestratore)...';
  if (statusBar) {
    statusBar.style.display = 'flex';
    statusBar.innerHTML = `<span id="chatStatusText">${escHtml(chatStatusText)}</span><button type="button" class="btn-stop" onclick="stopActiveAiRequest('chat')">Interrompi</button>`;
  }

  let polling = true;
  const pollTimer = setInterval(async () => {
    if (!polling || !activeAiRequestId) return;
    try {
      const pr = await fetch('/api/ai/chat-progress?request_id=' + encodeURIComponent(activeAiRequestId));
      const pd = await pr.json();
      if (polling && pd && pd.step) {
        chatStatusText = pd.step;
        const stEl = document.getElementById('chatStatusText');
        if (stEl) stEl.textContent = pd.step;
      }
    } catch { /* ignore transient poll error */ }
  }, 300);

  const hideStatus = () => {
    polling = false;
    clearInterval(pollTimer);
    chatIsThinking = false;
    chatStatusText = '';
    const curSb = document.getElementById('chatStatusBar');
    if (curSb) {
      curSb.style.display = 'none';
      curSb.innerHTML = '';
    }
  };

  try {
    const resp = await fetch('/api/ai/chat-reformulate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        text_provider_id: textSel.value,
        sql_provider_id: sqlSel.value,
        question: text,
        chat_sources: chatSources,
        chat_web_search: chatWebSearch,
        film_id: (chatFilmContext && chatFilmContext.source !== 'tmdb') ? chatFilmContext.id : null,
        request_id: activeAiRequestId,
      }),
      signal,
    });
    const orch = await resp.json();

    if (orch.cancelled) {
      hideStatus();
      activeAiController = null;
      activeAiRequestId = null;
      chatHistory.pop();
      appendChatHtml(`<div class="chat-msg ai"><em>Richiesta interrotta dall'utente.</em></div>`);
      return;
    }

    if (orch.stato === 'chiarimento' && orch.domanda_utente) {
      hideStatus();
      activeAiController = null;
      activeAiRequestId = null;
      chatHistory.push({ role: 'assistant', content: orch.domanda_utente });
      appendChatHtml(`<div class="chat-msg ai"><div class="md-body">${renderSafeMarkdown(orch.domanda_utente)}</div></div>`);
      return;
    }

    // Fase 2 (SQL) -> Fase 3 (Analisi Sintetizzatore)
    const chatResp = await fetch('/api/ai/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        sql_provider_id: sqlSel.value,
        text_provider_id: textSel.value,
        confirmed_question: orch.istruzioni_sql || text,
        original_question: text,
        richiede_calcolo: Boolean(orch.richiede_calcolo),
        cerca_web_se_manca: Boolean(orch.cerca_web_se_manca),
        sorgenti: orch.sorgenti || chatSources,
        chat_sources: chatSources,
        chat_web_search: chatWebSearch,
        messages: chatHistory,
        film_id: (chatFilmContext && chatFilmContext.source !== 'tmdb') ? chatFilmContext.id : null,
        search_source: searchSource,
        tmdb_film: (chatFilmContext && chatFilmContext.source === 'tmdb') ? chatFilmContext : null,
        request_id: activeAiRequestId,
      }),
      signal,
    });
    const data = await chatResp.json();
    hideStatus();
    activeAiController = null;
    activeAiRequestId = null;

    if (data.cancelled) {
      chatHistory.pop();
      appendChatHtml(`<div class="chat-msg ai"><em>Richiesta interrotta dall'utente.</em></div>`);
      return;
    }
    if (!data.ok) {
      appendChatHtml(`<div class="chat-msg ai">Errore: ${escHtml(data.error || 'Impossibile rispondere')}</div>`);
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
      ? data.db_context_summary
      : (dbCount > 0 ? `Basato su ${dbCount} ${dbCount === 1 ? 'scheda' : 'schede'} di mereghetti_full.db` : 'Risposta generale del modello (nessun dato estratto da mereghetti_full.db)');
    const tmdbNote = tmdbCount > 0 ? ` &middot; TMDB: ${tmdbCount} risultati` : '';
    const webSources = Array.isArray(data.web_sources) ? data.web_sources : [];
    const webHtml = webSources.length > 0
      ? `<div class="chat-meta" style="margin-top:6px;"><strong>Fonti Web:</strong> ${webSources.map(s => `<a href="${escHtml(s.url)}" target="_blank" rel="noopener">${escHtml(s.title || s.url)}</a>`).join(' &middot; ')}</div>`
      : '';
    const sqlHtml = data.executed_sql
      ? `<details class="sql-details"><summary>Query eseguita (${dbCount} righe)</summary><code class="sql-code">${escHtml(data.executed_sql)}</code></details>`
      : '';
    appendChatHtml(`<div class="chat-msg ai"><div class="md-body">${renderSafeMarkdown(data.text)}</div><div class="chat-meta">${escHtml(dbNote)}${tmdbNote} &middot; ${escHtml(fb)}</div>${webHtml}${sqlHtml}</div>`);
  } catch (err) {
    hideStatus();
    activeAiController = null;
    activeAiRequestId = null;
    if (err && err.name === 'AbortError') {
      chatHistory.pop();
      appendChatHtml(`<div class="chat-msg ai"><em>Richiesta interrotta dall'utente.</em></div>`);
    } else {
      appendChatHtml(`<div class="chat-msg ai">Errore di rete: ${escHtml(err.message)}</div>`);
    }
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
    const resp = await fetch('/api/ai/chat-extract', {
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
    const extData = await resp.json();
    hideStatus();
    activeAiController = null;
    activeAiRequestId = null;

    if (!extData.ok) {
      const replyEl = document.createElement('div');
      replyEl.className = 'chat-msg ai';
      if (extData.cancelled) {
        chatHistory.pop();
        replyEl.innerHTML = `<em>Richiesta interrotta dall'utente.</em>`;
      } else {
        replyEl.textContent = 'Errore estrazione: ' + (extData.error || 'errore');
      }
      box.appendChild(replyEl);
      box.scrollTop = box.scrollHeight;
      return;
    }

    window._pendingTextOpConfirm = {
      extractId: extData.extract_id,
      textPlan: extData.text_plan,
      finalQuestion,
      sqlProviderId,
      textProviderId,
    };
    const existingTextCard = document.getElementById('chatTextConfirmCard');
    if (existingTextCard) existingTextCard.remove();

    const textConfirmEl = document.createElement('div');
    textConfirmEl.id = 'chatTextConfirmCard';
    textConfirmEl.className = 'chat-msg ai chat-confirm-card';
    textConfirmEl.innerHTML = `
      <div style="font-size:0.84rem;font-weight:700;color:var(--ink-teal);margin-bottom:4px;">2. Conferma operazione sui risultati estratti (${escHtml(String(extData.row_count ?? 0))} risultati)</div>
      <div id="chatTextPlanDisplay" style="font-size:0.92rem;color:#0f172a;margin-bottom:8px;">${escHtml(extData.text_plan)}</div>
      <textarea id="chatTextPlanEdit" rows="2" style="display:none;width:100%;margin-bottom:8px;padding:6px;border:1px solid var(--border-mid);border-radius:6px;">${escHtml(extData.text_plan)}</textarea>
      <div style="display:flex;gap:8px;flex-wrap:wrap;">
        <button type="button" class="btn-save" onclick="confirmTextOperationAndAnswer()">Conferma ed elabora risposta</button>
        <button type="button" class="btn-std" onclick="editTextOperationPlan()">Modifica</button>
        <button type="button" class="btn-cancel" onclick="cancelTextOperationPlan()">Annulla</button>
      </div>
    `;
    box.appendChild(textConfirmEl);
    box.scrollTop = box.scrollHeight;
  } catch (err) {
    hideStatus();
    activeAiController = null;
    activeAiRequestId = null;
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

window.editTextOperationPlan = function() {
  const disp = document.getElementById('chatTextPlanDisplay');
  const ed = document.getElementById('chatTextPlanEdit');
  if (disp && ed) {
    disp.style.display = 'none';
    ed.style.display = 'block';
    ed.focus();
  }
};

window.cancelTextOperationPlan = function() {
  const card = document.getElementById('chatTextConfirmCard');
  if (card) card.remove();
  if (window._pendingTextOpConfirm) {
    chatHistory.pop();
    window._pendingTextOpConfirm = null;
  }
  const box = document.getElementById('chatMessages');
  if (box) {
    box.innerHTML += `<div class="chat-msg ai"><em>Elaborazione dei risultati annullata dall'utente.</em></div>`;
    box.scrollTop = box.scrollHeight;
  }
};

window.confirmTextOperationAndAnswer = async function() {
  const pending = window._pendingTextOpConfirm;
  if (!pending) return;
  const box = document.getElementById('chatMessages');
  const statusBar = document.getElementById('chatStatusBar');
  const ed = document.getElementById('chatTextPlanEdit');
  const confirmedOp = (ed && ed.style.display !== 'none' ? ed.value.trim() : pending.textPlan) || pending.textPlan;
  window._pendingTextOpConfirm = null;

  const card = document.getElementById('chatTextConfirmCard');
  if (card) card.remove();

  if (activeAiController) activeAiController.abort();
  activeAiController = new AbortController();
  activeAiRequestId = 'chat-' + Date.now();
  const signal = activeAiController.signal;

  if (statusBar) {
    statusBar.style.display = 'flex';
    statusBar.innerHTML = `<span id="chatStatusText">Analisi dei risultati estratti in corso...</span><button type="button" class="btn-stop" onclick="stopActiveAiRequest('chat')">Interrompi</button>`;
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
        extract_id: pending.extractId,
        confirmed_text_operation: confirmedOp,
        sql_provider_id: pending.sqlProviderId,
        text_provider_id: pending.textProviderId,
        confirmed_question: pending.finalQuestion,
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
      ? data.db_context_summary
      : (dbCount > 0 ? `Basato su ${dbCount} ${dbCount === 1 ? 'scheda' : 'schede'} di mereghetti_full.db` : 'Risposta generale del modello (nessun dato estratto da mereghetti_full.db)');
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
  const matchesModel = (p) => {
    if (!p || p.kind !== 'local') return false;
    const pm = String(p.model || '').toLowerCase();
    if (!pm) return false;
    if (cid && (pm === cid || pm.startsWith(cid + '-'))) return true;
    if (ctag && pm === ctag) return true;
    if (cgguf && pm.includes(cgguf)) return true;
    return false;
  };
  return (discoveredLocalModels || []).some(matchesModel) || (appSettings.providers || []).some(matchesModel);
}

function renderInstallStatusBoxHtml() {
  if (!activeInstallJob) return '';
  const j = activeInstallJob;
  if (j.done && !j.ok) {
    if (j.cancelled) {
      return `<div style="padding:8px 12px;border-radius:8px;background:#fef3c7;border:1px solid #fcd34d;color:#92400e;font-weight:600;">${escHtml(j.error || j.message || 'Download interrotto.')}</div>`;
    }
    return `<div style="padding:8px 12px;border-radius:8px;background:#fee2e2;border:1px solid #fca5a5;color:#b91c1c;">${escHtml(j.error || j.message || 'Errore installazione')}</div>`;
  }
  const barHtml = (j.percent !== null && j.percent !== undefined)
    ? `<div style="margin-top:6px;width:100%;height:8px;background:#e2e8f0;border-radius:999px;overflow:hidden;"><div style="width:${Math.max(0, Math.min(100, Number(j.percent)))}%;height:100%;background:var(--accent-primary);transition:width 0.2s ease;"></div></div>`
    : '';
  const stopBtnHtml = (!j.done && j.jobId)
    ? `<button type="button" class="btn-danger" data-keep-enabled="1" style="padding:4px 10px;font-size:0.78rem;white-space:nowrap;" onclick="cancelLocalModelInstall()">Ferma download</button>`
    : '';
  const bg = j.done && j.ok ? '#dcfce7' : '#f1f5f9';
  const border = j.done && j.ok ? '#86efac' : '#cbd5e1';
  const color = j.done && j.ok ? '#166534' : '#0f172a';
  return `
    <div style="padding:8px 12px;border-radius:8px;background:${bg};border:1px solid ${border};color:${color};font-weight:600;">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
        <span>${escHtml(j.message)}</span>
        ${stopBtnHtml}
      </div>
      ${barHtml}
    </div>
  `;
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
      <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
        <button type="button" id="rescanBtn" class="btn-std" onclick="rescanLocalModels()">Rilancia scansione</button>
        <span id="rescanStatus" style="font-size:0.84rem;color:#475569;"></span>
      </div>
    </div>
  `;
}

function getProviderAssignedRoleLabel(p) {
  const enSql = isProviderEnabledForRole(p, 'sql');
  const enText = isProviderEnabledForRole(p, 'text');
  const rawRole = (p.role || 'both').toLowerCase();
  const hasSql = enSql && (rawRole === 'sql' || rawRole === 'both');
  const hasText = enText && (rawRole === 'text' || rawRole === 'both');
  if (hasSql && hasText) return 'Entrambi';
  if (hasSql) return 'SQL';
  if (hasText) return 'Analisi del testo';
  if (rawRole === 'sql') return 'SQL';
  if (rawRole === 'text') return 'Analisi del testo';
  return 'Entrambi';
}

function renderCurrentSetupSummaryHtml() {
  const allProviders = appSettings.providers || [];
  const setupModeLabel = appSettings.setup_mode === 'custom' ? 'Personalizzato' : 'Consigliato';
  const configured = allProviders.filter(p => {
    const enSql = isProviderEnabledForRole(p, 'sql');
    const enText = isProviderEnabledForRole(p, 'text');
    return enSql || enText || p.id === appSettings.sql_provider_id || p.id === appSettings.text_provider_id;
  });

  const rows = [];
  configured.forEach(p => {
    const roleLabel = getProviderAssignedRoleLabel(p);
    const primSql = appSettings.sql_provider_id === p.id;
    const primText = appSettings.text_provider_id === p.id;
    const isPrim = primSql || primText;
    let primBadge = '';
    if (primSql && primText) {
      primBadge = '<span class="role-badge role-best"><strong>Principale</strong></span>';
    } else if (primSql) {
      primBadge = '<span class="role-badge role-best"><strong>Principale</strong> (SQL)</span>';
    } else if (primText) {
      primBadge = '<span class="role-badge role-best"><strong>Principale</strong> (Analisi)</span>';
    }
    const kindTag = p.kind === 'cloud' ? 'cloud' : 'locale';
    const dlJob = p.kind === 'local' ? getActiveDownloadForModel(p.model) : null;
    const dlBadge = dlJob
      ? `<span class="role-badge role-warn">Download ${dlJob.percent !== null && dlJob.percent !== undefined ? `${dlJob.percent}%` : 'in corso...'}</span>`
      : '';
    rows.push(`
      <div class="provider-row">
        <div>
          <strong>${escHtml(formatProviderLabel(p.name, p.model))}</strong>
          <small>(${kindTag})</small>
        </div>
        <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;">
          <span class="role-badge ${isPrim ? 'role-ok' : ''}">${escHtml(roleLabel)}</span>
          ${primBadge}
          ${dlBadge}
        </div>
      </div>
    `);
  });

  // Also show any pending custom models assigned while downloading and not yet in providers
  const pendingMap = appSettings.pending_custom_models || {};
  Object.entries(pendingMap).forEach(([modelKey, info]) => {
    if (!info || !info.assignment || info.assignment === 'none') return;
    const alreadyShown = configured.some(p => {
      if (p.kind !== 'local') return false;
      const pm = normModelKey(p.model);
      return pm && (pm === normModelKey(modelKey) || (info.ollama_tag && pm === normModelKey(info.ollama_tag)));
    });
    if (alreadyShown) return;
    const roleLabel = info.role === 'sql' ? 'SQL' : (info.role === 'text' ? 'Analisi del testo' : 'Entrambi');
    const isPrim = info.assignment === 'primary';
    const dlJob = getActiveDownloadForModel(info.ollama_tag || modelKey, info.gguf_file || '');
    const dlBadge = dlJob
      ? `<span class="role-badge role-warn">Download ${dlJob.percent !== null && dlJob.percent !== undefined ? `${dlJob.percent}%` : 'in corso...'}</span>`
      : '<span class="role-badge role-warn">In attesa di rilevamento</span>';
    rows.push(`
      <div class="provider-row">
        <div>
          <strong>${escHtml(info.label || modelKey)}</strong>
          <small>(locale)</small>
        </div>
        <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;">
          <span class="role-badge ${isPrim ? 'role-ok' : ''}">${escHtml(roleLabel)}</span>
          ${isPrim ? '<span class="role-badge role-best"><strong>Principale</strong></span>' : ''}
          ${dlBadge}
        </div>
      </div>
    `);
  });

  const bodyHtml = rows.length
    ? rows.join('')
    : '<p style="font-size:0.84rem;color:#64748b;margin:0;">Nessun modello configurato. Usa <strong>Applica setup consigliato</strong> o <strong>Setup personalizzato</strong>.</p>';

  return `
    <div id="currentSetupPanel" class="sub-panel">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:6px;">
        <h3 style="margin:0;">Setup corrente</h3>
        <span class="role-badge ${appSettings.setup_mode === 'custom' ? 'role-installed' : 'role-ok'}">${setupModeLabel}</span>
      </div>
      ${bodyHtml}
    </div>
  `;
}

function getSetupJudgment(m, primary, gatePassed) {
  if (!gatePassed || !m.fits_hardware) return { label: 'Non usare', cls: 'role-err' };
  if (primary && m.id === primary.id) return { label: 'Consigliato come principale', cls: 'role-best' };
  return { label: 'Consigliato', cls: 'role-ok' };
}

function initCustomSetupSelection(hwData) {
  const rec = (hwData && hwData.recommendation) || {};
  const gate = (hwData && hwData.gate) || { passed: true };
  const allAlts = Array.isArray(rec.alternatives) ? rec.alternatives : [];
  const next = {};
  const seenSqlPrim = { set: false };
  const seenTextPrim = { set: false };
  [rec.sql_primary, rec.sql_alternative, rec.text_primary, rec.text_alternative, ...allAlts].forEach(m => {
    if (!m || !m.id || next[m.id] !== undefined) return;
    const prov = findProviderForCatalogModel(m);
    const roleKey = m.role === 'text' ? 'text' : 'sql';
    const activeId = appSettings[roleKey === 'sql' ? 'sql_provider_id' : 'text_provider_id'];
    if (prov && activeId && prov.id === activeId && isProviderEnabledForRole(prov, roleKey)) {
      if (roleKey === 'sql' && !seenSqlPrim.set) { next[m.id] = 'primary'; seenSqlPrim.set = true; return; }
      if (roleKey === 'text' && !seenTextPrim.set) { next[m.id] = 'primary'; seenTextPrim.set = true; return; }
    }
    if (prov && isProviderEnabledForRole(prov, roleKey)) {
      next[m.id] = 'recommended';
      return;
    }
    const j = getSetupJudgment(m, roleKey === 'sql' ? rec.sql_primary : rec.text_primary, gate.passed);
    if (!Object.keys(customSetupSelection).length && j.label === 'Consigliato come principale') {
      next[m.id] = 'primary';
    } else if (!Object.keys(customSetupSelection).length && j.label === 'Consigliato') {
      next[m.id] = 'recommended';
    } else {
      next[m.id] = 'none';
    }
  });
  customSetupSelection = { ...next, ...customSetupSelection };
}

function getCustomSetupAllEntries() {
  const rec = (hardwareInfo && hardwareInfo.recommendation) || {};
  const allAlts = Array.isArray(rec.alternatives) ? rec.alternatives : [];
  const locals = [];
  const seenKeys = new Set();

  // 1. Catalog models
  [rec.sql_primary, rec.sql_alternative, rec.text_primary, rec.text_alternative, ...allAlts].forEach(m => {
    if (!m || !m.id || seenKeys.has(m.id)) return;
    seenKeys.add(m.id);
    const prov = findProviderForCatalogModel(m);
    const installed = isCatalogModelInstalled(m);
    locals.push({
      key: `cat:${m.id}`,
      modelId: m.id,
      label: m.label,
      subtitle: `${m.quant || ''}, ~${m.size_gb} GB`,
      ollama_tag: m.ollama_tag || m.id,
      gguf_repo: m.gguf_repo || '',
      gguf_file: m.gguf_file || '',
      defaultRole: m.role === 'text' ? 'text' : (m.role === 'sql' ? 'sql' : 'both'),
      installed,
      provider: prov,
      kind: 'local',
    });
  });

  // 2. Extra installed/configured local providers not in catalog
  (appSettings.providers || []).forEach(p => {
    if (p.kind !== 'local') return;
    const alreadyInCatalog = locals.some(e => e.provider && e.provider.id === p.id);
    if (alreadyInCatalog) return;
    const hasScan = Array.isArray(discoveredLocalModels) && discoveredLocalModels.length > 0;
    const installed = !hasScan || discoveredLocalModels.some(d => d.id === p.id || normModelKey(d.model) === normModelKey(p.model));
    locals.push({
      key: `prov:${p.id}`,
      modelId: p.model || p.id,
      label: formatProviderLabel(p.name, p.model),
      subtitle: p.engine || 'locale',
      ollama_tag: p.engine === 'ollama' ? p.model : '',
      gguf_repo: '',
      gguf_file: '',
      defaultRole: (p.role || 'both').toLowerCase(),
      installed,
      provider: p,
      kind: 'local',
    });
  });

  // 3. Cloud providers (always at bottom)
  const clouds = (appSettings.providers || []).filter(p => p.kind !== 'local').map(p => ({
    key: `cloud:${p.id}`,
    modelId: p.model || p.id,
    label: formatProviderLabel(p.name, p.model),
    subtitle: 'cloud',
    defaultRole: (p.role || 'both').toLowerCase(),
    installed: true,
    provider: p,
    kind: 'cloud',
  }));

  return { locals, clouds };
}

function getAssignmentValueForEntry(entry) {
  if (customSetupModelState[entry.key]) return customSetupModelState[entry.key];
  const p = entry.provider;
  if (p) {
    const enSql = isProviderEnabledForRole(p, 'sql');
    const enText = isProviderEnabledForRole(p, 'text');
    const primSql = appSettings.sql_provider_id === p.id;
    const primText = appSettings.text_provider_id === p.id;
    if (primSql && primText) return 'primary:both';
    if (primSql) return 'primary:sql';
    if (primText) return 'primary:text';
    if (enSql && enText) {
      const r = (p.role || 'both').toLowerCase();
      return r === 'sql' ? 'use:sql' : (r === 'text' ? 'use:text' : 'use:both');
    }
    if (enSql) return 'use:sql';
    if (enText) return 'use:text';
    return 'none';
  }
  const pend = (appSettings.pending_custom_models || {})[entry.modelId];
  if (pend && pend.assignment && pend.assignment !== 'none') {
    return `${pend.assignment}:${pend.role || entry.defaultRole || 'both'}`;
  }
  return 'none';
}

function initCustomSetupModelState() {
  const { locals, clouds } = getCustomSetupAllEntries();
  const next = {};
  [...locals, ...clouds].forEach(entry => {
    if (customSetupModelState[entry.key]) {
      next[entry.key] = customSetupModelState[entry.key];
    } else {
      next[entry.key] = getAssignmentValueForEntry(entry);
    }
  });
  customSetupModelState = next;
}

window.enterCustomSetupMode = function() {
  customSetupActive = true;
  customSetupModelState = {};
  initCustomSetupModelState();
  window.openCustomSetupModal();
};

window.exitCustomSetupMode = function() {
  customSetupActive = false;
  setupCustomMode = false;
  window.openAiSettings('ai');
};

window.setCustomSetupAssignment = function(entryKey, value) {
  initCustomSetupModelState();
  const [mode, role] = String(value || 'none').split(':');
  if (mode === 'primary') {
    // Demote any other primary competing for the same role(s)
    Object.keys(customSetupModelState).forEach(k => {
      if (k === entryKey) return;
      const [om, orole] = String(customSetupModelState[k] || 'none').split(':');
      if (om !== 'primary') return;
      const conflicts =
        role === 'both' ||
        orole === 'both' ||
        role === orole;
      if (conflicts) {
        customSetupModelState[k] = `use:${orole || 'both'}`;
      }
    });
  }
  customSetupModelState[entryKey] = value || 'none';
  window.openCustomSetupModal();
};

window.promptUninstallInCustomSetup = function(entryKey) {
  const safeId = entryKey.replace(/[^a-zA-Z0-9_-]/g, '_');
  const box = document.getElementById(`csConfirmUninstall_${safeId}`);
  if (!box) return;
  const { locals } = getCustomSetupAllEntries();
  const entry = locals.find(e => e.key === entryKey);
  if (!entry) return;
  box.style.display = 'block';
  box.innerHTML = `
    <div style="font-size:0.82rem;color:#991b1b;margin-bottom:6px;">
      Attenzione: questa operazione rimuoverà <strong>${escHtml(entry.label)}</strong> <strong>dal PC intero (anche da Ollama / LM Studio)</strong>, non solo da questa app.
    </div>
    <div style="display:flex;gap:6px;flex-wrap:wrap;">
      <button type="button" class="btn-cancel" onclick="document.getElementById('csConfirmUninstall_${safeId}').style.display='none'">Annulla</button>
      <button type="button" class="btn-danger" onclick="uninstallInCustomSetup('${escHtml(entryKey)}')">Conferma rimozione dal PC</button>
    </div>
  `;
};

window.uninstallInCustomSetup = async function(entryKey) {
  const { locals } = getCustomSetupAllEntries();
  const entry = locals.find(e => e.key === entryKey);
  if (!entry) return;
  const prov = entry.provider;
  if (prov && (prov.engine === 'ollama' || prov.engine === 'llama_cpp')) {
    await fetch('/api/ai/local-model/remove', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ engine: prov.engine, model: prov.model, endpoint: prov.endpoint }),
    }).catch(() => {});
  }
  if (prov) {
    const idx = (appSettings.providers || []).findIndex(p => p.id === prov.id);
    if (idx >= 0) {
      const removed = appSettings.providers.splice(idx, 1)[0];
      appSettings.fallback_order = (appSettings.fallback_order || []).filter(id => id !== removed.id);
      if (appSettings.sql_provider_id === removed.id) appSettings.sql_provider_id = '';
      if (appSettings.text_provider_id === removed.id) appSettings.text_provider_id = '';
    }
  }
  discoveredLocalModels = (discoveredLocalModels || []).filter(d => normModelKey(d.model) !== normModelKey(entry.ollama_tag || entry.modelId));
  customSetupModelState[entryKey] = 'none';
  await persistAppSettings();
  window.openCustomSetupModal();
};

window.removeCloudFromCustomSetup = async function(providerId) {
  const idx = (appSettings.providers || []).findIndex(p => p.id === providerId);
  if (idx >= 0) {
    const removed = appSettings.providers.splice(idx, 1)[0];
    appSettings.fallback_order = (appSettings.fallback_order || []).filter(id => id !== removed.id);
    if (appSettings.sql_provider_id === removed.id) appSettings.sql_provider_id = '';
    if (appSettings.text_provider_id === removed.id) appSettings.text_provider_id = '';
    delete customSetupModelState[`cloud:${providerId}`];
    await persistAppSettings();
  }
  window.openCustomSetupModal();
};

window.installFromCustomSetup = async function(entryKey) {
  const { locals } = getCustomSetupAllEntries();
  const entry = locals.find(e => e.key === entryKey);
  if (!entry) return;
  const ollamaReachable = (localEnginesStatus || []).some(e => e.id === 'ollama' && e.reachable);
  if (ollamaReachable && entry.ollama_tag) {
    await window.installLocalModel('ollama', entry.ollama_tag, entry.defaultRole || 'both', '', '', entry.label);
  } else if (entry.gguf_repo && entry.gguf_file) {
    const url = `https://huggingface.co/${entry.gguf_repo}/resolve/main/${entry.gguf_file}`;
    await window.installLocalModel('llama_cpp', entry.ollama_tag || entry.modelId, entry.defaultRole || 'both', url, entry.gguf_file, entry.label);
  }
};

window.addCloudProviderFromCustomSetup = async function() {
  const presetKey = document.getElementById('csAddCloudPreset')?.value || 'gemini';
  const apiKey = document.getElementById('csAddCloudKey')?.value.trim() || '';
  const statusEl = document.getElementById('csCloudAddStatus');
  const btn = document.getElementById('csAddCloudBtn');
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
      role: 'both',
      enabled: true,
      enabled_sql: true,
      enabled_text: true,
    });
    appSettings.fallback_order.push(id);
    customSetupModelState[`cloud:${id}`] = 'use:both';
  });
  await persistAppSettings();
  window.openCustomSetupModal();
  const stAfter = document.getElementById('csCloudAddStatus');
  if (stAfter) stAfter.innerHTML = `<span style="color:#15803d;font-weight:600;">Chiave API validata: ${modelsToAdd.length} modell${modelsToAdd.length === 1 ? 'o aggiunto' : 'i aggiunti'} all'elenco sopra.</span>`;
};

function renderCustomSetupSelectHtml(entryKey, currentVal) {
  const opts = [
    ['none', 'Non usare'],
    ['use:sql', 'Usare — SQL'],
    ['use:text', 'Usare — Analisi del testo'],
    ['use:both', 'Usare — Entrambi'],
    ['primary:sql', 'Principale — SQL'],
    ['primary:text', 'Principale — Analisi del testo'],
    ['primary:both', 'Principale — Entrambi'],
  ];
  return `<select class="custom-setup-select" onchange="setCustomSetupAssignment('${escHtml(entryKey)}', this.value)">${opts.map(([v, label]) => `<option value="${v}" ${currentVal === v ? 'selected' : ''}>${label}</option>`).join('')}</select>`;
}

function updateCustomSetupDownloadBadges() {
  if (!customSetupActive) return;
  const { locals } = getCustomSetupAllEntries();
  locals.forEach(entry => {
    const safeId = entry.key.replace(/[^a-zA-Z0-9_-]/g, '_');
    const badge = document.getElementById(`csDlBadge_${safeId}`);
    const fill = document.getElementById(`csDlFill_${safeId}`);
    if (!badge && !fill) return;
    const dlJob = getActiveDownloadForModel(entry.ollama_tag || entry.modelId, entry.gguf_file);
    if (!dlJob) return;
    const pct = (dlJob.percent !== null && dlJob.percent !== undefined) ? `${dlJob.percent}%` : 'in corso...';
    if (badge) badge.textContent = `Download ${pct}`;
    if (fill && dlJob.percent !== null && dlJob.percent !== undefined) {
      fill.style.width = `${Math.max(0, Math.min(100, Number(dlJob.percent)))}%`;
    }
  });
}

window.openCustomSetupModal = function() {
  customSetupActive = true;
  isAiChatOpen = false;
  initCustomSetupModelState();
  const { locals, clouds } = getCustomSetupAllEntries();
  const ollamaReachable = (localEnginesStatus || []).some(e => e.id === 'ollama' && e.reachable);

  const localRowsHtml = locals.length ? locals.map(entry => {
    const safeId = entry.key.replace(/[^a-zA-Z0-9_-]/g, '_');
    const dlJob = getActiveDownloadForModel(entry.ollama_tag || entry.modelId, entry.gguf_file);
    let statusCtrlHtml = '';
    if (entry.installed) {
      statusCtrlHtml = `
        <span class="role-badge role-installed-gray">Installato</span>
        <button type="button" class="btn-danger" onclick="promptUninstallInCustomSetup('${escHtml(entry.key)}')">Disinstalla</button>
      `;
    } else if (dlJob) {
      const pct = (dlJob.percent !== null && dlJob.percent !== undefined) ? `${dlJob.percent}%` : 'in corso...';
      statusCtrlHtml = `<span id="csDlBadge_${safeId}" class="role-badge role-warn cs-dl-badge" data-dl-key="${escHtml(entry.key)}">Download ${escHtml(pct)}</span>`;
    } else if (ollamaReachable || (entry.gguf_repo && entry.gguf_file)) {
      statusCtrlHtml = `<button type="button" class="btn-ai" onclick="installFromCustomSetup('${escHtml(entry.key)}')">Installa</button>`;
    } else {
      statusCtrlHtml = `<span class="role-badge">Non installato</span>`;
    }
    const val = customSetupModelState[entry.key] || 'none';
    const dlBarHtml = dlJob && dlJob.percent !== null && dlJob.percent !== undefined
      ? `<div class="download-status-track" style="width:100%;margin-top:4px;"><div id="csDlFill_${safeId}" class="download-status-fill" style="width:${Math.max(0, Math.min(100, Number(dlJob.percent)))}%"></div></div>`
      : '';
    return `
      <div class="provider-row" style="flex-wrap:wrap;">
        <div style="min-width:180px;flex:1;">
          <strong>${escHtml(entry.label)}</strong>
          <small style="margin-left:4px;">(${escHtml(entry.subtitle)})</small>
        </div>
        <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
          ${statusCtrlHtml}
          ${renderCustomSetupSelectHtml(entry.key, val)}
        </div>
        ${dlBarHtml}
        <div id="csConfirmUninstall_${safeId}" style="display:none;width:100%;margin-top:6px;padding:8px 10px;border-radius:8px;background:#fef2f2;border:1px solid #fecaca;"></div>
      </div>
    `;
  }).join('') : '<p style="font-size:0.84rem;color:#64748b;margin:4px 0;">Nessun modello locale disponibile.</p>';

  const cloudRowsHtml = clouds.length ? clouds.map(entry => {
    const val = customSetupModelState[entry.key] || 'none';
    return `
      <div class="provider-row" style="flex-wrap:wrap;">
        <div style="min-width:180px;flex:1;">
          <strong>${escHtml(entry.label)}</strong>
          <small style="margin-left:4px;">(cloud)</small>
        </div>
        <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
          <span class="role-badge role-ok">Chiave API attiva</span>
          <button type="button" class="btn-danger" onclick="removeCloudFromCustomSetup('${escHtml(entry.provider.id)}')">Rimuovi chiave</button>
          ${renderCustomSetupSelectHtml(entry.key, val)}
        </div>
      </div>
    `;
  }).join('') : '<p style="font-size:0.84rem;color:#64748b;margin:4px 0;">Nessun modello cloud configurato. Aggiungi una chiave API qui sotto.</p>';

  modalBody.innerHTML = `
    <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;padding-right:38px;">
      <h2 class="modal-title" style="margin:0 0 4px;">Setup personalizzato</h2>
      <button type="button" class="btn-std" onclick="exitCustomSetupMode()">← Torna a Impostazioni AI</button>
    </div>
    <p style="font-size:0.84rem;color:#475569;margin:0 0 10px;">
      Scegli quali modelli usare (anche mentre un modello locale è in download) e assegna <strong>Usare</strong>, <strong>Non usare</strong> o <strong>Principale</strong> per SQL, Analisi del testo o entrambi.
    </p>
    <div id="localInstallStatus" style="margin:0 0 10px;font-size:0.84rem;color:#334155;">${renderInstallStatusBoxHtml()}</div>
    <div class="sub-panel">
      <div class="custom-setup-section-title" style="margin-top:0;">Modelli locali</div>
      ${localRowsHtml}
      <div class="custom-setup-section-title">Modelli cloud</div>
      ${cloudRowsHtml}
    </div>
    <div class="sub-panel">
      <h3>Aggiungi provider</h3>
      <div class="edit-grid">
        <div class="edit-field">
          <label for="csAddCloudPreset">Provider</label>
          <select id="csAddCloudPreset">
            <option value="gemini">Gemini (Google)</option>
            <option value="openai">ChatGPT (OpenAI)</option>
            <option value="anthropic">Claude (Anthropic)</option>
          </select>
        </div>
        <div class="edit-field">
          <label for="csAddCloudKey">API Key</label>
          <input id="csAddCloudKey" type="password" placeholder="Incolla qui la tua API Key..." />
        </div>
      </div>
      <button type="button" id="csAddCloudBtn" class="btn-ai" style="margin-top:10px;" onclick="addCloudProviderFromCustomSetup()">Rileva modelli e aggiungi</button>
      <div id="csCloudAddStatus" style="margin-top:8px;font-size:0.84rem;color:#475569;"></div>
    </div>
    <div class="modal-footer">
      <button type="button" class="btn-cancel" onclick="exitCustomSetupMode()">Annulla</button>
      <button type="button" class="btn-save" onclick="saveCustomSetup()">Salva impostazioni e applica setup personalizzato</button>
    </div>
  `;
  modal.classList.add('open');
};

window.saveCustomSetup = async function() {
  initCustomSetupModelState();
  const { locals, clouds } = getCustomSetupAllEntries();

  let newSqlPrimId = '';
  let newTextPrimId = '';
  const pendingCustom = {};

  // Reset all existing providers before applying explicit selections
  (appSettings.providers || []).forEach(p => {
    p.enabled = false;
    p.enabled_sql = false;
    p.enabled_text = false;
  });

  [...locals, ...clouds].forEach(entry => {
    const raw = customSetupModelState[entry.key] || 'none';
    if (raw === 'none') return;
    const [mode, role] = raw.split(':');
    const effRole = role || entry.defaultRole || 'both';
    const prov = entry.provider;
    if (prov) {
      prov.enabled = true;
      prov.role = effRole;
      prov.enabled_sql = (effRole === 'sql' || effRole === 'both');
      prov.enabled_text = (effRole === 'text' || effRole === 'both');
      if (mode === 'primary') {
        if (effRole === 'sql' || effRole === 'both') newSqlPrimId = prov.id;
        if (effRole === 'text' || effRole === 'both') newTextPrimId = prov.id;
      }
    } else if (entry.kind === 'local') {
      // Model assigned while not yet installed / still downloading
      pendingCustom[entry.modelId] = {
        assignment: mode,
        role: effRole,
        label: entry.label,
        ollama_tag: entry.ollama_tag || entry.modelId,
        gguf_file: entry.gguf_file || '',
      };
    }
  });

  appSettings.setup_mode = 'custom';
  appSettings.pending_custom_models = pendingCustom;
  if (newSqlPrimId) appSettings.sql_provider_id = newSqlPrimId;
  else {
    const firstSql = (appSettings.providers || []).find(p => isProviderEnabledForRole(p, 'sql'));
    appSettings.sql_provider_id = firstSql ? firstSql.id : '';
  }
  if (newTextPrimId) appSettings.text_provider_id = newTextPrimId;
  else {
    const firstText = (appSettings.providers || []).find(p => isProviderEnabledForRole(p, 'text'));
    appSettings.text_provider_id = firstText ? firstText.id : '';
  }
  appSettings.fallback_order = (appSettings.providers || []).map(p => p.id);
  customSetupActive = false;
  setupCustomMode = false;
  await persistAppSettings();
  window.openAiSettings('ai');
};

function renderRecommendedSetupHtml(hwData, engines) {
  const gate = (hwData && hwData.gate) || { passed: true };
  if (!gate.passed && !setupCustomMode) {
    return `
      <div id="setupAssistantPanel" class="sub-panel">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:6px;">
          <h3 style="margin:0;">Setup consigliato</h3>
          <button type="button" class="btn-std" onclick="enterCustomSetupMode()">Setup personalizzato</button>
        </div>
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
  if (setupCustomMode) initCustomSetupSelection(hwData);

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
        : (setupCustomMode ? '' : '<span class="role-badge">Non installato</span>');

      let actionBadgeOrBtn = '';
      let installBtn = '';
      if (setupCustomMode) {
        const cState = customSetupSelection[m.id] || 'none';
        const btnCls = cState === 'primary' ? 'btn-save' : (cState === 'recommended' ? 'btn-ai' : 'btn-std');
        const btnLabel = cState === 'primary' ? 'Usa: Principale' : (cState === 'recommended' ? 'Usa: Consigliato' : 'Usa: Non usare');
        actionBadgeOrBtn = `<button type="button" class="${btnCls}" data-keep-enabled="1" onclick="cycleCustomModelState('${escHtml(m.id)}', '${escHtml(roleKey)}')">${btnLabel}</button>`;
      } else {
        actionBadgeOrBtn = `<span class="role-badge ${j.cls}">${j.label}</span>`;
        installBtn = (!installed && j.label !== 'Non usare')
          ? (ollamaReachable
              ? `<button type="button" class="btn-ai" ${busy ? 'disabled' : ''} onclick="installLocalModel('ollama', '${escHtml(m.ollama_tag)}', '${escHtml(m.role)}')">Installa con Ollama</button>`
              : (m.gguf_repo && m.gguf_file
                  ? `<button type="button" class="btn-std" ${busy ? 'disabled' : ''} onclick="installLocalModel('llama_cpp', '${escHtml(m.ollama_tag)}', '${escHtml(m.role)}', 'https://huggingface.co/${escHtml(m.gguf_repo)}/resolve/main/${escHtml(m.gguf_file)}', '${escHtml(m.gguf_file)}')">Scarica GGUF</button>`
                  : ''))
          : '';
      }
      return `
        <div class="provider-row">
          <div>
            <strong>${escHtml(m.label)}</strong>
            <small>(${escHtml(m.quant || '')}, ~${escHtml(m.size_gb)} GB)</small>
            ${m.note ? `<div style="font-size:0.78rem;color:#475569;">${escHtml(m.note)}</div>` : ''}
          </div>
          <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
            ${statusBadge}
            ${actionBadgeOrBtn}
            ${installBtn}
          </div>
        </div>
      `;
    }).join('');
  };

  const panelTitle = setupCustomMode ? 'Setup personalizzato' : 'Setup consigliato';
  const footerControls = setupCustomMode
    ? `
      <span style="font-size:0.8rem;color:#475569;">Clicca su <strong>Usa</strong> per scegliere Principale (max 1 per categoria), Consigliato o Non usare. Puoi salvare anche mentre un modello sta scaricando.</span>
      <div style="display:flex;gap:8px;flex-wrap:wrap;">
        <button type="button" class="btn-std" data-keep-enabled="1" onclick="exitCustomSetupMode()">Torna a Setup consigliato</button>
        <button type="button" class="btn-save" data-keep-enabled="1" onclick="saveCustomSetup()">Salva setup personalizzato</button>
      </div>
    `
    : `
      <span style="font-size:0.8rem;color:#475569;">Attiva i modelli consigliati già installati per SQL e Analisi (chiede conferma prima di scaricare eventuali modelli mancanti).</span>
      <div style="display:flex;gap:8px;flex-wrap:wrap;">
        <button type="button" class="btn-std" ${busy ? 'disabled' : ''} onclick="enterCustomSetupMode()">Setup personalizzato</button>
        <button type="button" class="btn-ai" ${busy ? 'disabled' : ''} onclick="applyRecommendedSetup()">Applica setup consigliato</button>
      </div>
    `;

  return `
    <div id="setupAssistantPanel" class="sub-panel">
      <h3>${panelTitle}</h3>
      <div id="localInstallStatus" style="margin:0 0 10px;font-size:0.84rem;color:#334155;">${renderInstallStatusBoxHtml()}</div>
      <h4 style="margin:6px 0;font-size:0.92rem;color:#1e293b;">SQL (riformulazione + generazione query)</h4>
      ${renderRoleList('sql', rec.sql_primary, rec.sql_alternative)}
      <h4 style="margin:12px 0 6px;font-size:0.92rem;color:#1e293b;">Analisi del testo (riassunto e risposta)</h4>
      ${renderRoleList('text', rec.text_primary, rec.text_alternative)}
      <div style="margin-top:12px;padding-top:10px;border-top:1px solid var(--border-light);display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;">
        ${footerControls}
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

function renderModelManagementHtml() {
  const allProviders = appSettings.providers || [];
  const ollamaReachable = (localEnginesStatus || []).some(e => e.id === 'ollama' && e.reachable);
  const seen = new Set();
  const uniqueProviders = [];
  allProviders.forEach((p, idx) => {
    const key = String(p.id || `${p.kind}:${p.model}`).toLowerCase();
    if (seen.has(key)) return;
    seen.add(key);
    uniqueProviders.push({ p, idx });
  });

  const rowsHtml = uniqueProviders.map(({ p, idx }) => {
    const isLocal = p.kind === 'local';
    const hasScan = Array.isArray(discoveredLocalModels) && discoveredLocalModels.length > 0;
    const isInstalled = !isLocal || !hasScan || discoveredLocalModels.some(d => d.id === p.id || String(d.model || '').toLowerCase() === String(p.model || '').toLowerCase());
    const statusOrInstallHtml = isInstalled
      ? '<span class="role-badge role-installed">Installato</span>'
      : (ollamaReachable
          ? `<button type="button" class="btn-ai" onclick="installLocalModel('ollama', '${escHtml(p.model)}', '${escHtml(p.role || 'both')}')">Installa</button>`
          : '');
    const removeHtml = isLocal
      ? (isInstalled ? `<button type="button" class="btn-danger" onclick="promptUninstallLocalProvider(${idx}, 'all')">Disinstalla dal PC</button>` : '')
      : `<button type="button" class="btn-danger" onclick="removeProvider(${idx})">Rimuovi chiave</button>`;

    return `
      <div class="provider-row">
        <div>
          <strong>${escHtml(p.name)}</strong> <small>(${isLocal ? 'Locale' : 'Cloud'} &middot; ${escHtml(p.model)})</small>
        </div>
        <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;">
          ${statusOrInstallHtml}
          ${removeHtml}
        </div>
        <div id="confirmUninstall_all_${idx}" style="display:none;width:100%;margin-top:6px;padding:8px 10px;border-radius:8px;background:#fef2f2;border:1px solid #fecaca;"></div>
      </div>
    `;
  }).join('') || `<p style="font-size:0.86rem;color:#475569;">Nessun modello installato o cloud configurato.</p>`;

  return `
    <div class="sub-panel">
      <h3>Gestione dei modelli</h3>
      ${rowsHtml}
    </div>
  `;
}

window.activateRoleProvider = (activeIdKey, providerId) => {
  appSettings[activeIdKey] = providerId;
  window.openAiSettings('ai');
};

let installCancelRequested = false;

window.cancelLocalModelInstall = async (specificJobId = '') => {
  installCancelRequested = true;
  const targetJob = specificJobId
    ? Object.values(activeInstallJobs || {}).find(j => j && j.jobId === specificJobId)
    : activeInstallJob;
  if (!targetJob || targetJob.done || !targetJob.jobId) return;
  const jobId = targetJob.jobId;
  targetJob.message = 'Interruzione download in corso...';
  if (activeInstallJob && activeInstallJob.jobId === jobId) {
    activeInstallJob = { ...activeInstallJob, message: 'Interruzione download in corso...' };
  }
  const st = document.getElementById('localInstallStatus');
  if (st) st.innerHTML = renderInstallStatusBoxHtml();
  updateHomeDownloadBanner();
  try {
    await fetch('/api/ai/local-model/install/cancel', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ job_id: jobId }),
    });
  } catch { /* ignore */ }
};

window.installLocalModel = async (mode, modelTag, role = 'both', ggufUrl = '', filename = '', modelLabel = '') => {
  installCancelRequested = false;
  const panel = document.getElementById('setupAssistantPanel');
  const setBtnsDisabled = (disabled) => {
    if (!panel) return;
    panel.querySelectorAll('button').forEach(b => {
      if (b.hasAttribute('data-keep-enabled') || b.closest('#localInstallStatus')) return;
      b.disabled = disabled;
    });
  };
  const renderProgress = (fullRefresh = false) => {
    const curSt = document.getElementById('localInstallStatus');
    if (curSt) curSt.innerHTML = renderInstallStatusBoxHtml();
    updateHomeDownloadBanner();
    if (isAiChatOpen) window.updateChatActivationPrompt();
    if (customSetupActive) {
      if (fullRefresh) window.openCustomSetupModal();
      else updateCustomSetupDownloadBadges();
    }
  };

  const jobId = 'inst-' + Date.now();
  const displayLabel = modelLabel || modelTag || filename;
  const jobKey = normModelKey(modelTag || filename || jobId);
  const jobObj = {
    jobId,
    modelTag: modelTag || '',
    filename: filename || '',
    modelLabel: displayLabel,
    message: `Avvio download di ${displayLabel}...`,
    percent: 0,
    done: false,
    ok: true,
    cancelled: false,
    error: '',
  };
  activeInstallJob = jobObj;
  activeInstallJobs[jobKey] = jobObj;
  setBtnsDisabled(true);
  renderProgress(true);
  try {
    const resp = await fetch('/api/ai/local-model/install', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ mode, model: modelTag, gguf_url: ggufUrl, filename, role, job_id: jobId }),
    });
    const res = await resp.json();
    if (!resp.ok || !res.ok) {
      const errObj = { ...jobObj, message: res.error || 'Errore installazione', percent: null, done: true, ok: false, cancelled: false, error: res.error || 'Errore installazione' };
      activeInstallJob = errObj;
      activeInstallJobs[jobKey] = errObj;
      setBtnsDisabled(false);
      renderProgress();
      return { ok: false, cancelled: false };
    }

    if (res.started) {
      return await new Promise((resolve) => {
        const timer = setInterval(async () => {
          try {
            const pr = await fetch('/api/ai/local-model/progress?job_id=' + encodeURIComponent(jobId));
            const pd = await pr.json();
            const updated = {
              ...jobObj,
              message: pd.message || '',
              percent: pd.percent,
              done: Boolean(pd.done),
              ok: Boolean(pd.ok),
              cancelled: Boolean(pd.cancelled),
              error: pd.error || '',
            };
            activeInstallJob = updated;
            activeInstallJobs[jobKey] = updated;
            if (pd.done) {
              clearInterval(timer);
              if (pd.ok) {
                updated.message = pd.message || 'Installazione completata! Aggiornamento modelli locali...';
                updated.percent = 100;
                updateHomeDownloadBanner();
                await window.rescanLocalModels();
                // Apply any pending assignment stored while downloading
                const pendingMap = appSettings.pending_custom_models || {};
                let changedPending = false;
                Object.entries(pendingMap).forEach(([pk, info]) => {
                  if (!info) return;
                  const prov = (appSettings.providers || []).find(p => {
                    if (p.kind !== 'local') return false;
                    const pm = normModelKey(p.model);
                    return pm && (pm === normModelKey(pk) || (info.ollama_tag && pm === normModelKey(info.ollama_tag)));
                  });
                  if (prov) {
                    prov.enabled = true;
                    prov.role = info.role || 'both';
                    prov.enabled_sql = (prov.role === 'sql' || prov.role === 'both');
                    prov.enabled_text = (prov.role === 'text' || prov.role === 'both');
                    if (info.assignment === 'primary') {
                      if (prov.enabled_sql) appSettings.sql_provider_id = prov.id;
                      if (prov.enabled_text) appSettings.text_provider_id = prov.id;
                    }
                    delete pendingMap[pk];
                    changedPending = true;
                  }
                });
                if (changedPending) {
                  appSettings.pending_custom_models = pendingMap;
                  await persistAppSettings();
                }
                if (isAiChatOpen) window.updateChatActivationPrompt();
                if (customSetupActive) window.openCustomSetupModal();
                resolve({ ok: true, cancelled: false });
              } else {
                setBtnsDisabled(false);
                renderProgress();
                resolve({ ok: false, cancelled: Boolean(pd.cancelled) });
              }
              return;
            }
            if (pd.message) {
              renderProgress();
            }
          } catch { /* ignore transient poll error */ }
        }, 500);
      });
    }

    const doneObj = { ...jobObj, message: 'Installazione completata!', percent: 100, done: true, ok: true, cancelled: false, error: '' };
    activeInstallJob = doneObj;
    activeInstallJobs[jobKey] = doneObj;
    renderProgress();
    await window.rescanLocalModels();
    return { ok: true, cancelled: false };
  } catch (err) {
    const errObj = { ...jobObj, message: err.message, percent: null, done: true, ok: false, cancelled: false, error: err.message };
    activeInstallJob = errObj;
    activeInstallJobs[jobKey] = errObj;
    setBtnsDisabled(false);
    renderProgress();
    return { ok: false, cancelled: false };
  }
};

function promptModelInstallConfirmation(m) {
  return new Promise((resolve) => {
    const st = document.getElementById('localInstallStatus');
    if (!st) {
      resolve('skip');
      return;
    }
    const roleLabel = m.role === 'sql' ? 'SQL' : (m.role === 'text' ? 'Analisi del testo' : 'SQL + Analisi');
    st.innerHTML = `
      <div style="padding:10px 12px;border-radius:8px;background:#fffbeb;border:1px solid #fcd34d;color:#78350f;">
        <div style="font-weight:700;margin-bottom:4px;">Conferma download modello consigliato</div>
        <div style="font-size:0.84rem;margin-bottom:8px;">
          Il modello <strong>${escHtml(m.label)}</strong> (${escHtml(roleLabel)}, ~${escHtml(m.size_gb)} GB) non è installato sul PC. Vuoi scaricarlo e installarlo ora?
        </div>
        <div style="display:flex;gap:6px;flex-wrap:wrap;">
          <button type="button" class="btn-ai" data-keep-enabled="1" id="confirmSetupInstallBtn">Scarica e installa</button>
          <button type="button" class="btn-std" data-keep-enabled="1" id="confirmSetupSkipBtn">Salta questo modello</button>
          <button type="button" class="btn-cancel" data-keep-enabled="1" id="confirmSetupCancelBtn">Annulla setup</button>
        </div>
      </div>
    `;
    const cleanup = (choice) => {
      st.innerHTML = '';
      resolve(choice);
    };
    const bInstall = document.getElementById('confirmSetupInstallBtn');
    const bSkip = document.getElementById('confirmSetupSkipBtn');
    const bCancel = document.getElementById('confirmSetupCancelBtn');
    if (bInstall) bInstall.onclick = () => cleanup('install');
    if (bSkip) bSkip.onclick = () => cleanup('skip');
    if (bCancel) bCancel.onclick = () => cleanup('cancel');
  });
}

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
  const candidates = [rec.sql_primary, rec.sql_alternative, rec.text_primary, rec.text_alternative].filter(Boolean);
  const eligible = gate.passed ? candidates.filter(m => Boolean(m.fits_hardware)) : [];

  // Se tutto è "Non usare" (o gate non superato), non attiva nulla: disattiva i modelli locali.
  if (!eligible.length) {
    (appSettings.providers || []).forEach(p => {
      if (p.kind === 'local') {
        p.enabled = false;
        p.enabled_sql = false;
        p.enabled_text = false;
      }
    });
    const isLocalOrDisabled = (id) => {
      if (!id) return false;
      const p = (appSettings.providers || []).find(x => x.id === id);
      return !p || p.kind === 'local' || !p.enabled;
    };
    if (isLocalOrDisabled(appSettings.sql_provider_id)) appSettings.sql_provider_id = '';
    if (isLocalOrDisabled(appSettings.text_provider_id)) appSettings.text_provider_id = '';
    await persistAppSettings();
    activeInstallJob = {
      jobId: 'setup-none-' + Date.now(),
      message: 'Tutti i modelli consigliati risultano "Non usare" per questo hardware: nessun modello attivato e modelli locali disattivati.',
      percent: null,
      done: true,
      ok: false,
      cancelled: true,
      error: 'Tutti i modelli consigliati risultano "Non usare" per questo hardware: nessun modello attivato e modelli locali disattivati.',
    };
    window.openAiSettings('ai');
    return;
  }

  const ollamaReachable = (localEnginesStatus || []).some(e => e.id === 'ollama' && e.reachable);
  installCancelRequested = false;

  for (const m of eligible) {
    if (!isCatalogModelInstalled(m)) {
      const canDownload = ollamaReachable || (m.gguf_repo && m.gguf_file);
      if (!canDownload) continue;
      const choice = await promptModelInstallConfirmation(m);
      if (choice === 'cancel') {
        activeInstallJob = {
          jobId: 'setup-cancel-' + Date.now(),
          message: 'Setup consigliato annullato dall\'utente.',
          percent: null,
          done: true,
          ok: false,
          cancelled: true,
          error: 'Setup consigliato annullato dall\'utente.',
        };
        const st = document.getElementById('localInstallStatus');
        if (st) st.innerHTML = renderInstallStatusBoxHtml();
        return;
      }
      if (choice === 'skip') continue;
      let dlRes = null;
      if (ollamaReachable) {
        dlRes = await window.installLocalModel('ollama', m.ollama_tag, m.role);
      } else if (m.gguf_repo && m.gguf_file) {
        const url = `https://huggingface.co/${m.gguf_repo}/resolve/main/${m.gguf_file}`;
        dlRes = await window.installLocalModel('llama_cpp', m.ollama_tag, m.role, url, m.gguf_file);
      }
      if ((dlRes && dlRes.cancelled) || installCancelRequested) {
        return;
      }
    }
  }

  // Disattiva prima tutti i modelli locali, poi attiva solo principale + consigliati per ruolo (Cloud con API resta sempre)
  const sqlP = (rec.sql_primary && rec.sql_primary.fits_hardware) ? findProviderForCatalogModel(rec.sql_primary) : null;
  const sqlA = (rec.sql_alternative && rec.sql_alternative.fits_hardware) ? findProviderForCatalogModel(rec.sql_alternative) : null;
  const txtP = (rec.text_primary && rec.text_primary.fits_hardware) ? findProviderForCatalogModel(rec.text_primary) : null;
  const txtA = (rec.text_alternative && rec.text_alternative.fits_hardware) ? findProviderForCatalogModel(rec.text_alternative) : null;

  (appSettings.providers || []).forEach(p => {
    if (p.kind === 'local') {
      p.enabled = false;
      p.enabled_sql = false;
      p.enabled_text = false;
    }
  });
  [sqlP, sqlA].forEach(p => { if (p) { p.enabled_sql = true; p.enabled = true; } });
  [txtP, txtA].forEach(p => { if (p) { p.enabled_text = true; p.enabled = true; } });

  const chosenSql = sqlP || sqlA;
  const chosenText = txtP || txtA;
  const keepCloudIfValid = (id, roleKey) => {
    if (!id) return '';
    const p = (appSettings.providers || []).find(x => x.id === id);
    return (p && p.kind !== 'local' && isProviderEnabledForRole(p, roleKey)) ? p.id : '';
  };
  appSettings.setup_mode = 'recommended';
  setupCustomMode = false;
  appSettings.sql_provider_id = chosenSql ? chosenSql.id : keepCloudIfValid(appSettings.sql_provider_id, 'sql');
  appSettings.text_provider_id = chosenText ? chosenText.id : keepCloudIfValid(appSettings.text_provider_id, 'text');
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

  const guideBlockHtml = currentKey
    ? `
      <div style="margin-top:8px;">
        <button type="button" class="btn-link" style="font-size:0.84rem;padding:0;" onclick="toggleApiKeyGuide('${context}', '${kind}')">Info: come ottenere la chiave ${title}</button>
        <div id="apiKeyGuide_${context}_${kind}" style="display:none;">${guideHtml}</div>
      </div>
    `
    : guideHtml;

  const saveBtnId = `saveKeyBtn_${context}_${kind}`;
  const saveBtnHtml = currentKey
    ? `<button type="button" id="${saveBtnId}" class="btn-save" style="display:none;" onclick="saveApiKeyFromCard('${kind}', '${inputId}', '${context}')">Aggiorna chiave ${title}</button>`
    : `<button type="button" id="${saveBtnId}" class="btn-save" onclick="saveApiKeyFromCard('${kind}', '${inputId}', '${context}')">Salva chiave ${title}</button>`;

  return `
    <div class="sub-panel">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:8px;">
        <h3 style="margin:0;">${title}</h3>
        <span class="role-badge ${currentKey ? 'role-ok' : ''}">${currentKey ? 'Chiave configurata' : 'Non configurata'}</span>
      </div>
      <div class="edit-field">
        <label for="${inputId}">${labelText}</label>
        <input id="${inputId}" type="password" value="${escHtml(appSettings[keyField] || '')}" placeholder="${placeholderText}" oninput="onApiKeyInputChange('${kind}', '${context}', this.value)" />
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
  const keyField = kind === 'tmdb' ? 'tmdb_api_key' : 'omdb_api_key';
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
  isAiChatOpen = false;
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
  if (activeSettingsTab === 'ai') {
    startRamMonitor();
  } else {
    stopRamMonitor();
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
  const btn = document.getElementById('rescanBtn');
  const st = document.getElementById('rescanStatus');
  if (btn) {
    btn.disabled = true;
    btn.textContent = 'Scansione in corso...';
  }
  if (st) {
    st.innerHTML = '<span style="color:#b45309;font-weight:600;">⏳ Scansione motori locali (Ollama, LM Studio, Colibri, GGUF) e hardware in corso...</span>';
  }
  try {
    const colUrl = document.getElementById('setColibriUrl')?.value.trim();
    if (colUrl !== undefined) {
      appSettings.local_engines = { ...(appSettings.local_engines || {}), colibri_url: colUrl };
      await fetch('/api/settings', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(appSettings) });
    }
    const r = await fetch('/api/ai/discover');
    const d = await r.json();
    if (d.engines) localEnginesStatus = d.engines;
    if (Array.isArray(d.discovered)) discoveredLocalModels = d.discovered;
    if (Array.isArray(d.running_ollama_models)) runningOllamaModels = d.running_ollama_models;
    if (d.hardware) hardwareInfo = d.hardware;
    const existingIds = new Set(appSettings.providers.map(p => p.id));
    let addedCount = 0;
    for (const m of (d.discovered || [])) {
      if (!existingIds.has(m.id)) {
        appSettings.providers.push({ ...m, enabled: true });
        appSettings.fallback_order.push(m.id);
        addedCount++;
      }
    }
    if (customSetupActive) {
      window.openCustomSetupModal();
    } else {
      window.openAiSettings('ai');
    }
    const stAfter = document.getElementById('rescanStatus');
    if (stAfter) {
      const nowStr = new Date().toLocaleTimeString('it-IT', { hour: '2-digit', minute: '2-digit', second: '2-digit' });
      const totalLocal = (d.discovered || []).length;
      const activeEngines = (d.engines || []).filter(e => e.reachable).map(e => `${e.label} (${e.model_count})`).join(', ') || 'nessuno';
      stAfter.innerHTML = `<span style="color:#15803d;font-weight:600;">✅ Scansione completata (${nowStr}): ${totalLocal} modelli locali rilevati${addedCount ? `, ${addedCount} nuovi aggiunti` : ''} · Motori attivi: ${escHtml(activeEngines)}.</span>`;
    }
  } catch (err) {
    if (btn) {
      btn.disabled = false;
      btn.textContent = 'Rilancia scansione';
    }
    if (st) {
      st.innerHTML = `<span style="color:#b91c1c;font-weight:600;">Errore scansione: ${escHtml(err.message)}</span>`;
    }
  }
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
    discoveredLocalModels = data.discovered_local_models || [];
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
