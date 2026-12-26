const API_ENDPOINTS = Object.freeze({
  startup: '/api/startup',
  settings: '/api/settings',
  search: '/api/search',
  unifiedSearch: '/api/unified-search',
  wikiSearch: '/api/wiki/search',
  tmdbSearch: '/api/tmdb/search',
  tmdbGenres: '/api/tmdb/genres',
  tmdbMovie: '/api/tmdb/movie',
  omdbSearch: '/api/omdb/search',
  imdbSearch: '/api/imdb/search',
  streamingSources: '/api/streaming/sources',
  streamingVerify: '/api/streaming/verify',
  streamingFind: '/api/streaming/find',
  export: '/api/export',
  verifyWiki: '/api/verify-wiki',
  update: '/api/update',
  markVerified: '/api/mark-verified',
  aiChat: '/api/ai/chat',
  aiChatReformulate: '/api/ai/chat-reformulate',
  aiChatProgress: '/api/ai/chat-progress',
  aiCancel: '/api/ai/cancel',
  aiDiscover: '/api/ai/discover',
  aiDiscoverCloud: '/api/ai/discover-cloud',
  aiHardware: '/api/ai/hardware',
  systemRam: '/api/system/ram',
  appUpdateCheck: '/api/app-update/check',
  appUpdateProgress: '/api/app-update/progress',
  appUpdateInstall: '/api/app-update/install',
  appUpdateStageOnExit: '/api/app-update/stage-on-exit',
  appUninstall: '/api/app/uninstall',
});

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
  setup_mode: 'recommended',
  pending_custom_models: {},
  local_engines: { colibri_url: '' },
  context_length: 0,
  tmdb_api_key: '',
  omdb_api_key: '',
  allow_ai_web_search: false,
};
let settingsLoadedFromServer = false;
let startupReadyPromise = null;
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

window.checkFilmStreamingOnCard = async function(ev, itemKey) {
  if (ev) ev.stopPropagation();
  const f = currentItemsMap[itemKey];
  const slot = document.getElementById(`cardStream_${itemKey}`);
  if (!f || !slot) return;
  slot.innerHTML = '<div class="streaming-status-box" style="margin:6px 0 0;padding:6px 10px;font-size:0.78rem;"><span>Ricerca su streaming free in corso...</span></div>';
  try {
    const resp = await fetch('/api/streaming/find', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        title_it: f.titolo_it || '',
        title_orig: f.titolo_orig || '',
        year: f.anno || '',
      }),
    });
    const res = await resp.json();
    if (res.status === 'found' && res.url) {
      slot.innerHTML = `<div class="streaming-status-box is-found" style="margin:6px 0 0;padding:6px 10px;font-size:0.78rem;"><span><strong>Disponibile in streaming free</strong></span><a class="btn-streaming btn-streaming-sm" href="${escHtml(res.url)}" target="_blank" rel="noopener" onclick="event.stopPropagation()">Apri streaming</a></div>`;
      return;
    }
    if (res.status === 'not_found') {
      slot.innerHTML = '<div class="streaming-status-box" style="margin:6px 0 0;padding:6px 10px;font-size:0.78rem;"><span>Questo film non è presente in streaming free al momento.</span></div>';
      return;
    }
    const sid = String(res.source_id || 'streamingcommunity');
    slot.innerHTML = `<div class="streaming-status-box is-offline" style="margin:6px 0 0;padding:6px 10px;font-size:0.78rem;"><span>${escHtml(res.message || 'Sito momentaneamente offline (probabile cambio dominio in corso). Riprova più tardi.')}</span><button type="button" class="btn-outline-cream" style="padding:2px 8px;font-size:0.72rem;" onclick="event.stopPropagation();openEditStreamingSource('${escHtml(sid)}')">Aggiorna link</button></div>`;
  } catch {
    slot.innerHTML = '<div class="streaming-status-box is-offline" style="margin:6px 0 0;padding:6px 10px;font-size:0.78rem;"><span>Sito momentaneamente offline (probabile cambio dominio in corso). Riprova più tardi.</span></div>';
  }
};

window.checkFilmStreaming = async function(itemKey, forceRefresh = false) {
  const f = currentItemsMap[itemKey];
  const panel = document.getElementById('streamingPanel');
  if (!f || !panel) return;
  panel.innerHTML = '<div class="streaming-status-box"><span>Ricerca su streaming free in corso...</span></div>';
  try {
    const resp = await fetch('/api/streaming/find', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        title_it: f.titolo_it || '',
        title_orig: f.titolo_orig || '',
        year: f.anno || '',
        force_refresh: Boolean(forceRefresh),
      }),
    });
    const res = await resp.json();
    if (res.status === 'found' && res.url) {
      const domTxt = res.domain ? ` <small style="color:#475569;">(${escHtml(res.domain)})</small>` : '';
      panel.innerHTML = `
        <div class="streaming-status-box is-found">
          <span><strong>Disponibile in streaming free</strong>${domTxt}</span>
          <a class="btn-streaming" href="${escHtml(res.url)}" target="_blank" rel="noopener">Vedi in streaming free</a>
        </div>
      `;
      return;
    }
    if (res.status === 'not_found') {
      panel.innerHTML = `<div class="streaming-status-box"><span>Questo film non è presente in streaming free al momento.</span></div>`;
      return;
    }
    const sid = String(res.source_id || 'streamingcommunity');
    panel.innerHTML = `
      <div class="streaming-status-box is-offline">
        <span>${escHtml(res.message || 'Sito momentaneamente offline (probabile cambio dominio in corso). Riprova più tardi.')}</span>
        <button type="button" class="btn-outline-cream" style="padding:4px 10px;font-size:0.78rem;" onclick="openEditStreamingSource('${escHtml(sid)}')">Aggiorna link</button>
      </div>
    `;
  } catch {
    panel.innerHTML = `
      <div class="streaming-status-box is-offline">
        <span>Sito momentaneamente offline (probabile cambio dominio in corso). Riprova più tardi.</span>
        <button type="button" class="btn-outline-cream" style="padding:4px 10px;font-size:0.78rem;" onclick="openEditStreamingSource('streamingcommunity')">Aggiorna link</button>
      </div>
    `;
  }
};

window.verifyStreamingSource = async function(id) {
  const st = document.getElementById('streamingStatusMsg');
  if (st) st.textContent = id ? 'Verifica link in corso...' : 'Verifica di tutti i link in corso...';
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

let searchSource = 'all';
let tmdbGenresLoaded = false;
let isOffline = false;
let omdbQuotaStatus = { count: 0, limit: 1000, rate_limited: false, rate_limited_until: '' };
const OMDB_RATE_LIMIT_TOOLTIP = 'Limite giornaliero OMDb raggiunto (1.000/1.000). Si riattiva a mezzanotte UTC.';
const OFFLINE_TOOLTIP = 'Connessione internet assente';

async function ensureTmdbGenresLoaded() {
  if (tmdbGenresLoaded) return;
  const sel = document.getElementById('tmdbGenre');
  const allSel = document.getElementById('allTmdbGenre');
  if (!sel && !allSel) return;
  try {
    const resp = await fetch('/api/tmdb/genres');
    const data = await resp.json();
    if (data.ok && Array.isArray(data.genres) && data.genres.length > 0) {
      const optsHtml = '<option value="">Tutti i generi</option>' +
        data.genres.map(g => `<option value="${escHtml(g.id)}">${escHtml(g.name)}</option>`).join('');
      if (sel) {
        const prev = sel.value;
        sel.innerHTML = optsHtml;
        sel.value = prev;
      }
      if (allSel) {
        const prevAll = allSel.value;
        allSel.innerHTML = optsHtml;
        allSel.value = prevAll;
      }
      tmdbGenresLoaded = true;
    }
  } catch { /* fallback static genres already present */ }
}

function syncSourceButtonsAndFilters() {
  const hasTmdb = Boolean((appSettings.tmdb_api_key || '').trim());
  const hasOmdb = Boolean((appSettings.omdb_api_key || '').trim());
  const hasImdb = Boolean(imdbStatus && imdbStatus.available);

  const allBtn = document.getElementById('sourceAllBtn');
  const localBtn = document.getElementById('sourceLocalBtn');
  const tmdbBtn = document.getElementById('sourceTmdbBtn');
  const omdbBtn = document.getElementById('sourceOmdbBtn');
  const imdbBtn = document.getElementById('sourceImdbBtn');
  const wikiBtn = document.getElementById('sourceWikiBtn');

  if (tmdbBtn) {
    tmdbBtn.disabled = !hasTmdb || isOffline;
    tmdbBtn.title = isOffline ? OFFLINE_TOOLTIP : (hasTmdb ? '' : 'Richiede chiave TMDB');
  }
  if (omdbBtn) {
    const omdbLimited = hasOmdb && Boolean(omdbQuotaStatus && omdbQuotaStatus.rate_limited);
    omdbBtn.disabled = !hasOmdb || omdbLimited || isOffline;
    omdbBtn.title = isOffline ? OFFLINE_TOOLTIP : (!hasOmdb ? 'Richiede chiave OMDb' : (omdbLimited ? OMDB_RATE_LIMIT_TOOLTIP : ''));
  }
  if (imdbBtn) {
    imdbBtn.disabled = !hasImdb;
    imdbBtn.title = hasImdb ? `Dataset locale (${Number(imdbStatus.count || 0).toLocaleString('it-IT')} film)` : 'Scarica IMDb Datasets da Impostazioni → Database';
  }
  if (wikiBtn) {
    wikiBtn.disabled = isOffline;
    wikiBtn.title = isOffline ? OFFLINE_TOOLTIP : '';
  }

  // If currently on a source whose key was removed, OMDb rate-limited, or offline, fall back gracefully
  if (searchSource === 'tmdb' && (!hasTmdb || isOffline)) searchSource = isOffline ? 'local' : 'all';
  if (searchSource === 'omdb' && (!hasOmdb || isOffline || (omdbQuotaStatus && omdbQuotaStatus.rate_limited))) searchSource = isOffline ? 'local' : 'all';
  if (searchSource === 'imdb' || searchSource === 'wiki') searchSource = isOffline ? 'local' : 'all';

  const map = [
    [allBtn, 'all'],
    [localBtn, 'local'],
    [tmdbBtn, 'tmdb'],
    [omdbBtn, 'omdb'],
    [imdbBtn, 'imdb'],
    [wikiBtn, 'wiki'],
  ];
  for (const [btn, key] of map) {
    if (!btn) continue;
    const isActive = (searchSource === key);
    btn.classList.toggle('active', isActive);
    btn.setAttribute('aria-selected', isActive ? 'true' : 'false');
  }

  const allFilters = document.getElementById('advAllFilters');
  const localFilters = document.getElementById('advLocalFilters');
  const tmdbFilters = document.getElementById('advTmdbFilters');
  const imdbFilters = document.getElementById('advImdbFilters');
  if (allFilters) allFilters.style.display = (searchSource === 'all') ? '' : 'none';
  if (localFilters) localFilters.style.display = (searchSource === 'local') ? '' : 'none';
  if (tmdbFilters) tmdbFilters.style.display = (searchSource === 'tmdb') ? '' : 'none';
  if (imdbFilters) imdbFilters.style.display = (searchSource === 'imdb') ? '' : 'none';

  // Opzione B: keep exclusive TMDB filters visible but disabled with tooltip when key missing
  const tmdbOnlyFields = [
    ['fieldAllGenre', 'allTmdbGenre'],
    ['fieldAllVoteMin', 'allTmdbVoteMin'],
    ['fieldAllPerson', 'allTmdbPerson'],
  ];
  for (const [wrapId, inputId] of tmdbOnlyFields) {
    const wrap = document.getElementById(wrapId);
    const el = document.getElementById(inputId);
    if (wrap) {
      wrap.classList.toggle('disabled-filter', !hasTmdb);
      wrap.title = hasTmdb ? '' : 'Richiede chiave TMDB';
    }
    if (el) {
      el.disabled = !hasTmdb;
      if (!hasTmdb) el.value = '';
    }
  }

  // Tooltips on shared badges when optional keys are missing
  const missingBoth = (!hasTmdb && !hasOmdb)
    ? 'Richiede chiave TMDB/OMDb per filtrare anche le fonti esterne'
    : (!hasTmdb ? 'Richiede chiave TMDB per filtrare anche TMDB' : (!hasOmdb ? 'Richiede chiave OMDb per filtrare anche OMDb' : ''));
  const missingTmdb = !hasTmdb ? 'Richiede chiave TMDB per filtrare anche TMDB' : '';

  ['badgeAllYearMin', 'badgeAllYearMax'].forEach(id => {
    const el = document.getElementById(id);
    if (el) el.title = missingBoth;
  });
  ['badgeAllDurMin', 'badgeAllDurMax', 'badgeAllPaese'].forEach(id => {
    const el = document.getElementById(id);
    if (el) el.title = missingTmdb;
  });
}

window.setSearchSource = function(src) {
  const allowed = ['all', 'local', 'tmdb', 'omdb'];
  searchSource = allowed.includes(src) ? src : 'all';
  syncSourceButtonsAndFilters();

  if (searchSource === 'tmdb' || searchSource === 'all') {
    if ((appSettings.tmdb_api_key || '').trim()) {
      ensureTmdbGenresLoaded();
    }
  }

  if (searchSource === 'tmdb' && !(appSettings.tmdb_api_key || '').trim()) {
    renderMissingApiKeyPrompt('tmdb');
    return;
  }
  if (searchSource === 'omdb' && !(appSettings.omdb_api_key || '').trim()) {
    renderMissingApiKeyPrompt('omdb');
    return;
  }

  if (
    input.value.trim()
    || (searchSource === 'tmdb' && hasActiveTmdbFilters())
    || (searchSource === 'all' && hasActiveAllFilters())
  ) {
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

function hasActiveAllFilters() {
  const allIds = [
    'allStarsMin', 'allStarsMax', 'allYearMin', 'allYearMax',
    'allDurMin', 'allDurMax', 'allColore', 'allPaese',
    'allTmdbGenre', 'allTmdbVoteMin', 'allTmdbPerson', 'allImdbMin', 'allImdbSort',
  ];
  return allIds.some(id => {
    const el = document.getElementById(id);
    return el && !el.disabled && String(el.value || '').trim() !== '';
  });
}

function resetFiltersOnly() {
  ['starsMin', 'starsMax', 'yearMin', 'yearMax', 'durMin', 'durMax', 'colore', 'paese',
   'tmdbYearMin', 'tmdbYearMax', 'tmdbGenre', 'tmdbCountry', 'tmdbVoteMin', 'tmdbPerson', 'tmdbDurMin', 'tmdbDurMax',
   'allStarsMin', 'allStarsMax', 'allYearMin', 'allYearMax', 'allDurMin', 'allDurMax', 'allColore', 'allPaese',
   'allTmdbGenre', 'allTmdbVoteMin', 'allTmdbPerson', 'allImdbMin', 'allImdbSort', 'imdbMin', 'imdbSort',
   'imdbTabYearMin', 'imdbTabYearMax', 'imdbTabDurMin', 'imdbTabDurMax', 'imdbTabMin', 'imdbTabSort']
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
    advToggle.classList.remove('is-active');
    advToggle.textContent = 'Filtri avanzati ▾';
  }
}

advToggle.addEventListener('click', () => {
  const open = advPanel.classList.toggle('open');
  advToggle.classList.toggle('is-active', open);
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

    const imdbBadge = formatImdbBadgeHtml(f, false);
    cardsHtml += `<article class="card" style="border-left-color:${g.color}" onclick="openCardFromList('${key}')">`;
    cardsHtml += `<div class="card-top"><h2 class="film-title">${escHtml(f.titolo_it || '(Senza titolo)')}</h2><div class="stars" style="display:flex;gap:6px;align-items:center;">${formatFilmRating(f)}${imdbBadge}<button type="button" class="btn-streaming btn-streaming-sm" onclick="checkFilmStreamingOnCard(event, '${key}')">Vedi in streaming free</button></div></div>`;
    if (metaParts.length) cardsHtml += `<div class="meta">${metaParts.join(' &middot; ')}</div>`;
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
  const st = document.getElementById('exportListStatus');
  if (st) st.textContent = 'Preparazione esportazione completa...';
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

const SOURCE_BADGE_MAP = {
  local: { label: 'Mereghetti', cls: 'local' },
  tmdb: { label: 'TMDB', cls: 'tmdb' },
  omdb: { label: 'OMDb', cls: 'omdb' },
  wikipedia: { label: 'Wikipedia', cls: 'wikipedia' },
  web: { label: 'Web', cls: 'web' },
};

const DISCREPANCY_LABELS = {
  anno: 'Anno',
  durata_min: 'Durata',
  regista: 'Regia',
  titolo_orig: 'Titolo orig.',
};

function renderSourceBadge(src) {
  const info = SOURCE_BADGE_MAP[src] || { label: src, cls: '' };
  return `<span class="src-badge ${escHtml(info.cls)}">${escHtml(info.label)}</span>`;
}

function renderDiscrepanciesHtml(discrepancies) {
  if (!discrepancies || typeof discrepancies !== 'object') return '';
  const keys = Object.keys(discrepancies);
  if (keys.length === 0) return '';
  const lines = keys.map(k => {
    const entries = discrepancies[k] || [];
    const formatted = entries.map(e => `${escHtml(e.value)} ${renderSourceBadge(e.source)}`).join(' / ');
    return `<div class="unified-discrepancy-line"><strong>${escHtml(DISCREPANCY_LABELS[k] || k)}:</strong> ${formatted}</div>`;
  }).join('');
  return `<div class="unified-discrepancies">${lines}</div>`;
}

function renderUnifiedRatingsHtml(ratings) {
  if (!Array.isArray(ratings) || ratings.length === 0) return '';
  const chips = ratings.map(r => {
    let valHtml = '';
    if (r.kind === 'stars' && r.value !== undefined && r.value !== null) {
      valHtml = `<strong>${escHtml(formatStars(r.value))}</strong>`;
    } else {
      valHtml = `<strong>${escHtml(r.display || '')}</strong>`;
    }
    const extraLbl = (r.source === 'omdb' && r.label && r.label !== 'OMDb')
      ? `<span style="color:var(--muted);font-size:0.76rem;">${escHtml(r.label.replace(/^OMDb\s*·\s*/i, ''))}</span>`
      : '';
    return `<span class="unified-rating-chip">${renderSourceBadge(r.source)} ${extraLbl} ${valHtml}</span>`;
  }).join('');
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
  const allowed = ['relevance', 'title', 'year', 'rating', 'duration'];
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

function renderUnifiedResults(data, q, resetCategory = true) {
  if (resetCategory) {
    activeUnifiedCategory = 'all';
    activeUnifiedSourceFilter = 'all';
  }
  lastUnifiedData = data;
  lastUnifiedQuery = q;

  const allItems = Array.isArray(data.items) ? data.items : [];
  const st = data.sources_status || {};
  if (typeof data.offline === 'boolean' && data.offline !== isOffline) {
    isOffline = data.offline;
    syncSourceButtonsAndFilters();
  }
  if (st.omdb && st.omdb.quota) {
    omdbQuotaStatus = { ...omdbQuotaStatus, ...st.omdb.quota };
    syncSourceButtonsAndFilters();
  }

  // Compute category counts (use backend summary if present, else compute client-side)
  const catCounts = {};
  for (const cat of UNIFIED_CATEGORY_ORDER) catCounts[cat] = 0;
  if (data.category_counts && typeof data.category_counts === 'object') {
    for (const [k, v] of Object.entries(data.category_counts)) {
      if (UNIFIED_CATEGORY_ORDER.includes(k)) catCounts[k] = Number(v || 0);
    }
  } else {
    for (const f of allItems) {
      const cats = Array.isArray(f.match_categories) ? f.match_categories : [];
      for (const c of cats) {
        if (UNIFIED_CATEGORY_ORDER.includes(c)) catCounts[c] += 1;
      }
    }
  }

  // Compute per-source counts from loaded items
  const srcCounts = {};
  for (const sKey of UNIFIED_SOURCE_ORDER) srcCounts[sKey] = 0;
  for (const f of allItems) {
    const srcs = Array.isArray(f.sources) ? f.sources : [];
    for (const sKey of srcs) {
      if (UNIFIED_SOURCE_ORDER.includes(sKey)) srcCounts[sKey] += 1;
    }
  }

  // Combine Filtra sezione AND Filtra fonte locally, then apply Ordina per
  const filteredItems = allItems.filter(f => {
    const catOk = (activeUnifiedCategory === 'all')
      || (Array.isArray(f.match_categories) && f.match_categories.includes(activeUnifiedCategory));
    const srcOk = (activeUnifiedSourceFilter === 'all')
      || (Array.isArray(f.sources) && f.sources.includes(activeUnifiedSourceFilter));
    return catOk && srcOk;
  });
  const items = sortUnifiedItems(filteredItems, activeUnifiedSortField, activeUnifiedSortDir);

  const statusChips = UNIFIED_SOURCE_ORDER
    .filter(key => key !== 'wikipedia' && key !== 'imdb')
    .map(key => {
      const s = st[key];
      if (!s || !s.active) return '';
      const countTxt = s.error ? 'errore' : String(s.count ?? 0);
      const titleAttr = s.error ? ` title="${escHtml(s.error)}"` : '';
      return `<span class="unified-rating-chip" style="padding:2px 8px;font-size:0.76rem;"${titleAttr}>${renderSourceBadge(key)} <span>${escHtml(countTxt)}</span></span>`;
    }).filter(Boolean).join('');

  const catPillsHtml = allItems.length > 0
    ? [
        `<button type="button" class="unified-cat-pill${activeUnifiedCategory === 'all' ? ' active' : ''}" onclick="setUnifiedCategory('all')">Tutte <span class="unified-cat-count">${allItems.length}</span></button>`,
        ...UNIFIED_CATEGORY_ORDER
          .filter(cat => (catCounts[cat] || 0) > 0)
          .map(cat => `<button type="button" class="unified-cat-pill${activeUnifiedCategory === cat ? ' active' : ''}" onclick="setUnifiedCategory('${cat}')">${escHtml(UNIFIED_CATEGORY_LABELS[cat])} <span class="unified-cat-count">${catCounts[cat]}</span></button>`),
      ].join('')
    : '';

  const activePrimarySourcesCount = UNIFIED_SOURCE_ORDER
    .filter(sKey => sKey !== 'web' && sKey !== 'wikipedia' && sKey !== 'imdb' && (srcCounts[sKey] || 0) > 0)
    .length;
  const srcPillsHtml = (allItems.length > 0 && activePrimarySourcesCount >= 2)
    ? [
        `<button type="button" class="unified-cat-pill${activeUnifiedSourceFilter === 'all' ? ' active' : ''}" onclick="setUnifiedSourceFilter('all')">Tutte <span class="unified-cat-count">${allItems.length}</span></button>`,
        ...UNIFIED_SOURCE_ORDER
          .filter(sKey => sKey !== 'web' && sKey !== 'wikipedia' && sKey !== 'imdb' && (srcCounts[sKey] || 0) > 0)
          .map(sKey => {
            const lbl = (SOURCE_BADGE_MAP[sKey] ? SOURCE_BADGE_MAP[sKey].label : sKey);
            return `<button type="button" class="unified-cat-pill${activeUnifiedSourceFilter === sKey ? ' active' : ''}" onclick="setUnifiedSourceFilter('${sKey}')">${escHtml(lbl)} <span class="unified-cat-count">${srcCounts[sKey]}</span></button>`;
          }),
      ].join('')
    : '';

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
  const sortRowHtml = allItems.length > 0
    ? `<div class="unified-categories-row">
         <strong style="color:var(--ink-teal-dark);">Ordina per:</strong>
         <select id="unifiedSortSelect" class="unified-sort-select" aria-label="Ordina per" onchange="setUnifiedSort(this.value)">
           <option value="relevance"${activeUnifiedSortField === 'relevance' ? ' selected' : ''}>Rilevanza</option>
           <option value="title"${activeUnifiedSortField === 'title' ? ' selected' : ''}>Titolo</option>
           <option value="year"${activeUnifiedSortField === 'year' ? ' selected' : ''}>Anno</option>
           <option value="rating"${activeUnifiedSortField === 'rating' ? ' selected' : ''}>Voto</option>
           <option value="duration"${activeUnifiedSortField === 'duration' ? ' selected' : ''}>Durata</option>
         </select>
         <button type="button" id="unifiedSortDirBtn" class="unified-sort-dir-btn" ${activeUnifiedSortField === 'relevance' ? 'disabled' : ''} title="${escHtml(sortDirTitle)}" aria-label="${escHtml(sortDirTitle)}" onclick="toggleUnifiedSortDir()">${sortDirArrow}</button>
       </div>`
    : '';

  const offlineBadgeHtml = (isOffline || data.offline)
    ? `<span class="role-badge role-best" title="${escHtml(OFFLINE_TOOLTIP)}">Offline — solo Mereghetti 2011</span>`
    : '';
  let html = dymHtml + ((statusChips || catPillsHtml || srcPillsHtml || sortRowHtml || offlineBadgeHtml)
    ? `<div class="unified-sources-summary">
         ${(statusChips || offlineBadgeHtml) ? `<div class="unified-sources-row"><strong style="color:var(--ink-teal-dark);">Fonti interrogate:</strong> ${offlineBadgeHtml}${statusChips}</div>` : ''}
         ${catPillsHtml ? `<div class="unified-categories-row"><strong style="color:var(--ink-teal-dark);">Filtra sezione:</strong> ${catPillsHtml}</div>` : ''}
         ${srcPillsHtml ? `<div class="unified-categories-row"><strong style="color:var(--ink-teal-dark);">Filtra fonte:</strong> ${srcPillsHtml}</div>` : ''}
         ${sortRowHtml}
       </div>`
    : '');

  if (items.length === 0) {
    lastSearchGroups = [];
    const errored = UNIFIED_SOURCE_ORDER
      .filter(k => st[k] && st[k].active && st[k].error)
      .map(k => (SOURCE_BADGE_MAP[k] ? SOURCE_BADGE_MAP[k].label : k));
    const hasLocalFilter = activeUnifiedCategory !== 'all' || activeUnifiedSourceFilter !== 'all';
    const msg = allItems.length > 0 && hasLocalFilter
      ? 'Nessun risultato corrisponde ai filtri selezionati.'
      : (errored.length > 0
          ? `Nessun risultato trovato. Errore su: ${errored.join(', ')}.`
          : 'Nessun risultato trovato nelle fonti attive.');
    resultsEl.innerHTML = html + `<div class="empty-msg">${escHtml(msg)}</div>`;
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

  html += `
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
    const isDubious = f.local_match_status === 'dubious';
    const badges = (f.sources || []).map(renderSourceBadge).join('');
    const posterHtml = f.poster_url
      ? `<img class="unified-poster" src="${escHtml(f.poster_url)}" alt="${escHtml(f.titolo_it || '')}" loading="lazy" />`
      : '';

    const metaParts = [];
    if (f.titolo_orig) metaParts.push(escHtml(f.titolo_orig));
    if (f.paese) metaParts.push(escHtml(f.paese));
    if (f.anno) metaParts.push(escHtml(String(f.anno)));
    if (f.colore) metaParts.push(escHtml(f.colore));
    if (f.durata_min) metaParts.push(escHtml(f.durata_min + "'"));

    const hasDubiousReview = (f.reviews || []).some(rev => rev.dubious);
    const alertHtml = (isDubious && f.dubious_alert && !hasDubiousReview)
      ? `<div class="match-alert-dubious">⚠ ${escHtml(f.dubious_alert)}</div>`
      : '';

    const ratingsHtml = renderUnifiedRatingsHtml(f.ratings);
    const hasOmdbImdbChip = Array.isArray(f.ratings) && f.ratings.some(r => String(r.label || '').toLowerCase().includes('imdb'));
    const imdbBadgeUnified = (!hasOmdbImdbChip && f.imdb_rating) ? `<div style="margin:4px 0;">${formatImdbBadgeHtml(f, false)}</div>` : '';
    const discHtml = renderDiscrepanciesHtml(f.discrepancies);

    const reviewsHtml = (f.reviews || []).map(rev => {
      const revAlert = (rev.dubious && f.dubious_alert)
        ? `<div class="match-alert-dubious" style="margin:4px 0 6px;">⚠ ${escHtml(f.dubious_alert)}</div>`
        : '';
      return `
        <div class="unified-review-block">
          <div class="unified-review-header">${renderSourceBadge(rev.source)} <span>${escHtml(rev.label || '')}</span></div>
          ${revAlert}
          <div class="unified-review-snippet">${highlight(rev.text || '', q)}</div>
        </div>
      `;
    }).join('');

    const webHtml = (Array.isArray(f.web_results) && f.web_results.length > 0)
      ? `<div class="unified-review-block">
           <div class="unified-review-header">${renderSourceBadge('web')} <span>Approfondimenti Web</span></div>
           <ul class="unified-web-list">
             ${f.web_results.map(w => `<li><a href="${escHtml(w.url)}" target="_blank" rel="noopener">${escHtml(w.title || w.url)}</a>${w.snippet ? ` — ${escHtml(w.snippet)}` : ''}</li>`).join('')}
           </ul>
         </div>`
      : '';

    const borderColor = getUnifiedCardBorderColor(f, activeUnifiedCategory);
    html += `
      <article class="card unified-card${isDubious ? ' is-dubious' : ''}" style="border-left-color:${borderColor};" onclick="openCardFromList('${key}')">
        <div class="unified-card-layout">
          ${posterHtml}
          <div class="unified-card-main">
            <div class="unified-badges-row" style="align-items:center;">${badges}<button type="button" class="btn-streaming btn-streaming-sm" onclick="checkFilmStreamingOnCard(event, '${key}')">Vedi in streaming free</button></div>
            <div id="cardStream_${key}" onclick="event.stopPropagation()"></div>
            <div class="card-top">
              <h2 class="film-title">${highlight(f.titolo_it || '(Senza titolo)', q)}</h2>
            </div>
            ${metaParts.length ? `<div class="meta">${metaParts.join(' &middot; ')}</div>` : ''}
            ${f.regista ? `<div class="meta"><strong>Regia:</strong> ${highlight(f.regista, q)}</div>` : ''}
            ${alertHtml}
            ${discHtml}
            ${ratingsHtml}
            ${imdbBadgeUnified}
            ${(reviewsHtml || webHtml) ? `<div class="unified-reviews-list">${reviewsHtml}${webHtml}</div>` : ''}
          </div>
        </div>
      </article>
    `;
  }
  resultsEl.innerHTML = html;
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
              <h2 class="film-title">${highlight(f.titolo_it || '(Senza titolo)', q)}</h2>
              ${f.anno ? `<span class="meta"><strong>${escHtml(String(f.anno))}</strong></span>` : ''}
            </div>
            ${f.extract ? `<div class="unified-review-snippet" style="margin-top:6px;">${highlight(f.extract, q)}</div>` : ''}
          </div>
        </div>
      </article>
    `;
  }
  html += webInt.resultsHtml;
  resultsEl.innerHTML = html;
}

window.openLocalFromUnified = function(itemKey) {
  const f = currentItemsMap[itemKey];
  if (!f || !f.local_film) return;
  const localKey = itemKey + '_local';
  currentItemsMap[localKey] = f.local_film;
  renderModalView(localKey);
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

  const sourcesStatus = {
    [normSrc]: { active: true, count: items.length },
  };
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

  if (searchSource === 'all' && !q && !hasActiveAllFilters()) {
    resultsEl.innerHTML = '<div class="empty-msg">Inserisci un titolo, un regista, un attore o una parola per cercare in tutte le fonti attive.</div>';
    return;
  }
  if (searchSource === 'wiki' && !q) {
    resultsEl.innerHTML = '<div class="empty-msg">Inserisci un titolo o un termine per cercare su Wikipedia.</div>';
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

  if (searchSource === 'all') {
    const allIds = [
      ['stars_min', 'allStarsMin'], ['stars_max', 'allStarsMax'],
      ['year_min', 'allYearMin'], ['year_max', 'allYearMax'],
      ['dur_min', 'allDurMin'], ['dur_max', 'allDurMax'],
      ['colore', 'allColore'], ['paese', 'allPaese'],
      ['genre', 'allTmdbGenre'], ['vote_min', 'allTmdbVoteMin'],
      ['person', 'allTmdbPerson'],
      ['imdb_min', 'allImdbMin'], ['imdb_sort', 'allImdbSort'],
    ];
    for (const [paramName, elId] of allIds) {
      const el = document.getElementById(elId);
      const v = (el && !el.disabled) ? el.value.trim() : '';
      if (v) params.set(paramName, v);
    }
    if (checkedFields.length > 0) params.set('fields', checkedFields.join(','));
  } else if (searchSource === 'local') {
    const ids = [
      ['stars_min', 'starsMin'], ['stars_max', 'starsMax'],
      ['year_min', 'yearMin'], ['year_max', 'yearMax'],
      ['dur_min', 'durMin'], ['dur_max', 'durMax'],
      ['colore', 'colore'], ['paese', 'paese'],
      ['imdb_min', 'imdbMin'], ['imdb_sort', 'imdbSort'],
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
  } else if (searchSource === 'imdb') {
    const imdbIds = [
      ['year_min', 'imdbTabYearMin'], ['year_max', 'imdbTabYearMax'],
      ['dur_min', 'imdbTabDurMin'], ['dur_max', 'imdbTabDurMax'],
      ['imdb_min', 'imdbTabMin'], ['imdb_sort', 'imdbTabSort'],
    ];
    for (const [paramName, elId] of imdbIds) {
      const el = document.getElementById(elId);
      const v = el ? el.value.trim() : '';
      if (v) params.set(paramName, v);
    }
  } else {
    if (checkedFields.length > 0) params.set('fields', checkedFields.join(','));
  }

  heroEl.classList.add('compact');
  currentItemsMap = {};

  if (searchSource === 'all') {
    resultsEl.innerHTML = '<div class="empty-msg">Ricerca in parallelo su tutte le fonti attive...</div>';
  } else if (searchSource === 'wiki') {
    resultsEl.innerHTML = '<div class="empty-msg">Ricerca su Wikipedia in corso...</div>';
  } else if (searchSource === 'tmdb') {
    resultsEl.innerHTML = '<div class="empty-msg">Ricerca su TMDB in corso...</div>';
  } else if (searchSource === 'omdb') {
    resultsEl.innerHTML = '<div class="empty-msg">Ricerca su OMDb in corso...</div>';
  } else if (searchSource === 'imdb') {
    resultsEl.innerHTML = '<div class="empty-msg">Ricerca su IMDb Datasets in corso...</div>';
  }

  try {
    const endpoint = searchSource === 'all'
      ? `${API_ENDPOINTS.unifiedSearch}?`
      : (searchSource === 'wiki'
        ? `${API_ENDPOINTS.wikiSearch}?`
        : (searchSource === 'tmdb'
          ? `${API_ENDPOINTS.tmdbSearch}?`
          : (searchSource === 'omdb'
            ? `${API_ENDPOINTS.omdbSearch}?`
            : (searchSource === 'imdb' ? `${API_ENDPOINTS.imdbSearch}?` : `${API_ENDPOINTS.search}?`))));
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

    lastSearchEndpoint = endpoint;
    lastSearchParamsStr = params.toString();
    lastSearchSource = searchSource;

    lastSearchGroups = [];
    const unifiedData = searchSource === 'all'
      ? data
      : adaptSingleSourceToUnified(data, searchSource, q);
    renderUnifiedResults(unifiedData, q);
    if (!keepScroll) window.scrollTo({ top: 0, behavior: 'smooth' });
  } catch (err) {
    resultsEl.innerHTML = `<div class="error-msg">Errore locale: ${escHtml(err.message)}</div>`;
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
  const isUnified = f.source === 'unified';
  const isWiki = f.source === 'wikipedia';

  if (isUnified) {
    const badges = (f.sources || []).map(renderSourceBadge).join('');
    const posterHtml = f.poster_url
      ? `<img class="unified-poster-modal" src="${escHtml(f.poster_url)}" alt="${escHtml(f.titolo_it || '')}" />`
      : '';
    const fs = f.field_sources || {};
    const metaLines = [];
    if (f.titolo_orig) metaLines.push(`<span>${highlight(f.titolo_orig, q)} ${fs.titolo_orig ? `<span class="filter-src-badge">${escHtml(fs.titolo_orig)}</span>` : ''}</span>`);
    if (f.paese) metaLines.push(`<span>${highlight(f.paese, q)}</span>`);
    if (f.anno) metaLines.push(`<span>${highlight(String(f.anno), q)}</span>`);
    if (f.colore) metaLines.push(`<span>${escHtml(f.colore)}</span>`);
    if (f.durata_min) metaLines.push(`<span>${escHtml(f.durata_min + "'")}</span>`);
    if (f.generi) metaLines.push(`<span>${escHtml(f.generi)}</span>`);

    const hasDubiousReview = (f.reviews || []).some(rev => rev.dubious);
    const alertHtml = (f.local_match_status === 'dubious' && f.dubious_alert && !hasDubiousReview)
      ? `<div class="match-alert-dubious">⚠ ${escHtml(f.dubious_alert)}</div>`
      : '';

    const reviewsHtml = (f.reviews || []).map(rev => {
      const revLink = rev.url
        ? `<a href="${escHtml(rev.url)}" target="_blank" rel="noopener" style="margin-left:auto;font-size:0.78rem;font-weight:600;color:var(--ink-teal);">Apri fonte</a>`
        : '';
      const revAlert = (rev.dubious && f.dubious_alert)
        ? `<div class="match-alert-dubious" style="margin:4px 0 6px;">⚠ ${escHtml(f.dubious_alert)}</div>`
        : '';
      return `
        <div class="unified-review-block">
          <div class="unified-review-header">${renderSourceBadge(rev.source)} <span>${escHtml(rev.label || '')}</span>${revLink}</div>
          ${revAlert}
          <div class="unified-review-text">${highlight(rev.text || '', q)}</div>
        </div>
      `;
    }).join('');

    const webHtml = (Array.isArray(f.web_results) && f.web_results.length > 0)
      ? `<div class="unified-review-block">
           <div class="unified-review-header">${renderSourceBadge('web')} <span>Approfondimenti Web</span></div>
           <ul class="unified-web-list">
             ${f.web_results.map(w => `<li><a href="${escHtml(w.url)}" target="_blank" rel="noopener">${escHtml(w.title || w.url)}</a>${w.snippet ? ` — ${escHtml(w.snippet)}` : ''}</li>`).join('')}
           </ul>
         </div>`
      : '';

    const extLinks = [];
    if (f.tmdb_url) extLinks.push(`<a class="btn-std" style="text-decoration:none;" href="${escHtml(f.tmdb_url)}" target="_blank" rel="noopener">TMDB</a>`);
    if (f.omdb_url) extLinks.push(`<a class="btn-std" style="text-decoration:none;" href="${escHtml(f.omdb_url)}" target="_blank" rel="noopener">IMDb</a>`);
    if (f.wiki_url) extLinks.push(`<a class="btn-std" style="text-decoration:none;" href="${escHtml(f.wiki_url)}" target="_blank" rel="noopener">Wikipedia</a>`);
    if (f.imdb_rating) {
      const imdbDet = formatImdbBadgeHtml(f, true);
      if (imdbDet && !extLinks.some(l => l.includes('>IMDb<'))) {
        extLinks.push(imdbDet);
      }
    }

    modalBody.innerHTML = `
      <div class="modal-top-actions">
        <button type="button" class="btn-ai" onclick="openAiChat('${itemKey}')">Chiedi a AI</button>
        <button type="button" class="btn-streaming" onclick="checkFilmStreaming('${itemKey}')">Vedi in streaming free</button>
        ${f.local_film ? `<button type="button" class="btn-wiki" onclick="openLocalFromUnified('${itemKey}')">Apri scheda Mereghetti (Verifica / Edit)</button>` : ''}
      </div>
      <div class="unified-badges-row">${badges}</div>
      <div class="unified-card-layout" style="margin-bottom:10px;">
        ${posterHtml}
        <div class="unified-card-main">
          <h2 class="modal-title">${highlight(f.titolo_it || '(Senza titolo)', q)}</h2>
          ${metaLines.length ? `<div class="modal-meta">${metaLines.join(' &middot; ')}</div>` : ''}
          ${f.regista ? `<div class="modal-meta"><strong>Regia:</strong> ${highlight(f.regista, q)}</div>` : ''}
          ${f.cast ? `<div class="modal-meta"><strong>Cast:</strong> ${highlight(f.cast, q)}</div>` : ''}
          ${alertHtml}
          ${renderDiscrepanciesHtml(f.discrepancies)}
          ${renderUnifiedRatingsHtml(f.ratings)}
        </div>
      </div>
      ${(reviewsHtml || webHtml) ? `<div class="unified-reviews-list">${reviewsHtml}${webHtml}</div>` : ''}
      <div id="streamingPanel"></div>
      <div class="modal-export-bar">
        <span style="font-size:0.8rem;font-weight:600;color:#475569;margin-right:2px;">Esporta scheda:</span>
        <button type="button" class="btn-std export-btn" onclick="exportSingleFilm('${itemKey}', 'xlsx')">Excel (.xlsx)</button>
        <button type="button" class="btn-std export-btn" onclick="exportSingleFilm('${itemKey}', 'pdf')">PDF (.pdf)</button>
        <button type="button" class="btn-std export-btn" onclick="exportSingleFilm('${itemKey}', 'docx')">Word (.docx)</button>
        <span id="exportSingleStatus" style="font-size:0.8rem;color:#475569;margin-left:auto;"></span>
      </div>
      <div class="modal-footer">
        ${extLinks.join(' ')}
        <span style="flex:1;"></span>
      </div>
    `;
    modal.classList.add('open');
    modal.scrollTop = 0;
    return;
  }

  if (isWiki) {
    const posterHtml = f.poster_url
      ? `<img class="unified-poster-modal" src="${escHtml(f.poster_url)}" alt="${escHtml(f.titolo_it || '')}" />`
      : '';
    modalBody.innerHTML = `
      <div class="unified-badges-row">${renderSourceBadge('wikipedia')}</div>
      <div class="unified-card-layout">
        ${posterHtml}
        <div class="unified-card-main">
          <h2 class="modal-title">${highlight(f.titolo_it || '(Senza titolo)', q)}</h2>
          ${f.anno ? `<div class="modal-meta"><strong>Anno:</strong> ${escHtml(String(f.anno))}</div>` : ''}
          ${f.extract ? `<div class="modal-review" style="margin-top:10px;padding-top:10px;">${highlight(f.extract, q)}</div>` : ''}
        </div>
      </div>
      <div class="modal-export-bar">
        <span style="font-size:0.8rem;font-weight:600;color:#475569;margin-right:2px;">Esporta scheda:</span>
        <button type="button" class="btn-std export-btn" onclick="exportSingleFilm('${itemKey}', 'xlsx')">Excel (.xlsx)</button>
        <button type="button" class="btn-std export-btn" onclick="exportSingleFilm('${itemKey}', 'pdf')">PDF (.pdf)</button>
        <button type="button" class="btn-std export-btn" onclick="exportSingleFilm('${itemKey}', 'docx')">Word (.docx)</button>
        <span id="exportSingleStatus" style="font-size:0.8rem;color:#475569;margin-left:auto;"></span>
      </div>
      <div class="modal-footer">
        ${f.wiki_url ? `<a class="btn-std" style="text-decoration:none;" href="${escHtml(f.wiki_url)}" target="_blank" rel="noopener">Apri su Wikipedia</a>` : ''}
      </div>
    `;
    modal.classList.add('open');
    modal.scrollTop = 0;
    return;
  }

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
        <button type="button" class="btn-streaming" onclick="checkFilmStreaming('${itemKey}')">Vedi in streaming free</button>
      </div>
      <div class="status-badges"><span class="status-pill">${sourceBadge}</span></div>
      <h2 class="modal-title">${highlight(f.titolo_it || '(Senza titolo)', q)}</h2>
    `;
    if (ratingText) html += `<div class="modal-stars" style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;"><span>${escHtml(ratingText)}</span>${formatImdbBadgeHtml(f, true)}</div>`;
    else if (f.imdb_rating) html += `<div class="modal-stars">${formatImdbBadgeHtml(f, true)}</div>`;
    if (metaChips.length) html += `<div class="modal-meta">${metaChips.join(' &middot; ')}</div>`;
    if (f.regista) html += `<div class="modal-meta"><strong>Regia:</strong> ${highlight(f.regista, q)}</div>`;
    if (f.cast) html += `<div class="modal-meta"><strong>Cast:</strong> ${highlight(f.cast, q)}</div>`;
    if (f.recensione) html += `<div class="modal-review"><strong>Sinossi:</strong> ${highlight(f.recensione, q)}</div>`;

    html += `
      <div id="streamingPanel"></div>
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
      <button type="button" class="btn-streaming" onclick="checkFilmStreaming('${itemKey}')">Vedi in streaming free</button>
    </div>
    <h2 class="modal-title">${highlight(f.titolo_it || '(Senza titolo)', q)}</h2>
  `;
  if (f.stelle !== null && f.stelle !== undefined && f.stelle !== '') {
    html += `<div class="modal-stars" style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;"><span>${formatStars(f.stelle)}</span>${formatImdbBadgeHtml(f, true)}</div>`;
  } else if (f.imdb_rating) {
    html += `<div class="modal-stars">${formatImdbBadgeHtml(f, true)}</div>`;
  }
  html += badgesHtml;
  if (metaChips.length) html += `<div class="modal-meta">${metaChips.join(' &middot; ')}</div>`;
  if (f.regista) html += `<div class="modal-meta"><strong>Regia:</strong> ${buildClickableChips(f.regista, 'person', q)}</div>`;
  if (f.cast) html += `<div class="modal-meta"><strong>Cast:</strong> ${buildClickableChips(f.cast, 'person', q)}</div>`;
  if (f.recensione) html += `<div class="modal-review">${highlight(f.recensione, q)}</div>`;

  html += `
    <div id="wikiPanel"></div>
    <div id="streamingPanel"></div>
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
  return all.filter(p => {
    if (!isProviderEnabledForRole(p, role)) return false;
    const r = (p.role || 'both').toLowerCase();
    return r === role || r === 'both';
  });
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

async function loadSettingsFromServer() {
  try {
    const resp = await fetch('/api/settings', { cache: 'no-store' });
    if (!resp.ok) return false;
    const data = await resp.json();
    if (data && data.settings && typeof data.settings === 'object') {
      appSettings = { ...appSettings, ...data.settings };
      settingsLoadedFromServer = true;
      return true;
    }
  } catch { /* ignore transient error */ }
  return false;
}

function getOptionalRecommendedToDownload() {
  const rec = (hardwareInfo && hardwareInfo.recommendation) || {};
  const seen = new Set();
  const list = [];
  const allCandidates = [
    rec.sql_primary,
    rec.sql_alternative,
    rec.text_primary,
    rec.text_alternative,
    ...(Array.isArray(rec.alternatives) ? rec.alternatives : []),
  ];
  allCandidates.forEach(m => {
    if (!m || !m.id || seen.has(m.id)) return;
    seen.add(m.id);
    if (!isCatalogModelInstalled(m)) {
      list.push(m.label || m.ollama_tag || m.id);
    }
  });
  return list;
}

function extractFallbackReason(attempts) {
  if (!Array.isArray(attempts) || attempts.length === 0) return '';
  const failed = attempts.find(a => a && typeof a.status === 'string' && a.status.toLowerCase().startsWith('errore'));
  if (!failed) return '';
  const raw = failed.status.replace(/^errore:\s*/i, '').trim();
  const httpMatch = raw.match(/\bHTTP\s+(\d{3})\b/i);
  if (httpMatch) return `HTTP ${httpMatch[1]}`;
  if (/timeout|timed out/i.test(raw)) return 'timeout';
  if (raw.length > 48) return raw.slice(0, 45).trim() + '…';
  return raw;
}

function formatFallbackBadgeText(data, usedLabel) {
  const reason = extractFallbackReason(data && data.attempts);
  const suffix = reason ? ` (${reason})` : '';
  return `Fallback da ${data.fallback_from} → ${usedLabel}${suffix}`;
}

window.openOllamaDownload = function() {
  window.open('https://ollama.com/download', '_blank', 'noopener');
};

window.openCloudKeySettings = function() {
  window.openAiSettings('ai');
  setTimeout(() => {
    const inp = document.getElementById('addCloudKey');
    if (inp) {
      inp.scrollIntoView({ behavior: 'smooth', block: 'center' });
      inp.focus();
    }
  }, 120);
};

function isOllamaInstalledOrListening() {
  return (localEnginesStatus || []).some(e => e.id === 'ollama' && (e.state === 'listening' || e.state === 'stopped' || e.reachable || e.installed));
}

function getEngineStateForProvider(p) {
  if (!p) return null;
  if (p.kind === 'cloud') {
    const shortName = String(p.name || p.engine || 'Cloud').replace(/\s*\([^)]*\)\s*/g, '').trim();
    return { key: `cloud:${shortName.toLowerCase()}`, label: `Cloud: ${shortName} attivo`, cls: 'role-ok' };
  }
  const engId = (p.engine === 'ollama') ? 'ollama'
    : ((p.endpoint && String(p.endpoint).includes('1234')) || String(p.name || '').toLowerCase().includes('lm studio') ? 'lmstudio' : (p.engine || 'local'));
  const stObj = (localEnginesStatus || []).find(e => e.id === engId || (p.endpoint && e.url && e.url.replace(/\/+$/, '') === String(p.endpoint).replace(/\/+$/, '')));
  const dispName = stObj ? stObj.label : (engId === 'ollama' ? 'Ollama' : (engId === 'lmstudio' ? 'LM Studio' : (p.name || engId)));
  const state = stObj
    ? (stObj.state || (stObj.reachable ? 'listening' : (stObj.installed ? 'stopped' : 'missing')))
    : (engId === 'ollama' && runningOllamaModels.length > 0 ? 'listening' : 'missing');
  const label = state === 'listening'
    ? `${dispName}: In ascolto`
    : (state === 'stopped' ? `${dispName}: Installato (spento)` : `${dispName}: Non installato`);
  const cls = state === 'listening' ? 'role-ok' : (state === 'stopped' ? 'role-best' : 'role-fallback');
  return { key: `local:${engId}`, label, cls };
}

function getChatEngineBadgesHtml(sqlProv, textProv) {
  const seen = new Set();
  const badges = [];
  [sqlProv, textProv].forEach(p => {
    const info = getEngineStateForProvider(p);
    if (!info || seen.has(info.key)) return;
    seen.add(info.key);
    badges.push(`<span class="role-badge ${info.cls}">${escHtml(info.label)}</span>`);
  });
  return badges.length ? `<div class="chat-engine-badges">${badges.join('')}</div>` : '';
}

window.updateChatActivationPrompt = function() {
  const promptEl = document.getElementById('chatActivationPrompt');
  const sendBtn = document.getElementById('chatSendBtn');
  const chatInp = document.getElementById('chatInput');
  const sqlSel = document.getElementById('chatSqlProviderSel');
  const textSel = document.getElementById('chatTextProviderSel');
  const sqlTagEl = document.getElementById('chatSqlSelectedTag');
  const textTagEl = document.getElementById('chatTextSelectedTag');
  const zeroBox = document.getElementById('chatZeroPlaceholder');
  if (sqlTagEl && sqlSel) sqlTagEl.innerHTML = renderChatSelectedTagHtml(sqlSel.value, 'sql');
  if (textTagEl && textSel) textTagEl.innerHTML = renderChatSelectedTagHtml(textSel.value, 'text');
  if (!promptEl) return;

  const downloadingAssigned = getDownloadingAssignedModels();
  if (downloadingAssigned.length > 0) {
    if (sendBtn) sendBtn.disabled = true;
    if (chatInp) chatInp.disabled = true;
    const stillDownloading = downloadingAssigned.filter(x => !x.finishedNeedsRestart);
    const needsRestart = downloadingAssigned.filter(x => x.finishedNeedsRestart);
    const lines = [];
    if (stillDownloading.length > 0) {
      const names = stillDownloading.map(x => `${escHtml(x.label)}${x.percent !== null && x.percent !== undefined ? ` (${x.percent}%)` : ''}`).join(', ');
      lines.push(`<div class="chat-status-line"><span class="status-dot status-dot-warn"></span><span><strong>Download in corso:</strong> ${names}. Attendi il completamento prima di inviare richieste.</span></div>`);
    }
    if (needsRestart.length > 0) {
      const names = needsRestart.map(x => escHtml(x.label)).join(', ');
      lines.push(`<div class="chat-status-line"><span class="status-dot status-dot-warn"></span><span><strong>In attesa di rilevamento:</strong> ${names}.</span></div>`);
    }
    promptEl.style.display = 'flex';
    promptEl.className = 'chat-status-box';
    promptEl.style.background = '';
    promptEl.style.borderColor = '';
    promptEl.innerHTML = `
      <div class="chat-status-lines">${lines.join('')}</div>
      <button type="button" class="btn-outline-cream" onclick="openAiSettings('ai')">Impostazioni AI &amp; Provider</button>
    `;
    return;
  }

  const sqlProv = (appSettings.providers || []).find(p => p.id === (sqlSel ? sqlSel.value : appSettings.sql_provider_id));
  const textProv = (appSettings.providers || []).find(p => p.id === (textSel ? textSel.value : appSettings.text_provider_id));
  const hasLocalModel = (appSettings.providers || []).some(p => p.kind === 'local' && p.enabled !== false);
  const offlineNoLocal = isOffline && !hasLocalModel;
  const hasAnyActive = !offlineNoLocal && Boolean(sqlProv || textProv);
  if (sqlSel) sqlSel.disabled = !hasAnyActive;
  if (textSel) textSel.disabled = !hasAnyActive;
  if (sendBtn) sendBtn.disabled = !hasAnyActive;
  if (chatInp) chatInp.disabled = !hasAnyActive;
  if (zeroBox) zeroBox.style.display = (!hasAnyActive && !offlineNoLocal && !chatRenderedHtml) ? 'block' : 'none';

  if (offlineNoLocal) {
    promptEl.style.display = 'block';
    promptEl.className = 'chat-status-box';
    promptEl.style.background = '#fffbeb';
    promptEl.style.borderColor = '#fcd34d';
    promptEl.innerHTML = `
      <div class="chat-status-line" style="color:#92400e;line-height:1.45;">
        <span class="status-dot status-dot-warn"></span>
        <span><strong>AI momentaneamente non disponibile:</strong> nessuna connessione internet per le API cloud e nessun modello locale (es. Ollama) rilevato. Puoi comunque usare la ricerca normale su <strong>Mereghetti 2011</strong> (anche con suggerimento refusi ed esportazione), oppure riconnetterti / installare un modello locale.</span>
      </div>
      <div class="chat-zero-actions">
        <button type="button" class="btn-ai" onclick="closeModal(); setSearchSource('local');">Torna alla ricerca Mereghetti</button>
        <button type="button" class="btn-outline-cream" onclick="openAiSettings('ai')">Impostazioni AI &amp; Provider</button>
      </div>
    `;
    return;
  }

  if (!hasAnyActive) {
    promptEl.style.display = 'block';
    promptEl.className = 'chat-status-box';
    promptEl.style.background = '#fffbeb';
    promptEl.style.borderColor = '#fcd34d';
    promptEl.innerHTML = `
      <div class="chat-status-line" style="color:#92400e;">
        <span class="status-dot status-dot-warn"></span>
        <span><strong>Nessun provider AI rilevato.</strong> Per attivare la chat scegli una delle due opzioni:</span>
      </div>
      <div class="chat-zero-actions">
        <button type="button" class="btn-ai" onclick="openOllamaDownload()">Installa Ollama (Locale)</button>
        <button type="button" class="btn-outline-cream" onclick="openCloudKeySettings()">Aggiungi chiave API (Cloud)</button>
        <button type="button" class="btn-link" onclick="openAiSettings('ai')">Apri Impostazioni</button>
      </div>
    `;
    return;
  }

  const lines = [];
  const engineBadges = getChatEngineBadgesHtml(sqlProv, textProv);
  const readyParts = [];
  if (sqlProv) readyParts.push(`${sqlProv.model || sqlProv.name} (SQL)`);
  if (textProv) readyParts.push(`${textProv.model || textProv.name} (Analisi)`);
  const prefix = appSettings.setup_mode === 'custom'
    ? 'Setup personalizzato pronto all\'uso:'
    : 'Setup consigliato pronto all\'uso:';
  lines.push(`<div class="chat-status-line"><span class="status-dot status-dot-ok"></span><span>${escHtml(prefix)} ${escHtml(readyParts.join(', '))}</span></div>`);

  const toDownload = getOptionalRecommendedToDownload();
  if (toDownload.length > 0) {
    lines.push(`<div class="chat-status-line"><span class="status-dot status-dot-warn"></span><span>Da scaricare (opzionali consigliati): ${escHtml(toDownload.slice(0, 3).join(', '))}</span></div>`);
  }

  promptEl.style.display = 'flex';
  promptEl.className = 'chat-status-box';
  promptEl.style.background = '';
  promptEl.style.borderColor = '';
  promptEl.innerHTML = `
    <div class="chat-status-lines">${engineBadges}${lines.join('')}</div>
    <button type="button" class="btn-outline-cream" onclick="openAiSettings('ai')">Impostazioni AI &amp; Provider</button>
  `;
};

window.onChatProviderChanged = async function() {
  const sqlSel = document.getElementById('chatSqlProviderSel');
  const textSel = document.getElementById('chatTextProviderSel');
  let changed = false;
  if (sqlSel && sqlSel.value && sqlSel.value !== appSettings.sql_provider_id) {
    appSettings.sql_provider_id = sqlSel.value;
    changed = true;
  }
  if (textSel && textSel.value && textSel.value !== appSettings.text_provider_id) {
    appSettings.text_provider_id = textSel.value;
    changed = true;
  }
  if (changed) {
    persistAppSettings().catch(() => {});
  }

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

window.openAiChat = async function(itemKey = null) {
  isAiChatOpen = true;
  if (itemKey) {
    const newCtx = currentItemsMap[itemKey] || null;
    if (!chatFilmContext || (newCtx && newCtx.id !== chatFilmContext.id)) {
      chatFilmContext = newCtx;
    }
  }
  pendingChatConfirm = null;

  // Carica sempre le impostazioni persistenti dal backend prima di mostrare i controlli
  await loadSettingsFromServer();
  if (!hardwareInfo) {
    try {
      const hr = await fetch('/api/ai/hardware');
      if (hr.ok) hardwareInfo = await hr.json();
    } catch { /* ignore */ }
  }

  let sqlProviders = getProvidersForRole('sql');
  let textProviders = getProvidersForRole('text');
  // Fallback: se ci sono provider salvati ma flag disallineati, includi comunque quelli abilitati/cloud
  if (sqlProviders.length === 0 && (appSettings.providers || []).length > 0) {
    const savedSql = (appSettings.providers || []).find(p => p.id === appSettings.sql_provider_id);
    if (savedSql) sqlProviders = [savedSql];
    else sqlProviders = (appSettings.providers || []).filter(p => p.enabled !== false);
  }
  if (textProviders.length === 0 && (appSettings.providers || []).length > 0) {
    const savedText = (appSettings.providers || []).find(p => p.id === appSettings.text_provider_id);
    if (savedText) textProviders = [savedText];
    else textProviders = (appSettings.providers || []).filter(p => p.enabled !== false);
  }

  const activeSqlId = (sqlProviders.some(p => p.id === appSettings.sql_provider_id) ? appSettings.sql_provider_id : ((sqlProviders[0] && sqlProviders[0].id) || ''));
  const activeTextId = (textProviders.some(p => p.id === appSettings.text_provider_id) ? appSettings.text_provider_id : ((textProviders[0] && textProviders[0].id) || ''));

  const hasAnyProvider = sqlProviders.length > 0 || textProviders.length > 0;
  const sqlOpts = sqlProviders.length
    ? sqlProviders.map(p => {
        const isPrim = isPrimaryForRole(p, 'sql');
        return `<option value="${escHtml(p.id)}" ${p.id === activeSqlId ? 'selected' : ''} ${isPrim ? 'style="font-weight:700;"' : ''}>${escHtml(formatChatDropdownLabel(p, 'sql'))}</option>`;
      }).join('')
    : '<option value="">Nessun modello disponibile</option>';
  const textOpts = textProviders.length
    ? textProviders.map(p => {
        const isPrim = isPrimaryForRole(p, 'text');
        return `<option value="${escHtml(p.id)}" ${p.id === activeTextId ? 'selected' : ''} ${isPrim ? 'style="font-weight:700;"' : ''}>${escHtml(formatChatDropdownLabel(p, 'text'))}</option>`;
      }).join('')
    : '<option value="">Nessun modello disponibile</option>';

  const selectorHtml = `
    <div class="edit-grid" style="margin-bottom:10px;">
      <div class="edit-field">
        <label for="chatSqlProviderSel">Modello SQL (ricerca)</label>
        <select id="chatSqlProviderSel" ${hasAnyProvider ? '' : 'disabled'} onchange="onChatProviderChanged()">${sqlOpts}</select>
        <div id="chatSqlSelectedTag" class="chat-selected-tag">${renderChatSelectedTagHtml(activeSqlId, 'sql')}</div>
      </div>
      <div class="edit-field">
        <label for="chatTextProviderSel">Modello Analisi del testo (risposta)</label>
        <select id="chatTextProviderSel" ${hasAnyProvider ? '' : 'disabled'} onchange="onChatProviderChanged()">${textOpts}</select>
        <div id="chatTextSelectedTag" class="chat-selected-tag">${renderChatSelectedTagHtml(activeTextId, 'text')}</div>
      </div>
    </div>
  `;

  const hasTmdb = Boolean((appSettings.tmdb_api_key || '').trim());
  const hasOmdb = Boolean((appSettings.omdb_api_key || '').trim());
  const omdbLimited = hasOmdb && Boolean(omdbQuotaStatus && omdbQuotaStatus.rate_limited);
  const hasWeb = Boolean(appSettings.allow_ai_web_search);
  const prefs = window._chatSourcePrefs || {
    mereghetti: true,
    wikipedia: true,
    tmdb: hasTmdb,
    omdb: hasOmdb,
    web: hasWeb,
  };
  window._chatSourcePrefs = prefs;

  const pillHtml = (id, key, label, available, tooltip = '') => {
    const checked = available && Boolean(prefs[key]);
    const cls = !available ? 'chat-src-pill disabled' : (checked ? 'chat-src-pill active' : 'chat-src-pill');
    const titleAttr = tooltip ? ` title="${escHtml(tooltip)}"` : '';
    const disAttr = available ? '' : ' disabled';
    const chkAttr = checked ? ' checked' : '';
    return `<label class="${cls}"${titleAttr}><input type="checkbox" id="${id}"${chkAttr}${disAttr} onchange="onChatSourcePillToggle('${key}', this)" /><span class="chat-src-box" aria-hidden="true"></span><span>${escHtml(label)}</span></label>`;
  };

  const chatSourcesHtml = `
    <div class="chat-sources-bar" role="group" aria-label="Sorgenti da interrogare">
      <span class="chat-sources-title">Sorgenti da interrogare:</span>
      <button type="button" class="chat-src-select-all" onclick="selectAllChatSources()">Seleziona tutte</button>
      ${pillHtml('chatSrcMereghetti', 'mereghetti', 'Mereghetti 2011', true, 'DB locale SQLite in sola lettura')}
      ${pillHtml('chatSrcWiki', 'wikipedia', 'Wikipedia', !isOffline, isOffline ? OFFLINE_TOOLTIP : 'API pubblica MediaWiki (sempre disponibile)')}
      ${pillHtml('chatSrcTmdb', 'tmdb', 'TMDB', hasTmdb && !isOffline, isOffline ? OFFLINE_TOOLTIP : (hasTmdb ? 'API REST TMDB' : 'Richiede chiave API TMDB'))}
      ${pillHtml('chatSrcOmdb', 'omdb', 'OMDb', hasOmdb && !omdbLimited && !isOffline, isOffline ? OFFLINE_TOOLTIP : (!hasOmdb ? 'Richiede chiave API OMDb' : (omdbLimited ? OMDB_RATE_LIMIT_TOOLTIP : 'API REST OMDb')))}
      ${pillHtml('chatSrcWeb', 'web', 'Ricerca Web', hasWeb && !isOffline, isOffline ? OFFLINE_TOOLTIP : (hasWeb ? 'Ricerca Web abilitata in Impostazioni' : 'Abilita la ricerca web in Impostazioni'))}
      <span class="chat-sources-hint">(clicca per attivare/disattivare)</span>
    </div>
  `;

  const filmContextChipHtml = chatFilmContext
    ? `<div id="chatFilmContextChip" class="chat-context-chip">
         <span>Contesto scheda: <strong>«${escHtml(chatFilmContext.titolo_it || '')}»</strong>${chatFilmContext.anno ? ` (${escHtml(String(chatFilmContext.anno))})` : ''}</span>
         <button type="button" class="chat-context-clear" title="Rimuovi contesto scheda" aria-label="Rimuovi contesto scheda" onclick="clearChatFilmContext()">×</button>
       </div>`
    : '';

  const chatBoxInputHtml = `
    ${filmContextChipHtml}
    <div id="chatZeroPlaceholder" class="chat-empty-zero" style="display:${(!hasAnyProvider && !chatRenderedHtml) ? 'block' : 'none'};">
      Configura un modello locale (es. Ollama o LM Studio) oppure una chiave API Cloud per iniziare una conversazione sui film.
    </div>
    <div id="chatMessages" class="chat-box" style="display:${chatRenderedHtml ? 'flex' : 'none'};">${chatRenderedHtml}</div>
    <div id="chatStatusBar" class="chat-status-bar" style="display:${chatIsThinking ? 'flex' : 'none'};">
      ${chatIsThinking ? `<span id="chatStatusText">${escHtml(chatStatusText || 'Elaborazione in corso...')}</span><button type="button" class="btn-stop" onclick="stopActiveAiRequest('chat')">Interrompi</button>` : ''}
    </div>
    ${chatSourcesHtml}
    <div class="edit-field" style="display:flex;flex-direction:row;gap:8px;">
      <input id="chatInput" type="text" ${hasAnyProvider ? '' : 'disabled'} placeholder="Fai una domanda sui film o chiedi un confronto..." onkeydown="if(event.key==='Enter')sendAiChat()" />
      <button type="button" id="chatSendBtn" class="btn-ai" ${hasAnyProvider ? '' : 'disabled'} onclick="sendAiChat()">Invia</button>
    </div>
  `;

  const ctxLabel = chatFilmContext
    ? `<p style="font-size:0.88rem;color:#475569;margin:0 0 8px;">Contesto scheda: <strong>${escHtml(chatFilmContext.titolo_it)}</strong> (${escHtml(chatFilmContext.anno || '')})</p>`
    : `<p style="font-size:0.88rem;color:#475569;margin:0 0 8px;">Accesso in sola lettura ai database selezionati.</p>`;

  modalBody.innerHTML = `
    <div class="chat-modal-split">
      <div class="chat-modal-top">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;padding-right:38px;">
          <h2 class="modal-title" style="margin:0 0 4px;">Chiedi a AI</h2>
          <button type="button" class="btn-danger" onclick="endAiChatConversation()">Termina conversazione</button>
        </div>
        ${ctxLabel}
        <div id="chatRamMonitor" style="margin-bottom:10px;padding:8px 10px;border-radius:8px;background:#f8fafc;border:1px solid var(--border-light);">${renderChatRamMonitorInnerHtml()}</div>
        ${selectorHtml}
        <div id="chatActivationPrompt" class="chat-status-box"></div>
      </div>
      <div class="chat-modal-divider" aria-hidden="true"></div>
      <div class="chat-modal-bottom">
        <div class="chat-section-label">
          <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"></path></svg>
          <span>Conversazione</span>
        </div>
        ${chatBoxInputHtml}
      </div>
    </div>
  `;
  modal.classList.add('open');
  const boxEl = document.getElementById('chatMessages');
  if (boxEl && chatRenderedHtml) boxEl.scrollTop = boxEl.scrollHeight;
  window.updateChatActivationPrompt();
  startRamMonitor();
};

window.onChatSourcePillToggle = function(key, cbEl) {
  if (!cbEl || cbEl.disabled) return;
  const active = Boolean(cbEl.checked);
  if (!window._chatSourcePrefs) window._chatSourcePrefs = {};
  window._chatSourcePrefs[key] = active;
  const pill = cbEl.closest('.chat-src-pill');
  if (pill) pill.classList.toggle('active', active);
};

window.selectAllChatSources = function() {
  if (!window._chatSourcePrefs) window._chatSourcePrefs = {};
  [
    ['chatSrcMereghetti', 'mereghetti'],
    ['chatSrcWiki', 'wikipedia'],
    ['chatSrcTmdb', 'tmdb'],
    ['chatSrcOmdb', 'omdb'],
    ['chatSrcWeb', 'web'],
  ].forEach(([id, key]) => {
    const cb = document.getElementById(id);
    if (!cb || cb.disabled) return;
    cb.checked = true;
    window._chatSourcePrefs[key] = true;
    const pill = cb.closest('.chat-src-pill');
    if (pill) pill.classList.add('active');
  });
};

window.clearChatFilmContext = function() {
  chatFilmContext = null;
  const chip = document.getElementById('chatFilmContextChip');
  if (chip) chip.remove();
};

window.sendDisambiguatedAiChat = function(origPhrase, chosen, origQuestion) {
  const inp = document.getElementById('chatInput');
  if (!inp) return;
  let nextQ = String(origQuestion || '');
  if (origPhrase && chosen && origPhrase.toLowerCase() !== chosen.toLowerCase()) {
    const rx = new RegExp(escapeRegex(origPhrase), 'i');
    nextQ = nextQ.replace(rx, chosen);
  }
  window._nextChatSkipDisamb = true;
  inp.value = nextQ;
  window.sendAiChat();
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
  if (document.getElementById('chatSrcWiki')?.checked) chatSources.push('wikipedia');
  const tmdbCb = document.getElementById('chatSrcTmdb');
  if (tmdbCb && !tmdbCb.disabled && tmdbCb.checked) chatSources.push('tmdb');
  const omdbCb = document.getElementById('chatSrcOmdb');
  if (omdbCb && !omdbCb.disabled && omdbCb.checked) chatSources.push('omdb');
  const webCb = document.getElementById('chatSrcWeb');
  const chatWebSearch = Boolean(webCb && !webCb.disabled && webCb.checked);
  if (!chatSources.length && !chatWebSearch) {
    appendChatHtml(`<div class="chat-msg ai"><em>Seleziona almeno una sorgente da interrogare prima di inviare la domanda.</em></div>`);
    return;
  }

  if (activeAiController) activeAiController.abort();
  activeAiController = new AbortController();
  activeAiRequestId = 'ref-' + Date.now();
  const signal = activeAiController.signal;

  inp.value = '';
  chatHistory.push({ role: 'user', content: text });
  appendChatHtml(`<div class="chat-msg user">${escHtml(text)}</div>`);

  const preflightSteps = [];
  const renderPreflightHtml = () => {
    const rows = preflightSteps.map(s => {
      const dotCls = s.err ? 'status-dot-warn' : (s.done ? 'status-dot-ok' : 'status-dot-warn');
      return `<div class="chat-preflight-step ${s.err ? 'err' : ''}"><span class="status-dot ${dotCls}"></span><span>${escHtml(s.text)}</span></div>`;
    }).join('');
    return `<div class="chat-preflight-steps">${rows}</div><button type="button" class="btn-stop" onclick="stopActiveAiRequest('chat')">Interrompi</button>`;
  };
  const pushStep = (textStep, opts = {}) => {
    preflightSteps.push({ text: textStep, done: Boolean(opts.done), err: Boolean(opts.err) });
    if (statusBar) {
      statusBar.style.display = 'flex';
      statusBar.innerHTML = renderPreflightHtml();
    }
  };
  const updateLastStep = (textStep, opts = {}) => {
    if (!preflightSteps.length) { pushStep(textStep, opts); return; }
    preflightSteps[preflightSteps.length - 1] = { text: textStep, done: Boolean(opts.done), err: Boolean(opts.err) };
    if (statusBar) {
      statusBar.style.display = 'flex';
      statusBar.innerHTML = renderPreflightHtml();
    }
  };

  chatIsThinking = true;
  const sqlProvObj = (appSettings.providers || []).find(p => p.id === sqlSel.value);
  const textProvObj = (appSettings.providers || []).find(p => p.id === textSel.value);
  // Avoid pre-warming both SQL and Analysis Ollama models simultaneously in RAM (keep_alive: 0 loads one at a time)
  const localTagsToWarm = [];
  const needsPreflight = Boolean((sqlProvObj && sqlProvObj.kind === 'local') || (textProvObj && textProvObj.kind === 'local'));

  if (needsPreflight && statusBar) {
    const engInfo = getEngineStateForProvider(sqlProvObj || textProvObj);
    const engName = (engInfo && engInfo.label.split(':')[0]) || 'motore locale';
    pushStep(`Verifica motore ${engName}...`);
    if (localTagsToWarm.length > 0) {
      const sqlTag = (sqlProvObj && sqlProvObj.kind === 'local' && sqlProvObj.engine === 'ollama') ? sqlProvObj.model : '';
      const txtTag = (textProvObj && textProvObj.kind === 'local' && textProvObj.engine === 'ollama') ? textProvObj.model : '';
      for (const tag of localTagsToWarm) {
        const roleName = (tag === sqlTag && tag === txtTag) ? 'SQL/Analisi' : (tag === sqlTag ? 'SQL' : 'Analisi');
        updateLastStep(`Caricamento modello ${roleName} (${tag}) in RAM...`);
        const loadRes = await window.loadOllamaModelsInRam([tag], 'chat');
        if (!loadRes || !loadRes.ok) {
          const errMsg = (loadRes && loadRes.errors && loadRes.errors.join(', ')) || (loadRes && loadRes.error) || `Errore caricamento ${tag}`;
          updateLastStep(`${roleName} (${tag}): ${errMsg}`, { err: true });
        } else {
          updateLastStep(`Caricamento modello ${roleName} (${tag}) in RAM → Pronto`, { done: true });
        }
      }
      await refreshLiveRamInfo();
      window.updateChatActivationPrompt();
    } else {
      updateLastStep(`Motore ${engName} pronto`, { done: true });
    }
    pushStep('Invio della richiesta...');
  } else {
    chatStatusText = 'Riscrittura domanda in corso...';
    if (statusBar) {
      statusBar.style.display = 'flex';
      statusBar.innerHTML = `<span id="chatStatusText">${escHtml(chatStatusText)}</span><button type="button" class="btn-stop" onclick="stopActiveAiRequest('chat')">Interrompi</button>`;
    }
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
    let orch = { stato: 'ok', istruzioni_sql: text, richiede_calcolo: false, cerca_web_se_manca: false, sorgenti: chatSources };
    const hasFilmContext = Boolean(chatFilmContext);
    if (!hasFilmContext) {
      const skipDisamb = Boolean(window._nextChatSkipDisamb);
      window._nextChatSkipDisamb = false;
      const resp = await fetch('/api/ai/chat-reformulate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          text_provider_id: textSel.value,
          sql_provider_id: sqlSel.value,
          question: text,
          chat_sources: chatSources,
          chat_web_search: chatWebSearch,
          skip_disambiguation: skipDisamb,
          film_id: null,
          request_id: activeAiRequestId,
        }),
        signal,
      });
      orch = await resp.json();

      if (orch.cancelled) {
        hideStatus();
        activeAiController = null;
        activeAiRequestId = null;
        chatHistory.pop();
        appendChatHtml(`<div class="chat-msg ai"><em>Richiesta interrotta dall'utente.</em></div>`);
        return;
      }

      if (orch.stato === 'disambiguazione' && Array.isArray(orch.suggestions) && orch.suggestions.length > 0) {
        hideStatus();
        activeAiController = null;
        activeAiRequestId = null;
        const encOrig = encodeURIComponent(orch.original_phrase || '');
        const encQ = encodeURIComponent(text);
        const pills = orch.suggestions.map(s => {
          const encS = encodeURIComponent(s);
          return `<button type="button" class="did-you-mean-pill" onclick="sendDisambiguatedAiChat(decodeURIComponent('${encOrig}'), decodeURIComponent('${encS}'), decodeURIComponent('${encQ}'))">${escHtml(s)}</button>`;
        }).join('');
        const proceedBtn = `<button type="button" class="unified-cat-pill" onclick="sendDisambiguatedAiChat(decodeURIComponent('${encOrig}'), decodeURIComponent('${encOrig}'), decodeURIComponent('${encQ}'))">Procedi comunque con "${escHtml(orch.original_phrase || text)}"</button>`;
        appendChatHtml(`<div class="chat-msg ai"><div class="md-body">${escHtml(orch.domanda_utente || 'Intendevi uno di questi?')}</div><div class="chat-disamb-pills">${pills}${proceedBtn}</div></div>`);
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

      const rewritten = String(orch.domanda_riscritta || orch.istruzioni_sql || text).trim();
      hideStatus();
      activeAiController = null;
      activeAiRequestId = null;
      pendingChatConfirm = {
        originalQuestion: text,
        reformulatedQuestion: rewritten,
        sqlProviderId: sqlSel.value,
        textProviderId: textSel.value,
        chatSources,
        chatWebSearch,
        orch,
      };
      const oldCard = document.getElementById('chatConfirmCard');
      if (oldCard) oldCard.remove();
      appendChatHtml(
        `<div id="chatConfirmCard" class="chat-msg ai">
          <div class="md-body"><strong>Ho interpretato la tua richiesta così:</strong></div>
          <div id="chatReformulatedDisplay" class="md-body" style="margin:6px 0;padding:8px 10px;border-radius:8px;background:rgba(17,94,99,0.06);border:1px solid rgba(17,94,99,0.18);">${escHtml(rewritten)}</div>
          <textarea id="chatReformulatedEdit" rows="2" style="display:none;width:100%;margin:6px 0;padding:6px 8px;border-radius:8px;border:1px solid rgba(17,94,99,0.3);font:inherit;">${escHtml(rewritten)}</textarea>
          <div class="chat-disamb-pills" style="margin-top:8px;">
            <button type="button" class="btn-ai" onclick="executeConfirmedAiChat(false)">Conferma e cerca</button>
            <button type="button" class="btn-std" onclick="executeConfirmedAiChat(true)">Usa domanda originale</button>
            <button type="button" class="btn-std" onclick="editChatReformulation()">Modifica</button>
          </div>
        </div>`
      );
      return;
    }

    await window._runAiChatExecute({
      originalQuestion: text,
      confirmedQuestion: orch.istruzioni_sql || text,
      sqlProviderId: sqlSel.value,
      textProviderId: textSel.value,
      chatSources,
      chatWebSearch,
      orch,
      existingController: activeAiController,
      existingRequestId: activeAiRequestId,
      existingHideStatus: hideStatus,
    });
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

window.executeConfirmedAiChat = async function(useOriginal = false) {
  if (!pendingChatConfirm) return;
  const ed = document.getElementById('chatReformulatedEdit');
  const editedVal = (ed && ed.style.display !== 'none') ? ed.value.trim() : '';
  const ctx = pendingChatConfirm;
  pendingChatConfirm = null;
  const card = document.getElementById('chatConfirmCard');
  if (card) card.remove();

  const chosenQuestion = useOriginal
    ? ctx.originalQuestion
    : (editedVal || ctx.reformulatedQuestion || ctx.originalQuestion);

  await window._runAiChatExecute({
    originalQuestion: ctx.originalQuestion,
    confirmedQuestion: chosenQuestion,
    sqlProviderId: ctx.sqlProviderId,
    textProviderId: ctx.textProviderId,
    chatSources: ctx.chatSources,
    chatWebSearch: ctx.chatWebSearch,
    orch: ctx.orch,
  });
};

window._runAiChatExecute = async function(opts) {
  const statusBar = document.getElementById('chatStatusBar');
  const controller = opts.existingController || new AbortController();
  const reqId = opts.existingRequestId || ('chat-' + Date.now());
  activeAiController = controller;
  activeAiRequestId = reqId;
  const signal = controller.signal;
  const orch = opts.orch || {};
  const hasFilmContext = Boolean(chatFilmContext);

  let polling = true;
  let pollTimer = null;
  let hideStatus = opts.existingHideStatus;
  if (!hideStatus) {
    chatIsThinking = true;
    chatStatusText = 'Generazione query SQL con Modello SQL...';
    if (typeof window.updateChatActivationPrompt === 'function') window.updateChatActivationPrompt();
    if (statusBar) {
      statusBar.style.display = 'flex';
      statusBar.innerHTML = `<span id="chatStatusText">${escHtml(chatStatusText)}</span><button type="button" class="btn-stop" onclick="stopActiveAiRequest('chat')">Interrompi</button>`;
    }
    pollTimer = setInterval(async () => {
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
    hideStatus = () => {
      polling = false;
      if (pollTimer) clearInterval(pollTimer);
      chatIsThinking = false;
      chatStatusText = '';
      if (typeof window.updateChatActivationPrompt === 'function') window.updateChatActivationPrompt();
      const curSb = document.getElementById('chatStatusBar');
      if (curSb) {
        curSb.style.display = 'none';
        curSb.innerHTML = '';
      }
    };
  }

  try {
    // Fase 2 (SQL) -> Fase 3 (Analisi Sintetizzatore)
    const chatResp = await fetch('/api/ai/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        sql_provider_id: opts.sqlProviderId,
        text_provider_id: opts.textProviderId,
        confirmed_question: opts.confirmedQuestion,
        original_question: opts.originalQuestion,
        richiede_calcolo: Boolean(orch.richiede_calcolo),
        cerca_web_se_manca: Boolean(orch.cerca_web_se_manca),
        sorgenti: orch.sorgenti || opts.chatSources,
        chat_sources: opts.chatSources,
        chat_web_search: opts.chatWebSearch,
        messages: chatHistory,
        film_id: (chatFilmContext && chatFilmContext.source !== 'tmdb' && chatFilmContext.source !== 'unified' && chatFilmContext.source !== 'wikipedia') ? chatFilmContext.id : null,
        film_context: hasFilmContext ? chatFilmContext : null,
        search_source: searchSource,
        tmdb_film: (chatFilmContext && chatFilmContext.source === 'tmdb') ? chatFilmContext : null,
        request_id: reqId,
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
      ? formatFallbackBadgeText(data, usedLabel)
      : `${sqlUsedNote}${usedLabel}`;
    const dbCount = Number(data.db_context_count ?? 0);
    const tmdbCount = Number(data.tmdb_context_count ?? 0);
    const queriedList = Array.isArray(data.queried_sources) ? data.queried_sources : [];
    const dbNote = queriedList.length > 0
      ? `Fonti interrogate: ${queriedList.join(' · ')}`
      : (data.db_context_summary || 'Nessuna sorgente interrogata');
    const webSources = Array.isArray(data.web_sources) ? data.web_sources : [];
    const webHtml = webSources.length > 0
      ? `<div class="chat-meta" style="margin-top:6px;"><strong>Fonti Web:</strong> ${webSources.map(s => `<a href="${escHtml(s.url)}" target="_blank" rel="noopener">${escHtml(s.title || s.url)}</a>`).join(' &middot; ')}</div>`
      : '';
    const sqlHtml = data.executed_sql
      ? `<details class="sql-details"><summary>Query eseguita (${dbCount} righe)</summary><code class="sql-code">${escHtml(data.executed_sql)}</code></details>`
      : '';
    appendChatHtml(`<div class="chat-msg ai"><div class="md-body">${renderSafeMarkdown(data.text)}</div><div class="chat-meta">${escHtml(dbNote)} &middot; ${escHtml(fb)}</div>${webHtml}${sqlHtml}</div>`);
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
      ? formatFallbackBadgeText(data, usedLabel)
      : `${sqlUsedNote}${usedLabel}`;
    const dbCount = Number(data.db_context_count ?? 0);
    const tmdbCount = Number(data.tmdb_context_count ?? 0);
    const queriedList = Array.isArray(data.queried_sources) ? data.queried_sources : [];
    const dbNote = queriedList.length > 0
      ? `Fonti interrogate: ${queriedList.join(' · ')}`
      : (data.db_context_summary || 'Nessuna sorgente interrogata');
    const webSources = Array.isArray(data.web_sources) ? data.web_sources : [];
    const webHtml = webSources.length > 0
      ? `<div class="chat-meta" style="margin-top:6px;"><strong>Fonti Web:</strong> ${webSources.map(s => `<a href="${escHtml(s.url)}" target="_blank" rel="noopener">${escHtml(s.title || s.url)}</a>`).join(' &middot; ')}</div>`
      : '';
    const sqlHtml = data.executed_sql
      ? `<details class="sql-details"><summary>Query eseguita (${dbCount} righe)</summary><code class="sql-code">${escHtml(data.executed_sql)}</code></details>`
      : '';
    replyEl.innerHTML = `<div class="md-body">${renderSafeMarkdown(data.text)}</div><div class="chat-meta">${escHtml(dbNote)} &middot; ${escHtml(fb)}</div>${webHtml}${sqlHtml}`;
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

function getLocalModelRamBadgeHtml(p) {
  const engine = (p.engine || '').toLowerCase();
  if (engine === 'ollama') {
    const inRam = isOllamaModelInRam(p.model);
    return inRam
      ? '<span class="role-badge role-ok">In RAM</span>'
      : '<span class="role-badge role-installed-gray">Su disco (non in RAM)</span>';
  }
  const disc = (discoveredLocalModels || []).find(d => d.id === p.id || (normModelKey(d.model) === normModelKey(p.model) && d.engine === p.engine));
  if (disc && disc.in_ram === true) return '<span class="role-badge role-ok">In RAM</span>';
  if (disc && disc.in_ram === false) return '<span class="role-badge role-installed-gray">Su disco (non in RAM)</span>';
  return '<span class="role-badge role-fallback">Stato RAM n/d</span>';
}

function renderEngineCategoryRowsHtml(items) {
  if (!items.length) return '<div style="font-size:0.8rem;color:#64748b;">Nessuna voce rilevata.</div>';
  return items.map(e => {
    const state = e.state || (e.reachable ? 'listening' : (e.installed ? 'stopped' : 'missing'));
    const stateBadge = state === 'listening'
      ? `<span class="role-badge role-ok">Attivo · ${Number(e.model_count || 0)} modelli</span>`
      : (state === 'stopped'
          ? `<span class="role-badge role-best">Installato ma spento</span>`
          : `<span class="role-badge role-fallback">Non installato</span>`);
    let actionHtml = '';
    if (state === 'missing') {
      if (e.hw_status === 'not_recommended' || e.hw_compatible === false) {
        const reason = e.hw_reason || 'Risorse hardware insufficienti';
        actionHtml = `<span class="role-badge role-err" title="${escHtml(reason)}">Non consigliato su questo hardware</span>`;
      } else if (e.download_url) {
        const heavyNote = e.hw_status === 'heavy'
          ? `<span class="role-badge role-best" title="${escHtml(e.hw_reason || 'Può risultare lento')}">Pesante</span>`
          : '';
        actionHtml = `${heavyNote}<a class="btn-outline-cream" style="text-decoration:none;padding:2px 8px;font-size:0.76rem;" href="${escHtml(e.download_url)}" target="_blank" rel="noopener">Scarica / Installa</a>`;
      }
    }
    return `
      <div class="provider-row" style="padding:5px 8px;margin-bottom:4px;">
        <span style="font-size:0.82rem;"><strong>${escHtml(e.label)}</strong></span>
        <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
          ${stateBadge}
          ${actionHtml}
        </div>
      </div>
    `;
  }).join('');
}

function renderDetectedModelsHtml(enginesHtml) {
  const allProviders = appSettings.providers || [];
  const localModels = allProviders.filter(p => p.kind === 'local');
  const allEngines = Array.isArray(localEnginesStatus) ? localEnginesStatus : [];

  const runtimes = allEngines.filter(e => (e.category || 'runtime') === 'runtime');
  const harnesses = allEngines.filter(e => e.category === 'app_harness');
  const tools = allEngines.filter(e => e.category === 'tool_extractor');
  const ragMcp = allEngines.filter(e => e.category === 'rag_mcp');
  const cloudEntries = allEngines.filter(e => e.category === 'cloud');

  const cloudRowsHtml = cloudEntries.length
    ? cloudEntries.map(c => {
        const configured = Boolean(c.installed || c.reachable);
        const badge = configured
          ? `<span class="role-badge role-ok">Chiave API configurata (${Number(c.model_count || 0)})</span>`
          : `<span class="role-badge role-fallback">Non configurata</span>`;
        const btn = configured
          ? ''
          : `<button type="button" class="btn-outline-cream" style="padding:2px 8px;font-size:0.76rem;" onclick="openCloudKeySettings()">Configura</button>`;
        return `
          <div class="provider-row" style="padding:5px 8px;margin-bottom:4px;">
            <span style="font-size:0.82rem;"><strong>${escHtml(c.label)}</strong></span>
            <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">${badge}${btn}</div>
          </div>
        `;
      }).join('')
    : '<div style="font-size:0.8rem;color:#64748b;">Nessun provider cloud rilevato.</div>';

  const discOnlyLocal = (discoveredLocalModels || []).filter(d => !localModels.some(p => p.id === d.id));
  const combinedLocal = [...localModels, ...discOnlyLocal];
  const localModelsRowsHtml = combinedLocal.length
    ? combinedLocal.map(p => `
        <div class="provider-row" style="padding:5px 8px;margin-bottom:4px;">
          <span style="font-size:0.82rem;"><strong>${escHtml(p.model || p.name)}</strong> <small style="color:#64748b;">(${escHtml(p.engine || 'locale')})</small></span>
          ${getLocalModelRamBadgeHtml(p)}
        </div>
      `).join('')
    : '<div style="font-size:0.8rem;color:#64748b;">Nessun modello locale su disco.</div>';

  return `
    <div class="sub-panel">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:8px;">
        <h3 style="margin:0;">Modelli e motori rilevati</h3>
        <button type="button" id="rescanBtn" class="btn-outline-cream" onclick="rescanLocalModels()">↻ Rilancia scansione</button>
      </div>
      <div style="font-size:0.8rem;font-weight:700;color:var(--muted);margin:6px 0 4px;">1. Motori di inferenza (Runtime)</div>
      ${renderEngineCategoryRowsHtml(runtimes)}
      <div style="font-size:0.8rem;font-weight:700;color:var(--muted);margin:10px 0 4px;">2. Modelli locali (su disco / in RAM)</div>
      ${localModelsRowsHtml}
      <div style="font-size:0.8rem;font-weight:700;color:var(--muted);margin:10px 0 4px;">3. App / Interfacce esterne &amp; Harness</div>
      ${renderEngineCategoryRowsHtml(harnesses)}
      <div style="font-size:0.8rem;font-weight:700;color:var(--muted);margin:10px 0 4px;">4. Tool ed Estrattori locali non-LLM</div>
      ${renderEngineCategoryRowsHtml(tools)}
      <div style="font-size:0.8rem;font-weight:700;color:var(--muted);margin:10px 0 4px;">5. RAG e Protocolli / Connettori</div>
      ${renderEngineCategoryRowsHtml(ragMcp)}
      <div style="font-size:0.8rem;font-weight:700;color:var(--muted);margin:10px 0 4px;">6. Provider Cloud</div>
      ${cloudRowsHtml}
      <div id="rescanStatus" style="margin-top:6px;font-size:0.8rem;color:#475569;"></div>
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
  const isCustom = appSettings.setup_mode === 'custom';
  const sqlProv = allProviders.find(p => p.id === appSettings.sql_provider_id)
    || getProvidersForRole('sql')[0]
    || null;
  const textProv = allProviders.find(p => p.id === appSettings.text_provider_id)
    || getProvidersForRole('text')[0]
    || null;
  const hasAnySetup = Boolean(sqlProv || textProv);
  const setupModeLabel = !hasAnySetup ? 'Non configurato' : (isCustom ? 'Setup personalizzato' : 'Setup consigliato attivo');
  const setupBadgeCls = !hasAnySetup ? 'role-fallback' : 'role-installed';

  const renderRoleCard = (prefix, roleBadgeText, roleBadgeCls, primaryBadgeText, prov) => {
    const label = prov
      ? `${formatProviderLabel(prov.name, prov.model)} — Principale (${getKindShortLabel(prov)})`
      : 'Non assegnato';
    const dlJob = (prov && prov.kind === 'local') ? getActiveDownloadForModel(prov.model) : null;
    const dlBadge = dlJob
      ? `<span class="role-badge role-warn">Download ${dlJob.percent !== null && dlJob.percent !== undefined ? `${dlJob.percent}%` : 'in corso...'}</span>`
      : '';
    return `
      <div class="setup-role-card">
        <div class="setup-role-title"><strong>${escHtml(prefix)}:</strong> ${escHtml(label)}</div>
        <div class="setup-role-badges">
          <span class="role-badge ${roleBadgeCls}">${escHtml(roleBadgeText)}</span>
          ${prov ? `<span class="role-badge role-best">${escHtml(primaryBadgeText)}</span>` : ''}
          ${dlBadge}
        </div>
      </div>
    `;
  };

  const cloudFallbacks = [];
  const seenFb = new Set();
  allProviders.forEach(p => {
    if (p.kind !== 'local' && p.enabled !== false && String(p.api_key || '').trim()) {
      const shortName = String(p.name || p.engine || 'Cloud').replace(/\s*\([^)]*\)\s*/g, '').trim();
      const key = shortName.toLowerCase();
      if (!seenFb.has(key)) {
        seenFb.add(key);
        cloudFallbacks.push(`${shortName} (cloud)`);
      }
    }
  });
  const fallbackNote = cloudFallbacks.length
    ? `<div style="margin-top:8px;font-size:0.8rem;color:#475569;">Fallback cloud attivi: ${escHtml(cloudFallbacks.join(', '))}</div>`
    : '';

  return `
    <div id="currentSetupPanel" class="sub-panel">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:8px;">
        <h3 style="margin:0;">Setup corrente</h3>
        <span class="role-badge ${setupBadgeCls}">${setupModeLabel}</span>
      </div>
      <div class="setup-roles-grid">
        ${renderRoleCard('SQL', 'SQL', 'role-sql', 'Principale (SQL)', sqlProv)}
        ${renderRoleCard('Analisi', 'Analisi del testo', 'role-ok', 'Principale (Analisi)', textProv)}
      </div>
      ${fallbackNote}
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

function formatEngineDiagBadge(engineObj, fallbackLabel) {
  if (!engineObj) {
    return `<span class="role-badge role-fallback">${escHtml(fallbackLabel)}: Non installato</span>`;
  }
  const state = engineObj.state || (engineObj.reachable ? 'listening' : (engineObj.installed ? 'stopped' : 'missing'));
  if (state === 'listening') {
    const cnt = Number(engineObj.model_count || 0);
    return `<span class="role-badge role-ok">${escHtml(engineObj.label)}: Attivo (${cnt} modelli)</span>`;
  }
  if (state === 'stopped') {
    return `<span class="role-badge role-best">${escHtml(engineObj.label)}: Installato ma spento</span>`;
  }
  return `<span class="role-badge role-fallback">${escHtml(engineObj.label)}: Non installato</span>`;
}

function renderDiagnosticEngineChoiceBoxHtml(hwData, engines) {
  const hw = (hwData && hwData.hardware) || {};
  const osLabel = hw.os ? `${hw.os}${hw.arch ? ` (${hw.arch})` : ''}` : 'n/d';
  const availRam = Number(hw.available_ram_gb || 0);
  const totalRam = Number(hw.total_ram_gb || 0);
  const ramLabel = totalRam > 0 ? `${availRam.toFixed(1)} GB liberi / ${totalRam.toFixed(1)} GB` : 'n/d';

  const ollamaEng = (engines || []).find(e => e.id === 'ollama') || null;
  const lmEng = (engines || []).find(e => e.id === 'lmstudio') || null;
  const ollamaState = ollamaEng ? (ollamaEng.state || (ollamaEng.reachable ? 'listening' : (ollamaEng.installed ? 'stopped' : 'missing'))) : 'missing';
  const lmState = lmEng ? (lmEng.state || (lmEng.reachable ? 'listening' : (lmEng.installed ? 'stopped' : 'missing'))) : 'missing';

  const ollamaActionHtml = ollamaState === 'listening'
    ? '<span class="role-badge role-ok">Attivo</span>'
    : (ollamaState === 'stopped'
        ? '<span class="role-badge role-best">Avvia Ollama (già installato)</span>'
        : '<button type="button" class="btn-ai" onclick="openOllamaDownload()">Scarica Ollama</button>');

  const lmActionHtml = lmState === 'listening'
    ? '<span class="role-badge role-ok">Attivo (:1234)</span>'
    : (lmState === 'stopped'
        ? '<span class="role-badge role-best">Apri LM Studio → avvia server porta 1234</span>'
        : '<span class="role-badge role-fallback">Non installato</span>');

  return `
    <div class="sub-panel" style="margin:0 0 12px;">
      <h4 style="margin:0 0 6px;font-size:0.9rem;">Diagnosi motori e scelta libera</h4>
      <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;margin-bottom:8px;font-size:0.8rem;">
        <span class="role-badge role-installed-gray">OS: ${escHtml(osLabel)}</span>
        <span class="role-badge role-installed-gray">RAM: ${escHtml(ramLabel)}</span>
        ${formatEngineDiagBadge(ollamaEng, 'Ollama')}
        ${formatEngineDiagBadge(lmEng, 'LM Studio')}
      </div>
      <p style="font-size:0.8rem;color:#475569;margin:0 0 8px;">
        <strong>Perché consigliamo Ollama:</strong> installazione e aggiornamento rapidi, rilascio automatico della RAM con <code>keep_alive: 0</code> e integrazione diretta via CLI senza dover tenere aperta un'interfaccia grafica esterna.
      </p>
      <div style="display:flex;flex-direction:column;gap:6px;">
        <div class="provider-row" style="margin:0;">
          <div><strong>Ollama</strong> <small>(Consigliato per l'automazione)</small></div>
          <div>${ollamaActionHtml}</div>
        </div>
        <div class="provider-row" style="margin:0;">
          <div><strong>LM Studio</strong> <small>(Alternativa con interfaccia grafica${lmState === 'stopped' ? ' · già installato, avvia il server locale su porta 1234' : ''})</small></div>
          <div>${lmActionHtml}</div>
        </div>
        <div class="provider-row" style="margin:0;">
          <div><strong>Solo API Cloud</strong> <small>(Gemini, OpenAI, Claude · zero RAM, nessuna installazione locale)</small></div>
          <div><button type="button" class="btn-outline-cream" onclick="openCloudKeySettings()">Configura API Cloud</button></div>
        </div>
      </div>
    </div>
  `;
}

function renderRecommendedSetupHtml(hwData, engines) {
  const gate = (hwData && hwData.gate) || { passed: true };
  if (!gate.passed && !setupCustomMode) {
    return `
      <div id="setupAssistantPanel" class="sub-panel">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:6px;">
          <h3 style="margin:0;">Modelli consigliati e stato download</h3>
          <button type="button" class="btn-outline-cream" onclick="enterCustomSetupMode()">Setup personalizzato</button>
        </div>
        <p style="font-size:0.88rem;color:#b91c1c;margin:0;">
          Il sistema non raggiunge i requisiti minimi per l'AI locale. Puoi comunque usare provider <strong>Cloud</strong> oppure la ricerca deterministica integrata.
        </p>
      </div>
    `;
  }
  const rec = (hwData && hwData.recommendation) || {};
  const allAlts = Array.isArray(rec.alternatives) ? rec.alternatives : [];
  const lmCanPull = (engines || []).some(e => e.id === 'lmstudio' && e.can_pull);
  const ollamaReachable = (engines || []).some(e => e.id === 'ollama' && e.reachable);
  const ollamaInstalled = isOllamaInstalledOrListening();
  const busy = Boolean(activeInstallJob && !activeInstallJob.done);
  const diagChoiceBoxHtml = renderDiagnosticEngineChoiceBoxHtml(hwData, engines);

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
    const enriched = list.map(m => {
      const installed = isCatalogModelInstalled(m);
      let rank = 2;
      let statusBadgeHtml = '';
      if (installed) {
        statusBadgeHtml = '<span class="role-badge role-ok">Già installato</span>';
        rank = (gate.passed && m.fits_hardware) ? (primary && m.id === primary.id ? 0 : 1) : 2;
      } else if (gate.passed && m.fits_hardware) {
        rank = (primary && m.id === primary.id) ? 0 : 1;
        statusBadgeHtml = `<span class="role-badge role-best">${primary && m.id === primary.id ? '★ ' : ''}Installabile — Consigliato</span>`;
      } else {
        rank = 2;
        statusBadgeHtml = '<span class="role-badge role-err" title="Richiede più RAM o può risultare lento in modalità CPU-only">Installabile — Pesante / Lento</span>';
      }
      return { m, installed, rank, statusBadgeHtml };
    });
    enriched.sort((a, b) => {
      if (a.rank !== b.rank) return a.rank - b.rank;
      if (a.installed !== b.installed) return a.installed ? -1 : 1;
      return 0;
    });
    return enriched.map(({ m, installed, statusBadgeHtml }) => {
      let rightControls = '';
      if (installed) {
        const provIdx = (appSettings.providers || []).findIndex(
          p => p.kind === 'local' && normModelKey(p.model) === normModelKey(m.ollama_tag || m.id)
        );
        const rmBtn = provIdx >= 0
          ? `<button type="button" class="btn-danger" style="padding:2px 8px;font-size:0.76rem;" onclick="uninstallLocalProvider(${provIdx})">Rimuovi</button>`
          : '';
        rightControls = `${statusBadgeHtml}${rmBtn}`;
      } else {
        const lmModelArg = String(m.lmstudio_id || m.ollama_tag || '').split(' ')[0];
        const installBtn = ollamaReachable
          ? `<button type="button" class="btn-install-soft" ${busy ? 'disabled' : ''} onclick="installLocalModel('ollama', '${escHtml(m.ollama_tag)}', '${escHtml(m.role)}')">Installa</button>`
          : (lmCanPull && lmModelArg
              ? `<button type="button" class="btn-install-soft" ${busy ? 'disabled' : ''} onclick="installLocalModel('lmstudio', '${escHtml(lmModelArg)}', '${escHtml(m.role)}')">Installa (LM Studio)</button>`
              : (m.gguf_repo && m.gguf_file
                  ? `<button type="button" class="btn-install-soft" ${busy ? 'disabled' : ''} onclick="installLocalModel('llama_cpp', '${escHtml(m.ollama_tag)}', '${escHtml(m.role)}', 'https://huggingface.co/${escHtml(m.gguf_repo)}/resolve/main/${escHtml(m.gguf_file)}', '${escHtml(m.gguf_file)}')">Scarica GGUF</button>`
                  : `<button type="button" class="btn-install-soft" disabled title="Installa prima Ollama o LM Studio (CLI lms)">Installa</button>`));
        rightControls = `${statusBadgeHtml}${installBtn}`;
      }
      return `
        <div class="provider-row">
          <div>
            <strong>${escHtml(m.label)}</strong>
            <small>(${escHtml(m.quant || '')}, ~${escHtml(m.size_gb)} GB)</small>
          </div>
          <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
            ${rightControls}
          </div>
        </div>
      `;
    }).join('');
  };

  return `
    <div id="setupAssistantPanel" class="sub-panel">
      <h3 style="margin:0 0 4px;">Modelli consigliati e stato download</h3>
      <p style="font-size:0.8rem;color:#475569;margin:0 0 10px;">Modelli raccomandati per l'hardware rilevato. I modelli non presenti possono essere installati con un clic.</p>
      <div id="localInstallStatus" style="margin:0 0 8px;font-size:0.84rem;color:#334155;">${renderInstallStatusBoxHtml()}</div>
      ${diagChoiceBoxHtml}
      <h4 style="margin:6px 0 6px;font-size:0.88rem;color:var(--text);">Modelli per SQL (riformulazione + query)</h4>
      ${renderRoleList('sql', rec.sql_primary, rec.sql_alternative)}
      <h4 style="margin:12px 0 6px;font-size:0.88rem;color:var(--text);">Modelli per Analisi del testo (riassunto e risposta)</h4>
      ${renderRoleList('text', rec.text_primary, rec.text_alternative)}
      <div style="margin-top:12px;display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;">
        <button type="button" class="btn-outline-cream" ${busy ? 'disabled' : ''} onclick="enterCustomSetupMode()">Setup personalizzato</button>
        <button type="button" class="btn-ai" ${busy ? 'disabled' : ''} onclick="applyRecommendedSetup()">Applica setup consigliato</button>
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
  syncSourceButtonsAndFilters();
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
  syncSourceButtonsAndFilters();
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
    } else if (p.kind === 'cloud' && Boolean(String(p.api_key || '').trim())) {
      p.enabled = true;
      p.role = 'both';
      p.enabled_sql = true;
      p.enabled_text = true;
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
          <li><strong>Compila il modulo:</strong> accetta i termini, indica <em>Desktop Application</em> / <em>Personal Project</em>, inserisci <code>Mestolo 2011</code> come nome app, <code>http://localhost</code> come URL e una breve descrizione.</li>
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
  syncSourceButtonsAndFilters();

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
  syncSourceButtonsAndFilters();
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

function renderCloudProvidersCardHtml() {
  const cloudProviders = (appSettings.providers || []).filter(p => p.kind !== 'local' && String(p.api_key || '').trim());
  const groups = [];
  const groupMap = new Map();
  cloudProviders.forEach(p => {
    const key = `${p.engine || p.name}::${p.api_key}`;
    if (!groupMap.has(key)) {
      const grp = {
        key,
        engine: p.engine || '',
        api_key: p.api_key,
        name: p.name || p.engine || 'Cloud',
        models: [],
      };
      groupMap.set(key, grp);
      groups.push(grp);
    }
    if (p.model) groupMap.get(key).models.push(p.model);
  });

  const savedKeysHtml = groups.length
    ? groups.map(g => {
        const modelsStr = g.models.length ? ` — ${g.models.join(', ')}` : '';
        const encEngine = encodeURIComponent(g.engine);
        const encKey = encodeURIComponent(g.api_key);
        return `
          <div class="provider-row">
            <div>
              <strong>${escHtml(g.name)}</strong>${escHtml(modelsStr)}
            </div>
            <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
              <span class="role-badge role-ok">Chiave attiva</span>
              <button type="button" class="btn-danger" onclick="removeCloudKeyGroup(decodeURIComponent('${encEngine}'), decodeURIComponent('${encKey}'))">Rimuovi</button>
            </div>
          </div>
        `;
      }).join('')
    : '<p style="font-size:0.84rem;color:#64748b;margin:0 0 8px;">Nessuna chiave API cloud configurata.</p>';

  return `
    <div class="sub-panel">
      <h3 style="margin:0 0 4px;">Provider Cloud e Chiavi API</h3>
      <p style="font-size:0.8rem;color:#475569;margin:0 0 10px;">Configura le chiavi per i modelli cloud attivi</p>
      ${savedKeysHtml}
      <div class="cloud-inline-row">
        <span class="cloud-inline-label">Aggiungi nuova chiave:</span>
        <select id="addCloudPreset" class="cloud-inline-select">
          <option value="gemini">Provider: Gemini (Google)</option>
          <option value="openai">Provider: ChatGPT (OpenAI)</option>
          <option value="anthropic">Provider: Claude (Anthropic)</option>
        </select>
        <input id="addCloudKey" class="cloud-inline-input" type="password" placeholder="Incolla qui la tua API Key..." />
        <button type="button" id="addCloudBtn" class="btn-ai" onclick="addProviderFromSettings()">Aggiungi e verifica</button>
      </div>
      <div id="cloudAddStatus" style="margin-top:6px;font-size:0.82rem;color:#475569;"></div>
    </div>
  `;
}

window.removeCloudKeyGroup = async function(engine, apiKey) {
  const removedIds = new Set();
  appSettings.providers = (appSettings.providers || []).filter(p => {
    const match = p.kind !== 'local' && (p.engine || '') === engine && (p.api_key || '') === apiKey;
    if (match) removedIds.add(p.id);
    return !match;
  });
  appSettings.fallback_order = (appSettings.fallback_order || []).filter(id => !removedIds.has(id));
  if (removedIds.has(appSettings.sql_provider_id)) {
    const nextSql = getProvidersForRole('sql')[0];
    appSettings.sql_provider_id = nextSql ? nextSql.id : '';
  }
  if (removedIds.has(appSettings.text_provider_id)) {
    const nextText = getProvidersForRole('text')[0];
    appSettings.text_provider_id = nextText ? nextText.id : '';
  }
  await persistAppSettings();
  window.openAiSettings('ai');
};

window.startImdbSync = async function() {
  const btn = document.getElementById('imdbSyncBtn');
  const stEl = document.getElementById('imdbSyncStatus');
  if (btn) btn.disabled = true;
  if (stEl) stEl.textContent = 'Avvio aggiornamento IMDb Datasets...';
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
      if (stEl) stEl.textContent = res.error || 'Errore avvio sync IMDb.';
      if (btn) btn.disabled = false;
      imdbSyncJob = null;
      return;
    }
    const timer = setInterval(async () => {
      try {
        const pr = await fetch('/api/imdb/sync-progress?job_id=' + encodeURIComponent(jobId));
        const pd = await pr.json();
        const curEl = document.getElementById('imdbSyncStatus');
        if (curEl) curEl.textContent = pd.message || 'Aggiornamento in corso...';
        if (pd.done) {
          clearInterval(timer);
          imdbSyncJob = null;
          const sr = await fetch('/api/imdb/status');
          const sd = await sr.json();
          if (sd && sd.ok) {
            imdbStatus = sd;
            syncSourceButtonsAndFilters();
          }
          if (activeSettingsTab === 'databases') window.openAiSettings('databases');
        }
      } catch { /* retry on next tick */ }
    }, 1000);
  } catch (err) {
    if (stEl) stEl.textContent = 'Errore: ' + err.message;
    if (btn) btn.disabled = false;
    imdbSyncJob = null;
  }
};

window.openAiSettings = function(tabName = activeSettingsTab || 'updates') {
  isAiChatOpen = false;
  activeSettingsTab = tabName;
  const enginesHtml = (localEnginesStatus || []).map(e => {
    const state = e.state || (e.reachable ? 'listening' : (e.installed ? 'stopped' : 'missing'));
    if (state === 'listening') {
      return `<span class="role-badge role-ok">${escHtml(e.label)}: In ascolto · ${e.model_count} modelli</span>`;
    }
    if (state === 'stopped') {
      return `<span class="role-badge role-best">${escHtml(e.label)}: Installato ma spento</span>`;
    }
    return `<span class="role-badge role-fallback">${escHtml(e.label)}: Non installato</span>`;
  }).join(' ');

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
      ${renderDetectedModelsHtml(enginesHtml)}
      ${renderCurrentSetupSummaryHtml()}
      ${renderRecommendedSetupHtml(hardwareInfo, localEnginesStatus)}
      ${renderCloudProvidersCardHtml()}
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
        <div class="provider-row">
          <div>
            <strong>IMDb Non-Commercial Datasets</strong>
            <div style="font-size:0.8rem;color:#475569;">
              ${imdbStatus.available
                ? `Indicizzati ${Number(imdbStatus.count || 0).toLocaleString('it-IT')} film (${escHtml(String(imdbStatus.size_mb || 0))} MB)${imdbStatus.last_updated ? ` · Ultimo aggiornamento: ${escHtml(imdbStatus.last_updated.slice(0, 10))}` : ''}`
                : 'Non ancora scaricato (database separato <code>imdb_titles.db</code>)'}
            </div>
            <div id="imdbSyncStatus" style="font-size:0.78rem;color:#475569;margin-top:3px;"></div>
            <div style="font-size:0.74rem;color:#64748b;margin-top:3px;">Information courtesy of IMDb (<a href="https://www.imdb.com" target="_blank" rel="noopener">https://www.imdb.com</a>). Used with permission.</div>
          </div>
          <button type="button" id="imdbSyncBtn" class="btn-outline-cream" ${imdbSyncJob ? 'disabled' : ''} onclick="startImdbSync()">Aggiorna IMDb Datasets</button>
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
      ${renderStreamingManagementHtml()}
      ${renderApiKeyCardHtml('tmdb', 'settings')}
      ${renderApiKeyCardHtml('omdb', 'settings')}
      <div class="modal-footer">
        <button type="button" class="btn-save" onclick="saveSettingsModal()">Salva impostazioni</button>
      </div>
    `;
  } else if (activeSettingsTab === 'updates') {
    tabBody = `
      <div class="sub-panel">
        <h3>Aggiornamenti Mestolo 2011 (v${escHtml(currentAppVersion)})</h3>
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
          Avvia la rimozione di <strong>Mestolo 2011</strong> dal sistema (uninstaller su Windows / spostamento nel Cestino su macOS).
        </p>
        <label style="display:flex;gap:8px;align-items:center;margin-bottom:12px;font-size:0.92rem;">
          <input type="checkbox" id="uninstallKeepDb" />
          Mantieni il database locale modificato (<code>mereghetti_full.db</code>)
        </label>
        <div id="uninstallConfirmBox">
          <button type="button" class="btn-danger" onclick="promptUninstallConfirm()">Disinstalla Mestolo 2011</button>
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
    <p style="font-size:0.9rem;color:#b91c1c;margin:0 0 10px;">Confermi la disinstallazione di Mestolo 2011? ${note}</p>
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
window.removeProvider = async (idx) => {
  const removed = appSettings.providers.splice(idx, 1)[0];
  if (removed) {
    appSettings.fallback_order = (appSettings.fallback_order || []).filter(id => id !== removed.id);
    if (appSettings.sql_provider_id === removed.id) appSettings.sql_provider_id = '';
    if (appSettings.text_provider_id === removed.id) appSettings.text_provider_id = '';
  }
  await persistAppSettings();
  window.openAiSettings('ai');
};
window.moveProvider = async (idx, delta) => {
  const target = idx + delta;
  if (target < 0 || target >= appSettings.providers.length) return;
  const arr = appSettings.providers;
  [arr[idx], arr[target]] = [arr[target], arr[idx]];
  appSettings.fallback_order = arr.map(p => p.id);
  await persistAppSettings();
  window.openAiSettings('ai');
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
      role: 'both',
      enabled: true,
      enabled_sql: true,
      enabled_text: true,
    });
    appSettings.fallback_order.push(id);
  });

  appSettings.fallback_order = (appSettings.providers || []).map(p => p.id);
  await persistAppSettings();
  window.openAiSettings('ai');
  const stAfter = document.getElementById('cloudAddStatus');
  if (stAfter) stAfter.innerHTML = `<span style="color:#15803d;font-weight:600;">Chiave API validata e salvata: ${modelsToAdd.length} modell${modelsToAdd.length === 1 ? 'o aggiunto' : 'i aggiunti'}.</span>`;
};

window.addAdvancedProviderFromSettings = async () => {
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
  await persistAppSettings();
  window.openAiSettings('ai');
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

startupReadyPromise = (async function initApp() {
  try {
    const resp = await fetch('/api/startup');
    const data = await resp.json();
    currentAppVersion = data.app_version || currentAppVersion;
    appSettings = { ...appSettings, ...(data.settings || {}) };
    if (typeof data.offline === 'boolean') isOffline = data.offline;
    if (data.omdb_quota) omdbQuotaStatus = { ...omdbQuotaStatus, ...data.omdb_quota };
    settingsLoadedFromServer = true;
    syncSourceButtonsAndFilters();
    if ((appSettings.tmdb_api_key || '').trim()) ensureTmdbGenresLoaded();
    hardwareInfo = data.hardware || null;
    localEnginesStatus = data.local_engines_status || [];
    if (data.imdb_status) imdbStatus = data.imdb_status;
    updateImdbStaleBanner();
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
