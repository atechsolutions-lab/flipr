/* Flipr UI - plain JavaScript, no build step.
   Views: inventory, item form, dashboard (settings lives in settings.js). */
'use strict';

const S = { meta: null, dirty: false, flush: null, hash: null, restoring: false };   // app-wide state (flush: saves the open item now, see viewItem)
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
  const tag = item.asset_tag.toLowerCase(), t = tag.match(/^fl-(\d+)$/);
  return tag === q || !!(m && t && Number(m[1]) === Number(t[1]));
}
/* In stock for at least the "stale after" setting? (only items still in stock count) */
const isStale = (i) => ['acquired', 'ready', 'listed'].includes(i.status) && i.remaining > 0 && i.days_in_stock != null && i.days_in_stock >= S.meta.settings.stale_days;
const fmtDate = (iso) => iso ? new Date(iso + 'T00:00:00').toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' }) : '';
/* Today on this device as YYYY-MM-DD. Not toISOString(): that is the UTC date, which is already tomorrow in a Canadian evening. */
const today = () => { const d = new Date(); return [d.getFullYear(), String(d.getMonth() + 1).padStart(2, '0'), String(d.getDate()).padStart(2, '0')].join('-'); };
const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);
const round2 = (x) => Math.round(x * 100) / 100;
const num = (x) => Number(x) || 0;
/* The fee as the server will save it (money.py): counted in cents, the percent part rounded half up. 1e-6 covers float error on a half cent. */
const feeFor = (sold, shipping, pct, fixed) => (Math.round((Math.round(num(sold) * 100) + Math.round(num(shipping) * 100)) * num(pct) / 100 + 1e-6) + Math.round(num(fixed) * 100)) / 100;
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
  check: 'M20 6L9 17l-5-5',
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
async function api(method, url, body, more) {
  const opts = { method, headers: {}, ...more };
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

/* Text the browser can't use ("12-" in a price) reads as an empty field, so saving would silently lose it. This returns the first such field in
   `root` with the reason, as "Cost paid: Please enter a number", or null. */
function invalidIn(root, skip) {
  const el = [...root.querySelectorAll('input:invalid, textarea:invalid')].find((x) => x !== skip);
  if (!el) return null;
  const label = el.closest('label');
  return { el, text: `${label ? label.firstChild.textContent.replace(' (each)', '') : el.getAttribute('aria-label') || 'A field'}: ${el.validationMessage}` };
}
/* The same, for a button: shows the reason and goes to the field. True = stop. */
function stopInvalid(root) {
  const wrong = invalidIn(root);
  if (wrong) { toast(wrong.text, true); wrong.el.focus(); }
  return !!wrong;
}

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
          if (stopInvalid(dialog)) return;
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
  const list = () => listById(listId);                // looked up each time: auto save loads the lists again while the form stays open
  const id = 'combo' + (++comboCount);
  let current = value || null;
  const input = h('input', { type: 'text', placeholder: 'Select or type to add…', autocomplete: 'off', role: 'combobox',
    'aria-autocomplete': 'list', 'aria-expanded': 'false', 'aria-controls': id + '-menu' });
  const clear = h('button', { type: 'button', class: 'clear', title: 'Clear', 'aria-label': 'Clear', tabindex: '-1',
    onmousedown: (e) => { e.preventDefault(); pick(null); } }, icon('x'));
  const menu = h('div', { class: 'menu', id: id + '-menu', role: 'listbox', hidden: true });
  const wrap = h('div', { class: 'combo' }, input, clear, menu);
  let hi = -1, shown = [];
  const label = (oid) => (list().options.find((o) => o.id === oid) || {}).value || '';
  input.value = label(current);

  const setOpen = (open) => { menu.hidden = !open; input.setAttribute('aria-expanded', open ? 'true' : 'false'); };
  function pick(oid) {
    current = oid; input.value = label(oid); setOpen(false); onChange(oid);
    input.dispatchEvent(new Event('input', { bubbles: true }));       // lets the form notice it changed
  }
  async function addNew(text) {
    const opt = await guard(() => api('POST', `/api/lists/${listId}/options`, { value: text }));
    if (!opt) return;
    const existing = list().options.find((o) => o.id === opt.id);
    if (existing) existing.archived = 0; else list().options.push(opt);
    pick(opt.id);
  }
  function render(q) {
    q = q.trim().toLowerCase();
    menu.innerHTML = ''; shown = []; hi = -1;
    const all = sortedOptions(list(), false);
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
    else if (e.key === 'Enter') {
      e.preventDefault(); if (menu.hidden) return;
      const typed = input.value.trim().toLowerCase();         // without arrow keys: the exact choice if there is one ("SATA", not "M.2 SATA")
      (shown[hi >= 0 ? hi : Math.max(0, shown.findIndex((s) => s.el.textContent.toLowerCase() === typed))] || {}).run?.();
    }
    else if (e.key === 'Escape') { setOpen(false); input.value = label(current); e.stopPropagation(); }
  });
  input.addEventListener('blur', () => { setOpen(false); input.value = label(current); });
  return wrap;
}

/* ---------- router (with unsaved-changes guard and a guard against slow pages painting over newer ones) ---------- */
const OPEN = new Set();                                        // models whose group is open in Inventory
const F = { q: '', status: 'active', category: '', sort: 'newest', check: '' };   // inventory filters survive navigation
let routeSeq = 0;

async function route() {
  const seq = ++routeSeq;
  const hash = location.hash || '#/dashboard';
  const [, rawPage, arg] = hash.split('/');
  const page = ['dashboard', 'inventory', 'settings', 'item', 'labels', 'tag'].includes(rawPage) ? rawPage : 'dashboard';   // unknown hash -> dashboard
  const oldRule = document.getElementById('label-page-rule'); if (oldRule) oldRule.remove();   // the label page's @page rule must not leak to other pages
  if (page === 'tag') {                            // someone scanned a QR code: open the item that has this asset tag
    try {
      const found = await api('GET', `/api/tag/${encodeURIComponent(decodeURIComponent(arg || ''))}`);
      if (seq === routeSeq) location.replace(`#/item/${found.id}`);
    } catch (e) { toast(e.message, true); if (seq === routeSeq) location.replace('#/inventory'); }
    return;
  }
  $main().classList.add('busy');                   // dims the old page only if the new one is slow
  $main().inert = true;                            // and what you would still type there would be lost
  document.querySelectorAll('#nav a').forEach((a) => {
    const on = a.dataset.route === (page === 'item' && arg === 'new' ? 'new' : ['item', 'labels'].includes(page) ? 'inventory' : page);
    a.classList.toggle('active', on);
    if (on) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
  });
  const view = h('div', {});                       // build off-screen, then swap in if we are still the latest navigation
  try {
    if (!S.meta) await loadMeta();
    if (page === 'dashboard') await viewDashboard(view);
    else if (page === 'settings') await viewSettings(view);
    else if (page === 'item') await viewItem(view, arg === 'new' ? null : Number(arg));
    else if (page === 'labels') await viewLabels(view, arg);
    else await viewInventory(view);                // page is always one of the known routes here
  } catch (e) { view.append(h('div', { class: 'card bad' }, 'Error: ' + e.message)); }
  if (seq !== routeSeq) return;
  const title = view.querySelector('h1');
  document.title = title ? title.textContent + ' · Flipr' : 'Flipr';
  $main().classList.remove('busy'); $main().inert = false;
  $main().replaceChildren(...view.childNodes);
  window.scrollTo(0, 0);
  S.hash = hash; S.dirty = false; S.flush = view.flush || null;
}

/* Re-render the current page (after a sale / listing change). */
function reload() { route(); }

/* Sales and listings refresh the whole page, which would throw away unsaved edits - so save those first. False = that did not work. */
async function needSaved() {
  if (!S.dirty || (S.flush && await S.flush(true))) return true;
  toast('Your changes to the details could not be saved yet. The reason is at the bottom of the page.', true);
  return false;
}

window.addEventListener('hashchange', async () => {
  if (S.restoring) { S.restoring = false; return; }          // we just put the old hash back after a cancel
  if (S.dirty && S.flush) await S.flush(true);               // save the last edits; what can't be saved is asked about below
  if (S.dirty) {
    if (location.hash === S.hash) return;                    // already back on the page while the save was being tried
    // put the old page back right away, then only go on if the user confirms
    const target = location.hash;
    S.restoring = true; location.hash = S.hash;
    confirmModal('You have unsaved changes. Leave without saving?', { title: 'Unsaved changes', confirmLabel: 'Leave', danger: true })
      .then((leave) => { if (leave) { S.dirty = false; location.hash = target; } });
    return;
  }
  route();
});
window.addEventListener('beforeunload', (e) => { if (S.dirty) { if (S.flush) S.flush(); e.preventDefault(); e.returnValue = ''; } });
window.addEventListener('load', route);
// going to another app or tab: save now, a phone may close the page. Coming back: pick up lists/platforms changed from another device
document.addEventListener('visibilitychange', () => {
  if (document.hidden) { if (S.dirty && S.flush) S.flush(); } else if (S.meta && !S.dirty) loadMeta().catch(() => {});
});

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

/* What the dashboard lists under "Needs attention"; a click there shows just these items in Inventory (F.check). key: [words after "3 items", test] */
const inStock = (i) => ['acquired', 'ready', 'listed'].includes(i.status) && i.remaining > 0;
const CHECKS = {
  cost: ['without a cost', (i) => inStock(i) && i.cost === null],
  photos: ['without photos', (i) => inStock(i) && !i.photos.length],
  offer: ['with a lowest offer above the asking price', (i) => inStock(i) && i.min_offer !== null && i.asking_price !== null && i.min_offer > i.asking_price],
  stale: ['in stock for too long', (i) => isStale(i)],
  soldcost: ['sold without a cost, so the profit is too high', (i) => i.missing_cost],
};
const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;

const matchesStatus = (i, status) => status === 'all' || (status === 'active' ? ['acquired', 'ready', 'listed'].includes(i.status) : i.status === status);
/* 'FL-000017 · 5CG0123ABC': enough to pick the right laptop from the shelf */
const tagAndSerial = (i) => [i.asset_tag, i.serial].filter(Boolean).join(' · ');

/* What tells these entries apart: returns a function that lists, for one of them, the condition and specs that are not the same on all. */
function differences(items) {
  const value = (i, label) => (i.spec_text.find((s) => s.label === label) || {}).value;
  const differs = (get) => new Set(items.map(get)).size > 1;
  const labels = [...new Set(items.flatMap((i) => i.spec_text.map((s) => s.label)))].filter((l) => differs((i) => value(i, l)));
  const condition = differs((i) => i.condition);
  return (i) => [condition ? i.condition : null, ...labels.map((l) => (value(i, l) === undefined ? null : `${l} ${value(i, l)}`))].filter(Boolean);
}
/* "$1,000.00 – $1,200.00", or one amount when they are all the same */
function moneyRange(values) {
  const known = values.filter((v) => v !== null && v !== undefined);
  if (!known.length) return money(null);
  const lo = Math.min(...known), hi = Math.max(...known);
  return lo === hi ? money(lo) : `${money(lo)} – ${money(hi)}`;
}

/* "Download photos (12)": all photos of these items in one zip. The download attribute keeps the page, and unsaved changes on it, as they are. */
function photosLink(items, cls) {
  const count = items.reduce((n, i) => n + i.photos.length, 0);
  return count ? h('a', { class: 'btn ' + (cls || ''), download: '', href: '/api/photos.zip?ids=' + items.filter((i) => i.photos.length).map((i) => i.id).join(',') },
    icon('download'), `Download photos (${count})`) : '';        // '' and not null: append() would write the word "null"
}

async function viewInventory(main) {
  const items = await api('GET', '/api/items');
  const selected = new Set();
  const results = h('div', { class: 'card tablewrap' });
  const bulk = h('div', { class: 'bar card', hidden: true });

  /* category + search text (not the status tab), shared by the list and the tab counts */
  function matchesText(i, q) {
    if (F.category && String(i.category_id) !== F.category) return false;
    if (F.check && !CHECKS[F.check][1](i)) return false;
    if (!q) return true;
    const hay = [i.asset_tag, i.title, i.model, i.summary, i.serial, i.location, i.notes, i.listing_notes, i.category, i.condition, ...i.spec_text.map((s) => s.value)].join(' ').toLowerCase();
    return q.split(/\s+/).every((w) => hay.includes(w));
  }

  function visible() {
    const q = F.q.trim().toLowerCase();
    const tagHits = q ? items.filter((i) => isTagSearch(i, q)) : [];
    if (tagHits.length) return tagHits;                // an asset tag (FL-42, fl-000042) jumps straight to that item, whatever the filters say
    return items.filter((i) => matchesStatus(i, F.status) && matchesText(i, q)).sort(SORTS[F.sort][1]);
  }

  /* "Only items without photos (x)": the filter from the dashboard, with a click to remove it */
  const checkBar = h('div', { class: 'chips mb', hidden: !F.check });
  if (F.check) checkBar.append(h('button', { type: 'button', class: 'chip active', onclick: () => { F.check = ''; checkBar.hidden = true; renderRows(); } }, `Only items ${CHECKS[F.check][0]} `, icon('x')));

  /* quick tabs: each one is just the status filter preset, with a count of the items in that status */
  const TABS = [['active', 'In stock'], ['acquired', 'Acquired'], ['ready', 'Ready'], ['listed', 'Listed'], ['sold', 'Sold'], ['shipped', 'Shipped'], ['removed', 'Removed'], ['all', 'All']];
  const tabBar = h('div', { class: 'tabs scroll', role: 'tablist', 'aria-label': 'Inventory view' });
  function renderTabs() {
    const q = F.q.trim().toLowerCase();
    tabBar.replaceChildren(...TABS.map(([key, label]) => h('button', { type: 'button', role: 'tab', class: F.status === key ? 'active' : '', 'aria-selected': String(F.status === key),
      onclick: () => { F.status = key; renderRows(); } },
      label, h('span', { class: 'count' }, String(items.filter((i) => matchesStatus(i, key) && matchesText(i, q)).length)))));
  }

  function renderBulk() {
    bulk.hidden = selected.size === 0; bulk.innerHTML = '';
    if (!selected.size) return;
    bulk.append(h('b', {}, `${selected.size} selected`),
      h('button', { class: 'primary', onclick: () => openBulkModal(items.filter((i) => selected.has(i.id))) }, icon('sliders'), 'Change…'),
      h('button', { onclick: () => { location.hash = '#/labels/' + [...selected].join(','); } }, icon('printer'), 'Print labels'),
      photosLink(items.filter((i) => selected.has(i.id))),
      h('button', { onclick: () => { selected.clear(); renderRows(); } }, 'Clear'));
  }

  function priceCell(i) {
    if (fullySold(i)) return h('span', { class: 'good' }, money(i.sold_total));
    return h('span', {}, money(i.asking_price), i.units_sold > 0 ? h('div', { class: 'sub' }, `${i.units_sold} sold`) : null);
  }
  const thumb = (cover) => cover ? h('img', { class: 'thumb', loading: 'lazy', alt: '', src: '/photos/' + cover.thumb }) : h('div', { class: 'thumb ph' }, icon('camera'));
  const badge = (status) => h('span', { class: 'badge st-' + status }, status);
  const daysCell = (i) => h('td', { class: 'days right ' + (isStale(i) ? 'stale' : 'muted'), title: isStale(i) ? `In stock ${i.days_in_stock} days` : null }, i.days_in_stock ?? '');
  const selectCell = (label, list) => h('td', { class: 'sel', onclick: (e) => e.stopPropagation() }, h('input', { type: 'checkbox', 'aria-label': 'Select ' + label, checked: list.every((i) => selected.has(i.id)),
    onchange: (e) => { list.forEach((i) => e.target.checked ? selected.add(i.id) : selected.delete(i.id)); renderRows(); } }));

  /* one item on its own line */
  const itemRow = (i) => h('tr', { class: 'row', ...clickable(() => { location.hash = `#/item/${i.id}`; }) },
    selectCell(i.title, [i]),
    h('td', { class: 'ph' }, thumb(i.cover)),
    h('td', { class: 'main' }, h('div', { class: 'title' }, i.title),
      h('div', { class: 'sub' }, h('span', { class: 'tag' }, i.asset_tag), [i.condition, extraSummary(i)].filter(Boolean).map((x) => ' · ' + x), i.location ? [' · ', icon('pin'), ' ' + i.location] : null)),
    h('td', { class: 'cat' }, i.category),
    h('td', { class: 'st' }, badge(i.status)),
    h('td', { class: 'qty right' }, ['active', 'all'].includes(F.status) ? i.remaining : i.quantity),
    h('td', { class: 'cost right' }, money(i.total_cost)),
    h('td', { class: 'ask right' }, priceCell(i)),
    daysCell(i));

  /* several laptops of the same model: one line that opens to show each of them */
  function groupRows(key, list, open) {
    const first = list[0], what = differences(list);
    const same = (first.summary || '').split(' · ').filter((x) => x && !first.model.toLowerCase().includes(x.toLowerCase()) && list.every((i) => (i.summary || '').split(' · ').includes(x)));
    const statuses = [...new Set(list.map((i) => i.status))];
    const toggle = () => { open ? OPEN.delete(key) : OPEN.add(key); renderRows(); };
    const head = h('tr', { class: 'row group', 'aria-expanded': String(open), ...clickable(toggle) },
      selectCell('all ' + first.model, list),
      h('td', { class: 'ph' }, thumb((list.find((i) => i.cover) || {}).cover)),
      h('td', { class: 'main' }, h('div', { class: 'title' }, icon(open ? 'chevron-down' : 'chevron-right'), ' ' + first.model),
        h('div', { class: 'sub' }, [`${list.length} entries`, [...new Set(list.map((i) => i.condition).filter(Boolean))].join(', '), ...same].filter(Boolean).join(' · '))),
      h('td', { class: 'cat' }, first.category),
      h('td', { class: 'st' }, statuses.map((s) => h('span', { class: 'badge st-' + s }, statuses.length > 1 ? `${list.filter((i) => i.status === s).length} ${s}` : s))),
      h('td', { class: 'qty right' }, list.length),
      h('td', { class: 'cost right' }, moneyRange(list.map((i) => i.total_cost))),
      h('td', { class: 'ask right' }, moneyRange(list.map((i) => fullySold(i) ? i.sold_total : i.asking_price))),
      daysCell(list.reduce((a, b) => (b.days_in_stock || 0) > (a.days_in_stock || 0) ? b : a)));
    const childRow = (i) => h('tr', { class: 'child', ...clickable(() => { location.hash = `#/item/${i.id}`; }) },
      selectCell(tagAndSerial(i), [i]),
      h('td', { class: 'gap' }),
      h('td', { class: 'main' }, h('div', { class: 'tag' }, tagAndSerial(i)), h('div', { class: 'sub' }, [...what(i), i.location].filter(Boolean).join(' · '))),
      h('td', { class: 'cat' }),
      h('td', { class: 'st' }, badge(i.status)),
      h('td', { class: 'qty right' }),
      h('td', { class: 'cost right' }, money(i.total_cost)),
      h('td', { class: 'ask right' }, priceCell(i)),
      daysCell(i));
    return open ? [head, ...list.map(childRow)] : [head];
  }

  function renderRows() {
    const list = visible();
    renderTabs();
    results.innerHTML = ''; renderBulk();
    if (!list.length) {
      results.append(h('p', { class: 'muted zero' }, '0'));      // nothing here: just a 0
      return;
    }
    const groups = new Map();                                    // same model = one group, at the place of its first item; everything else stands alone
    list.forEach((i) => {
      const key = i.model ? `${i.category_id} ${i.model.toLowerCase()}` : `item ${i.id}`;
      groups.set(key, [...(groups.get(key) || []), i]);
    });
    const allBox = h('input', { type: 'checkbox', 'aria-label': 'Select all', checked: list.every((i) => selected.has(i.id)),
      onchange: (e) => { list.forEach((i) => e.target.checked ? selected.add(i.id) : selected.delete(i.id)); renderRows(); } });
    const head = h('thead', {}, h('tr', {}, h('th', { class: 'th-sel' }, allBox), h('th', {}), h('th', {}, 'Item'), h('th', {}, 'Category'),
      h('th', {}, 'Status'), h('th', { class: 'right' }, 'Qty'), h('th', { class: 'right' }, 'Cost'), h('th', { class: 'right' }, 'Price'), h('th', { class: 'right' }, 'Days')));
    const searching = F.q.trim() !== '' || F.check !== '';       // a search opens the groups: you are looking for one of them
    results.append(h('table', {}, head, h('tbody', {}, [...groups].flatMap(([key, g]) => (g.length > 1 ? groupRows(key, g, searching || OPEN.has(key)) : itemRow(g[0]))))));
  }

  const header = pageHeader('Inventory', {}, h('a', { class: 'btn primary', href: '#/item/new' }, icon('plus'), 'Add item'));
  const controls = h('div', { class: 'bar' },
    h('input', { type: 'search', 'aria-label': 'Search', placeholder: 'Search asset tag, title, specs, serial, notes…', value: F.q, class: 'search', oninput: (e) => { F.q = e.target.value; renderRows(); } }),
    h('select', { 'aria-label': 'Category filter', class: 'filter', value: F.category, onchange: (e) => { F.category = e.target.value; renderRows(); } },
      h('option', { value: '' }, 'All categories'), S.meta.categories.map((c) => h('option', { value: c.id }, c.name))),
    h('select', { 'aria-label': 'Sort', class: 'filter', value: F.sort, onchange: (e) => { F.sort = e.target.value; renderRows(); } },
      Object.entries(SORTS).map(([k, v]) => h('option', { value: k }, v[0]))));
  main.append(header, tabBar, controls, checkBar, bulk, results);
  renderRows();
}

/* The same change to every selected item. Only what you fill in is changed. */
function openBulkModal(items) {
  const v = {};                                                  // field -> new value, only for the ones that are filled in
  const set = (key) => (e) => { if (e.target.value === '') delete v[key]; else v[key] = e.target.value; };
  const amount = (label, key) => field(label, h('input', { type: 'number', step: 'any', min: '0', placeholder: 'No change', oninput: set(key) }));
  const condList = conditionList();
  const content = h('div', {}, h('p', { class: 'muted' }, 'Fields you leave empty stay as they are.'),
    h('div', { class: 'grid' },
      field('Status', h('select', { onchange: set('status') }, h('option', { value: '' }, 'No change'), S.meta.manual_statuses.map((s) => h('option', { value: s }, cap(s))))),
      condList ? field('Condition', h('select', { onchange: set('condition_id') }, h('option', { value: '' }, 'No change'), sortedOptions(condList, false).map((o) => h('option', { value: o.id }, o.value)))) : null,
      amount('Asking price (each)', 'asking_price'), amount('Lowest offer (each)', 'min_offer'), amount('Cost paid (each)', 'cost'), amount('Other costs (each)', 'other_cost'),
      field('Location / shelf', h('input', { type: 'text', maxlength: '300', placeholder: 'No change', oninput: set('location') }))));
  modal(`Change ${items.length} item${items.length === 1 ? '' : 's'}`, content, [{ label: 'Apply', primary: true, run: async () => {
    if (!Object.keys(v).length) { toast('Fill in what you want to change first', true); return false; }
    const r = await guard(() => api('POST', '/api/items/bulk', { ids: items.map((i) => i.id), ...v }));
    if (!r) return false;
    toast(r.kept_status ? `Changed ${r.changed} (${r.kept_status} sold: status stays as it is)` : `Changed ${r.changed}`); route();
  } }]);
}

/* =====================================================================
   ITEM FORM (add + edit)
   ===================================================================== */
/* One spec field's input (dropdown, number, yes/no or text) editing `specs[f.key]`. */
function specControl(f, specs) {
  const set = (v) => { if (v === '' || v === null || v === undefined) delete specs[f.key]; else specs[f.key] = v; };
  const cur = specs[f.key];
  if (f.type === 'dropdown') return field(f.label, combo(f.list_id, cur, set));
  if (f.type === 'number') return field(f.label, h('input', { type: 'number', step: 'any', value: cur ?? '', oninput: (e) => set(e.target.value === '' ? null : Number(e.target.value)) }));
  if (f.type === 'yesno') return field(f.label, h('select', { value: cur === undefined ? '' : cur ? 'y' : 'n', onchange: (e) => set(e.target.value === '' ? null : e.target.value === 'y') },
    h('option', { value: '' }, '—'), h('option', { value: 'y' }, 'Yes'), h('option', { value: 'n' }, 'No')));
  return field(f.label, h('input', { type: 'text', maxlength: '300', value: cur ?? '', oninput: (e) => set(e.target.value) }));
}

async function viewItem(main, id) {
  const item = id ? await api('GET', `/api/items/${id}`) : null;
  const lastCat = Number((() => { try { return localStorage.getItem('lastCategory'); } catch (e) { return null; } })());
  const form = item ? {
    title: item.title, category_id: item.category_id, status: item.status, condition_id: item.condition_id,
    cost: item.cost ?? '', other_cost: item.other_cost ?? '', asking_price: item.asking_price ?? '', min_offer: item.min_offer ?? '', quantity: item.quantity,
    serial: item.serial, location: item.location || '', date_acquired: item.date_acquired || '', notes: item.notes || '', listing_notes: item.listing_notes || '',
    specs: { ...item.specs },
  } : {
    title: '', category_id: S.meta.categories.some((c) => c.id === lastCat) ? lastCat : S.meta.categories[0].id, status: S.meta.settings.default_status,
    condition_id: null, cost: '', other_cost: '', asking_price: '', min_offer: '', quantity: 1, serial: '', location: '',
    date_acquired: today(), notes: '', listing_notes: '', specs: {},
  };
  const soldOut = !!item && fullySold(item);                // status then follows the sales, not this form
  const pending = [];                                       // photos chosen before the item exists
  const cat = () => S.meta.categories.find((c) => c.id === Number(form.category_id));

  /* --- common fields --- */
  const bind = (key, type, extra) => h('input', { type: type || 'text', value: form[key], ...extra, oninput: (e) => { form[key] = e.target.value; } });
  const titleInput = bind('title', 'text', { placeholder: 'e.g. HP EliteBook 665 G11, Ryzen 7, 32GB, 512GB', maxlength: '200' });

  const catSelect = h('select', { value: form.category_id, onchange: (e) => {
    form.category_id = Number(e.target.value); try { localStorage.setItem('lastCategory', form.category_id); } catch (err) { /* ignore */ }
    renderSpecs(); syncKind();
  } }, S.meta.categories.map((c) => h('option', { value: c.id }, c.name)));

  const statusSelect = soldOut
    ? h('select', { disabled: true, title: 'Delete the sale(s) below to change this' }, h('option', {}, cap(item.status)))
    : h('select', { value: form.status, onchange: (e) => { form.status = e.target.value; } },
      S.meta.manual_statuses.map((s) => h('option', { value: s }, cap(s))));

  /* --- laptops/computers (category "one entry per piece"): no quantity. When adding, several serials make several entries. --- */
  const isTracked = () => !!(cat() && cat().track_units);
  const serialIn = item && isTracked() ? bind('serial', 'text', { maxlength: '300' })
    : item ? h('textarea', { class: 'short', maxlength: '300', oninput: (e) => { form.serial = e.target.value; } }, form.serial)      // several pieces: one serial number per line
    : h('textarea', { class: 'short', placeholder: 'Type or scan. Several of the same? One serial number per line.', oninput: (e) => { form.serial = e.target.value; countSerials(); } }, form.serial);
  const serialHint = h('span', { class: 'sub', 'aria-live': 'polite' });
  const serialField = field('Serial number', h('div', {}, serialIn, serialHint), item && isTracked() ? '' : 'wide');
  function countSerials() {                                            // new laptops: one entry per line
    const n = serialLines(form.serial).length;
    serialHint.textContent = !item && isTracked() && n > 1 ? `${n} entries will be added, each with its own asset tag.` : '';
  }
  const qtyInput = bind('quantity', 'number', { min: Math.max(1, item ? item.units_sold : 1), step: 1, required: true });
  const qtyField = field(item && item.units_sold ? `Quantity (${item.units_sold} sold)` : 'Quantity', qtyInput);
  const each = (text) => h('span', {}, text, h('span', { class: 'each' }, ' (each)'));      // "(each)" is only there for items with a quantity
  function syncKind() {                                                // after the category changes
    details.classList.toggle('single', isTracked());
    qtyField.hidden = isTracked() && Number(form.quantity) === 1;      // a quantity above 1 stays visible: it has to become 1 first
    countSerials();
  }
  const condList = conditionList();
  const details = h('div', { class: 'card' }, h('h2', {}, 'Details'),
    h('div', { class: 'grid' },
      h('label', { class: 'f wide' }, 'Title', h('div', { class: 'inline' }, titleInput,
        h('button', { type: 'button', title: 'Build the title from the specs below', onclick: () => { titleInput.value = autoTitle(); titleInput.dispatchEvent(new Event('input', { bubbles: true })); } }, icon('sparkles'), 'Auto'))),
      field('Category', catSelect),
      field('Status', statusSelect),
      condList ? field('Condition', combo(condList.id, form.condition_id, (v) => { form.condition_id = v; })) : null,
      qtyField, serialField,
      field(each('Cost paid'), bind('cost', 'number', { step: 'any', min: 0 })),
      field(each('Other costs'), bind('other_cost', 'number', { step: 'any', min: 0, placeholder: 'Parts, repairs, shipping to you' })),
      field(each('Asking price'), bind('asking_price', 'number', { step: 'any', min: 0 })),
      field(each('Lowest offer'), bind('min_offer', 'number', { step: 'any', min: 0 })),
      field('Location / shelf', bind('location')),
      field('Date acquired', bind('date_acquired', 'date', { required: !!form.date_acquired })),        // a date can be changed, not emptied
      h('label', { class: 'f wide' }, 'Listing notes (copied with the listing text)', h('textarea', { maxlength: '5000', oninput: (e) => { form.listing_notes = e.target.value; } }, form.listing_notes)),
      h('label', { class: 'f wide' }, 'Internal notes (only for you, never copied)', h('textarea', { maxlength: '5000', oninput: (e) => { form.notes = e.target.value; } }, form.notes))));

  syncKind();

  /* --- category specific fields, rebuilt when the category changes --- */
  const specsBox = h('div', { class: 'card' });
  const typed = { ...form.specs };                          // also the values of categories you switched away from: picked the wrong one? Going back brings them back
  let shownKeys = [];
  function renderSpecs() {
    const c = cat();
    shownKeys.forEach((k) => { if (form.specs[k] === undefined) delete typed[k]; else typed[k] = form.specs[k]; });
    shownKeys = c.fields.map((f) => f.key);
    form.specs = {};                                        // only what makes sense for this category
    shownKeys.forEach((k) => { if (typed[k] !== undefined) form.specs[k] = typed[k]; });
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
    if (!item) { pending.push(...files); S.dirty = true; renderPhotos(); return; }     // not uploaded yet: ask before leaving the page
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
          h('button', { type: 'button', title: 'Make cover photo', 'aria-label': 'Make cover photo', onclick: async () => { if (!(await guard(() => api('POST', `/api/photos/${p.id}/cover`)))) return; item.photos.forEach((x) => { x.is_cover = x.id === p.id ? 1 : 0; }); renderPhotos(); } }, icon('star', p.is_cover ? 'filled' : '')),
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
    photosBox.append(h('h2', {}, 'Photos'), grid.children.length ? grid : '', drop, item ? photosLink([item], 'mt') : '', fileInput, cameraInput);
  }
  renderPhotos();

  /* --- save a new item (one that exists saves itself, see below) --- */
  let saving = false;                                       // stops a double click saving the item twice
  async function saveNew(another) {
    if (saving) return;
    if (!form.title.trim()) { toast('Give the item a title first', true); titleInput.focus(); return; }
    if (stopInvalid(left)) return;
    const several = isTracked() ? serialLines(form.serial) : [];      // the first one is this item, the others are copied from it
    const twice = several.find((x, n) => several.findIndex((y) => y.toLowerCase() === x.toLowerCase()) !== n);
    if (twice) { toast(`Serial number ${twice} is in the list twice`, true); return; }
    saving = true;
    await guard(async () => {
      const body = { ...form, condition_id: form.condition_id || null, serial: isTracked() ? several[0] || '' : form.serial.trim() };
      const created = await api('POST', '/api/items', body);
      S.dirty = false;
      const problems = [];
      if (pending.length) { try { await uploadPhotos(created.id, pending); } catch (e) { problems.push('photos failed: ' + e.message); } }
      if (several.length > 1) { try { await api('POST', `/api/items/${created.id}/copies`, { serials: several.slice(1), other_cost: form.other_cost }); } catch (e) { problems.push('the others were not added: ' + e.message); } }
      await loadMeta().catch(() => {});                // the item exists by now: an error here would leave the form up, and saving again adds it twice
      if (problems.length) toast('Item added, but ' + problems.join('; '), true); else toast(several.length > 1 ? `${several.length} entries added` : 'Item added');   // one message: a second toast would replace the first
      if (another) route(); else location.hash = `#/item/${created.id}`;
    });
    saving = false;
  }

  /* --- header + layout --- */
  const badge = item ? h('span', { class: 'badge st-' + item.status }, item.status) : null;
  const header = pageHeader(item ? item.title : 'Add item',
    { back: '#/inventory', badge: item ? h('span', { class: 'row-actions' }, badge,
      h('button', { type: 'button', class: 'small', title: 'Copy the asset tag', 'aria-label': 'Copy asset tag ' + item.asset_tag,
        onclick: async () => { if (await copyText(item.asset_tag)) toast('Copied ' + item.asset_tag); } }, icon('copy'), h('span', { class: 'tag' }, item.asset_tag)),
      h('a', { class: 'btn small', href: '#/labels/' + item.id, title: 'Print a QR label' }, icon('printer'), 'Label')) : null });
  const left = h('div', {}, details, specsBox);
  left.addEventListener('input', () => { S.dirty = true; });
  left.addEventListener('change', () => { S.dirty = true; });
  const right = h('div', {}, photosBox);
  if (!item) {
    main.append(header, h('div', { class: 'cols' }, left, right), h('div', { class: 'sticky' },
      h('button', { class: 'primary', onclick: () => saveNew(false) }, 'Save item'),
      h('button', { onclick: () => saveNew(true) }, 'Save & add another')));
    return;
  }

  /* --- the cards on the right: drawn again when auto save changed what they show, but never while you are using them --- */
  const listings = listingsCard(item);
  const liveCard = (build, shows) => {
    const box = h('div', {}, build()); let was = JSON.stringify(shows());
    box.update = () => {
      const is = JSON.stringify(shows());
      if (is !== was && !box.contains(document.activeElement)) { box.replaceChildren(build()); was = is; }
    };
    return box;
  };
  const sales = liveCard(() => salesCard(item), () => [item.sales, item.quantity, item.remaining, item.missing_cost]);
  const same = liveCard(() => (isTracked() ? sameModelCard(item) : ''), () => [isTracked(), item.model, item.condition, item.spec_text, item.same_model]);
  right.append(listings, sales, same);

  /* --- auto save: a moment after you stop typing, and right away when you leave a field, the page or the app --- */
  const copyOf = (x) => JSON.parse(JSON.stringify(x));
  const asText = (v) => String(v ?? '');                    // 12 and "12" are the same value
  const differing = (from, to) => Object.fromEntries(Object.entries(from).map(([k, v]) => [k, k === 'specs' ? specChanges(v, to[k]) : v])
    .filter(([k, v]) => (k === 'specs' ? Object.keys(v).length : asText(v) !== asText(to[k]))));
  const specChanges = (from, to) => Object.fromEntries(Object.keys({ ...to, ...from }).filter((k) => asText(from[k]) !== asText(to[k])).map((k) => [k, from[k] ?? null]));   // null = cleared
  const opened = copyOf(form);                              // for "Undo changes"
  let saved = copyOf(form);                                 // what the server has. Only what differs is sent, so an old tab can't put back other fields
  let timer, queue = Promise.resolve(true);
  const saveText = h('span', { 'aria-live': 'polite' }), retry = h('button', { type: 'button', class: 'small', hidden: true, onclick: () => flush() }, 'Try again');
  const undo = h('button', { type: 'button', class: 'small', hidden: true, onclick: undoAll }, icon('undo'), 'Undo changes');
  let problem = false;
  const say = (text, bad, again) => { problem = !!bad; saveText.className = bad ? 'bad' : 'muted'; saveText.replaceChildren(text === 'Saved' ? icon('check') : '', text); retry.hidden = !again; };
  say('Changes save by themselves');

  const later = (ms) => { clearTimeout(timer); timer = setTimeout(() => { if (left.isConnected) flush(); }, ms); };
  let typingQty = false;                                    // half of a number can mean "sold out", so it waits until you leave the field
  /* One save at a time, in order; true = everything is saved. all = also a quantity you are still typing (you are leaving the page). */
  const flush = (all) => { clearTimeout(timer); queue = queue.then(() => { if (all) typingQty = false; return saveChanges(); }); return queue; };
  function unsaved() {
    const body = differing(form, saved);
    if (soldOut || fullySold(item)) delete body.status;     // sold/shipped follow the sales
    return body;
  }
  main.flush = flush;                                       // the router calls this before it leaves the page

  async function saveChanges() {
    const body = unsaved(), waiting = typingQty && 'quantity' in body;
    if (waiting) delete body.quantity;
    const wrong = invalidIn(left, typingQty ? qtyInput : null);      // "12-" in a price, a quantity below what is sold...
    if (wrong) { say('Not saved. ' + wrong.text, true); return false; }
    if (!Object.keys(body).length) {
      if (waiting) return false;
      S.dirty = false; if (problem) say('Saved');
      if (fullySold(item) !== soldOut && left.isConnected) route();             // the quantity was changed to exactly what is sold (or no longer is): another page
      return true;
    }
    if (!form.title.trim()) { say('Not saved: the item needs a title', true); return false; }
    const sent = copyOf(body);
    say('Saving…');
    try {
      const fresh = await api('PATCH', `/api/items/${item.id}`, body, { keepalive: true });   // keepalive: also arrives when the page is being closed
      const specs = { ...saved.specs, ...sent.specs };
      Object.assign(saved, sent, { specs: Object.fromEntries(Object.entries(specs).filter(([, v]) => v !== null)) });
      await showSaved(fresh, sent);
    } catch (e) {
      const offline = e instanceof TypeError;               // fetch: no answer at all
      say('Not saved: ' + (offline ? 'Flipr can\'t be reached' : e.message), true, true);
      if (offline) later(5000);
      return false;
    }
    undo.hidden = !Object.keys(differing(saved, opened)).length; say('Saved');
    return saveChanges();                                   // you may have typed on in the meantime
  }

  /* The page stays as it is (you may be typing); only what depends on the saved values is updated. */
  async function showSaved(fresh, sent) {
    if ('specs' in sent || 'category_id' in sent || 'condition_id' in sent) {       // other laptops may be "the same model" now, and the lists show recent values first
      fresh = await api('GET', `/api/items/${item.id}`).catch(() => fresh); await loadMeta().catch(() => {});
    }
    Object.assign(item, fresh);
    header.querySelector('h1').textContent = item.title;
    if (left.isConnected) document.title = item.title + ' · Flipr';
    badge.className = 'badge st-' + item.status; badge.textContent = item.status;
    if (fullySold(item) !== soldOut) return;                // the page is loaded again as soon as everything is saved
    if (!soldOut && form.status === saved.status) { form.status = saved.status = item.status; statusSelect.value = item.status; }
    listings.update(); sales.update(); same.update();
  }

  async function undoAll() {
    if (!(await confirmModal('Put the details and specs back as they were when you opened this page?', { title: 'Undo changes?', confirmLabel: 'Undo' }))) return;
    clearTimeout(timer); await queue;
    const body = differing(opened, saved); if (soldOut) delete body.status;
    if (Object.keys(body).length && !(await guard(() => api('PATCH', `/api/items/${item.id}`, body)))) return;
    S.dirty = false; toast('Changes undone'); await loadMeta(); route();
  }

  // the quantity waits until you leave the field: half of a number can mean "sold out"
  left.addEventListener('input', (e) => { if (e.target === qtyInput) typingQty = true; else later(800); });
  left.addEventListener('change', (e) => { if (e.target === qtyInput) typingQty = false; flush(); });

  main.append(header, h('div', { class: 'cols' }, left, right), h('div', { class: 'sticky' },
    h('button', { onclick: () => guard(async () => {
      if (!(await needSaved())) return;
      const t = await api('GET', `/api/items/${item.id}/listing-text`); const full = t.title + '\n\n' + t.body;
      if (await copyText(full)) toast('Listing text copied');
      else { const ta = h('textarea', {}, full); modal('Listing text', ta); ta.select(); }
    }) }, icon('copy'), 'Copy listing text'),
    h('button', { onclick: () => { if (item.remaining > 0) openSaleModal(item, null); else toast('Already sold', true); } }, icon('dollar'), 'Record sale'),
    h('div', { class: 'save-state' }, saveText, retry, undo),
    h('button', { class: 'danger', onclick: async () => { if (!(await confirmDelete(`Delete "${item.title}", its photos and its sales?`, 'Delete item?'))) return;
      clearTimeout(timer); await queue;
      if (!(await guard(() => api('DELETE', `/api/items/${item.id}`)))) return;
      S.dirty = false; toast('Deleted'); location.hash = '#/inventory'; } }, icon('trash'), 'Delete')));
}

/* ---------- laptops of the same model: the others in stock or sold, and a quick way to add more ---------- */
function sameModelCard(item) {
  const others = item.same_model, what = differences([item, ...others]);
  return h('div', { class: 'card' }, h('h2', {}, others.length ? `More ${item.model || 'of these'} (${others.length})` : 'More of the same?'),
    others.length ? others.map((o) => h('div', { class: 'mini link', role: 'link', ...clickable(() => { location.hash = `#/item/${o.id}`; }) },
      h('div', { class: 'grow' }, h('div', { class: 'tag' }, tagAndSerial(o)), h('div', { class: 'sub' }, what(o).join(' · '))),
      h('span', { class: 'badge st-' + o.status }, o.status), h('span', {}, money(o.asking_price))))
      : h('p', { class: 'muted' }, 'Every piece is its own entry with its own asset tag. This copies the details, so you only type the serial numbers.'),
    h('button', { class: 'mt', onclick: async () => { if (await needSaved()) openCopiesModal(item); } }, icon('copy'), 'Add more like this'));
}

const serialLines = (text) => text.split('\n').map((x) => x.trim()).filter(Boolean);
function openCopiesModal(item) {
  const v = { cost: item.cost ?? '', date_acquired: today(), photos: item.photos.length > 0 };
  const box = h('textarea', { placeholder: 'One serial number per line. A scanner works too.' });
  const content = h('div', {}, h('p', { class: 'muted' }, 'Each serial number becomes a new entry with its own asset tag. Specs, condition, prices and notes are copied from this one (not its other costs); change what is different afterwards.'),
    field('Serial numbers (leave empty to add one without)', box),
    h('div', { class: 'grid mt' },
      field('Cost paid (each)', h('input', { type: 'number', step: 'any', min: '0', value: v.cost, oninput: (e) => { v.cost = e.target.value; } })),
      field('Date acquired', h('input', { type: 'date', value: v.date_acquired, oninput: (e) => { v.date_acquired = e.target.value; } })),
      item.photos.length ? h('label', { class: 'f check wide' }, h('input', { type: 'checkbox', checked: true, onchange: (e) => { v.photos = e.target.checked; } }), 'Copy the photos too') : null));
  modal('Add more like this', content, [{ label: 'Add', primary: true, run: async () => {
    const serials = serialLines(box.value);
    const r = await guard(() => api('POST', `/api/items/${item.id}/copies`, { ...v, serials: serials.length ? serials : [''] }));
    if (!r) return false;
    toast(r.ids.length === 1 ? '1 entry added' : `${r.ids.length} entries added`); reload();
  } }]);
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
  let ownPrice = false;
  function render() {
    box.innerHTML = '';
    box.append(h('h2', {}, 'Listings'));
    if (!item.listings.length) box.append(emptyState('Not listed anywhere yet.'));
    item.listings.forEach((l) => box.append(h('div', { class: 'mini wrap' },
      h('b', {}, l.platform), h('span', { class: 'grow' }, safeUrl(l.url) ? h('a', { href: l.url, target: '_blank', rel: 'noopener noreferrer' }, 'Open listing ', icon('external')) : h('span', { class: 'muted' }, 'no link')),
      l.active ? null : h('span', { class: 'badge' }, 'ended'), h('span', {}, money(l.price)),
      h('span', { class: 'row-actions' },
        h('button', { class: 'small', onclick: async () => { if (await needSaved()) openListingModal(l); } }, 'Edit'),
        fullySold(item) ? null : h('button', { class: 'small', onclick: async () => { if (await needSaved()) change('PATCH', l, { active: !l.active }, l.active ? 'Listing ended' : 'Listed again'); } }, l.active ? 'End' : 'List again'),
        h('button', { class: 'small danger icon', title: 'Delete listing', 'aria-label': 'Delete listing', onclick: async () => {
          if (await needSaved() && await confirmDelete(`Delete the ${l.platform} listing?`, 'Delete listing?')) change('DELETE', l, undefined, 'Listing deleted'); } }, icon('trash'))))));
    const plat = h('select', { 'aria-label': 'Platform' }, platforms.map((p) => h('option', { value: p.id }, p.name)));
    if (S.meta.settings.default_platform_id && platforms.some((p) => p.id === S.meta.settings.default_platform_id)) plat.value = S.meta.settings.default_platform_id;
    const price = h('input', { type: 'number', step: 'any', min: '0', placeholder: 'Price', 'aria-label': 'Listing price', value: item.asking_price ?? '', oninput: () => { ownPrice = true; } });
    box.update = () => { if (!ownPrice) price.value = item.asking_price ?? ''; };      // after an auto save: follow the asking price until you type your own
    const url = h('input', { type: 'url', placeholder: 'Listing link (optional)', 'aria-label': 'Listing link' });
    box.append(h('div', { class: 'grid mt' }, plat, price, h('div', { class: 'wide' }, url),
      h('button', { class: 'wide', onclick: async () => {
        if (stopInvalid(box) || !(await needSaved())) return;
        const ok = await guard(() => api('POST', `/api/items/${item.id}/listings`, { platform_id: Number(plat.value), price: price.value, url: url.value }));
        if (ok) { toast('Listing added'); reload(); }
      } }, icon('plus'), 'Add listing')));
  }
  /* The item's status can change with it (the last listing ended: Listed -> Ready), so load the page again. */
  async function change(method, l, body, message) {
    if (await guard(() => api(method, `/api/listings/${l.id}`, body))) { toast(message); reload(); }
  }
  render();
  return box;
}

function openListingModal(l) {
  const price = h('input', { type: 'number', step: 'any', min: '0', value: l.price ?? '' });
  const url = h('input', { type: 'url', value: l.url || '', placeholder: 'Optional' });
  modal(`${l.platform} listing`, h('div', { class: 'grid' }, field('Price', price), field('Link', url, 'wide')), [{ label: 'Save', primary: true, run: async () => {
    if (!(await guard(() => api('PATCH', `/api/listings/${l.id}`, { price: price.value, url: url.value })))) return false;
    toast('Listing saved'); reload();
  } }]);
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
      h('div', { class: 'sub' }, `${fmtDate(s.sold_at)}${s.shipped ? ' · shipped' : ''} · fees ${money(s.fee_amount)}`)),
    h('span', { class: s.profit >= 0 ? 'good' : 'bad' }, `${money(s.profit)} profit`),
    s.shipped ? null : h('button', { class: 'small', onclick: async () => {
      if (await needSaved() && await guard(() => api('PATCH', `/api/sales/${s.id}`, { shipped: true }))) { toast('Marked as shipped'); reload(); } } }, 'Mark shipped'),
    h('button', { class: 'small', onclick: () => openSaleModal(item, s) }, 'Edit'),
    h('button', { class: 'small danger icon', title: 'Delete sale', 'aria-label': 'Delete sale', onclick: async () => {
      if (!(await needSaved()) || !(await confirmDelete(item.quantity === 1 ? 'Delete this sale? It goes back into stock.' : 'Delete this sale? The pieces go back into stock.', 'Delete sale?'))) return;
      if (await guard(() => api('DELETE', `/api/sales/${s.id}`))) { toast('Sale removed'); reload(); } } }, icon('trash')))));
  box.append(h('button', { class: 'primary mt', disabled: item.remaining <= 0, onclick: () => openSaleModal(item, null) }, icon('plus'), 'Record a sale'));
  return box;
}

/* The sale form (new or edit) with a live fee / profit preview. */
async function openSaleModal(item, sale) {
  if (!(await needSaved())) return;
  const platforms = S.meta.platforms.filter((p) => !p.archived || (sale && p.id === sale.platform_id));   // an old sale keeps its platform
  const maxQty = item.remaining + (sale ? sale.quantity : 0);
  const startPlat = sale ? platforms.find((p) => p.id === sale.platform_id)
    : (platforms.find((p) => item.listings.some((l) => l.platform === p.name && l.active)) || platforms.find((p) => p.id === S.meta.settings.default_platform_id) || platforms[0]);
  const qty0 = sale ? sale.quantity : Math.max(maxQty, 1);               // new sale defaults to "everything that is left"
  const v = {
    platform_id: startPlat ? startPlat.id : '', quantity: qty0,
    sold_price: sale ? sale.sold_price : (item.asking_price == null ? '' : round2(item.asking_price * qty0)),
    shipping_charged: sale ? sale.shipping_charged : 0, shipping_cost: sale ? sale.shipping_cost : 0,
    fee_pct: sale ? sale.fee_pct : (startPlat ? startPlat.fee_pct : 0), fee_fixed: sale ? sale.fee_fixed : (startPlat ? startPlat.fee_fixed : 0),
    fee_amount: sale ? sale.fee_amount : 0, sold_at: sale ? sale.sold_at : today(), shipped: sale ? sale.shipped : false,
  };
  let manualFee = !!sale;          // an existing sale keeps its saved fee until you change a number that drives the fee
  let priceTouched = !!sale;
  const out = { fee: h('b', {}), net: h('b', {}), profit: h('b', {}), profitLabel: h('span', {}) };

  function recalc() {
    if (!manualFee) {
      v.fee_amount = feeFor(v.sold_price, v.shipping_charged, v.fee_pct, v.fee_fixed);
      feeIn.value = v.fee_amount;
    }
    // an emptied fee total is calculated by the server, so show that amount and not "no fee"
    const fee = v.fee_amount === '' ? feeFor(v.sold_price, v.shipping_charged, v.fee_pct, v.fee_fixed) : v.fee_amount;
    const net = num(v.sold_price) + num(v.shipping_charged) - num(fee) - num(v.shipping_cost);
    const cost = num(item.total_cost) * num(v.quantity);
    const profit = net - cost;
    out.fee.textContent = money(fee); out.net.textContent = money(net);
    out.profit.textContent = money(profit); out.profit.className = profit >= 0 ? 'good' : 'bad';
    out.profitLabel.textContent = item.cost == null ? 'Profit (no cost entered!)' : `Profit (after ${money(cost)} cost)`;
  }
  const driver = (key) => (e) => { v[key] = e.target.value; manualFee = false; if (key === 'sold_price') priceTouched = true; recalc(); };
  const numIn = (key, label, oninput) => h('label', { class: 'f' }, label, h('input', { type: 'number', step: 'any', min: '0', value: v[key], oninput }));
  const feeIn = h('input', { type: 'number', step: 'any', min: '0', value: v.fee_amount, oninput: (e) => { v.fee_amount = e.target.value; manualFee = true; recalc(); } });
  const pctIn = h('input', { type: 'number', step: 'any', min: '0', max: '100', value: v.fee_pct, oninput: driver('fee_pct') });
  const fixIn = h('input', { type: 'number', step: 'any', min: '0', value: v.fee_fixed, oninput: driver('fee_fixed') });
  const priceIn = h('input', { type: 'number', step: 'any', min: '0', value: v.sold_price, oninput: driver('sold_price') });
  const qtyIn = h('input', { type: 'number', min: '1', max: String(maxQty), step: '1', value: v.quantity, oninput: (e) => {
    v.quantity = e.target.value;
    if (!priceTouched && item.asking_price != null) { v.sold_price = round2(item.asking_price * num(v.quantity)); priceIn.value = v.sold_price; manualFee = false; }
    recalc();
  } });
  const platSel = h('select', { value: v.platform_id, onchange: (e) => {
    v.platform_id = Number(e.target.value); const p = platforms.find((x) => x.id === v.platform_id);
    if (p) { v.fee_pct = p.fee_pct; v.fee_fixed = p.fee_fixed; pctIn.value = p.fee_pct; fixIn.value = p.fee_fixed; manualFee = false; recalc(); }
  } }, platforms.map((p) => h('option', { value: p.id }, p.name)));

  const content = h('div', {},
    h('div', { class: 'muted mb' }, item.quantity === 1 ? `${item.title} — ${tagAndSerial(item)}` : `${item.title} — ${maxQty} available to sell`),
    h('div', { class: 'grid' },
      h('label', { class: 'f' }, 'Platform', platSel),
      item.quantity === 1 ? null : h('label', { class: 'f' }, `How many sold (max ${maxQty})`, qtyIn),
      h('label', { class: 'f' }, item.quantity === 1 ? 'Sold price' : 'Sold price (total for these)', priceIn),
      numIn('shipping_charged', 'Shipping paid by buyer', driver('shipping_charged')),
      numIn('shipping_cost', 'Your shipping cost (label)', (e) => { v.shipping_cost = e.target.value; recalc(); }),   // no part of the fee: a typed fee stays
      h('label', { class: 'f' }, 'Fee %', pctIn), h('label', { class: 'f' }, 'Fixed fee', fixIn),
      h('label', { class: 'f' }, 'Fee total (auto, editable)', feeIn),
      h('label', { class: 'f' }, 'Date sold', h('input', { type: 'date', required: true, value: v.sold_at, oninput: (e) => { v.sold_at = e.target.value; } })),
      h('label', { class: 'f check wide' }, h('input', { type: 'checkbox', checked: v.shipped, onchange: (e) => { v.shipped = e.target.checked; } }), 'Already shipped')),
    h('div', { class: 'net' }, 'Fees', out.fee, 'You receive (after fees & shipping)', out.net,
      out.profitLabel, out.profit),
    item.cost == null ? notice('This item has no cost, so the profit shown ignores what you paid.') : null);

  modal(sale ? 'Edit sale' : 'Record a sale', content, [{ label: 'Save sale', primary: true, run: async () => {
    const body = { platform_id: v.platform_id || null, quantity: Number(v.quantity), sold_price: v.sold_price, shipping_charged: v.shipping_charged,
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
  const [d, items] = await Promise.all([api('GET', '/api/dashboard'), api('GET', '/api/items')]);
  const kpi = (l, v, sub, cls) => h('div', { class: 'kpi' }, h('div', { class: 'l' }, l), h('div', { class: 'v ' + (cls || '') }, v), sub ? h('div', { class: 'sub' }, sub) : null);
  const mini = (i, right) => h('div', { class: 'mini link', role: 'link', ...clickable(() => { location.hash = `#/item/${i.id}`; }) },
    i.cover ? h('img', { class: 'thumb sm', alt: '', src: '/photos/' + i.cover.thumb }) : h('div', { class: 'thumb sm ph' }, icon('camera')),
    h('div', { class: 'grow' }, h('div', { class: 'title' }, i.title), h('div', { class: 'sub' }, i.category)), right);
  const potential = d.stock.asking - d.stock.cost;
  /* one line per problem; a click shows those items in Inventory. Nothing to fix = no card. */
  const todo = Object.entries(CHECKS).map(([key, [words, test]]) => [key, words, items.filter(test).length]).filter(([, , n]) => n);
  const attention = todo.length ? [h('div', { class: 'card' }, h('h2', {}, 'Needs attention'),
    todo.map(([key, words, n]) => h('div', { class: 'mini link', role: 'link', ...clickable(() => {
      Object.assign(F, { check: key, status: key === 'soldcost' ? 'all' : 'active', q: '', category: '' }); location.hash = '#/inventory'; }) },
      h('span', { class: 'grow' }, `${plural(n, 'item')} ${words}`), icon('chevron-right'))))] : [];

  main.append(pageHeader('Dashboard', {}, h('a', { class: 'btn primary', href: '#/item/new' }, icon('plus'), 'Add item')),
    ...attention,
    h('h2', { class: 'section-title' }, 'In stock'),
    h('div', { class: 'kpis' },
      kpi('Items in stock', d.stock.count, `${d.stock.units} units`),
      kpi('Money tied up (cost)', money(d.stock.cost)),
      kpi('Total potential', money(d.stock.asking), 'everything in stock, at your asking prices'),
      kpi('Listed now', money(d.listed.value), d.listed.count ? `${plural(d.listed.count, 'item')}, at the listing price` : 'nothing is listed'),
      kpi('Potential gross margin', money(potential), 'asking − cost, before fees', potential >= 0 ? 'good' : 'bad')),
    h('div', { class: 'chips mb' }, Object.entries(d.stock.by_status).map(([s, c]) =>
      h('button', { class: 'chip', onclick: () => { F.status = s; F.check = ''; location.hash = '#/inventory'; } }, `${cap(s)}: ${c}`))),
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
