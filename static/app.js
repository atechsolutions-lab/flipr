/* Flipr UI - plain JavaScript, no build step.
   Views: inventory, item form, dashboard (settings lives in settings.js). */
'use strict';

const S = { meta: null, dirty: false, hash: null, restoring: false };   // app-wide state
const $main = () => document.getElementById('main');
const CURRENCY_LOCALES = { CAD: 'en-CA', USD: 'en-US', EUR: 'en-IE', GBP: 'en-GB', AUD: 'en-AU' };   // sets the symbol style/position
let moneyFmt = { code: null, fmt: null };                                   // formatter is rebuilt only when the currency setting changes
const money = (n) => {
  if (n === null || n === undefined || n === '') return '—';
  const code = (S.meta && S.meta.settings && S.meta.settings.currency) || 'CAD';
  if (moneyFmt.code !== code) moneyFmt = { code, fmt: new Intl.NumberFormat(CURRENCY_LOCALES[code] || 'en-CA', { style: 'currency', currency: code }) };
  return moneyFmt.fmt.format(n);
};
/* Does the search text name exactly this item's asset tag? "FL-000042", "fl-42" and "FL42" all find tag FL-000042. */
function isTagSearch(item, q) {
  const m = q.match(/^fl-?(\d+)$/);
  return (item.units || []).some((u) => {                   // any unit's tag counts
    const tag = u.asset_tag.toLowerCase(), t = tag.match(/^fl-(\d+)$/);
    return tag === q || !!(m && t && Number(m[1]) === Number(t[1]));
  });
}
/* In stock for at least the "stale after" setting? (only items still in stock count) */
const isStale = (i) => ['acquired', 'ready', 'listed'].includes(i.status) && i.remaining > 0 && i.days_in_stock != null && i.days_in_stock >= S.meta.settings.stale_days;
const fmtDate = (iso) => iso ? new Date(iso + 'T00:00:00').toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' }) : '';
/* Today on this device as YYYY-MM-DD. Not toISOString(): that is the UTC date, which is already tomorrow in a Canadian evening. */
const today = () => { const d = new Date(); return [d.getFullYear(), String(d.getMonth() + 1).padStart(2, '0'), String(d.getDate()).padStart(2, '0')].join('-'); };
const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);
const round2 = (x) => Math.round(x * 100) / 100;
const num = (x) => Number(x) || 0;
const safeUrl = (u) => /^https?:\/\//i.test(u || '');       // only ever link to http(s)

/* ---------- tiny DOM helper: h('div', {class:'x', onclick: fn}, child, child...) ---------- */
function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  let later = null;                       // value must be set after <option> children exist
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else if (k === 'class') el.className = v;
    else if (k === 'value') later = v;
    else if (['checked', 'hidden', 'disabled', 'selected'].includes(k)) el[k] = v;
    else el.setAttribute(k, v === true ? '' : v);
  }
  kids.flat(Infinity).forEach((c) => {
    if (c === null || c === undefined || c === false) return;
    el.append(c.nodeType ? c : document.createTextNode(c));
  });
  if (later !== null) el.value = later;
  return el;
}

/* ---------- icons: one inline-SVG set that follows the text color (no emoji / unicode glyphs in the UI) ---------- */
const ICONS = {
  box: 'M21 8l-9-5-9 5v8l9 5 9-5z M3 8l9 5 9-5 M12 13v8',
  list: 'M8 6h13 M8 12h13 M8 18h13 M3 6h.01 M3 12h.01 M3 18h.01',
  plus: 'M12 5v14 M5 12h14',
  grid: 'M3 3h7v9H3z M14 3h7v5h-7z M14 12h7v9h-7z M3 16h7v5H3z',
  sliders: 'M4 21v-7 M4 10V3 M12 21v-9 M12 8V3 M20 21v-5 M20 12V3 M1 14h6 M9 8h6 M17 16h6',
  camera: 'M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z M12 17a4 4 0 1 0 0-8 4 4 0 0 0 0 8z',
  dollar: 'M12 1v22 M17 5H9.5a3.5 3.5 0 0 0 0 7h5a3.5 3.5 0 0 1 0 7H6',
  copy: 'M9 9h11v11H9z M5 15H4V4h11v1',
  sparkles: 'M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z',
  alert: 'M12 9v4 M12 17h.01 M10.3 3.9L1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z',
  upload: 'M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4 M17 8l-5-5-5 5 M12 3v12',
  download: 'M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4 M7 10l5 5 5-5 M12 15V3',
  star: 'M12 2l3.1 6.3 6.9 1-5 4.9 1.2 6.8-6.2-3.3-6.2 3.3L7 14.2 2 9.3l6.9-1z',
  x: 'M18 6L6 18 M6 6l12 12',
  up: 'M12 19V5 M5 12l7-7 7 7',
  down: 'M12 5v14 M19 12l-7 7-7-7',
  'arrow-left': 'M19 12H5 M12 19l-7-7 7-7',
  external: 'M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6 M15 3h6v6 M10 14L21 3',
  pin: 'M21 10c0 7-9 13-9 13S3 17 3 10a9 9 0 0 1 18 0z M12 13a3 3 0 1 0 0-6 3 3 0 0 0 0 6z',
  archive: 'M21 8v13H3V8 M1 3h22v5H1z M10 12h4',
  undo: 'M3 7v6h6 M3 13a9 9 0 1 0 3-7.7L3 8',
  printer: 'M6 9V2h12v7 M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2 M6 14h12v8H6z',
  'chevron-right': 'M9 18l6-6-6-6',
  'chevron-down': 'M6 9l6 6 6-6',
  sun: 'M12 17a5 5 0 1 0 0-10 5 5 0 0 0 0 10z M12 1v2 M12 21v2 M4.2 4.2l1.4 1.4 M18.4 18.4l1.4 1.4 M1 12h2 M21 12h2 M4.2 19.8l1.4-1.4 M18.4 5.6l1.4-1.4',
  moon: 'M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z',
  trash: 'M3 6h18 M8 6V4h8v2 M19 6l-1 14H6L5 6 M10 11v6 M14 11v6',
};
function icon(name, cls) {
  const NS = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(NS, 'svg');
  svg.setAttribute('viewBox', '0 0 24 24'); svg.setAttribute('class', 'icon' + (cls ? ' ' + cls : ''));
  svg.setAttribute('aria-hidden', 'true'); svg.setAttribute('focusable', 'false');
  const path = document.createElementNS(NS, 'path'); path.setAttribute('d', ICONS[name] || ''); svg.append(path);
  return svg;
}
document.querySelectorAll('[data-icon]').forEach((el) => el.replaceWith(icon(el.dataset.icon)));   // icons in index.html

/* Theme choice (Settings > General): System / Dark / Light, saved in this browser; index.html applies it before the page paints. */
const themeNow = () => { try { const t = localStorage.getItem('theme'); return t === 'dark' || t === 'light' ? t : 'system'; } catch (e) { return 'system'; } };
function setTheme(t) {
  try { t === 'system' ? localStorage.removeItem('theme') : localStorage.setItem('theme', t); } catch (e) { /* no storage: lasts until reload */ }
  if (t === 'system') delete document.documentElement.dataset.theme; else document.documentElement.dataset.theme = t;
}

/* ---------- shared page pieces: use these instead of hand-building the same markup ---------- */
const field = (label, control, cls) => h('label', { class: 'f ' + (cls || '') }, label, control);   // small label above a control
/* Page title row. opts: { back: '#/hash' (adds a back button), badge: node }. Everything after opts goes on the right. */
function pageHeader(title, opts, ...actions) {
  opts = opts || {};
  return h('div', { class: 'bar page-head' },
    opts.back ? h('a', { href: opts.back, class: 'btn icon', 'aria-label': 'Back' }, icon('arrow-left')) : null,
    h('h1', { class: 'grow' }, title), opts.badge || null, actions);
}
const emptyState = (text, ...extra) => h('div', { class: 'empty' }, text, ...extra);
const notice = (text) => h('div', { class: 'notice' }, icon('alert'), h('span', {}, text));
/* Props that make a non-link element (table row, card) open something by mouse AND keyboard. */
const clickable = (go) => ({ onclick: go, tabindex: '0',
  onkeydown: (e) => { if (e.target === e.currentTarget && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); go(); } } });

/* ---------- API + feedback ---------- */
async function api(method, url, body) {
  const opts = { method, headers: {} };
  if (body !== undefined) { opts.headers['Content-Type'] = 'application/json'; opts.body = JSON.stringify(body); }
  const res = await fetch(url, opts);
  if (!res.ok) throw new Error(await errorText(res));
  return res.json();
}
async function errorText(res) {
  let msg = res.statusText;
  try {
    const j = await res.json();
    if (typeof j.detail === 'string') msg = j.detail;
    else if (Array.isArray(j.detail)) {          // validation errors: "cost: Input should be greater than or equal to 0"
      msg = j.detail.map((d) => `${(d.loc || []).filter((x) => x !== 'body').join('.')}: ${d.msg}`).join('; ');
    }
  } catch (e) { /* not JSON */ }
  return msg;
}

let toastTimer;
function toast(msg, isErr) {
  const t = document.getElementById('toast');
  t.textContent = msg; t.className = 'show' + (isErr ? ' err' : '');
  clearTimeout(toastTimer); toastTimer = setTimeout(() => { t.className = ''; }, isErr ? 5000 : 1800);
}
/* Run an async action and show any error as a toast. Returns undefined on error. */
async function guard(fn) { try { return await fn(); } catch (e) { toast(e.message, true); } }

/* Dialog. actions = [{ label, primary, danger, run }]; run() returning false keeps it open.
   opts: { closeLabel, onClose }. Focus moves in on open, Tab stays inside, and focus returns to the opener on close. */
function modal(title, content, actions, opts) {
  opts = opts || {};
  const opener = document.activeElement;
  let closed = false;
  const close = () => {
    if (closed) return;
    closed = true; bg.remove();
    if (opts.onClose) opts.onClose();
    if (opener && opener.focus && document.contains(opener)) opener.focus();
  };
  const dialog = h('div', { class: 'modal', role: 'dialog', 'aria-modal': 'true', 'aria-label': title, tabindex: '-1' }, h('h2', {}, title), content,
    h('div', { class: 'row-actions modal-actions' },
      h('button', { onclick: close }, opts.closeLabel || 'Close'),
      (actions || []).map((a) => {
        const b = h('button', { class: [a.primary && 'primary', a.danger && 'danger'].filter(Boolean).join(' '), onclick: async () => {
          b.disabled = true;                                         // stops a double click running the action twice
          try { if (await a.run() !== false) close(); } finally { b.disabled = false; }
        } }, a.label);
        return b;
      })));
  const bg = h('div', { class: 'modal-bg', onmousedown: (e) => { if (e.target === bg) close(); } }, dialog);
  bg.close = close;
  dialog.addEventListener('keydown', (e) => {
    if (e.key !== 'Tab') return;
    const f = [...dialog.querySelectorAll('button, input, select, textarea, a[href]')].filter((x) => !x.disabled && !x.hidden);
    if (!f.length) return;
    if (e.shiftKey && document.activeElement === f[0]) { e.preventDefault(); f[f.length - 1].focus(); }
    else if (!e.shiftKey && document.activeElement === f[f.length - 1]) { e.preventDefault(); f[0].focus(); }
  });
  document.body.append(bg);
  (dialog.querySelector('input, select, textarea') || dialog.querySelector('button.primary') || dialog).focus();
  return close;
}
/* Replaces the browser's confirm(). Resolves true on confirm, false on cancel / Escape / click-away.
   opts: { title, confirmLabel, danger } */
function confirmModal(message, opts) {
  opts = opts || {};
  return new Promise((resolve) => {
    let answer = false;
    modal(opts.title || 'Are you sure?', h('p', { class: 'confirm-msg' }, message),
      [{ label: opts.confirmLabel || 'Confirm', primary: true, danger: !!opts.danger, run: () => { answer = true; } }],
      { closeLabel: 'Cancel', onClose: () => resolve(answer) });
  });
}
const confirmDelete = (message, title) => confirmModal(message, { title: title || 'Delete?', confirmLabel: 'Delete', danger: true });
document.addEventListener('keydown', (e) => {
  if (e.key !== 'Escape') return;
  const top = document.querySelector('#lightbox') || [...document.querySelectorAll('.modal-bg')].pop();
  if (top) (top.close || (() => top.remove()))();
});

function copyText(text) {
  // navigator.clipboard only works on https/localhost, so fall back for plain-http LAN use.
  if (navigator.clipboard && window.isSecureContext) return navigator.clipboard.writeText(text).then(() => true, () => false);
  const ta = h('textarea', { class: 'offscreen' }); ta.value = text; document.body.append(ta); ta.select();
  let ok = false; try { ok = document.execCommand('copy'); } catch (e) { /* ignore */ }
  ta.remove(); return Promise.resolve(ok);
}

function lightbox(src) {
  const box = h('div', { id: 'lightbox', role: 'dialog', 'aria-label': 'Photo', onclick: () => box.remove() }, h('img', { src, alt: 'Item photo' }));
  document.body.append(box);
}

async function loadMeta() { S.meta = await api('GET', '/api/meta'); }

/* ---------- dropdown helpers ---------- */
const listById = (id) => S.meta.lists.find((l) => l.id === id);
const natural = (a, b) => a.value.localeCompare(b.value, undefined, { numeric: true, sensitivity: 'base' });
/* "16GB", "1TB", '24"', "3200MHz": a number plus an optional unit, as one comparable size (so 512GB < 1TB and 48GB lands between 32GB and 64GB) */
const UNIT_SIZE = { tb: 1e6, gb: 1e3, mb: 1, ghz: 1e3, mhz: 1, hz: 1 };
const sizeOf = (v) => { const m = String(v).trim().match(/^(\d+(?:\.\d+)?)\s*([a-z]*)"?$/i); return m && (m[2] === '' || UNIT_SIZE[m[2].toLowerCase()]) ? Number(m[1]) * (UNIT_SIZE[m[2].toLowerCase()] || 1) : null; };
function sortedOptions(list, includeArchived) {
  const opts = list.options.filter((o) => includeArchived || !o.archived);
  if (opts.length && opts.every((o) => sizeOf(o.value) !== null)) return opts.slice().sort((a, b) => sizeOf(a.value) - sizeOf(b.value) || natural(a, b));   // sizes: smallest first, even for a value just added
  return list.manual ? opts.slice().sort((a, b) => a.sort - b.sort || a.id - b.id) : opts.slice().sort(natural);
}
const optionLabel = (id) => { for (const l of S.meta.lists) { const o = l.options.find((x) => x.id === id); if (o) return o.value; } return ''; };
const conditionList = () => S.meta.lists.find((l) => l.name.toLowerCase() === 'condition');

/* Type-to-search dropdown. If the typed text is not in the list you can add it right there. */
let comboCount = 0;
function combo(listId, value, onChange) {
  const list = listById(listId);
  const id = 'combo' + (++comboCount);
  let current = value || null;
  const input = h('input', { type: 'text', placeholder: 'Select or type to add…', autocomplete: 'off', role: 'combobox',
    'aria-autocomplete': 'list', 'aria-expanded': 'false', 'aria-controls': id + '-menu' });
  const clear = h('button', { type: 'button', class: 'clear', title: 'Clear', 'aria-label': 'Clear', tabindex: '-1',
    onmousedown: (e) => { e.preventDefault(); pick(null); } }, icon('x'));
  const menu = h('div', { class: 'menu', id: id + '-menu', role: 'listbox', hidden: true });
  const wrap = h('div', { class: 'combo' }, input, clear, menu);
  let hi = -1, shown = [];
  const label = (oid) => (list.options.find((o) => o.id === oid) || {}).value || '';
  input.value = label(current);

  const setOpen = (open) => { menu.hidden = !open; input.setAttribute('aria-expanded', open ? 'true' : 'false'); };
  function pick(oid) {
    current = oid; input.value = label(oid); setOpen(false); onChange(oid);
    input.dispatchEvent(new Event('input', { bubbles: true }));       // lets the form notice it changed
  }
  async function addNew(text) {
    const opt = await guard(() => api('POST', `/api/lists/${listId}/options`, { value: text }));
    if (!opt) return;
    const existing = list.options.find((o) => o.id === opt.id);
    if (existing) existing.archived = 0; else list.options.push(opt);
    pick(opt.id);
  }
  function render(q) {
    q = q.trim().toLowerCase();
    menu.innerHTML = ''; shown = []; hi = -1;
    const all = sortedOptions(list, false);
    const rows = [];
    if (!q) {
      all.forEach((o) => rows.push({ o }));
    } else {
      all.filter((o) => o.value.toLowerCase().includes(q)).forEach((o) => rows.push({ o }));
    }
    rows.forEach((r) => {
      if (r.grp) { menu.append(h('div', { class: 'grp', role: 'presentation' }, r.grp)); return; }
      const el = h('div', { class: 'opt', role: 'option', 'aria-selected': 'false', onmousedown: (e) => { e.preventDefault(); pick(r.o.id); } }, r.o.value);
      shown.push({ el, run: () => pick(r.o.id) }); menu.append(el);
    });
    if (q && !all.some((o) => o.value.toLowerCase() === q)) {
      const text = input.value.trim();
      const el = h('div', { class: 'opt add', role: 'option', 'aria-selected': 'false', onmousedown: (e) => { e.preventDefault(); addNew(text); } }, `+ Add “${text}”`);
      shown.push({ el, run: () => addNew(text) }); menu.append(el);
    }
    if (!shown.length) menu.append(h('div', { class: 'grp', role: 'presentation' }, 'Nothing here yet — type a value to add it'));
    setOpen(true);
  }
  const mark = () => shown.forEach((s, i) => { s.el.classList.toggle('hi', i === hi); s.el.setAttribute('aria-selected', i === hi ? 'true' : 'false'); });
  input.addEventListener('focus', () => { input.select(); render(''); });
  input.addEventListener('input', (e) => { if (e.isTrusted) render(input.value); });
  input.addEventListener('keydown', (e) => {
    if (e.key === 'ArrowDown') { e.preventDefault(); if (menu.hidden) render(input.value); hi = Math.min(hi + 1, shown.length - 1); mark(); shown[hi] && shown[hi].el.scrollIntoView({ block: 'nearest' }); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); hi = Math.max(hi - 1, 0); mark(); }
    else if (e.key === 'Enter') { e.preventDefault(); if (menu.hidden) return; (shown[hi >= 0 ? hi : 0] || {}).run?.(); }
    else if (e.key === 'Escape') { setOpen(false); input.value = label(current); e.stopPropagation(); }
  });
  input.addEventListener('blur', () => { setOpen(false); input.value = label(current); });
  return wrap;
}

/* ---------- router (with unsaved-changes guard and a guard against slow pages painting over newer ones) ---------- */
const OPEN = new Set();                                        // item ids whose unit rows are expanded in Inventory
const F = { q: '', status: 'active', category: '', sort: 'newest' };   // inventory filters survive navigation
let routeSeq = 0;

async function route() {
  const seq = ++routeSeq;
  const hash = location.hash || '#/dashboard';
  const [, rawPage, arg] = hash.split('/');
  const page = ['dashboard', 'inventory', 'settings', 'item', 'unit', 'labels', 'tag'].includes(rawPage) ? rawPage : 'dashboard';   // unknown hash -> dashboard
  const oldRule = document.getElementById('label-page-rule'); if (oldRule) oldRule.remove();   // the label page's @page rule must not leak to other pages
  if (page === 'tag') {                            // someone scanned a QR code: open the item that has this asset tag
    try {
      const found = await api('GET', `/api/tag/${encodeURIComponent(decodeURIComponent(arg || ''))}`);
      if (seq === routeSeq) location.replace(found.tracked ? `#/unit/${found.unit_id}` : `#/item/${found.id}`);   // laptops: straight to that unit
    } catch (e) { toast(e.message, true); if (seq === routeSeq) location.replace('#/inventory'); }
    return;
  }
  $main().classList.add('busy');                   // dims the old page only if the new one is slow
  document.querySelectorAll('#nav a').forEach((a) => {
    const on = a.dataset.route === (page === 'item' && arg === 'new' ? 'new' : ['item', 'unit', 'labels'].includes(page) ? 'inventory' : page);
    a.classList.toggle('active', on);
    if (on) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
  });
  const view = h('div', {});                       // build off-screen, then swap in if we are still the latest navigation
  try {
    if (!S.meta) await loadMeta();
    if (page === 'dashboard') await viewDashboard(view);
    else if (page === 'settings') await viewSettings(view);
    else if (page === 'item') await viewItem(view, arg === 'new' ? null : Number(arg));
    else if (page === 'unit') await viewUnit(view, Number(arg));
    else if (page === 'labels') await viewLabels(view, arg);
    else await viewInventory(view);                // page is always one of the known routes here
  } catch (e) { view.append(h('div', { class: 'card bad' }, 'Error: ' + e.message)); }
  if (seq !== routeSeq) return;
  const title = view.querySelector('h1');
  document.title = title ? title.textContent + ' · Flipr' : 'Flipr';
  $main().classList.remove('busy');
  $main().replaceChildren(...view.childNodes);
  window.scrollTo(0, 0);
  S.hash = hash; S.dirty = false;
}

/* Re-render the current page (after a sale / listing change). */
function reload() { route(); }

/* Sales and listings refresh the whole page, which would throw away unsaved edits - so ask for a save first. */
function needSaved() {
  if (!S.dirty) return true;
  toast('Save your changes to the details first, then try again.', true);
  return false;
}

window.addEventListener('hashchange', () => {
  if (S.restoring) { S.restoring = false; return; }          // we just put the old hash back after a cancel
  if (S.dirty && location.hash !== S.hash) {
    // put the old page back right away, then only go on if the user confirms
    const target = location.hash;
    S.restoring = true; location.hash = S.hash;
    confirmModal('You have unsaved changes. Leave without saving?', { title: 'Unsaved changes', confirmLabel: 'Leave', danger: true })
      .then((leave) => { if (leave) { S.dirty = false; location.hash = target; } });
    return;
  }
  route();
});
window.addEventListener('beforeunload', (e) => { if (S.dirty) { e.preventDefault(); e.returnValue = ''; } });
window.addEventListener('load', route);
// pick up lists/platforms changed from another device when you come back to the tab
document.addEventListener('visibilitychange', () => { if (!document.hidden && S.meta && !S.dirty) loadMeta().catch(() => {}); });

/* =====================================================================
   INVENTORY LIST
   ===================================================================== */
const SORTS = {
  newest: ['Newest first', (a, b) => b.id - a.id],
  oldest: ['Oldest first', (a, b) => a.id - b.id],
  title: ['Title A–Z', (a, b) => a.title.localeCompare(b.title)],
  price: ['Price high → low', (a, b) => (b.asking_price || 0) - (a.asking_price || 0)],
  days: ['Longest in stock', (a, b) => (b.days_in_stock || 0) - (a.days_in_stock || 0)],
};
const fullySold = (i) => i.units_sold > 0 && i.remaining <= 0;

/* Show only the summary parts the title doesn't already say. */
function extraSummary(i) {
  const t = i.title.toLowerCase();
  return (i.summary || '').split(' · ').filter((p) => p && !t.includes(p.toLowerCase())).join(' · ');
}

async function viewInventory(main) {
  const items = await api('GET', '/api/items');
  const selected = new Set();
  const results = h('div', { class: 'card tablewrap' });
  const bulk = h('div', { class: 'bar card', hidden: true });

  /* The units of an item that match the status filter. "In stock" = units not sold or removed; a status = units with that status. */
  const unitsWith = (i, status) => i.units.filter((u) => status === 'all' || (status === 'active' ? ['acquired', 'ready', 'listed'].includes(u.status) : u.status === status));
  const unitsShown = (i) => unitsWith(i, F.status);

  const many = (i) => i.units.length > 1;
  const tracked = (i) => { const c = S.meta.categories.find((x) => x.id === i.category_id); return !!(c && c.track_units); };
  /* Qty: tracked items count the units matching the filter; plain-quantity items show what is left (or the total for sold/removed views) */
  const qtyShown = (i) => tracked(i) ? (unitsShown(i).length || i.units.length) : (['active', 'all'].includes(F.status) ? i.remaining : i.quantity);
  /* a child row: one unit of an item, with its own tag, serial and status */
  const unitRow = (i, u) => h('tr', { class: 'child', ...clickable(() => { location.hash = `#/item/${i.id}`; }) },
    h('td', { class: 'gap', colspan: '2' }),
    h('td', { class: 'main' }, h('a', { class: 'tag', href: '#/unit/' + u.id, onclick: (e) => e.stopPropagation() }, u.asset_tag), u.serial ? [' · ', u.serial] : h('span', { class: 'muted' }, ' · no serial'),
      u.spec_text.some((x) => x.custom) ? h('span', { class: 'muted' }, ' · ' + u.spec_text.filter((x) => x.custom).map((x) => x.value).join(', ')) : null),
    h('td', { class: 'cat' }),
    h('td', { class: 'st' }, h('span', { class: 'badge st-' + u.status }, u.status)),
    h('td', { class: 'gap', colspan: '4' }));

  /* category + search text (not the status tab), shared by the list and the tab counts */
  function matchesText(i, q) {
    if (F.category && String(i.category_id) !== F.category) return false;
    if (!q) return true;
    const hay = [...i.units.map((u) => u.asset_tag), ...i.units.flatMap((u) => u.spec_text.filter((x) => x.custom).map((x) => x.value)), i.title, i.summary, i.serial, i.location, i.notes, i.category, i.condition, ...i.spec_text.map((s) => s.value)].join(' ').toLowerCase();
    return q.split(/\s+/).every((w) => hay.includes(w));
  }

  function visible() {
    const q = F.q.trim().toLowerCase();
    const tagHits = q ? items.filter((i) => isTagSearch(i, q)) : [];
    if (tagHits.length) return tagHits;                // an asset tag (FL-42, fl-000042) jumps straight to that item, whatever the filters say
    return items.filter((i) => unitsShown(i).length && matchesText(i, q)).sort(SORTS[F.sort][1]);
  }

  /* quick tabs: each one is just the status filter preset, with a count of items that have units in that status */
  const TABS = [['active', 'In stock'], ['acquired', 'Acquired'], ['ready', 'Ready'], ['listed', 'Listed'], ['sold', 'Sold'], ['shipped', 'Shipped'], ['removed', 'Removed'], ['all', 'All']];
  const tabBar = h('div', { class: 'tabs scroll', role: 'tablist', 'aria-label': 'Inventory view' });
  function renderTabs() {
    const q = F.q.trim().toLowerCase();
    tabBar.replaceChildren(...TABS.map(([key, label]) => h('button', { type: 'button', role: 'tab', class: F.status === key ? 'active' : '', 'aria-selected': String(F.status === key),
      onclick: () => { F.status = key; renderRows(); } },
      label, h('span', { class: 'count' }, String(items.filter((i) => unitsWith(i, key).length && matchesText(i, q)).length)))));
  }

  function renderBulk() {
    bulk.hidden = selected.size === 0; bulk.innerHTML = '';
    if (!selected.size) return;
    const sel = h('select', { class: 'auto', 'aria-label': 'New status' }, S.meta.manual_statuses.map((s) => h('option', { value: s }, cap(s))));
    bulk.append(h('b', {}, `${selected.size} selected`), 'Set status:', sel,
      h('button', { class: 'primary', onclick: () => guard(async () => {
        // fully sold items are skipped: their status follows their sales
        const ids = [...selected].filter((id) => !fullySold(items.find((i) => i.id === id)));
        for (const id of ids) await api('PATCH', `/api/items/${id}`, { status: sel.value });
        toast(ids.length < selected.size ? `Updated ${ids.length} (sold items are skipped)` : 'Updated'); route();
      }) }, 'Apply'),
      h('button', { onclick: () => { location.hash = '#/labels/' + [...selected].join(','); } }, icon('printer'), 'Print labels'),
      h('button', { onclick: () => { selected.clear(); renderRows(); } }, 'Clear'));
  }

  function priceCell(i) {
    if (fullySold(i)) return h('span', { class: 'good' }, money(i.sold_total));
    return h('span', {}, money(i.asking_price), i.units_sold > 0 ? h('div', { class: 'sub' }, `${i.units_sold} sold`) : null);
  }

  function renderRows() {
    const list = visible();
    renderTabs();
    results.innerHTML = ''; renderBulk();
    if (!list.length) {
      results.append(h('p', { class: 'muted zero' }, '0'));      // nothing here: just a 0
      return;
    }
    const allBox = h('input', { type: 'checkbox', 'aria-label': 'Select all', checked: list.every((i) => selected.has(i.id)),
      onchange: (e) => { list.forEach((i) => e.target.checked ? selected.add(i.id) : selected.delete(i.id)); renderRows(); } });
    const head = h('thead', {}, h('tr', {}, h('th', { class: 'th-sel' }, allBox), h('th', {}), h('th', {}, 'Item'), h('th', {}, 'Category'),
      h('th', {}, 'Status'), h('th', { class: 'right' }, 'Qty'), h('th', { class: 'right' }, 'Cost'), h('th', { class: 'right' }, 'Price'), h('th', { class: 'right' }, 'Days')));
    const body = h('tbody', {}, list.flatMap((i) => [h('tr', { class: 'row', ...clickable(() => { location.hash = `#/item/${i.id}`; }) },
      h('td', { class: 'sel', onclick: (e) => e.stopPropagation() }, h('input', { type: 'checkbox', 'aria-label': 'Select ' + i.title, checked: selected.has(i.id),
        onchange: (e) => { e.target.checked ? selected.add(i.id) : selected.delete(i.id); renderBulk(); } })),
      h('td', { class: 'ph' }, i.cover ? h('img', { class: 'thumb', loading: 'lazy', alt: '', src: '/photos/' + i.cover.thumb }) : h('div', { class: 'thumb ph' }, icon('camera'))),
      h('td', { class: 'main' }, h('div', { class: 'title' }, many(i) ? h('button', { type: 'button', class: 'small toggle', 'aria-expanded': String(OPEN.has(i.id)), 'aria-label': (OPEN.has(i.id) ? 'Hide' : 'Show') + ' units of ' + i.title,
          onclick: (e) => { e.stopPropagation(); OPEN.has(i.id) ? OPEN.delete(i.id) : OPEN.add(i.id); renderRows(); } }, icon(OPEN.has(i.id) ? 'chevron-down' : 'chevron-right')) : null, i.title),
        h('div', { class: 'sub' }, h('span', { class: 'tag' }, i.asset_tag), i.units.length > 1 ? ` +${i.units.length - 1}` : '', [i.condition, extraSummary(i)].filter(Boolean).length ? ' · ' : '',
          [i.condition, extraSummary(i)].filter(Boolean).join(' · '),
          i.location ? [' · ', icon('pin'), ' ' + i.location] : null)),
      h('td', { class: 'cat' }, i.category),
      h('td', { class: 'st' }, ['active', 'all'].includes(F.status) ? h('span', { class: 'badge st-' + i.status }, i.status) : h('span', { class: 'badge st-' + F.status }, F.status)),
      h('td', { class: 'qty right' }, qtyShown(i)),
      h('td', { class: 'cost right' }, money(i.cost)),
      h('td', { class: 'ask right' }, priceCell(i)),
      h('td', { class: 'days right ' + (isStale(i) ? 'stale' : 'muted'), title: isStale(i) ? `In stock ${i.days_in_stock} days` : null }, i.days_in_stock ?? '')), ...(many(i) && OPEN.has(i.id) ? (unitsShown(i).length ? unitsShown(i) : i.units).map((u) => unitRow(i, u)) : [])]));
    results.append(h('table', {}, head, body));
  }

  const header = pageHeader('Inventory', {}, h('a', { class: 'btn primary', href: '#/item/new' }, icon('plus'), 'Add item'));
  const controls = h('div', { class: 'bar' },
    h('input', { type: 'search', 'aria-label': 'Search', placeholder: 'Search asset tag, title, specs, serial, notes…', value: F.q, class: 'search', oninput: (e) => { F.q = e.target.value; renderRows(); } }),
    h('select', { 'aria-label': 'Category filter', class: 'filter', value: F.category, onchange: (e) => { F.category = e.target.value; renderRows(); } },
      h('option', { value: '' }, 'All categories'), S.meta.categories.map((c) => h('option', { value: c.id }, c.name))),
    h('select', { 'aria-label': 'Sort', class: 'filter', value: F.sort, onchange: (e) => { F.sort = e.target.value; renderRows(); } },
      Object.entries(SORTS).map(([k, v]) => h('option', { value: k }, v[0]))));
  main.append(header, tabBar, controls, bulk, results);
  renderRows();
}

/* =====================================================================
   ITEM FORM (add + edit)
   ===================================================================== */
/* One spec field's input (dropdown, number, yes/no or text) editing `specs[f.key]`. Used by the item form and the unit page. */
function specControl(f, specs) {
  const set = (v) => { if (v === '' || v === null || v === undefined) delete specs[f.key]; else specs[f.key] = v; };
  const cur = specs[f.key];
  if (f.type === 'dropdown') return field(f.label, combo(f.list_id, cur, set));
  if (f.type === 'number') return field(f.label, h('input', { type: 'number', step: 'any', value: cur ?? '', oninput: (e) => set(e.target.value === '' ? null : Number(e.target.value)) }));
  if (f.type === 'yesno') return field(f.label, h('select', { value: cur === undefined ? '' : cur ? 'y' : 'n', onchange: (e) => set(e.target.value === '' ? null : e.target.value === 'y') },
    h('option', { value: '' }, '—'), h('option', { value: 'y' }, 'Yes'), h('option', { value: 'n' }, 'No')));
  return field(f.label, h('input', { type: 'text', maxlength: '300', value: cur ?? '', oninput: (e) => set(e.target.value) }));
}

/* ---------- one unit (asset tag): its serial and its own copy of the specs ---------- */
async function viewUnit(main, id) {
  const item = await api('GET', `/api/units/${id}`);
  const unit = item.units.find((u) => u.id === id);
  const c = S.meta.categories.find((x) => x.id === item.category_id);
  const form = { serial: unit.serial, specs: { ...unit.specs } };

  const same = (a, b) => JSON.stringify(a ?? null) === JSON.stringify(b ?? null);
  const specsBox = h('div', { class: 'card' });
  function renderSpecs() {
    specsBox.replaceChildren(h('h2', {}, `${c.name} specs`),
      h('p', { class: 'muted' }, `Fields you leave alone follow the item "${item.title}". Change one and only ${unit.asset_tag} changes.`),
      c.fields.length ? h('div', { class: 'grid' }, c.fields.map((f) => h('div', {}, specControl(f, form.specs),
        same(form.specs[f.key], item.specs[f.key]) ? null
          : h('div', { class: 'sub' }, `Item: ${item.spec_text.find((x) => x.key === f.key)?.value ?? 'blank'} · `,
            h('button', { type: 'button', class: 'small', onclick: () => {
              if (item.specs[f.key] === undefined) delete form.specs[f.key]; else form.specs[f.key] = item.specs[f.key];
              S.dirty = true; renderSpecs();
            } }, 'Use item value'))))) : emptyState('This category has no fields yet.'));
  }
  renderSpecs();

  const details = h('div', { class: 'card' }, h('h2', {}, 'Asset'),
    h('div', { class: 'grid' },
      field('Asset tag', h('input', { type: 'text', value: unit.asset_tag, disabled: true })),
      field('Serial number', h('input', { type: 'text', maxlength: '300', value: form.serial, oninput: (e) => { form.serial = e.target.value; } })),
      field('Status', h('div', {}, h('span', { class: 'badge st-' + unit.status }, unit.status))),
      field('Item', h('a', { href: '#/item/' + item.id }, item.title))));

  async function save() {
    await guard(async () => {
      await api('PATCH', `/api/units/${id}`, { serial: form.serial, specs: form.specs });
      S.dirty = false; toast('Saved'); route();
    });
  }
  const wrap = h('div', {}, details, specsBox);
  wrap.addEventListener('input', () => { S.dirty = true; });
  wrap.addEventListener('change', () => { S.dirty = true; });
  main.append(
    pageHeader(unit.asset_tag, { back: `#/item/${item.id}`, badge: h('a', { class: 'btn small', href: '#/labels/u' + id, title: 'Print this unit\'s label' }, icon('printer'), 'Label') }),
    wrap, h('div', { class: 'sticky' }, h('button', { class: 'primary', onclick: save }, 'Save changes'),
      h('a', { class: 'btn', href: '#/item/' + item.id }, 'Back to item')));
}

async function viewItem(main, id) {
  const item = id ? await api('GET', `/api/items/${id}`) : null;
  const lastCat = Number((() => { try { return localStorage.getItem('lastCategory'); } catch (e) { return null; } })());
  const form = item ? {
    title: item.title, category_id: item.category_id, status: item.status, condition_id: item.condition_id,
    cost: item.cost ?? '', asking_price: item.asking_price ?? '', min_offer: item.min_offer ?? '', quantity: item.quantity,
    rows: item.units.map((u) => ({ id: u.id, tag: u.asset_tag, sold: u.sold, status: u.status, custom: u.custom.length, serial: u.serial })), location: item.location || '', date_acquired: item.date_acquired || '', notes: item.notes || '',
    specs: { ...item.specs },
  } : {
    title: '', category_id: S.meta.categories.some((c) => c.id === lastCat) ? lastCat : S.meta.categories[0].id, status: S.meta.settings.default_status,
    condition_id: null, cost: '', asking_price: '', min_offer: '', quantity: 1, rows: [], location: '',
    date_acquired: today(), notes: '', specs: {},
  };
  const soldOut = !!item && fullySold(item);                // status then follows the sales, not this form
  const pending = [];                                       // photos chosen before the item exists
  const cat = () => S.meta.categories.find((c) => c.id === Number(form.category_id));

  /* --- common fields --- */
  const bind = (key, type, extra) => h('input', { type: type || 'text', value: form[key], ...extra, oninput: (e) => { form[key] = e.target.value; } });
  const titleInput = bind('title', 'text', { placeholder: 'e.g. HP EliteBook 665 G11, Ryzen 7, 32GB, 512GB', maxlength: '200' });

  const catSelect = h('select', { value: form.category_id, onchange: (e) => {
    form.category_id = Number(e.target.value); try { localStorage.setItem('lastCategory', form.category_id); } catch (err) { /* ignore */ }
    renderSpecs(); syncUnits();
  } }, S.meta.categories.map((c) => h('option', { value: c.id }, c.name)));

  const statusSelect = soldOut
    ? h('select', { disabled: true, title: 'Delete the sale(s) below to change this' }, h('option', {}, cap(item.status)))
    : h('select', { value: form.status, onchange: (e) => { form.status = e.target.value; } },
      S.meta.manual_statuses.map((s) => h('option', { value: s }, cap(s))));

  /* --- serials. Laptops/computers (category "track each unit"): every serial is a unit with its own asset tag, and the quantity
         is just how many serials there are. Other categories: a plain Quantity and one optional serial. --- */
  const isTracked = () => !!(cat() && cat().track_units);
  const serialBox = h('div', { class: 'card' });   // its own card at the bottom: serials are per unit, not shared details
  const addSerial = (input) => {
    const value = input.value.trim();
    if (!value) { input.focus(); return; }
    form.rows.push({ id: null, serial: value });
    S.dirty = true; renderUnits(); serialBox.querySelector('.add-serial input').focus();
  };
  function renderUnits() {
    if (!isTracked()) {                                                // plain quantity: one optional serial
      if (!form.rows.length) form.rows.push({ id: null, serial: '' });
      const row = form.rows[0];
      serialBox.replaceChildren(h('h2', {}, 'Serial number'), h('label', { class: 'f' }, 'Optional', h('input', { type: 'text', maxlength: '300', value: row.serial, oninput: (e) => { row.serial = e.target.value; } })));
      return;
    }
    const adder = h('input', { type: 'text', maxlength: '300', placeholder: 'Type or scan a serial number, then press Enter',
      onkeydown: (e) => { if (e.key === 'Enter') { e.preventDefault(); addSerial(e.target); } } });
    serialBox.replaceChildren(h('h2', {}, form.rows.length ? `Serial numbers (${form.rows.length} unit${form.rows.length === 1 ? '' : 's'})` : 'Serial numbers'),
      form.rows.length ? '' : h('p', { class: 'muted' }, 'Add a serial number for each unit. Each one gets its own asset tag. With none, the item is saved as 1 unit.'),
      form.rows.length ? h('div', { class: 'unit-wrap' }, h('table', { class: 'unit-table' },
        h('thead', {}, h('tr', {}, h('th', {}, '#'), h('th', {}, 'Asset tag'), h('th', {}, 'Serial number'), h('th', {}, 'Status'), h('th', {}))),
        h('tbody', {}, form.rows.map((r, n) => h('tr', {},
          h('td', { class: 'muted' }, String(n + 1)),
          h('td', {}, r.id ? [h('a', { class: 'tag', href: '#/unit/' + r.id, title: 'Open this unit: its serial and specs' }, r.tag), r.custom ? h('div', { class: 'sub' }, `${r.custom} custom spec${r.custom === 1 ? '' : 's'}`) : null] : h('span', { class: 'muted' }, 'Assigned on save')),
          h('td', {}, h('input', { type: 'text', maxlength: '300', 'aria-label': 'Serial number for unit ' + (n + 1), placeholder: 'Serial number', value: r.serial, oninput: (e) => { r.serial = e.target.value; } })),
          h('td', {}, r.id ? h('span', { class: 'badge st-' + r.status }, r.status) : h('span', { class: 'badge' }, 'new')),
          h('td', { class: 'right nowrap' },
            r.id ? h('a', { class: 'btn small', href: '#/labels/u' + r.id, 'aria-label': 'Print label for ' + r.tag, title: 'Print this unit\'s label' }, icon('printer')) : null,
            !r.sold && form.rows.length > 1 ? h('button', { type: 'button', class: 'small', 'aria-label': 'Remove unit ' + (n + 1), title: 'Remove this unit',
              onclick: () => { form.rows.splice(n, 1); S.dirty = true; renderUnits(); } }, icon('x')) : null)))))) : '',
      h('div', { class: 'unit-row add-serial' }, adder, h('button', { type: 'button', onclick: () => addSerial(adder) }, icon('plus'), 'Add serial')));
  }
  function syncUnits() {                                               // after the category changes
    if (item && isTracked()) { while (form.rows.length < (Number(form.quantity) || 1) && form.rows.length < 500) form.rows.push({ id: null, serial: '' }); }
    qtyField.hidden = isTracked();
    renderUnits();
  }

  const qtyField = field(item && item.units_sold ? `Quantity (${item.units_sold} sold)` : 'Quantity', bind('quantity', 'number', { min: Math.max(1, item ? item.units_sold : 1), step: 1 }));
  const condList = conditionList();
  const details = h('div', { class: 'card' }, h('h2', {}, 'Details'),
    h('div', { class: 'grid' },
      h('label', { class: 'f wide' }, 'Title', h('div', { class: 'inline' }, titleInput,
        h('button', { type: 'button', title: 'Build the title from the specs below', onclick: () => { form.title = autoTitle(); titleInput.value = form.title; S.dirty = true; } }, icon('sparkles'), 'Auto'))),
      field('Category', catSelect),
      field('Status', statusSelect),
      condList ? field('Condition', combo(condList.id, form.condition_id, (v) => { form.condition_id = v; })) : null,
      qtyField,
      field('Cost paid (each)', bind('cost', 'number', { step: 'any', min: 0 })),
      field('Asking price (each)', bind('asking_price', 'number', { step: 'any', min: 0 })),
      field('Lowest offer (each)', bind('min_offer', 'number', { step: 'any', min: 0 })),
      field('Location / shelf', bind('location')),
      field('Date acquired', bind('date_acquired', 'date')),
      h('label', { class: 'f wide' }, 'Notes', h('textarea', { maxlength: '5000', oninput: (e) => { form.notes = e.target.value; } }, form.notes))));

  syncUnits();

  /* --- category specific fields, rebuilt when the category changes --- */
  const specsBox = h('div', { class: 'card' });
  function renderSpecs() {
    const c = cat();
    // keep only values that still make sense for this category
    const keep = {}; c.fields.forEach((f) => { if (form.specs[f.key] !== undefined) keep[f.key] = form.specs[f.key]; });
    form.specs = keep;
    specsBox.innerHTML = '';
    specsBox.append(h('h2', {}, `${c.name} specs`),
      c.fields.length ? h('div', { class: 'grid' }, c.fields.map((f) => specControl(f, form.specs))) : emptyState('No extra fields yet — add some under Settings → Categories.'));
  }
  function autoTitle() {
    return cat().fields.filter((f) => f.in_title && form.specs[f.key] !== undefined).map((f) => {
      const v = form.specs[f.key]; return f.type === 'dropdown' ? optionLabel(v) : String(v);
    }).join(' ').trim() || form.title;
  }
  renderSpecs();

  /* --- photos (saved immediately, so they don't count as unsaved changes) --- */
  const photosBox = h('div', { class: 'card' });
  const fileInput = h('input', { type: 'file', accept: 'image/*', multiple: true, hidden: true, onchange: (e) => { addFiles([...e.target.files]); e.target.value = ''; } });
  // capture opens the phone's camera app directly (one picture per tap); on a desktop it behaves like a normal file picker
  const cameraInput = h('input', { type: 'file', accept: 'image/*', capture: 'environment', hidden: true, onchange: (e) => { addFiles([...e.target.files]); e.target.value = ''; } });
  async function addFiles(files) {
    files = files.filter((f) => f.type.startsWith('image/') || /\.(heic|heif)$/i.test(f.name));
    if (!files.length) return;
    if (!item) { pending.push(...files); renderPhotos(); return; }
    await guard(async () => {
      let failed = '';
      try { await uploadPhotos(item.id, files); } catch (e) { failed = e.message; }
      const fresh = await api('GET', `/api/items/${item.id}`); item.photos = fresh.photos; renderPhotos();   // also after an error: the other photos were saved
      if (failed) toast('Photos failed: ' + failed, true); else toast('Photos added');
    });
  }
  function renderPhotos() {
    photosBox.innerHTML = '';
    const grid = h('div', { class: 'photos' });
    if (item) {
      let dragFrom = null;
      item.photos.forEach((p, n) => grid.append(h('div', { class: 'ph-item' + (p.is_cover ? ' cover' : ''), draggable: 'true',
        ondragstart: () => { dragFrom = n; }, ondragover: (e) => e.preventDefault(),
        ondrop: async (e) => { e.preventDefault(); if (dragFrom === null || dragFrom === n) return;
          const [moved] = item.photos.splice(dragFrom, 1); item.photos.splice(n, 0, moved);
          await guard(() => api('POST', `/api/items/${item.id}/photos/reorder`, { ids: item.photos.map((x) => x.id) })); renderPhotos(); } },
        h('img', { src: '/photos/' + p.thumb, alt: 'Item photo ' + (n + 1), onclick: () => lightbox('/photos/' + p.filename) }),
        h('div', { class: 'tools' },
          h('button', { type: 'button', title: 'Make cover photo', 'aria-label': 'Make cover photo', onclick: async () => { await guard(() => api('POST', `/api/photos/${p.id}/cover`)); item.photos.forEach((x) => { x.is_cover = x.id === p.id ? 1 : 0; }); renderPhotos(); } }, icon('star', p.is_cover ? 'filled' : '')),
          h('button', { type: 'button', title: 'Delete photo', 'aria-label': 'Delete photo', onclick: async () => { if (!(await confirmDelete('Delete this photo?', 'Delete photo?'))) return;
            await guard(() => api('DELETE', `/api/photos/${p.id}`)); const fresh = await api('GET', `/api/items/${item.id}`); item.photos = fresh.photos; renderPhotos(); } }, icon('trash'))))));
    } else {
      pending.forEach((f, n) => grid.append(h('div', { class: 'ph-item' + (n === 0 ? ' cover' : '') }, h('img', { src: URL.createObjectURL(f), alt: 'Selected photo ' + (n + 1) }),
        h('div', { class: 'tools' }, h('button', { type: 'button', 'aria-label': 'Remove photo', onclick: () => { pending.splice(n, 1); renderPhotos(); } }, icon('x'))))));
    }
    const drop = h('div', { class: 'drop', ondragover: (e) => { e.preventDefault(); drop.classList.add('over'); }, ondragleave: () => drop.classList.remove('over'),
      ondrop: (e) => { e.preventDefault(); drop.classList.remove('over'); addFiles([...e.dataTransfer.files]); } },
      h('div', { class: 'row-actions' },
        h('button', { type: 'button', onclick: () => cameraInput.click() }, icon('camera'), 'Take photo'),
        h('button', { type: 'button', onclick: () => fileInput.click() }, icon('upload'), 'Add photos')), h('div', { class: 'sub' }, 'or drag & drop here · first photo is the cover (use the star to change it; drag to reorder on desktop)'));
    photosBox.append(h('h2', {}, 'Photos'), grid.children.length ? grid : '', drop, fileInput, cameraInput);
  }
  renderPhotos();

  /* --- save --- */
  let saving = false;                                       // stops a double click saving the item twice
  async function save(another) {
    if (saving) return;
    if (!form.title.trim()) { toast('Give the item a title first', true); titleInput.focus(); return; }
    // a category without units keeps one asset tag. Units with a serial or own specs: the server refuses. Bare tags: ask here.
    const extra = item && !isTracked() ? item.units.slice(1) : [];
    if (extra.length && !extra.some((u) => u.serial || u.custom.length)
      && !(await confirmDelete(`${cat().name} keeps one asset tag per item. ${extra.map((u) => u.asset_tag).join(', ')} will be deleted, and labels already printed for them stop working.`, 'Delete the extra asset tags?'))) return;
    saving = true;
    await guard(async () => {
      const body = { ...form, condition_id: form.condition_id || null };
      delete body.rows;
      if (isTracked()) { body.units = form.rows.map((r) => ({ id: r.id, serial: r.serial })); if (!body.units.length) body.units.push({ id: null, serial: '' }); body.quantity = body.units.length; }   // each serial = a unit
      else { const r0 = form.rows[0] || { id: null, serial: '' }; body.units = [{ id: r0.id, serial: r0.serial }]; }
      if (soldOut) delete body.status;                      // sold/shipped follow the sales
      if (item) { await api('PATCH', `/api/items/${item.id}`, body); S.dirty = false; await loadMeta(); toast('Saved'); route(); return; }
      const created = await api('POST', '/api/items', body);
      S.dirty = false;
      let failed = '';
      if (pending.length) { try { await uploadPhotos(created.id, pending); } catch (e) { failed = e.message; } }
      await loadMeta();
      if (failed) toast('Item added, but photos failed: ' + failed, true); else toast('Item added');   // one message: a second toast would replace the first
      if (another) route(); else location.hash = `#/item/${created.id}`;
    });
    saving = false;
  }

  /* --- header + layout --- */
  const header = pageHeader(item ? item.title : 'Add item',
    { back: '#/inventory', badge: item ? h('span', { class: 'row-actions' }, h('span', { class: 'badge st-' + item.status }, item.status),
      h('button', { type: 'button', class: 'small', title: 'Copy the asset tag', 'aria-label': 'Copy asset tag ' + item.asset_tag,
        onclick: async () => { if (await copyText(item.asset_tag)) toast('Copied ' + item.asset_tag); } }, icon('copy'), h('span', { class: 'tag' }, item.asset_tag)),
      h('a', { class: 'btn small', href: '#/labels/' + item.id, title: 'Print a QR label for every unit' }, icon('printer'), 'Labels')) : null });
  const actions = h('div', { class: 'sticky' },
    h('button', { class: 'primary', onclick: () => save(false) }, item ? 'Save changes' : 'Save item'),
    item ? null : h('button', { onclick: () => save(true) }, 'Save & add another'),
    item ? h('button', { onclick: () => guard(async () => {
      const t = await api('GET', `/api/items/${item.id}/listing-text`); const full = t.title + '\n\n' + t.body;
      if (await copyText(full)) toast('Listing text copied');
      else { const ta = h('textarea', {}, full); modal('Listing text', ta); ta.select(); }
    }) }, icon('copy'), 'Copy listing text') : null,
    item ? h('button', { onclick: () => { if (item.remaining > 0) openSaleModal(item, null); else toast('Every unit is already sold', true); } }, icon('dollar'), 'Record sale') : null,
    item ? h('span', { class: 'grow' }) : null,
    item ? h('button', { class: 'danger', onclick: async () => { if (!(await confirmDelete(`Delete "${item.title}", its photos and its sales?`, 'Delete item?'))) return;
      await guard(() => api('DELETE', `/api/items/${item.id}`)); S.dirty = false; toast('Deleted'); location.hash = '#/inventory'; } }, icon('trash'), 'Delete') : null);

  const left = h('div', {}, details, specsBox, serialBox);
  // any edit in the details/specs column means "unsaved changes"
  left.addEventListener('input', () => { S.dirty = true; });
  left.addEventListener('change', () => { S.dirty = true; });
  const right = h('div', {}, photosBox);
  if (item) { right.append(listingsCard(item), salesCard(item)); }
  main.append(header, h('div', { class: 'cols' }, left, right), actions);
}

/* One request per photo: a reverse proxy often caps the size of a single request (nginx: 1 MB), so a batch of phone photos can be "too large" while each photo alone is fine. */
async function uploadPhotos(itemId, files) {
  const failed = [];
  for (const f of files) {
    const fd = new FormData();
    fd.append('files', f);
    const res = await fetch(`/api/items/${itemId}/photos`, { method: 'POST', body: fd });
    if (!res.ok) failed.push(f.name + ': ' + (res.status === 413 ? 'too large for the server or proxy' : await errorText(res)));
  }
  if (failed.length) throw new Error(failed.join('; '));
}

/* ---------- listings (where the item is for sale) ---------- */
function listingsCard(item) {
  const box = h('div', { class: 'card' });
  const platforms = S.meta.platforms.filter((p) => !p.archived);          // archived platforms are not offered for new listings
  function render() {
    box.innerHTML = '';
    box.append(h('h2', {}, 'Listings'));
    if (!item.listings.length) box.append(emptyState('Not listed anywhere yet.'));
    item.listings.forEach((l) => box.append(h('div', { class: 'mini' },
      h('b', {}, l.platform), h('span', { class: 'grow' }, safeUrl(l.url) ? h('a', { href: l.url, target: '_blank', rel: 'noopener noreferrer' }, 'Open listing ', icon('external')) : h('span', { class: 'muted' }, 'no link')),
      h('span', {}, money(l.price)), l.active ? '' : h('span', { class: 'muted' }, 'ended'),
      h('button', { class: 'small danger icon', title: 'Delete listing', 'aria-label': 'Delete listing', onclick: async () => {
        if (!(await confirmDelete(`Delete the ${l.platform} listing?`, 'Delete listing?'))) return;
        await guard(() => api('DELETE', `/api/listings/${l.id}`)); refresh(); } }, icon('trash')))));
    const plat = h('select', { 'aria-label': 'Platform' }, platforms.map((p) => h('option', { value: p.id }, p.name)));
    if (S.meta.settings.default_platform_id && platforms.some((p) => p.id === S.meta.settings.default_platform_id)) plat.value = S.meta.settings.default_platform_id;
    const price = h('input', { type: 'number', step: 'any', min: '0', placeholder: 'Price', 'aria-label': 'Listing price', value: item.asking_price ?? '' });
    const url = h('input', { type: 'url', placeholder: 'Listing link (optional)', 'aria-label': 'Listing link' });
    box.append(h('div', { class: 'grid mt' }, plat, price, h('div', { class: 'wide' }, url),
      h('button', { class: 'wide', onclick: async () => {
        if (!needSaved()) return;
        const ok = await guard(() => api('POST', `/api/items/${item.id}/listings`, { platform_id: Number(plat.value), price: price.value, url: url.value }));
        if (ok) { toast('Listing added'); reload(); }
      } }, icon('plus'), 'Add listing')));
  }
  async function refresh() { item.listings = (await api('GET', `/api/items/${item.id}`)).listings; render(); }
  render();
  return box;
}

/* ---------- sales: an item can have several (e.g. 10 RAM sticks sold in 3 orders) ---------- */
function salesCard(item) {
  const box = h('div', { class: 'card', id: 'sale-card' });
  box.append(h('h2', {}, 'Sales'),
    h('div', { class: 'muted mb' }, item.quantity > 1
      ? `${item.units_sold} of ${item.quantity} units sold · ${item.remaining} left` : (item.units_sold ? 'Sold' : 'Not sold yet')));
  if (item.missing_cost) box.append(notice('No cost entered for this item, so profit is overstated. Fill in “Cost paid” above.'));
  item.sales.forEach((s) => box.append(h('div', { class: 'mini wrap' },
    h('div', { class: 'grow' }, h('div', { class: 'title' }, `${s.quantity} × ${s.platform || 'Unknown'} · ${money(s.sold_price)}`),
      h('div', { class: 'sub' }, `${fmtDate(s.sold_at)}${s.shipped ? ' · shipped' : ''} · fees ${money(s.fee_amount)}`),
      tracksUnits(item) ? h('div', { class: 'sub' }, item.units.filter((u) => u.sale_id === s.id).map(unitName).join(', ')) : null),
    h('span', { class: s.profit >= 0 ? 'good' : 'bad' }, `${money(s.profit)} profit`),
    h('button', { class: 'small', onclick: () => openSaleModal(item, s) }, 'Edit'),
    h('button', { class: 'small danger icon', title: 'Delete sale', 'aria-label': 'Delete sale', onclick: async () => {
      if (!needSaved() || !(await confirmDelete('Delete this sale? The units go back into stock.', 'Delete sale?'))) return;
      await guard(() => api('DELETE', `/api/sales/${s.id}`)); toast('Sale removed'); reload(); } }, icon('trash')))));
  box.append(h('button', { class: 'primary mt', disabled: item.remaining <= 0, onclick: () => openSaleModal(item, null) }, icon('plus'), 'Record a sale'));
  return box;
}

const tracksUnits = (item) => S.meta.categories.some((c) => c.id === item.category_id && c.track_units);
/* 'FL-000017 · 5CG0123ABC · 16GB': enough to recognise one laptop among several of the same model */
const unitName = (u) => [u.asset_tag, u.serial, ...u.spec_text.filter((x) => x.custom).map((x) => x.value)].filter(Boolean).join(' · ');

/* The sale form (new or edit) with a live fee / profit preview. */
function openSaleModal(item, sale) {
  if (!needSaved()) return;
  const platforms = S.meta.platforms.filter((p) => !p.archived || (sale && p.id === sale.platform_id));   // an old sale keeps its platform
  const maxQty = item.remaining + (sale ? sale.quantity : 0);
  const startPlat = sale ? platforms.find((p) => p.id === sale.platform_id)
    : (platforms.find((p) => item.listings.some((l) => l.platform === p.name && l.active)) || platforms.find((p) => p.id === S.meta.settings.default_platform_id) || platforms[0]);
  // Laptops: tick which ones were sold, and the number of ticks is the quantity. Nothing is ticked for you unless only one is left.
  const units = tracksUnits(item) ? item.units.filter((u) => !u.sold || (sale && u.sale_id === sale.id)) : [];
  const picked = new Set(units.filter((u) => (sale ? u.sale_id === sale.id : units.length === 1)).map((u) => u.id));
  const qty0 = sale ? sale.quantity : units.length ? picked.size : Math.max(maxQty, 1);   // plain quantities default to "everything that is left"
  const v = {
    platform_id: startPlat ? startPlat.id : '', quantity: qty0,
    sold_price: sale ? sale.sold_price : (item.asking_price == null ? '' : round2(item.asking_price * Math.max(qty0, 1))),
    shipping_charged: sale ? sale.shipping_charged : 0, shipping_cost: sale ? sale.shipping_cost : 0,
    fee_pct: sale ? sale.fee_pct : (startPlat ? startPlat.fee_pct : 0), fee_fixed: sale ? sale.fee_fixed : (startPlat ? startPlat.fee_fixed : 0),
    fee_amount: sale ? sale.fee_amount : 0, sold_at: sale ? sale.sold_at : today(), shipped: sale ? sale.shipped : false,
  };
  let manualFee = !!sale;          // an existing sale keeps its saved fee until you change a number that drives the fee
  let priceTouched = !!sale;
  const out = { fee: h('b', {}), net: h('b', {}), profit: h('b', {}), profitLabel: h('span', {}) };

  function recalc() {
    if (!manualFee) {
      v.fee_amount = round2((num(v.sold_price) + num(v.shipping_charged)) * num(v.fee_pct) / 100 + num(v.fee_fixed));
      feeIn.value = v.fee_amount;
    }
    const net = num(v.sold_price) + num(v.shipping_charged) - num(v.fee_amount) - num(v.shipping_cost);
    const profit = net - num(item.cost) * num(v.quantity);
    out.fee.textContent = money(v.fee_amount); out.net.textContent = money(net);
    out.profit.textContent = money(profit); out.profit.className = profit >= 0 ? 'good' : 'bad';
    out.profitLabel.textContent = item.cost == null ? 'Profit (no cost entered!)' : `Profit (after ${money(num(item.cost) * num(v.quantity))} cost)`;
  }
  const driver = (key) => (e) => { v[key] = e.target.value; manualFee = false; if (key === 'sold_price') priceTouched = true; recalc(); };
  const numIn = (key, label, extra) => h('label', { class: 'f' }, label, h('input', { type: 'number', step: 'any', min: '0', value: v[key], ...extra, oninput: driver(key) }));
  const feeIn = h('input', { type: 'number', step: 'any', min: '0', value: v.fee_amount, oninput: (e) => { v.fee_amount = e.target.value; manualFee = true; recalc(); } });
  const pctIn = h('input', { type: 'number', step: 'any', min: '0', max: '100', value: v.fee_pct, oninput: driver('fee_pct') });
  const fixIn = h('input', { type: 'number', step: 'any', min: '0', value: v.fee_fixed, oninput: driver('fee_fixed') });
  const priceIn = h('input', { type: 'number', step: 'any', min: '0', value: v.sold_price, oninput: driver('sold_price') });
  const setQty = (n) => {
    v.quantity = n;
    if (!priceTouched && item.asking_price != null) { v.sold_price = round2(item.asking_price * Math.max(num(n), 1)); priceIn.value = v.sold_price; manualFee = false; }
    recalc();
  };
  const qtyIn = h('input', { type: 'number', min: '1', max: String(maxQty), step: '1', value: v.quantity, oninput: (e) => setQty(e.target.value) });
  const unitPicker = h('div', { class: 'unit-pick wide', role: 'group', 'aria-label': 'Which units were sold' }, h('div', { class: 'sub' }, 'Which ones did you sell?'),
    units.map((u) => h('label', { class: 'f check' }, h('input', { type: 'checkbox', checked: picked.has(u.id), onchange: (e) => {
      if (e.target.checked) picked.add(u.id); else picked.delete(u.id);
      setQty(picked.size);
    } }), unitName(u))));
  const platSel = h('select', { value: v.platform_id, onchange: (e) => {
    v.platform_id = Number(e.target.value); const p = platforms.find((x) => x.id === v.platform_id);
    if (p) { v.fee_pct = p.fee_pct; v.fee_fixed = p.fee_fixed; pctIn.value = p.fee_pct; fixIn.value = p.fee_fixed; manualFee = false; recalc(); }
  } }, platforms.map((p) => h('option', { value: p.id }, p.name)));

  const content = h('div', {},
    h('div', { class: 'muted mb' }, `${item.title} — ${maxQty} unit${maxQty === 1 ? '' : 's'} available to sell`),
    h('div', { class: 'grid' },
      h('label', { class: 'f' }, 'Platform', platSel),
      units.length ? unitPicker : h('label', { class: 'f' }, `Units sold (max ${maxQty})`, qtyIn),
      h('label', { class: 'f' }, 'Sold price (total for these units)', priceIn),
      numIn('shipping_charged', 'Shipping paid by buyer'), numIn('shipping_cost', 'Your shipping cost (label)'),
      h('label', { class: 'f' }, 'Fee %', pctIn), h('label', { class: 'f' }, 'Fixed fee', fixIn),
      h('label', { class: 'f' }, 'Fee total (auto, editable)', feeIn),
      h('label', { class: 'f' }, 'Date sold', h('input', { type: 'date', value: v.sold_at, oninput: (e) => { v.sold_at = e.target.value; } })),
      h('label', { class: 'f check wide' }, h('input', { type: 'checkbox', checked: v.shipped, onchange: (e) => { v.shipped = e.target.checked; } }), 'Already shipped')),
    h('div', { class: 'net' }, 'Fees', out.fee, 'You receive (after fees & shipping)', out.net,
      out.profitLabel, out.profit),
    item.cost == null ? notice('This item has no cost, so the profit shown ignores what you paid.') : null);

  modal(sale ? 'Edit sale' : 'Record a sale', content, [{ label: 'Save sale', primary: true, run: async () => {
    if (units.length && !picked.size) { toast('Tick which unit you sold first', true); return false; }
    const body = { platform_id: v.platform_id || null, quantity: Number(v.quantity), unit_ids: units.length ? [...picked] : null, sold_price: v.sold_price, shipping_charged: v.shipping_charged,
      shipping_cost: v.shipping_cost, fee_pct: v.fee_pct, fee_fixed: v.fee_fixed, fee_amount: manualFee ? v.fee_amount : null,
      sold_at: v.sold_at, shipped: v.shipped };
    const r = await guard(() => sale ? api('PUT', `/api/sales/${sale.id}`, body) : api('POST', `/api/items/${item.id}/sales`, body));
    if (!r) return false;
    toast('Sale saved'); S.dirty = false; route();
  } }]);
  recalc();
}

/* =====================================================================
   DASHBOARD
   ===================================================================== */
async function viewDashboard(main) {
  const d = await api('GET', '/api/dashboard');
  const kpi = (l, v, sub, cls) => h('div', { class: 'kpi' }, h('div', { class: 'l' }, l), h('div', { class: 'v ' + (cls || '') }, v), sub ? h('div', { class: 'sub' }, sub) : null);
  const mini = (i, right) => h('div', { class: 'mini link', role: 'link', ...clickable(() => { location.hash = `#/item/${i.id}`; }) },
    i.cover ? h('img', { class: 'thumb sm', alt: '', src: '/photos/' + i.cover.thumb }) : h('div', { class: 'thumb sm ph' }, icon('camera')),
    h('div', { class: 'grow' }, h('div', { class: 'title' }, i.title), h('div', { class: 'sub' }, i.category)), right);
  const potential = d.stock.asking - d.stock.cost;
  // append() would print the word "null" for a missing notice, so only build the ones that apply
  const notices = [
    d.stale_count ? notice(`${d.stale_count} item${d.stale_count > 1 ? 's have' : ' has'} been in stock for ${S.meta.settings.stale_days}+ days.`) : null,
    d.missing_cost ? notice(`${d.missing_cost} sale${d.missing_cost > 1 ? 's have' : ' has'} no cost entered, so profit is overstated.`) : null,
  ].filter(Boolean);

  main.append(pageHeader('Dashboard', {}, h('a', { class: 'btn primary', href: '#/item/new' }, icon('plus'), 'Add item')),
    ...notices,
    h('h2', { class: 'section-title' }, 'In stock'),
    h('div', { class: 'kpis' },
      kpi('Items in stock', d.stock.count, `${d.stock.units} units`),
      kpi('Money tied up (cost)', money(d.stock.cost)),
      kpi('Value at asking prices', money(d.stock.asking)),
      kpi('Potential gross margin', money(potential), 'asking − cost, before fees', potential >= 0 ? 'good' : 'bad')),
    h('div', { class: 'chips mb' }, Object.entries(d.stock.by_status).map(([s, c]) =>
      h('button', { class: 'chip', onclick: () => { F.status = s; location.hash = '#/inventory'; } }, `${cap(s)}: ${c}`))),
    h('h2', { class: 'section-title' }, 'This month'),
    h('div', { class: 'kpis' },
      kpi('Sales', d.month.count, `${d.month.units} unit${d.month.units === 1 ? '' : 's'}`), kpi('Revenue', money(d.month.revenue)), kpi('Fees', money(d.month.fees)),
      kpi('Profit', money(d.month.profit), null, d.month.profit >= 0 ? 'good' : 'bad')),
    h('div', { class: 'cols' },
      h('div', {},
        h('div', { class: 'card' }, h('h2', {}, 'Sitting the longest'),
          d.oldest.length ? d.oldest.map((i) => mini(i, h('span', { class: isStale(i) ? 'stale' : 'muted' }, `${i.remaining} left · ${i.days_in_stock ?? '?'} days · ${money(i.asking_price)}`))) : emptyState('Nothing in stock.')),
        h('div', { class: 'card' }, h('h2', {}, 'Recent sales'),
          d.recent_sales.length ? d.recent_sales.map((i) => mini(i, h('span', { class: i.sale.profit >= 0 ? 'good' : 'bad' }, `${i.sale.quantity} × · ${money(i.sale.profit)} profit`))) : emptyState('No sales yet.'))),
      h('div', { class: 'card' }, h('h2', {}, 'All-time'),
        h('div', { class: 'kpis' }, kpi('Sales', d.all_time.count, `${d.all_time.units} units`), kpi('Profit', money(d.all_time.profit), null, d.all_time.profit >= 0 ? 'good' : 'bad')),
        h('h2', {}, 'By platform'),
        Object.keys(d.by_platform).length ? h('table', {}, h('thead', {}, h('tr', {}, h('th', {}, 'Platform'), h('th', { class: 'right' }, 'Sales'), h('th', { class: 'right' }, 'Fees'), h('th', { class: 'right' }, 'Profit'))),
          h('tbody', {}, Object.entries(d.by_platform).map(([n, t]) => h('tr', {}, h('td', {}, n), h('td', { class: 'right' }, t.count), h('td', { class: 'right' }, money(t.fees)), h('td', { class: 'right' }, money(t.profit))))))
          : emptyState('No sales yet.'))));
}
