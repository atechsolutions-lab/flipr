/* Flipr UI - plain JavaScript, no build step.
   Views: inventory, item form, dashboard (settings lives in settings.js). */
'use strict';

const S = { meta: null, dirty: false, hash: null, restoring: false };   // app-wide state
const $main = () => document.getElementById('main');
const money = (n) => (n === null || n === undefined || n === '') ? '—'
  : new Intl.NumberFormat('en-CA', { style: 'currency', currency: 'CAD' }).format(n);
const today = () => new Date().toISOString().slice(0, 10);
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

function modal(title, content, actions) {
  const close = () => bg.remove();
  const bg = h('div', { class: 'modal-bg', onmousedown: (e) => { if (e.target === bg) close(); } },
    h('div', { class: 'modal', role: 'dialog', 'aria-modal': 'true', 'aria-label': title }, h('h2', {}, title), content,
      h('div', { class: 'row-actions', style: 'margin-top:1rem;justify-content:flex-end' },
        h('button', { onclick: close }, 'Close'),
        (actions || []).map((a) => h('button', { class: a.primary ? 'primary' : '', onclick: async () => { if (await a.run() !== false) close(); } }, a.label)))));
  document.body.append(bg);
  return close;
}
document.addEventListener('keydown', (e) => {
  if (e.key !== 'Escape') return;
  const top = document.querySelector('#lightbox') || [...document.querySelectorAll('.modal-bg')].pop();
  if (top) top.remove();
});

function copyText(text) {
  // navigator.clipboard only works on https/localhost, so fall back for plain-http LAN use.
  if (navigator.clipboard && window.isSecureContext) return navigator.clipboard.writeText(text).then(() => true, () => false);
  const ta = h('textarea', { style: 'position:fixed;opacity:0' }); ta.value = text; document.body.append(ta); ta.select();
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
function sortedOptions(list, includeArchived) {
  const opts = list.options.filter((o) => includeArchived || !o.archived);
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
    onmousedown: (e) => { e.preventDefault(); pick(null); } }, '×');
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
      const recent = all.filter((o) => o.last_used).sort((a, b) => b.last_used.localeCompare(a.last_used)).slice(0, 5);
      if (recent.length) { rows.push({ grp: 'Recent' }); recent.forEach((o) => rows.push({ o })); rows.push({ grp: 'All' }); }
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
const F = { q: '', status: 'active', category: '', sort: 'newest' };   // inventory filters survive navigation
let routeSeq = 0;

async function route() {
  const seq = ++routeSeq;
  const hash = location.hash || '#/inventory';
  const [, page, arg] = hash.split('/');
  document.querySelectorAll('#nav a').forEach((a) => a.classList.toggle('active',
    a.dataset.route === (page === 'item' && arg === 'new' ? 'new' : page === 'item' ? 'inventory' : page)));
  const view = h('div', {});                       // build off-screen, then swap in if we are still the latest navigation
  try {
    if (!S.meta) await loadMeta();
    if (page === 'dashboard') await viewDashboard(view);
    else if (page === 'settings') await viewSettings(view);
    else if (page === 'item') await viewItem(view, arg === 'new' ? null : Number(arg));
    else await viewInventory(view);
  } catch (e) { view.append(h('div', { class: 'card bad' }, 'Error: ' + e.message)); }
  if (seq !== routeSeq) return;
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
  if (S.dirty && location.hash !== S.hash && !confirm('You have unsaved changes. Leave without saving?')) {
    S.restoring = true; location.hash = S.hash; return;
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

  function visible() {
    const q = F.q.trim().toLowerCase();
    return items.filter((i) => {
      if (F.status === 'active' ? !['acquired', 'ready', 'listed'].includes(i.status) : (F.status !== 'all' && i.status !== F.status)) return false;
      if (F.category && String(i.category_id) !== F.category) return false;
      if (!q) return true;
      const hay = [i.title, i.summary, i.serial, i.location, i.notes, i.category, i.condition, ...i.spec_text.map((s) => s.value)].join(' ').toLowerCase();
      return q.split(/\s+/).every((w) => hay.includes(w));
    }).sort(SORTS[F.sort][1]);
  }

  function renderBulk() {
    bulk.hidden = selected.size === 0; bulk.innerHTML = '';
    if (!selected.size) return;
    const sel = h('select', { style: 'width:auto', 'aria-label': 'New status' }, S.meta.manual_statuses.map((s) => h('option', { value: s }, cap(s))));
    bulk.append(h('b', {}, `${selected.size} selected`), 'Set status:', sel,
      h('button', { class: 'primary', onclick: () => guard(async () => {
        // fully sold items are skipped: their status follows their sales
        const ids = [...selected].filter((id) => !fullySold(items.find((i) => i.id === id)));
        for (const id of ids) await api('PATCH', `/api/items/${id}`, { status: sel.value });
        toast(ids.length < selected.size ? `Updated ${ids.length} (sold items are skipped)` : 'Updated'); route();
      }) }, 'Apply'),
      h('button', { onclick: () => { selected.clear(); renderRows(); } }, 'Clear'));
  }

  function priceCell(i) {
    if (fullySold(i)) return h('span', { class: 'good' }, money(i.sold_total));
    return h('span', {}, money(i.asking_price), i.units_sold > 0 ? h('div', { class: 'sub' }, `${i.units_sold} sold`) : null);
  }

  function renderRows() {
    const list = visible();
    results.innerHTML = ''; renderBulk();
    if (!list.length) {
      results.append(h('div', { class: 'empty' }, items.length ? 'No items match these filters.' : 'No items yet. Add your first one!',
        h('div', { style: 'margin-top:.8rem' }, h('a', { class: 'btn primary', href: '#/item/new' }, '+ Add item'))));
      return;
    }
    const allBox = h('input', { type: 'checkbox', 'aria-label': 'Select all', checked: list.every((i) => selected.has(i.id)),
      onchange: (e) => { list.forEach((i) => e.target.checked ? selected.add(i.id) : selected.delete(i.id)); renderRows(); } });
    const head = h('thead', {}, h('tr', {}, h('th', { style: 'width:2rem' }, allBox), h('th', {}), h('th', {}, 'Item'), h('th', {}, 'Category'),
      h('th', {}, 'Status'), h('th', { class: 'right' }, 'Qty'), h('th', { class: 'right' }, 'Cost'), h('th', { class: 'right' }, 'Price'), h('th', { class: 'right' }, 'Days')));
    const body = h('tbody', {}, list.map((i) => h('tr', { class: 'row', onclick: () => { location.hash = `#/item/${i.id}`; } },
      h('td', { class: 'sel', onclick: (e) => e.stopPropagation() }, h('input', { type: 'checkbox', 'aria-label': 'Select ' + i.title, checked: selected.has(i.id),
        onchange: (e) => { e.target.checked ? selected.add(i.id) : selected.delete(i.id); renderBulk(); } })),
      h('td', { class: 'ph' }, i.cover ? h('img', { class: 'thumb', loading: 'lazy', alt: '', src: '/photos/' + i.cover.thumb }) : h('div', { class: 'thumb ph' }, '📷')),
      h('td', { class: 'main' }, h('div', { class: 'title' }, i.title),
        h('div', { class: 'sub' }, [i.condition, extraSummary(i), i.location && '📍 ' + i.location].filter(Boolean).join(' · '))),
      h('td', { class: 'cat' }, i.category),
      h('td', { class: 'st' }, h('span', { class: 'badge st-' + i.status }, i.status)),
      h('td', { class: 'qty right' }, i.units_sold > 0 && i.remaining > 0 ? `${i.remaining} / ${i.quantity}` : i.quantity),
      h('td', { class: 'cost right' }, money(i.cost)),
      h('td', { class: 'ask right' }, priceCell(i)),
      h('td', { class: 'days right muted' }, i.days_in_stock ?? ''))));
    results.append(h('table', {}, head, body));
  }

  const filters = h('div', { class: 'bar' },
    h('h1', { class: 'grow' }, 'Inventory'),
    h('a', { class: 'btn primary', href: '#/item/new' }, '+ Add item'));
  const controls = h('div', { class: 'bar' },
    h('input', { type: 'search', 'aria-label': 'Search', placeholder: 'Search title, specs, serial, notes…', value: F.q, style: 'flex:2;min-width:180px', oninput: (e) => { F.q = e.target.value; renderRows(); } }),
    h('select', { 'aria-label': 'Status filter', style: 'flex:1;min-width:120px', value: F.status, onchange: (e) => { F.status = e.target.value; renderRows(); } },
      h('option', { value: 'active' }, 'In stock'), h('option', { value: 'all' }, 'All'), S.meta.statuses.map((s) => h('option', { value: s }, cap(s)))),
    h('select', { 'aria-label': 'Category filter', style: 'flex:1;min-width:120px', value: F.category, onchange: (e) => { F.category = e.target.value; renderRows(); } },
      h('option', { value: '' }, 'All categories'), S.meta.categories.map((c) => h('option', { value: c.id }, c.name))),
    h('select', { 'aria-label': 'Sort', style: 'flex:1;min-width:120px', value: F.sort, onchange: (e) => { F.sort = e.target.value; renderRows(); } },
      Object.entries(SORTS).map(([k, v]) => h('option', { value: k }, v[0]))));
  main.append(filters, controls, bulk, results);
  renderRows();
}

/* =====================================================================
   ITEM FORM (add + edit)
   ===================================================================== */
async function viewItem(main, id) {
  const item = id ? await api('GET', `/api/items/${id}`) : null;
  const lastCat = Number((() => { try { return localStorage.getItem('lastCategory'); } catch (e) { return null; } })());
  const form = item ? {
    title: item.title, category_id: item.category_id, status: item.status, condition_id: item.condition_id,
    cost: item.cost ?? '', asking_price: item.asking_price ?? '', min_offer: item.min_offer ?? '', quantity: item.quantity,
    serial: item.serial || '', location: item.location || '', date_acquired: item.date_acquired || '', notes: item.notes || '',
    specs: { ...item.specs },
  } : {
    title: '', category_id: S.meta.categories.some((c) => c.id === lastCat) ? lastCat : S.meta.categories[0].id, status: 'acquired',
    condition_id: null, cost: '', asking_price: '', min_offer: '', quantity: 1, serial: '', location: '',
    date_acquired: today(), notes: '', specs: {},
  };
  const soldOut = !!item && fullySold(item);                // status then follows the sales, not this form
  const pending = [];                                       // photos chosen before the item exists
  const cat = () => S.meta.categories.find((c) => c.id === Number(form.category_id));

  /* --- common fields --- */
  const bind = (key, type, extra) => h('input', { type: type || 'text', value: form[key], ...extra, oninput: (e) => { form[key] = e.target.value; } });
  const field = (label, control, cls) => h('label', { class: 'f ' + (cls || '') }, label, control);
  const titleInput = bind('title', 'text', { placeholder: 'e.g. HP EliteBook 665 G11, Ryzen 7, 32GB, 512GB', maxlength: '200' });

  const catSelect = h('select', { value: form.category_id, onchange: (e) => {
    form.category_id = Number(e.target.value); try { localStorage.setItem('lastCategory', form.category_id); } catch (err) { /* ignore */ }
    renderSpecs();
  } }, S.meta.categories.map((c) => h('option', { value: c.id }, c.name)));

  const statusSelect = soldOut
    ? h('select', { disabled: true, title: 'Delete the sale(s) below to change this' }, h('option', {}, cap(item.status)))
    : h('select', { value: form.status, onchange: (e) => { form.status = e.target.value; } },
      S.meta.manual_statuses.map((s) => h('option', { value: s }, cap(s))));

  const condList = conditionList();
  const details = h('div', { class: 'card' }, h('h2', {}, 'Details'),
    h('div', { class: 'grid' },
      h('label', { class: 'f wide' }, 'Title', h('div', { style: 'display:flex;gap:.4rem' }, titleInput,
        h('button', { type: 'button', title: 'Build the title from the specs below', onclick: () => { form.title = autoTitle(); titleInput.value = form.title; S.dirty = true; } }, '✨ Auto'))),
      field('Category', catSelect),
      field('Status', statusSelect),
      condList ? field('Condition', combo(condList.id, form.condition_id, (v) => { form.condition_id = v; })) : null,
      field(item && item.units_sold ? `Quantity (${item.units_sold} sold)` : 'Quantity', bind('quantity', 'number', { min: Math.max(1, item ? item.units_sold : 1), step: 1 })),
      field('Cost paid (each, CAD)', bind('cost', 'number', { step: 'any', min: 0 })),
      field('Asking price (each)', bind('asking_price', 'number', { step: 'any', min: 0 })),
      field('Lowest offer (each)', bind('min_offer', 'number', { step: 'any', min: 0 })),
      field('Serial number', bind('serial')),
      field('Location / shelf', bind('location')),
      field('Date acquired', bind('date_acquired', 'date')),
      h('label', { class: 'f wide' }, 'Notes', h('textarea', { maxlength: '5000', oninput: (e) => { form.notes = e.target.value; } }, form.notes))));

  /* --- category specific fields, rebuilt when the category changes --- */
  const specsBox = h('div', { class: 'card' });
  function renderSpecs() {
    const c = cat();
    // keep only values that still make sense for this category
    const keep = {}; c.fields.forEach((f) => { if (form.specs[f.key] !== undefined) keep[f.key] = form.specs[f.key]; });
    form.specs = keep;
    specsBox.innerHTML = '';
    specsBox.append(h('h2', {}, `${c.name} specs`),
      c.fields.length ? h('div', { class: 'grid' }, c.fields.map((f) => specControl(f))) : h('div', { class: 'muted' }, 'No extra fields yet — add some under Settings → Categories.'));
  }
  function specControl(f) {
    const set = (v) => { if (v === '' || v === null || v === undefined) delete form.specs[f.key]; else form.specs[f.key] = v; };
    const cur = form.specs[f.key];
    if (f.type === 'dropdown') return field(f.label, combo(f.list_id, cur, set));
    if (f.type === 'number') return field(f.label, h('input', { type: 'number', step: 'any', value: cur ?? '', oninput: (e) => set(e.target.value === '' ? null : Number(e.target.value)) }));
    if (f.type === 'yesno') return field(f.label, h('select', { value: cur === undefined ? '' : cur ? 'y' : 'n', onchange: (e) => set(e.target.value === '' ? null : e.target.value === 'y') },
      h('option', { value: '' }, '—'), h('option', { value: 'y' }, 'Yes'), h('option', { value: 'n' }, 'No')));
    return field(f.label, h('input', { type: 'text', maxlength: '300', value: cur ?? '', oninput: (e) => set(e.target.value) }));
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
  async function addFiles(files) {
    files = files.filter((f) => f.type.startsWith('image/') || /\.(heic|heif)$/i.test(f.name));
    if (!files.length) return;
    if (!item) { pending.push(...files); renderPhotos(); return; }
    await guard(async () => { await uploadPhotos(item.id, files); const fresh = await api('GET', `/api/items/${item.id}`); item.photos = fresh.photos; renderPhotos(); toast('Photos added'); });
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
          h('button', { type: 'button', title: 'Make cover photo', 'aria-label': 'Make cover photo', onclick: async () => { await guard(() => api('POST', `/api/photos/${p.id}/cover`)); item.photos.forEach((x) => { x.is_cover = x.id === p.id ? 1 : 0; }); renderPhotos(); } }, p.is_cover ? '★' : '☆'),
          h('button', { type: 'button', title: 'Delete photo', 'aria-label': 'Delete photo', onclick: async () => { if (!confirm('Delete this photo?')) return;
            await guard(() => api('DELETE', `/api/photos/${p.id}`)); const fresh = await api('GET', `/api/items/${item.id}`); item.photos = fresh.photos; renderPhotos(); } }, '✕')))));
    } else {
      pending.forEach((f, n) => grid.append(h('div', { class: 'ph-item' + (n === 0 ? ' cover' : '') }, h('img', { src: URL.createObjectURL(f), alt: 'Selected photo ' + (n + 1) }),
        h('div', { class: 'tools' }, h('button', { type: 'button', 'aria-label': 'Remove photo', onclick: () => { pending.splice(n, 1); renderPhotos(); } }, '✕')))));
    }
    const drop = h('div', { class: 'drop', ondragover: (e) => { e.preventDefault(); drop.classList.add('over'); }, ondragleave: () => drop.classList.remove('over'),
      ondrop: (e) => { e.preventDefault(); drop.classList.remove('over'); addFiles([...e.dataTransfer.files]); } },
      h('button', { type: 'button', onclick: () => fileInput.click() }, '📷 Add photos'), h('div', { class: 'sub', style: 'margin-top:.4rem' }, 'or drag & drop here · first photo is the cover (★ to change; drag to reorder on desktop)'));
    photosBox.append(h('h2', {}, 'Photos'), grid.children.length ? grid : '', drop, fileInput);
  }
  renderPhotos();

  /* --- save --- */
  async function save(another) {
    if (!form.title.trim()) { toast('Give the item a title first', true); titleInput.focus(); return; }
    await guard(async () => {
      const body = { ...form, condition_id: form.condition_id || null };
      if (soldOut) delete body.status;                      // sold/shipped follow the sales
      if (item) { await api('PATCH', `/api/items/${item.id}`, body); S.dirty = false; await loadMeta(); toast('Saved'); route(); return; }
      const created = await api('POST', '/api/items', body);
      S.dirty = false;
      if (pending.length) { try { await uploadPhotos(created.id, pending); } catch (e) { toast('Item saved, but photos failed: ' + e.message, true); } }
      await loadMeta(); toast('Item added');
      if (another) route(); else location.hash = `#/item/${created.id}`;
    });
  }

  /* --- header + layout --- */
  const header = h('div', { class: 'bar' }, h('a', { href: '#/inventory', class: 'btn', 'aria-label': 'Back to inventory' }, '←'),
    h('h1', { class: 'grow' }, item ? item.title : 'Add item'),
    item ? h('span', { class: 'badge st-' + item.status }, item.status) : null);
  const actions = h('div', { class: 'sticky' },
    h('button', { class: 'primary', onclick: () => save(false) }, item ? 'Save changes' : 'Save item'),
    item ? null : h('button', { onclick: () => save(true) }, 'Save & add another'),
    item ? h('button', { onclick: () => guard(async () => {
      const t = await api('GET', `/api/items/${item.id}/listing-text`); const full = t.title + '\n\n' + t.body;
      if (await copyText(full)) toast('Listing text copied');
      else { const ta = h('textarea', {}, full); modal('Listing text', ta); ta.select(); }
    }) }, '📋 Copy listing text') : null,
    item ? h('button', { onclick: () => { if (item.remaining > 0) openSaleModal(item, null); else toast('Every unit is already sold', true); } }, '💰 Record sale') : null,
    item ? h('span', { class: 'grow' }) : null,
    item ? h('button', { class: 'danger', onclick: async () => { if (!confirm(`Delete "${item.title}", its photos and its sales?`)) return;
      await guard(() => api('DELETE', `/api/items/${item.id}`)); S.dirty = false; toast('Deleted'); location.hash = '#/inventory'; } }, 'Delete') : null);

  const left = h('div', {}, details, specsBox);
  // any edit in the details/specs column means "unsaved changes"
  left.addEventListener('input', () => { S.dirty = true; });
  left.addEventListener('change', () => { S.dirty = true; });
  const right = h('div', {}, photosBox);
  if (item) { right.append(listingsCard(item), salesCard(item)); }
  main.append(header, h('div', { class: 'cols' }, left, right), actions);
}

async function uploadPhotos(itemId, files) {
  const fd = new FormData();
  files.forEach((f) => fd.append('files', f));
  const res = await fetch(`/api/items/${itemId}/photos`, { method: 'POST', body: fd });
  if (!res.ok) throw new Error(await errorText(res));
}

/* ---------- listings (where the item is for sale) ---------- */
function listingsCard(item) {
  const box = h('div', { class: 'card' });
  const platforms = S.meta.platforms;
  function render() {
    box.innerHTML = '';
    box.append(h('h2', {}, 'Listings'));
    if (!item.listings.length) box.append(h('div', { class: 'muted', style: 'margin-bottom:.6rem' }, 'Not listed anywhere yet.'));
    item.listings.forEach((l) => box.append(h('div', { class: 'mini', style: 'cursor:default' },
      h('b', {}, l.platform), h('span', { class: 'grow' }, safeUrl(l.url) ? h('a', { href: l.url, target: '_blank', rel: 'noopener noreferrer' }, 'open listing ↗') : h('span', { class: 'muted' }, 'no link')),
      h('span', {}, money(l.price)), l.active ? '' : h('span', { class: 'muted' }, 'ended'),
      h('button', { class: 'small danger', 'aria-label': 'Delete listing', onclick: async () => { await guard(() => api('DELETE', `/api/listings/${l.id}`)); refresh(); } }, '✕'))));
    const plat = h('select', { 'aria-label': 'Platform' }, platforms.map((p) => h('option', { value: p.id }, p.name)));
    const price = h('input', { type: 'number', step: 'any', min: '0', placeholder: 'Price', 'aria-label': 'Listing price', value: item.asking_price ?? '' });
    const url = h('input', { type: 'url', placeholder: 'Listing link (optional)', 'aria-label': 'Listing link' });
    box.append(h('div', { class: 'grid', style: 'margin-top:.7rem' }, plat, price, h('div', { class: 'wide' }, url),
      h('button', { class: 'wide', onclick: async () => {
        if (!needSaved()) return;
        const ok = await guard(() => api('POST', `/api/items/${item.id}/listings`, { platform_id: Number(plat.value), price: price.value, url: url.value }));
        if (ok) { toast('Listing added'); reload(); }
      } }, '+ Add listing')));
  }
  async function refresh() { item.listings = (await api('GET', `/api/items/${item.id}`)).listings; render(); }
  render();
  return box;
}

/* ---------- sales: an item can have several (e.g. 10 RAM sticks sold in 3 orders) ---------- */
function salesCard(item) {
  const box = h('div', { class: 'card', id: 'sale-card' });
  box.append(h('h2', {}, '💰 Sales'),
    h('div', { class: 'muted', style: 'margin-bottom:.6rem' }, item.quantity > 1
      ? `${item.units_sold} of ${item.quantity} units sold · ${item.remaining} left` : (item.units_sold ? 'Sold' : 'Not sold yet')));
  if (item.missing_cost) box.append(h('div', { class: 'notice' }, '⚠ No cost entered for this item, so profit is overstated. Fill in “Cost paid” above.'));
  item.sales.forEach((s) => box.append(h('div', { class: 'mini', style: 'cursor:default;flex-wrap:wrap' },
    h('div', { class: 'grow' }, h('div', { class: 'title' }, `${s.quantity} × ${s.platform || 'Unknown'} · ${money(s.sold_price)}`),
      h('div', { class: 'sub' }, `${s.sold_at}${s.shipped ? ' · shipped' : ''} · fees ${money(s.fee_amount)}`)),
    h('span', { class: s.profit >= 0 ? 'good' : 'bad' }, `${money(s.profit)} profit`),
    h('button', { class: 'small', onclick: () => openSaleModal(item, s) }, 'Edit'),
    h('button', { class: 'small danger', 'aria-label': 'Delete sale', onclick: async () => { if (!needSaved() || !confirm('Delete this sale? The units go back into stock.')) return;
      await guard(() => api('DELETE', `/api/sales/${s.id}`)); toast('Sale removed'); reload(); } }, '✕'))));
  box.append(h('button', { class: 'primary', style: 'margin-top:.7rem', disabled: item.remaining <= 0, onclick: () => openSaleModal(item, null) }, '＋ Record a sale'));
  return box;
}

/* The sale form (new or edit) with a live fee / profit preview. */
function openSaleModal(item, sale) {
  if (!needSaved()) return;
  const platforms = S.meta.platforms;
  const maxQty = item.remaining + (sale ? sale.quantity : 0);
  const startPlat = sale ? platforms.find((p) => p.id === sale.platform_id)
    : (platforms.find((p) => item.listings.some((l) => l.platform === p.name && l.active)) || platforms[0]);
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
  const qtyIn = h('input', { type: 'number', min: '1', max: String(maxQty), step: '1', value: v.quantity, oninput: (e) => {
    v.quantity = e.target.value; manualFee = false;
    if (!priceTouched && item.asking_price != null) { v.sold_price = round2(item.asking_price * num(v.quantity)); priceIn.value = v.sold_price; }
    recalc();
  } });
  const platSel = h('select', { value: v.platform_id, onchange: (e) => {
    v.platform_id = Number(e.target.value); const p = platforms.find((x) => x.id === v.platform_id);
    if (p) { v.fee_pct = p.fee_pct; v.fee_fixed = p.fee_fixed; pctIn.value = p.fee_pct; fixIn.value = p.fee_fixed; manualFee = false; recalc(); }
  } }, platforms.map((p) => h('option', { value: p.id }, p.name)));

  const content = h('div', {},
    h('div', { class: 'muted', style: 'margin-bottom:.6rem' }, `${item.title} — ${maxQty} unit${maxQty === 1 ? '' : 's'} available to sell`),
    h('div', { class: 'grid' },
      h('label', { class: 'f' }, 'Platform', platSel),
      h('label', { class: 'f' }, `Units sold (max ${maxQty})`, qtyIn),
      h('label', { class: 'f' }, 'Sold price (total for these units)', priceIn),
      numIn('shipping_charged', 'Shipping paid by buyer'), numIn('shipping_cost', 'Your shipping cost (label)'),
      h('label', { class: 'f' }, 'Fee %', pctIn), h('label', { class: 'f' }, 'Fixed fee', fixIn),
      h('label', { class: 'f' }, 'Fee total (auto, editable)', feeIn),
      h('label', { class: 'f' }, 'Date sold', h('input', { type: 'date', value: v.sold_at, oninput: (e) => { v.sold_at = e.target.value; } })),
      h('label', { class: 'f check wide' }, h('input', { type: 'checkbox', checked: v.shipped, onchange: (e) => { v.shipped = e.target.checked; } }), 'Already shipped')),
    h('div', { class: 'net' }, 'Fees', out.fee, 'You receive (after fees & shipping)', out.net,
      out.profitLabel, out.profit),
    item.cost == null ? h('div', { class: 'notice' }, '⚠ This item has no cost, so the profit shown ignores what you paid.') : null);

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
  const d = await api('GET', '/api/dashboard');
  const kpi = (l, v, sub, cls) => h('div', { class: 'kpi' }, h('div', { class: 'l' }, l), h('div', { class: 'v ' + (cls || '') }, v), sub ? h('div', { class: 'sub' }, sub) : null);
  const mini = (i, right) => h('div', { class: 'mini', onclick: () => { location.hash = `#/item/${i.id}`; } },
    i.cover ? h('img', { class: 'thumb', alt: '', style: 'width:40px;height:40px', src: '/photos/' + i.cover.thumb }) : h('div', { class: 'thumb ph', style: 'width:40px;height:40px' }, '📷'),
    h('div', { class: 'grow' }, h('div', { class: 'title' }, i.title), h('div', { class: 'sub' }, i.category)), right);
  const potential = d.stock.asking - d.stock.cost;

  main.append(h('div', { class: 'bar' }, h('h1', { class: 'grow' }, 'Dashboard'), h('a', { class: 'btn primary', href: '#/item/new' }, '+ Add item')),
    d.missing_cost ? h('div', { class: 'notice' }, `⚠ ${d.missing_cost} sale${d.missing_cost > 1 ? 's have' : ' has'} no cost entered, so profit is overstated.`) : null,
    h('h2', {}, 'In stock'),
    h('div', { class: 'kpis' },
      kpi('Items in stock', d.stock.count, `${d.stock.units} units`),
      kpi('Money tied up (cost)', money(d.stock.cost)),
      kpi('Value at asking prices', money(d.stock.asking)),
      kpi('Potential gross margin', money(potential), 'asking − cost, before fees', potential >= 0 ? 'good' : 'bad')),
    h('div', { class: 'chips', style: 'margin-bottom:1.2rem' }, Object.entries(d.stock.by_status).map(([s, c]) =>
      h('button', { class: 'chip', onclick: () => { F.status = s; location.hash = '#/inventory'; } }, `${cap(s)}: ${c}`))),
    h('h2', {}, 'This month'),
    h('div', { class: 'kpis' },
      kpi('Sales', d.month.count, `${d.month.units} unit${d.month.units === 1 ? '' : 's'}`), kpi('Revenue', money(d.month.revenue)), kpi('Fees', money(d.month.fees)),
      kpi('Profit', money(d.month.profit), null, d.month.profit >= 0 ? 'good' : 'bad')),
    h('div', { class: 'cols' },
      h('div', {},
        h('div', { class: 'card' }, h('h2', {}, 'Sitting the longest'),
          d.oldest.length ? d.oldest.map((i) => mini(i, h('span', { class: 'muted' }, `${i.remaining} left · ${i.days_in_stock ?? '?'} days · ${money(i.asking_price)}`))) : h('div', { class: 'muted' }, 'Nothing in stock.')),
        h('div', { class: 'card' }, h('h2', {}, 'Recent sales'),
          d.recent_sales.length ? d.recent_sales.map((i) => mini(i, h('span', { class: i.sale.profit >= 0 ? 'good' : 'bad' }, `${i.sale.quantity} × · ${money(i.sale.profit)} profit`))) : h('div', { class: 'muted' }, 'No sales yet.'))),
      h('div', { class: 'card' }, h('h2', {}, 'All-time'),
        h('div', { class: 'kpis' }, kpi('Sales', d.all_time.count, `${d.all_time.units} units`), kpi('Profit', money(d.all_time.profit), null, d.all_time.profit >= 0 ? 'good' : 'bad')),
        h('h2', {}, 'By platform'),
        Object.keys(d.by_platform).length ? h('table', {}, h('thead', {}, h('tr', {}, h('th', {}, 'Platform'), h('th', { class: 'right' }, 'Sales'), h('th', { class: 'right' }, 'Fees'), h('th', { class: 'right' }, 'Profit'))),
          h('tbody', {}, Object.entries(d.by_platform).map(([n, t]) => h('tr', {}, h('td', {}, n), h('td', { class: 'right' }, t.count), h('td', { class: 'right' }, money(t.fees)), h('td', { class: 'right' }, money(t.profit))))))
          : h('div', { class: 'muted' }, 'No sales yet.'))));
}
