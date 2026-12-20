import os
import json
import sqlite3
import webbrowser
import urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer

DB_PATH = r"C:\dev\Mereghetti_2011\Mereghetti_2011_app\data\db\mereghetti_full.db"
PORT = 8766

SEARCH_FIELDS = [
    ("titolo_it",   "Trovato nel titolo",            "#1d4ed8"),
    ("titolo_orig", "Trovato nel titolo originale",  "#7c3aed"),
    ("regista",     "Trovato nel regista",           "#0f766e"),
    ("cast",        "Trovato nel cast",              "#b45309"),
    ("recensione",  "Trovato nella recensione",      "#be123c"),
    ("paese",       "Trovato nel paese",             "#4338ca"),
    ("anno",        "Trovato nell'anno",             "#0369a1"),
]

HTML_PAGE = r"""<!DOCTYPE html>
<html lang="it">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Il Mereghetti</title>
<style>
  :root {
    --bg-grad: radial-gradient(circle at 20% 0%, #1e293b 0%, #0f172a 55%, #020617 100%);
    --card: #ffffff;
    --text: #0f172a;
    --muted: #475569;
    --accent: #3b82f6;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    min-height: 100vh;
    font-family: 'Segoe UI', system-ui, -apple-system, sans-serif;
    background: var(--bg-grad);
    color: #f8fafc;
    padding: 0 18px 60px;
  }
  .hero {
    max-width: 820px;
    margin: 0 auto;
    padding: 80px 0 28px;
    text-align: center;
    transition: padding 0.25s ease;
  }
  .hero.compact { padding: 30px 0 18px; }
  .brand {
    font-size: 2.8rem;
    font-weight: 800;
    letter-spacing: -0.03em;
    margin: 0 0 6px;
    background: linear-gradient(90deg, #fde68a, #f59e0b, #fb923c);
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
  }
  .subtitle {
    margin: 0 0 24px;
    color: #94a3b8;
    font-size: 1.05rem;
  }
  .search-box {
    display: flex;
    gap: 10px;
    background: rgba(255, 255, 255, 0.08);
    padding: 10px;
    border-radius: 18px;
    border: 1px solid rgba(255, 255, 255, 0.16);
    box-shadow: 0 20px 50px rgba(0, 0, 0, 0.45);
    backdrop-filter: blur(8px);
  }
  .search-box input {
    flex: 1;
    border: none;
    outline: none;
    background: transparent;
    color: #ffffff;
    font-size: 1.15rem;
    padding: 12px 16px;
  }
  .search-box input::placeholder { color: #94a3b8; }
  .search-box button {
    border: none;
    border-radius: 12px;
    padding: 0 28px;
    font-size: 1.05rem;
    font-weight: 700;
    color: #0f172a;
    background: linear-gradient(135deg, #fde047, #f59e0b);
    cursor: pointer;
    transition: transform 0.15s ease, filter 0.15s ease;
  }
  .search-box button:hover { filter: brightness(1.08); transform: translateY(-1px); }

  .adv-toggle-row {
    margin-top: 14px;
    display: flex;
    justify-content: center;
    gap: 12px;
    flex-wrap: wrap;
  }
  .btn-link {
    background: none;
    border: 1px solid rgba(255, 255, 255, 0.2);
    color: #cbd5e1;
    padding: 6px 14px;
    border-radius: 999px;
    font-size: 0.9rem;
    cursor: pointer;
    transition: background 0.15s ease, color 0.15s ease;
  }
  .btn-link:hover { background: rgba(255, 255, 255, 0.1); color: #ffffff; }

  .adv-panel {
    display: none;
    margin-top: 14px;
    text-align: left;
    background: rgba(15, 23, 42, 0.85);
    border: 1px solid rgba(255, 255, 255, 0.16);
    border-radius: 16px;
    padding: 18px 20px;
    box-shadow: 0 16px 40px rgba(0, 0, 0, 0.45);
  }
  .adv-panel.open { display: block; }
  .adv-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
    gap: 12px;
  }
  .adv-field label {
    display: block;
    font-size: 0.8rem;
    color: #94a3b8;
    margin-bottom: 4px;
    font-weight: 600;
  }
  .adv-field input, .adv-field select {
    width: 100%;
    padding: 8px 10px;
    border-radius: 8px;
    border: 1px solid rgba(255, 255, 255, 0.2);
    background: #1e293b;
    color: #f8fafc;
    font-size: 0.95rem;
    outline: none;
  }
  .adv-checks {
    margin-top: 14px;
    padding-top: 12px;
    border-top: 1px solid rgba(255, 255, 255, 0.1);
    display: flex;
    flex-wrap: wrap;
    gap: 10px 16px;
    align-items: center;
  }
  .adv-checks-title {
    font-size: 0.82rem;
    color: #94a3b8;
    font-weight: 600;
    margin-right: 4px;
  }
  .adv-checks label {
    font-size: 0.9rem;
    color: #e2e8f0;
    display: inline-flex;
    align-items: center;
    gap: 6px;
    cursor: pointer;
  }

  .results {
    max-width: 960px;
    margin: 12px auto 0;
  }
  .empty-msg {
    text-align: center;
    margin-top: 40px;
    font-size: 1.15rem;
    color: #cbd5e1;
  }
  .error-msg {
    text-align: center;
    margin-top: 30px;
    padding: 14px 20px;
    border-radius: 12px;
    background: rgba(239, 68, 68, 0.18);
    border: 1px solid rgba(239, 68, 68, 0.45);
    color: #fecaca;
  }
  .section { margin-bottom: 30px; }
  .section-header {
    display: flex;
    align-items: center;
    gap: 10px;
    margin-bottom: 12px;
    font-size: 1.1rem;
    font-weight: 700;
    color: #f8fafc;
  }
  .badge {
    font-size: 0.82rem;
    font-weight: 700;
    padding: 3px 10px;
    border-radius: 999px;
    color: #ffffff;
  }
  .card {
    background: var(--card);
    color: var(--text);
    border-radius: 14px;
    padding: 16px 20px;
    margin-bottom: 12px;
    box-shadow: 0 10px 24px rgba(0, 0, 0, 0.28);
    border-left: 6px solid var(--accent);
    cursor: pointer;
    transition: transform 0.12s ease, box-shadow 0.12s ease;
  }
  .card:hover {
    transform: translateY(-2px);
    box-shadow: 0 14px 30px rgba(0, 0, 0, 0.36);
  }
  .card-top {
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    gap: 16px;
    flex-wrap: wrap;
    margin-bottom: 6px;
  }
  .film-title {
    margin: 0;
    font-size: 1.25rem;
    font-weight: 800;
    color: #0f172a;
  }
  .stars {
    font-size: 1.1rem;
    font-weight: 800;
    color: #d97706;
    white-space: nowrap;
  }
  .meta {
    font-size: 0.92rem;
    color: var(--muted);
    line-height: 1.45;
  }
  .meta strong { color: #0f172a; }
  mark {
    background: #fef08a;
    color: #0f172a;
    padding: 0 3px;
    border-radius: 4px;
    font-weight: 600;
  }

  /* Modale scheda completa */
  .modal-backdrop {
    display: none;
    position: fixed;
    inset: 0;
    background: rgba(2, 6, 23, 0.78);
    backdrop-filter: blur(4px);
    z-index: 1000;
    padding: 24px;
    overflow-y: auto;
    align-items: flex-start;
    justify-content: center;
  }
  .modal-backdrop.open { display: flex; }
  .modal-card {
    background: #ffffff;
    color: #0f172a;
    width: 100%;
    max-width: 780px;
    border-radius: 18px;
    padding: 28px 32px 24px;
    margin: 24px auto;
    box-shadow: 0 25px 60px rgba(0, 0, 0, 0.55);
    position: relative;
  }
  .modal-close {
    position: absolute;
    top: 16px;
    right: 18px;
    border: none;
    background: #e2e8f0;
    color: #0f172a;
    width: 34px;
    height: 34px;
    border-radius: 999px;
    font-size: 1.3rem;
    line-height: 1;
    cursor: pointer;
    font-weight: 700;
  }
  .modal-close:hover { background: #cbd5e1; }
  .modal-title {
    margin: 0 40px 6px 0;
    font-size: 1.7rem;
    font-weight: 800;
    color: #0f172a;
  }
  .modal-stars {
    font-size: 1.35rem;
    font-weight: 800;
    color: #d97706;
    margin-bottom: 12px;
  }
  .modal-meta {
    font-size: 0.98rem;
    color: #334155;
    margin-bottom: 8px;
    line-height: 1.65;
  }
  .modal-meta strong { color: #0f172a; }
  .modal-review {
    margin-top: 16px;
    padding-top: 16px;
    border-top: 1px solid #e2e8f0;
    font-size: 1.04rem;
    line-height: 1.7;
    color: #1e293b;
    text-align: justify;
  }

  /* Chip / Link cliccabili nella scheda */
  .tag-link {
    background: #f1f5f9;
    border: 1px solid #cbd5e1;
    color: #0f172a;
    border-radius: 6px;
    padding: 1px 8px;
    font-size: 0.92rem;
    cursor: pointer;
    margin: 2px 3px 2px 0;
    display: inline-block;
    transition: background 0.12s ease, border-color 0.12s ease;
  }
  .tag-link:hover {
    background: #dbeafe;
    border-color: #3b82f6;
    color: #1d4ed8;
  }

  /* Azioni in basso a destra nella modale */
  .modal-footer {
    margin-top: 20px;
    padding-top: 14px;
    border-top: 1px solid #e2e8f0;
    display: flex;
    justify-content: flex-end;
    gap: 10px;
    align-items: center;
  }
  .btn-edit, .btn-save, .btn-cancel {
    border: none;
    border-radius: 8px;
    padding: 8px 18px;
    font-size: 0.95rem;
    font-weight: 700;
    cursor: pointer;
  }
  .btn-edit { background: #e2e8f0; color: #0f172a; }
  .btn-edit:hover { background: #cbd5e1; }
  .btn-save { background: #16a34a; color: #ffffff; }
  .btn-save:hover { background: #15803d; }
  .btn-cancel { background: #f1f5f9; color: #475569; }
  .btn-cancel:hover { background: #e2e8f0; }

  /* Form di modifica */
  .edit-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
    gap: 12px;
    margin-top: 8px;
  }
  .edit-field { display: flex; flex-direction: column; gap: 4px; }
  .edit-field.full { grid-column: 1 / -1; }
  .edit-field label { font-size: 0.82rem; font-weight: 700; color: #475569; }
  .edit-field input, .edit-field select, .edit-field textarea {
    width: 100%;
    padding: 8px 10px;
    border: 1px solid #cbd5e1;
    border-radius: 8px;
    font-family: inherit;
    font-size: 0.96rem;
    color: #0f172a;
    background: #f8fafc;
  }
  .edit-field textarea { min-height: 150px; resize: vertical; line-height: 1.5; }
  .save-status { font-size: 0.9rem; font-weight: 600; color: #16a34a; margin-right: auto; }
  .save-status.err { color: #dc2626; }
</style>
</head>
<body>
  <div id="hero" class="hero">
    <h1 class="brand">Il Mereghetti</h1>
    <p class="subtitle">Dizionario dei film</p>
    <form id="searchForm" class="search-box" autocomplete="off">
      <input id="q" type="text" placeholder="Scrivi un titolo, un regista, un attore o una parola..." autofocus />
      <button type="submit">Cerca</button>
    </form>

    <div class="adv-toggle-row">
      <button type="button" id="advToggle" class="btn-link">Ricerca avanzata ▾</button>
      <button type="button" id="resetBtn" class="btn-link">Azzera filtri</button>
    </div>

    <div id="advPanel" class="adv-panel">
      <div class="adv-grid">
        <div class="adv-field">
          <label for="starsMin">Stelle minime</label>
          <select id="starsMin">
            <option value="">Qualsiasi</option>
            <option value="0.5">0.5 ★</option>
            <option value="1">1.0 ★</option>
            <option value="1.5">1.5 ★</option>
            <option value="2">2.0 ★</option>
            <option value="2.5">2.5 ★</option>
            <option value="3">3.0 ★</option>
            <option value="3.5">3.5 ★</option>
            <option value="4">4.0 ★</option>
          </select>
        </div>
        <div class="adv-field">
          <label for="starsMax">Stelle massime</label>
          <select id="starsMax">
            <option value="">Qualsiasi</option>
            <option value="0.5">0.5 ★</option>
            <option value="1">1.0 ★</option>
            <option value="1.5">1.5 ★</option>
            <option value="2">2.0 ★</option>
            <option value="2.5">2.5 ★</option>
            <option value="3">3.0 ★</option>
            <option value="3.5">3.5 ★</option>
            <option value="4">4.0 ★</option>
          </select>
        </div>
        <div class="adv-field">
          <label for="yearMin">Anno da</label>
          <input id="yearMin" type="number" placeholder="es. 1980" min="1895" max="2026" />
        </div>
        <div class="adv-field">
          <label for="yearMax">Anno a</label>
          <input id="yearMax" type="number" placeholder="es. 1999" min="1895" max="2026" />
        </div>
        <div class="adv-field">
          <label for="durMin">Durata min (minuti)</label>
          <input id="durMin" type="number" placeholder="es. 60" min="1" max="999" />
        </div>
        <div class="adv-field">
          <label for="durMax">Durata max (minuti)</label>
          <input id="durMax" type="number" placeholder="es. 120" min="1" max="999" />
        </div>
        <div class="adv-field">
          <label for="colore">Colore</label>
          <select id="colore">
            <option value="">Tutti</option>
            <option value="col">Colori (col)</option>
            <option value="b/n">Bianco e nero (b/n)</option>
          </select>
        </div>
        <div class="adv-field">
          <label for="paese">Paese</label>
          <input id="paese" type="text" placeholder="es. Italia, Usa..." />
        </div>
      </div>

      <div class="adv-checks">
        <span class="adv-checks-title">Cerca in:</span>
        <label><input type="checkbox" name="fields" value="titolo_it" checked /> Titolo</label>
        <label><input type="checkbox" name="fields" value="titolo_orig" checked /> Titolo orig.</label>
        <label><input type="checkbox" name="fields" value="regista" checked /> Regista</label>
        <label><input type="checkbox" name="fields" value="cast" checked /> Cast</label>
        <label><input type="checkbox" name="fields" value="recensione" checked /> Recensione</label>
        <label><input type="checkbox" name="fields" value="paese" checked /> Paese</label>
        <label><input type="checkbox" name="fields" value="anno" checked /> Anno</label>
      </div>
    </div>
  </div>

  <div id="results" class="results"></div>

  <!-- Modale scheda completa -->
  <div id="modal" class="modal-backdrop" role="dialog" aria-modal="true">
    <div class="modal-card">
      <button type="button" id="modalClose" class="modal-close" aria-label="Chiudi">×</button>
      <div id="modalBody"></div>
    </div>
  </div>

<script>
const form = document.getElementById('searchForm');
const input = document.getElementById('q');
const resultsEl = document.getElementById('results');
const heroEl = document.getElementById('hero');
const advToggle = document.getElementById('advToggle');
const advPanel = document.getElementById('advPanel');
const resetBtn = document.getElementById('resetBtn');
const modal = document.getElementById('modal');
const modalBody = document.getElementById('modalBody');
const modalClose = document.getElementById('modalClose');

let currentItemsMap = {};
let activeKey = null;
let lastQuery = '';

function escHtml(s) {
  return String(s ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function highlight(text, q) {
  const safe = escHtml(text);
  if (!q) return safe;
  const escapedQ = q.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  return safe.replace(new RegExp(`(${escapedQ})`, 'gi'), '<mark>$1</mark>');
}

function formatStars(val) {
  if (val === null || val === undefined || val === '') return '';
  const num = Number(val);
  const full = Math.floor(num);
  const half = (num - full) >= 0.4 ? '½' : '';
  return '★'.repeat(full) + half + ` (${num.toFixed(1)})`;
}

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

function resetFiltersOnly() {
  document.getElementById('starsMin').value = '';
  document.getElementById('starsMax').value = '';
  document.getElementById('yearMin').value = '';
  document.getElementById('yearMax').value = '';
  document.getElementById('durMin').value = '';
  document.getElementById('durMax').value = '';
  document.getElementById('colore').value = '';
  document.getElementById('paese').value = '';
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

  runSearch();
};

advToggle.addEventListener('click', () => {
  const open = advPanel.classList.toggle('open');
  advToggle.textContent = open ? 'Ricerca avanzata ▴' : 'Ricerca avanzata ▾';
});

resetBtn.addEventListener('click', () => {
  input.value = '';
  resetFiltersOnly();
  document.querySelectorAll('input[name="fields"]').forEach(cb => cb.checked = true);
  resultsEl.innerHTML = '';
  heroEl.classList.remove('compact');
});

function renderModalView(itemKey) {
  const f = currentItemsMap[itemKey];
  if (!f) return;
  activeKey = itemKey;
  const q = lastQuery;

  const metaChips = [];
  if (f.titolo_orig) metaChips.push(`<span>${highlight(f.titolo_orig, q)}</span>`);
  if (f.paese) metaChips.push(`<button type="button" class="tag-link" onclick="quickSearch('country', decodeURIComponent('${encodeURIComponent(f.paese)}'))">${highlight(f.paese, q)}</button>`);
  if (f.anno) metaChips.push(`<button type="button" class="tag-link" onclick="quickSearch('year', '${escHtml(f.anno)}')">${highlight(String(f.anno), q)}</button>`);
  if (f.colore) metaChips.push(`<button type="button" class="tag-link" onclick="quickSearch('color', '${escHtml(f.colore)}')">${escHtml(f.colore)}</button>`);
  if (f.durata_min) metaChips.push(`<span>${escHtml(f.durata_min + "'")}</span>`);

  let html = `<h2 class="modal-title">${highlight(f.titolo_it || '(Senza titolo)', q)}</h2>`;
  if (f.stelle !== null && f.stelle !== undefined && f.stelle !== '') {
    html += `<div class="modal-stars">${formatStars(f.stelle)}</div>`;
  }
  if (metaChips.length) {
    html += `<div class="modal-meta">${metaChips.join(' &middot; ')}</div>`;
  }
  if (f.regista) {
    html += `<div class="modal-meta"><strong>Regia:</strong> ${buildClickableChips(f.regista, 'person', q)}</div>`;
  }
  if (f.cast) {
    html += `<div class="modal-meta"><strong>Cast:</strong> ${buildClickableChips(f.cast, 'person', q)}</div>`;
  }
  if (f.recensione) {
    html += `<div class="modal-review">${highlight(f.recensione, q)}</div>`;
  }
  html += `
    <div class="modal-footer">
      <button type="button" class="btn-edit" onclick="renderModalEdit('${itemKey}')">Edit</button>
    </div>
  `;
  modalBody.innerHTML = html;
  modal.classList.add('open');
  modal.scrollTop = 0;
}

window.openModal = renderModalView;

window.renderModalEdit = function(itemKey) {
  const f = currentItemsMap[itemKey];
  if (!f) return;

  const starOpts = ['', '0.5', '1.0', '1.5', '2.0', '2.5', '3.0', '3.5', '4.0']
    .map(v => {
      const sel = (v === '' && (f.stelle === null || f.stelle === undefined)) || (v !== '' && Number(f.stelle) === Number(v)) ? 'selected' : '';
      return `<option value="${v}" ${sel}>${v === '' ? 'Nessuno' : v + ' ★'}</option>`;
    }).join('');

  modalBody.innerHTML = `
    <h2 class="modal-title">Modifica scheda</h2>
    <div class="edit-grid">
      <div class="edit-field full">
        <label for="ed_titolo_it">Titolo italiano</label>
        <input id="ed_titolo_it" type="text" value="${escHtml(f.titolo_it)}" />
      </div>
      <div class="edit-field full">
        <label for="ed_titolo_orig">Titolo originale</label>
        <input id="ed_titolo_orig" type="text" value="${escHtml(f.titolo_orig)}" />
      </div>
      <div class="edit-field">
        <label for="ed_stelle">Valutazione (stelle)</label>
        <select id="ed_stelle">${starOpts}</select>
      </div>
      <div class="edit-field">
        <label for="ed_anno">Anno</label>
        <input id="ed_anno" type="number" value="${escHtml(f.anno)}" />
      </div>
      <div class="edit-field">
        <label for="ed_durata_min">Durata (minuti)</label>
        <input id="ed_durata_min" type="number" value="${escHtml(f.durata_min)}" />
      </div>
      <div class="edit-field">
        <label for="ed_colore">Colore</label>
        <input id="ed_colore" type="text" value="${escHtml(f.colore)}" placeholder="col o b/n" />
      </div>
      <div class="edit-field">
        <label for="ed_paese">Paese</label>
        <input id="ed_paese" type="text" value="${escHtml(f.paese)}" />
      </div>
      <div class="edit-field full">
        <label for="ed_regista">Regista</label>
        <input id="ed_regista" type="text" value="${escHtml(f.regista)}" />
      </div>
      <div class="edit-field full">
        <label for="ed_cast">Cast (separato da virgole)</label>
        <input id="ed_cast" type="text" value="${escHtml(f.cast)}" />
      </div>
      <div class="edit-field full">
        <label for="ed_recensione">Recensione</label>
        <textarea id="ed_recensione">${escHtml(f.recensione)}</textarea>
      </div>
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
    recensione: document.getElementById('ed_recensione').value.trim()
  };

  try {
    const resp = await fetch('/api/update', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    const data = await resp.json();
    if (!resp.ok || data.error) {
      statusEl.className = 'save-status err';
      statusEl.textContent = 'Errore: ' + (data.error || resp.status);
      return;
    }
    currentItemsMap[itemKey] = { ...f, ...payload };
    renderModalView(itemKey);
    // Aggiorna anche la card sotto la modale
    runSearch(true);
  } catch (err) {
    statusEl.className = 'save-status err';
    statusEl.textContent = 'Errore di rete: ' + err.message;
  }
};

function closeModal() {
  modal.classList.remove('open');
}

modalClose.addEventListener('click', closeModal);
modal.addEventListener('click', (e) => { if (e.target === modal) closeModal(); });
document.addEventListener('keydown', (e) => { if (e.key === 'Escape') closeModal(); });

async function runSearch(keepScroll = false) {
  const q = input.value.trim();
  lastQuery = q;

  const params = new URLSearchParams();
  if (q) params.set('q', q);

  const starsMin = document.getElementById('starsMin').value;
  const starsMax = document.getElementById('starsMax').value;
  const yearMin  = document.getElementById('yearMin').value.trim();
  const yearMax  = document.getElementById('yearMax').value.trim();
  const durMin   = document.getElementById('durMin').value.trim();
  const durMax   = document.getElementById('durMax').value.trim();
  const colore   = document.getElementById('colore').value;
  const paese    = document.getElementById('paese').value.trim();

  if (starsMin) params.set('stars_min', starsMin);
  if (starsMax) params.set('stars_max', starsMax);
  if (yearMin)  params.set('year_min', yearMin);
  if (yearMax)  params.set('year_max', yearMax);
  if (durMin)   params.set('dur_min', durMin);
  if (durMax)   params.set('dur_max', durMax);
  if (colore)   params.set('colore', colore);
  if (paese)    params.set('paese', paese);

  const checkedFields = Array.from(document.querySelectorAll('input[name="fields"]:checked')).map(cb => cb.value);
  if (checkedFields.length > 0) {
    params.set('fields', checkedFields.join(','));
  }

  heroEl.classList.add('compact');
  currentItemsMap = {};

  try {
    const resp = await fetch('/api/search?' + params.toString());
    if (!resp.ok) {
      resultsEl.innerHTML = `<div class="error-msg">Errore del server: HTTP ${resp.status}</div>`;
      return;
    }
    const data = await resp.json();

    if (data.error) {
      resultsEl.innerHTML = `<div class="error-msg">${escHtml(data.error)}</div>`;
      return;
    }

    if (!data.groups || data.groups.length === 0) {
      resultsEl.innerHTML = '<div class="empty-msg">Nessun risultato trovato.</div>';
      return;
    }

    let html = '';
    let idxCounter = 0;
    for (const g of data.groups) {
      html += `<div class="section">`;
      html += `<div class="section-header"><span>${escHtml(g.label)}</span><span class="badge" style="background:${g.color}">${g.items.length}</span></div>`;
      for (const f of g.items) {
        const key = 'item_' + (idxCounter++);
        currentItemsMap[key] = f;

        const metaParts = [];
        if (f.titolo_orig) metaParts.push(highlight(f.titolo_orig, q));
        if (f.paese) metaParts.push(highlight(f.paese, q));
        if (f.anno) metaParts.push(highlight(String(f.anno), q));
        if (f.colore) metaParts.push(escHtml(f.colore));
        if (f.durata_min) metaParts.push(escHtml(f.durata_min + "'"));

        html += `<article class="card" style="border-left-color:${g.color}" onclick="openModal('${key}')">`;
        html += `<div class="card-top"><h2 class="film-title">${highlight(f.titolo_it || '(Senza titolo)', q)}</h2><div class="stars">${formatStars(f.stelle)}</div></div>`;
        if (metaParts.length) {
          html += `<div class="meta">${metaParts.join(' &middot; ')}</div>`;
        }
        if (f.regista) {
          html += `<div class="meta"><strong>Regia:</strong> ${highlight(f.regista, q)}</div>`;
        }
        html += `</article>`;
      }
      html += `</div>`;
    }
    resultsEl.innerHTML = html;
    if (!keepScroll) {
      window.scrollTo({ top: 0, behavior: 'smooth' });
    }
  } catch (err) {
    resultsEl.innerHTML = `<div class="error-msg">Impossibile contattare il server locale: ${escHtml(err.message)}</div>`;
  }
}

form.addEventListener('submit', (e) => {
  e.preventDefault();
  runSearch(false);
});
</script>
</body>
</html>
"""


def build_common_filters(qs):
    clauses = []
    params = []

    def get_val(name):
        return (qs.get(name, [""])[0]).strip()

    s_min = get_val("stars_min")
    if s_min:
        clauses.append("stelle >= ?")
        params.append(float(s_min))

    s_max = get_val("stars_max")
    if s_max:
        clauses.append("stelle <= ?")
        params.append(float(s_max))

    y_min = get_val("year_min")
    if y_min.isdigit():
        clauses.append("anno >= ?")
        params.append(int(y_min))

    y_max = get_val("year_max")
    if y_max.isdigit():
        clauses.append("anno <= ?")
        params.append(int(y_max))

    d_min = get_val("dur_min")
    if d_min.isdigit():
        clauses.append("durata_min >= ?")
        params.append(int(d_min))

    d_max = get_val("dur_max")
    if d_max.isdigit():
        clauses.append("durata_min <= ?")
        params.append(int(d_max))

    colore = get_val("colore")
    if colore:
        clauses.append('LOWER("colore") LIKE ?')
        params.append(f"{colore.lower()}%")

    paese = get_val("paese")
    if paese:
        clauses.append('"paese" LIKE ?')
        params.append(f"%{paese}%")

    return clauses, params


def search_db(qs):
    if not os.path.isfile(DB_PATH):
        raise FileNotFoundError(f"Database non trovato: {DB_PATH}")

    q = (qs.get("q", [""])[0]).strip()
    fields_param = (qs.get("fields", [""])[0]).strip()
    allowed_fields = set(fields_param.split(",")) if fields_param else {f[0] for f in SEARCH_FIELDS}

    common_clauses, common_params = build_common_filters(qs)

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    groups = []

    if not q:
        sql = "SELECT * FROM films"
        if common_clauses:
            sql += " WHERE " + " AND ".join(common_clauses)
        sql += " ORDER BY titolo_it COLLATE NOCASE ASC"
        cur.execute(sql, common_params)
        rows = [dict(r) for r in cur.fetchall()]
        if rows:
            groups.append({"field": "all", "label": "Risultati", "color": "#2563eb", "items": rows})
        conn.close()
        return groups

    like = f"%{q}%"
    for col_name, label, color in SEARCH_FIELDS:
        if col_name not in allowed_fields:
            continue

        clauses = list(common_clauses)
        params = list(common_params)

        if col_name == "anno":
            clauses.append('CAST("anno" AS TEXT) LIKE ?')
        else:
            clauses.append(f'"{col_name}" LIKE ?')
        params.append(like)

        sql = "SELECT * FROM films WHERE " + " AND ".join(clauses) + " ORDER BY titolo_it COLLATE NOCASE ASC"
        cur.execute(sql, params)
        rows = [dict(r) for r in cur.fetchall()]
        if rows:
            groups.append({"field": col_name, "label": label, "color": color, "items": rows})

    conn.close()
    return groups


def update_film_in_db(data: dict):
    film_id = data.get("id")
    if not film_id:
        raise ValueError("ID film mancante.")

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("""
        UPDATE films
        SET titolo_it = ?,
            titolo_orig = ?,
            stelle = ?,
            anno = ?,
            durata_min = ?,
            colore = ?,
            paese = ?,
            regista = ?,
            "cast" = ?,
            recensione = ?
        WHERE id = ?
    """, (
        data.get("titolo_it", ""),
        data.get("titolo_orig", ""),
        data.get("stelle"),
        data.get("anno"),
        data.get("durata_min"),
        data.get("colore", ""),
        data.get("paese", ""),
        data.get("regista", ""),
        data.get("cast", ""),
        data.get("recensione", ""),
        int(film_id)
    ))

    # Mantiene sincronizzato l'indice FTS5 se presente nel database
    cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='films_fts'")
    if cur.fetchone():
        cur.execute("INSERT INTO films_fts(films_fts) VALUES('rebuild')")

    conn.commit()
    conn.close()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def _send_json(self, payload: dict, status: int = 200):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/":
            body = HTML_PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if parsed.path == "/api/search":
            qs = urllib.parse.parse_qs(parsed.query)
            q = (qs.get("q", [""])[0]).strip()
            try:
                groups = search_db(qs)
                print(f"[RICERCA] q='{q}' -> {len(groups)} sezioni trovate")
                self._send_json({"groups": groups})
            except Exception as e:
                print(f"[ERRORE] {e}")
                self._send_json({"groups": [], "error": str(e)}, 500)
            return

        self.send_response(404)
        self.end_headers()

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/api/update":
            try:
                length = int(self.headers.get("Content-Length", 0))
                raw = self.rfile.read(length).decode("utf-8")
                data = json.loads(raw)
                update_film_in_db(data)
                print(f"[EDIT] Film ID {data.get('id')} aggiornato ({data.get('titolo_it')})")
                self._send_json({"ok": True})
            except Exception as e:
                print(f"[ERRORE EDIT] {e}")
                self._send_json({"ok": False, "error": str(e)}, 500)
            return

        self.send_response(404)
        self.end_headers()


if __name__ == "__main__":
    print(f"DB in uso: {DB_PATH}")
    if not os.path.isfile(DB_PATH):
        print("[ATTENZIONE] Il file DB non esiste in questo percorso!")
    url = f"http://127.0.0.1:{PORT}"
    server = HTTPServer(("127.0.0.1", PORT), Handler)
    print(f"Dizionario attivo su {url} (premi Ctrl+C o Stop per chiudere)")
    webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nChiuso.")