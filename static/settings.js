/* Settings: general defaults, catalog (categories, fields, dropdown lists), platform fees, data. */
'use strict';

let settingsTab = 'general';
let catalogSection = 'categories';                // sub-section of the Catalog tab: categories | fields | lists
const pick = { list: null, category: null };     // what is selected in each tab

async function viewSettings(main) {
  await loadMeta();                              // always show fresh data here
  const body = h('div', {});
  const tabs = [['general', 'General'], ['catalog', 'Catalog'], ['platforms', 'Platforms & fees'], ['data', 'Data']];
  const bar = h('div', { class: 'tabs', role: 'tablist' }, tabs.map(([k, label]) => h('button', {
    role: 'tab', 'aria-selected': k === settingsTab ? 'true' : 'false',
    class: k === settingsTab ? 'active' : '', onclick: () => { settingsTab = k; route(); } }, label)));
  main.append(pageHeader('Settings'), bar, body);
  if (settingsTab === 'general') generalTab(body);
  else if (settingsTab === 'catalog') await catalogTab(body);
  else if (settingsTab === 'platforms') platformsTab(body);
  else await dataTab(body);
}

/* ---------------------------------------------------------------- general */
function generalTab(body) {
  const cur = S.meta.settings;
  const flag = h('span', { class: 'saved-flag', 'aria-live': 'polite' });
  // Each control saves as soon as it changes; on a rejected value the old one is put back.
  const save = async (patch, undo) => {
    const r = await guard(() => api('PATCH', '/api/settings', patch));
    if (!r) { undo(); return; }
    await loadMeta();
    flag.textContent = 'Saved';
    setTimeout(() => { flag.textContent = ''; }, 2000);
  };
  const status = h('select', { onchange: (e) => save({ default_status: e.target.value }, () => { e.target.value = S.meta.settings.default_status; }) },
    ['acquired', 'ready', 'listed'].map((s) => h('option', { value: s, selected: s === cur.default_status }, cap(s))));
  const platform = h('select', { onchange: (e) => save({ default_platform_id: e.target.value ? Number(e.target.value) : null }, () => { e.target.value = S.meta.settings.default_platform_id || ''; }) },
    h('option', { value: '' }, 'None (first in the list)'),
    S.meta.platforms.filter((p) => !p.archived).map((p) => h('option', { value: p.id, selected: p.id === cur.default_platform_id }, p.name)));
  const currency = h('select', { onchange: (e) => save({ currency: e.target.value }, () => { e.target.value = S.meta.settings.currency; }) },
    Object.keys(CURRENCY_LOCALES).map((c) => h('option', { value: c, selected: c === cur.currency }, c)));
  const theme = h('select', { onchange: (e) => setTheme(e.target.value) },
    [['system', 'Follow the system'], ['dark', 'Dark'], ['light', 'Light']].map(([v, label]) => h('option', { value: v, selected: v === themeNow() }, label)));
  const stale = h('input', { type: 'number', min: '1', max: '3650', step: '1', value: cur.stale_days,
    onchange: (e) => save({ stale_days: e.target.value }, () => { e.target.value = S.meta.settings.stale_days; }) });
  const address = h('input', { type: 'url', placeholder: 'https://flipr.example.com (leave empty to use the address in your browser)', value: cur.public_url,
    onchange: (e) => save({ public_url: e.target.value }, () => { e.target.value = S.meta.settings.public_url; }) });
  body.append(h('div', { class: 'card' }, h('h2', {}, 'General', flag),
    h('p', { class: 'muted' }, 'Defaults that save the clicks you repeat most. Change them any time.'),
    h('div', { class: 'grid' },
      h('label', { class: 'f' }, 'Status for new items', status),
      h('label', { class: 'f' }, 'Platform for new listings and sales', platform),
      h('label', { class: 'f' }, 'Currency', currency),
      h('label', { class: 'f' }, 'Theme (this browser only)', theme),
      h('label', { class: 'f' }, 'Flag as stale after (days in stock)', stale),
      h('label', { class: 'f wide' }, 'Address printed in QR codes', address),
      h('p', { class: 'muted wide' }, 'Labels link to this address. Use the one your phone can reach (for example your home-network or public address), not localhost.'))));
}

/* ---------------------------------------------------------------- catalog: categories, fields and dropdown lists in one place */
async function catalogTab(body) {
  const sections = [
    ['categories', 'Categories', 'What you sell. Pick which fields each category shows and in what order.'],
    ['fields', 'Fields', 'The shared library of fields (like spreadsheet columns). Define one once, tick the categories that use it.'],
    ['lists', 'Dropdown lists', 'The choices behind dropdown fields (brands, CPUs, RAM sizes ...).'],
  ];
  const [, , help] = sections.find(([k]) => k === catalogSection) || sections[0];
  body.append(
    h('div', { class: 'chips mb', role: 'group', 'aria-label': 'Catalog section' }, sections.map(([k, label]) => h('button', {
      class: 'chip' + (k === catalogSection ? ' active' : ''), 'aria-pressed': k === catalogSection ? 'true' : 'false',
      onclick: () => { catalogSection = k; route(); } }, label))),
    h('p', { class: 'muted' }, help));
  if (catalogSection === 'fields') fieldsTab(body);
  else if (catalogSection === 'lists') await listsTab(body);
  else categoriesTab(body);
}

/* ---------------------------------------------------------------- dropdown lists */
async function listsTab(body) {
  const lists = S.meta.lists;
  if (!lists.some((l) => l.id === pick.list)) pick.list = lists[0] ? lists[0].id : null;
  const usage = await api('GET', '/api/options/usage');
  const cur = lists.find((l) => l.id === pick.list);

  const picker = h('div', { class: 'card listpick' },
    lists.map((l) => h('button', { class: l.id === pick.list ? 'active' : '', onclick: () => { pick.list = l.id; route(); } },
      `${l.name} (${l.options.filter((o) => !o.archived).length})`)),
    h('button', { class: 'primary mt', onclick: () => {
      const name = h('input', { type: 'text', placeholder: 'e.g. Keyboard layout' });
      modal('New list', field('List name', name), [{ label: 'Create', primary: true, run: async () => {
        const l = await guard(() => api('POST', '/api/lists', { name: name.value })); if (!l) return false; pick.list = l.id; route(); } }]);
    } }, icon('plus'), 'New list'));

  const detail = h('div', { class: 'card' });
  if (cur) {
    const all = sortedOptions(cur, true);
    const newOpt = h('input', { type: 'text', class: 'mb', 'aria-label': 'New option', placeholder: 'Add an option and press Enter…', onkeydown: async (e) => {
      if (e.key !== 'Enter' || !e.target.value.trim()) return;
      await guard(() => api('POST', `/api/lists/${cur.id}/options`, { value: e.target.value })); route(); } });
    detail.append(
      h('div', { class: 'bar' },
        h('h2', { class: 'grow' }, cur.name),
        h('label', { class: 'f check', title: 'Manual = you set the order (RAM sizes). Off = A–Z / 1–10.' },
          h('input', { type: 'checkbox', checked: !!cur.manual, onchange: (e) => guard(async () => { await api('PATCH', `/api/lists/${cur.id}`, { manual: e.target.checked }); route(); }) }), 'Manual order'),
        h('button', { onclick: () => {
          const name = h('input', { type: 'text', value: cur.name });
          modal('Rename list', field('List name', name), [{ label: 'Save', primary: true, run: async () => { const r = await guard(() => api('PATCH', `/api/lists/${cur.id}`, { name: name.value })); if (!r) return false; route(); } }]);
        } }, 'Rename'),
        h('button', { class: 'danger', onclick: async () => { if (!(await confirmDelete(`Delete the list "${cur.name}"?`, 'Delete list?'))) return;
          const r = await guard(() => api('DELETE', `/api/lists/${cur.id}`)); if (r) route(); } }, icon('trash'), 'Delete')),
      newOpt,
      all.length ? '' : emptyState('No options yet.'),
      ...all.map((o, n) => {
        const count = usage[o.id] || 0;
        const move = (dir) => guard(async () => {
          const ids = all.map((x) => x.id); const j = n + dir; if (j < 0 || j >= ids.length) return;
          [ids[n], ids[j]] = [ids[j], ids[n]];
          await api('POST', `/api/lists/${cur.id}/options/reorder`, { ids }); route();
        });
        return h('div', { class: 'optrow' + (o.archived ? ' arch' : '') },
          h('input', { type: 'text', value: o.value, onchange: async (e) => {
            const r = await guard(() => api('PATCH', `/api/options/${o.id}`, { value: e.target.value })); if (!r) e.target.value = o.value; else { toast('Renamed'); await loadMeta(); } } }),
          h('span', { class: 'muted nowrap' }, count ? `${count} item${count > 1 ? 's' : ''}` : 'unused'),
          h('div', { class: 'row-actions' },
            cur.manual ? [h('button', { class: 'small icon', title: 'Move up', 'aria-label': 'Move up', onclick: () => move(-1) }, icon('up')), h('button', { class: 'small icon', title: 'Move down', 'aria-label': 'Move down', onclick: () => move(1) }, icon('down'))] : null,
            h('button', { class: 'small', onclick: () => guard(async () => { await api('PATCH', `/api/options/${o.id}`, { archived: !o.archived }); route(); }) }, o.archived ? 'Restore' : 'Archive'),
            h('button', { class: 'small', disabled: all.length < 2, onclick: () => {
              const sel = h('select', {}, all.filter((x) => x.id !== o.id).map((x) => h('option', { value: x.id }, x.value)));
              modal(`Merge “${o.value}” into…`, h('div', {}, h('p', { class: 'muted' }, 'Every item using this option will switch to the one you pick, then this option is removed.'), sel),
                [{ label: 'Merge', primary: true, run: async () => { const r = await guard(() => api('POST', `/api/options/${o.id}/merge`, { into_id: Number(sel.value) })); if (!r) return false; toast('Merged'); route(); } }]);
            } }, 'Merge'),
            h('button', { class: 'small danger icon', 'aria-label': 'Delete option', disabled: count > 0, title: count ? 'In use - archive or merge instead' : 'Delete', onclick: async () => {
              const r = await guard(() => api('DELETE', `/api/options/${o.id}`)); if (r) route(); } }, icon('trash'))));
      }));
  }
  body.append(h('div', { class: 'split' }, picker, detail));
}

/* ---------------------------------------------------------------- shared field library (the "columns") */
const TYPE_LABELS = { dropdown: 'Dropdown (pick from a list)', text: 'Free text', number: 'Number', yesno: 'Yes / No' };
const TYPE_NAMES = { dropdown: 'Dropdown', text: 'Text', number: 'Number', yesno: 'Yes / No' };

function fieldListSelect(selected, onchange, blankLabel) {
  return h('select', { value: selected ?? '', onchange },
    blankLabel ? h('option', { value: '' }, blankLabel) : null, S.meta.lists.map((l) => h('option', { value: l.id }, l.name)));
}

function fieldsTab(body) {
  const cats = S.meta.categories, fields = S.meta.fields;
  const matrix = h('table', { class: 'matrix' },
    h('thead', {}, h('tr', {}, h('th', {}, 'Field'), h('th', {}, 'Type'), cats.map((c) => h('th', { class: 'c' }, c.name)), h('th', {}, ''))),
    h('tbody', {}, fields.length ? fields.map((f) => h('tr', {},
      h('td', {}, h('input', { type: 'text', value: f.label, 'aria-label': 'Field name',
        onchange: async (e) => { const r = await guard(() => api('PATCH', `/api/fields/${f.id}`, { label: e.target.value })); if (!r) e.target.value = f.label; else { toast('Saved'); await loadMeta(); } } }),
        f.type === 'dropdown' ? fieldListSelect(f.list_id, async (e) => { const r = await guard(() => api('PATCH', `/api/fields/${f.id}`, { list_id: Number(e.target.value) })); if (r) { toast('Saved'); await loadMeta(); } else route(); }) : null),
      h('td', {}, h('span', { class: 'badge' }, f.type)),
      cats.map((c) => h('td', { class: 'c' }, h('input', { type: 'checkbox', 'aria-label': `${f.label} in ${c.name}`, checked: f.category_ids.includes(c.id),
        onchange: async (e) => {
          const on = e.target.checked;
          if (!on) {
            const used = (await api('GET', `/api/fields/${f.id}/usage`)).items;
            if (used && !(await confirmModal(`Hide “${f.label}” in ${c.name}? Values saved on this category's items for it will be cleared.`, { title: 'Hide field?', confirmLabel: 'Hide', danger: true }))) { e.target.checked = true; return; }
          }
          const r = await guard(() => api(on ? 'PUT' : 'DELETE', `/api/categories/${c.id}/fields/${f.id}`, on ? {} : undefined));
          if (!r) e.target.checked = !on; else { toast('Saved'); await loadMeta(); f.category_ids = S.meta.fields.find((x) => x.id === f.id).category_ids; }
        } }))),
      h('td', {}, h('div', { class: 'row-actions' },
        h('button', { class: 'small', title: 'Show in every category', onclick: () => guard(async () => { await api('POST', `/api/fields/${f.id}/apply-all`); route(); }) }, 'All'),
        h('button', { class: 'small danger icon', title: 'Delete everywhere', 'aria-label': 'Delete field everywhere', onclick: async () => {
          const used = (await api('GET', `/api/fields/${f.id}/usage`)).items;
          if (!(await confirmDelete(`Delete “${f.label}” from every category?${used ? ` Values saved on ${used} item(s) will be erased.` : ''}`, 'Delete field?'))) return;
          const r = await guard(() => api('DELETE', `/api/fields/${f.id}`)); if (r) route(); } }, icon('trash'))))))
      : h('tr', {}, h('td', { colspan: cats.length + 3, class: 'muted' }, 'No fields yet.'))));

  const label = h('input', { type: 'text', placeholder: 'Field name, e.g. Color' });
  const type = h('select', { onchange: () => { listRow.hidden = type.value !== 'dropdown'; } },
    S.meta.field_types.map((t) => h('option', { value: t }, TYPE_LABELS[t])));
  const list = fieldListSelect(null, null, '(new list named after the field)');
  const listRow = h('label', { class: 'f' }, 'Use list', list);
  const inTitle = h('input', { type: 'checkbox' });
  const boxes = cats.map((c) => ({ c, box: h('input', { type: 'checkbox', checked: true }) }));
  const form = h('div', { class: 'card' }, h('h2', {}, 'Add a field'),
    h('p', { class: 'muted' }, 'A field is created once and can be shown in as many categories as you like — like a column in a spreadsheet.'),
    h('div', { class: 'grid' }, h('label', { class: 'f' }, 'Name', label), h('label', { class: 'f' }, 'Type', type), listRow,
      h('label', { class: 'f check' }, inTitle, 'Use in auto title')),
    h('div', { class: 'chips my' }, boxes.map(({ c, box }) => h('label', { class: 'f check' }, box, c.name))),
    h('button', { class: 'primary', onclick: () => guard(async () => {
      await api('POST', '/api/fields', { label: label.value, type: type.value, list_id: list.value ? Number(list.value) : null,
        in_title: inTitle.checked, category_ids: boxes.filter((b) => b.box.checked).map((b) => b.c.id) });
      toast('Field added'); route(); }) }, icon('plus'), 'Add field'));
  body.append(h('div', { class: 'card matrix-wrap' }, h('h2', {}, 'Fields'),
    h('p', { class: 'muted' }, 'Every field you have created, and which categories show it. To add a field to one category, use Categories & fields.'), matrix), form);
}

/* ---------------------------------------------------------------- categories */
/* Add-a-field form for one category: name, type and - for dropdowns - the options, all in one step. */
function addFieldForm(cur) {
  const label = h('input', { type: 'text', placeholder: 'e.g. Color', maxlength: '60' });
  const type = h('select', {}, S.meta.field_types.map((t) => h('option', { value: t }, TYPE_LABELS[t])));
  const useList = fieldListSelect(null, () => sync(), 'A new list (type the options below)');
  const opts = h('textarea', { placeholder: 'Black\nSilver\nBlue' });
  const optsLabel = field('Options - one per line (you can add more later)', opts, 'wide');
  const extra = h('div', { class: 'grid mt', hidden: true }, field('Options come from', useList), optsLabel);
  const inTitle = h('input', { type: 'checkbox' });
  const sync = () => { extra.hidden = type.value !== 'dropdown'; optsLabel.hidden = !!useList.value; };
  type.addEventListener('change', sync);
  sync();                                            // Dropdown is already chosen: show its options box right away

  const add = () => guard(async () => {
    const f = await api('POST', '/api/fields', { label: label.value, type: type.value, list_id: useList.value ? Number(useList.value) : null,
      in_title: inTitle.checked, category_ids: [cur.id] });
    // a brand-new dropdown list starts with the options typed above
    const lines = type.value === 'dropdown' && !useList.value ? [...new Set(opts.value.split('\n').map((x) => x.trim()).filter(Boolean))] : [];
    let failed = 0;
    for (const v of lines) { try { await api('POST', `/api/lists/${f.list_id}/options`, { value: v }); } catch (e) { failed++; } }
    toast(failed ? `Field added, but ${failed} option(s) could not be added` : 'Field added', failed > 0);
    route();
  });
  label.addEventListener('keydown', (e) => { if (e.key === 'Enter') add(); });

  const spare = S.meta.fields.filter((f) => !f.category_ids.includes(cur.id));
  const reuse = h('select', { 'aria-label': 'Existing field' }, spare.map((f) => h('option', { value: f.id }, f.label)));
  return h('div', { class: 'card' }, h('h2', {}, `Add a field to ${cur.name}`),
    h('div', { class: 'grid' }, field('Field name', label), field('Type', type)),
    extra,
    h('label', { class: 'f check mt' }, inTitle, 'Include in the auto-built item title'),
    h('button', { class: 'primary mt', onclick: add }, icon('plus'), 'Add field'),
    spare.length ? [h('h2', { class: 'mt-lg' }, 'Or reuse a field from another category'),
      h('div', { class: 'inline' }, reuse, h('button', { onclick: () => guard(async () => {
        await api('PUT', `/api/categories/${cur.id}/fields/${reuse.value}`, {}); toast('Added'); route(); }) }, icon('plus'), 'Add'))] : null);
}

function categoriesTab(body) {
  const cats = S.meta.categories;
  if (!cats.some((c) => c.id === pick.category)) pick.category = cats[0] ? cats[0].id : null;
  const cur = cats.find((c) => c.id === pick.category);

  const picker = h('div', { class: 'card listpick' },
    cats.map((c) => h('button', { class: c.id === pick.category ? 'active' : '', onclick: () => { pick.category = c.id; route(); } }, c.name)),
    h('button', { class: 'primary mt', onclick: () => {
      const name = h('input', { type: 'text', placeholder: 'e.g. Printer' });
      const copy = h('select', {}, h('option', { value: '' }, 'Start empty'), cats.map((c) => h('option', { value: c.id }, 'Copy fields from ' + c.name)));
      modal('New category', h('div', { class: 'grid' }, field('Category name', name), field('Fields', copy)), [{ label: 'Create', primary: true, run: async () => {
        const c = await guard(() => api('POST', '/api/categories', { name: name.value, copy_from: copy.value ? Number(copy.value) : null })); if (!c) return false; pick.category = c.id; route(); } }]);
    } }, icon('plus'), 'New category'));

  const detail = h('div', {});
  if (!cur) detail.append(h('div', { class: 'card' }, emptyState('No categories yet. Create one on the left.')));
  else {
    const fields = cur.fields;
    const list = h('div', { class: 'card' },
      h('div', { class: 'bar' }, h('h2', { class: 'grow' }, cur.name),
        h('button', { onclick: () => {
          const name = h('input', { type: 'text', value: cur.name });
          modal('Rename category', field('Category name', name), [{ label: 'Save', primary: true, run: async () => { const r = await guard(() => api('PATCH', `/api/categories/${cur.id}`, { name: name.value })); if (!r) return false; route(); } }]);
        } }, 'Rename'),
        h('button', { class: 'danger', onclick: async () => { if (!(await confirmDelete(`Delete category "${cur.name}"?`, 'Delete category?'))) return;
          const r = await guard(() => api('DELETE', `/api/categories/${cur.id}`)); if (r) route(); } }, icon('trash'), 'Delete')),
      h('label', { class: 'f check' }, h('input', { type: 'checkbox', checked: !!cur.track_units,
        onchange: async (e) => {
          const r = await guard(() => api('PATCH', `/api/categories/${cur.id}`, { track_units: e.target.checked }));   // refused while an item has a quantity above 1
          if (!r) { e.target.checked = !e.target.checked; return; }
          await loadMeta(); toast('Saved'); route();
        } }),
        'One entry per piece (laptops, computers): each has its own asset tag, serial number, price and specs. Off = one entry with a quantity (RAM, cables).'),
      h('p', { class: 'muted' }, 'These fields appear on the item form for this category, in this order. Tick “In title” for the ones the Auto button should put in the item title.'),
      fields.length ? '' : emptyState('No fields yet. Add the first one below.'),
      fields.map((f, n) => {
        const move = (dir) => guard(async () => {
          const ids = fields.map((x) => x.id); const j = n + dir; if (j < 0 || j >= ids.length) return;
          [ids[n], ids[j]] = [ids[j], ids[n]];
          await api('POST', `/api/categories/${cur.id}/fields/reorder`, { ids }); route();
        });
        const lst = f.type === 'dropdown' ? listById(f.list_id) : null;
        return h('div', { class: 'optrow' },
          h('div', { class: 'fieldname' },
            h('input', { type: 'text', value: f.label, 'aria-label': 'Field name', title: 'Renaming changes it in every category that uses this field',
              onchange: async (e) => { const r = await guard(() => api('PATCH', `/api/fields/${f.id}`, { label: e.target.value })); if (!r) e.target.value = f.label; else { toast('Renamed'); await loadMeta(); } } }),
            h('span', { class: 'badge' }, TYPE_NAMES[f.type] || f.type),
            lst ? h('button', { class: 'small', title: 'Edit the choices in this dropdown', onclick: () => { catalogSection = 'lists'; pick.list = lst.id; route(); } },
              `${lst.options.filter((o) => !o.archived).length} options - edit`) : null),
          h('label', { class: 'f check' }, h('input', { type: 'checkbox', checked: !!f.in_title,
            onchange: (e) => guard(async () => { await api('PUT', `/api/categories/${cur.id}/fields/${f.id}`, { in_title: e.target.checked }); await loadMeta(); }) }), 'In title'),
          h('div', { class: 'row-actions' },
            h('button', { class: 'small icon', title: 'Move up', 'aria-label': 'Move up', onclick: () => move(-1) }, icon('up')),
            h('button', { class: 'small icon', title: 'Move down', 'aria-label': 'Move down', onclick: () => move(1) }, icon('down')),
            h('button', { class: 'small danger icon', title: 'Hide in this category', 'aria-label': 'Hide in this category', onclick: async () => {
              const used = (await api('GET', `/api/fields/${f.id}/usage`)).items;
              if (used && !(await confirmModal(`Hide “${f.label}” in ${cur.name}? Values saved for it on this category's items will be cleared.`, { title: 'Hide field?', confirmLabel: 'Hide', danger: true }))) return;
              await guard(() => api('DELETE', `/api/categories/${cur.id}/fields/${f.id}`)); route(); } }, icon('x'))));
      }));
    detail.append(list, addFieldForm(cur));
  }
  body.append(h('div', { class: 'split' }, picker, detail));
}

/* ---------------------------------------------------------------- platforms */
function platformsTab(body) {
  const active = S.meta.platforms.filter((p) => !p.archived);
  const archived = S.meta.platforms.filter((p) => p.archived);
  const usedText = (p) => (p.uses ? `Used by ${p.uses} listing${p.uses === 1 ? '' : 's'} / sale${p.uses === 1 ? '' : 's'}` : 'Not used yet');

  const card = h('div', { class: 'card' }, h('h2', {}, 'Platforms & fees'),
    h('p', { class: 'muted' }, 'Fee = (sold price + shipping paid by buyer) × fee % + fixed fee. These are only defaults — you can override the fee on each sale. Check them against your real eBay rates.'));

  active.forEach((p) => {
    const flag = h('span', { class: 'saved-flag', 'aria-live': 'polite' });           // "Saved" shows next to the row you just edited
    const save = async (patch, input) => {
      const wrong = input && !input.validity.valid;
      if (wrong) toast(input.validationMessage, true);                                 // "3-" reads as empty and would be saved as 0
      const r = !wrong && await guard(() => api('PATCH', `/api/platforms/${p.id}`, patch));
      if (!r) return;
      await loadMeta();
      flag.textContent = 'Saved';
      setTimeout(() => { flag.textContent = ''; }, 2000);
    };
    const archive = async () => {
      if (!(await confirmModal(`Archive ${p.name}? It disappears from the platform pickers, old listings and sales keep it, and you can restore it any time.`, { title: 'Archive platform?', confirmLabel: 'Archive' }))) return;
      if (await guard(() => api('PATCH', `/api/platforms/${p.id}`, { archived: true }))) route();
    };
    const remove = async () => {
      if (!(await confirmDelete(`Delete ${p.name}? Nothing uses it, so no data is lost.`, 'Delete platform?'))) return;
      if (await guard(() => api('DELETE', `/api/platforms/${p.id}`))) route();
    };
    card.append(h('div', { class: 'grid end' },
      h('label', { class: 'f' }, 'Name', h('input', { type: 'text', value: p.name, onchange: (e) => save({ name: e.target.value }) })),
      h('label', { class: 'f' }, 'Fee %', h('input', { type: 'number', step: 'any', value: p.fee_pct, onchange: (e) => save({ fee_pct: e.target.value }, e.target) })),
      h('label', { class: 'f' }, 'Fixed fee', h('input', { type: 'number', step: 'any', value: p.fee_fixed, onchange: (e) => save({ fee_fixed: e.target.value }, e.target) })),
      h('div', { class: 'row-actions' },
        h('button', { onclick: archive }, icon('archive'), 'Archive'),
        p.uses ? null : h('button', { class: 'danger', onclick: remove }, icon('trash'), 'Delete'))),
      h('div', { class: 'sub mb' }, usedText(p), flag));
  });

  const name = h('input', { type: 'text' });
  const pct = h('input', { type: 'number', step: 'any' });
  const fixed = h('input', { type: 'number', step: 'any' });
  const added = h('div', { class: 'grid end' });
  added.append(field('Name', name), field('Fee %', pct), field('Fixed fee', fixed),
      h('button', { class: 'primary', onclick: () => { if (!stopInvalid(added)) guard(async () => { await api('POST', '/api/platforms', { name: name.value, fee_pct: pct.value, fee_fixed: fixed.value }); route(); }); } }, icon('plus'), 'Add platform'));
  card.append(h('h2', { class: 'mt-lg' }, 'Add platform'), added);
  body.append(card);

  if (archived.length) {
    const box = h('div', { class: 'card' }, h('h2', {}, 'Archived platforms'),
      h('p', { class: 'muted' }, 'Hidden from the pickers. Restore one to use it again.'));
    archived.forEach((p) => box.append(h('div', { class: 'mini' },
      h('div', { class: 'grow' }, h('div', { class: 'title' }, p.name), h('div', { class: 'sub' }, `${p.fee_pct}% + ${money(p.fee_fixed)} · ${usedText(p)}`)),
      h('button', { onclick: async () => { if (await guard(() => api('PATCH', `/api/platforms/${p.id}`, { archived: false }))) route(); } }, icon('undo'), 'Restore'))));
    body.append(box);
  }
}

/* ---------------------------------------------------------------- data */
/* 1234567 -> "1.2 MB" */
function fmtBytes(n) {
  if (n < 1024) return n + ' B';
  const units = ['KB', 'MB', 'GB'];
  let v = n / 1024, u = 0;
  while (v >= 1024 && u < units.length - 1) { v /= 1024; u++; }
  return v.toFixed(v < 10 ? 1 : 0) + ' ' + units[u];
}

async function dataTab(body) {
  const d = await api('GET', '/api/data-info');
  const stat = (label, value, sub) => h('div', { class: 'kpi' }, h('div', { class: 'l' }, label), h('div', { class: 'v' }, value), sub ? h('div', { class: 'sub' }, sub) : null);
  body.append(h('div', { class: 'card' }, h('h2', {}, 'Data'),
    h('div', { class: 'kpis' },
      stat('Items', d.items, `${d.sales} sales`),
      stat('Photos', d.photos, fmtBytes(d.photo_bytes)),
      stat('Database size', fmtBytes(d.db_bytes)),
      stat('Flipr version', d.app_version, `database schema v${d.schema_version}`)),
    h('p', {}, h('a', { class: 'btn', href: '/api/export.csv' }, icon('download'), 'Export everything to CSV')),
    h('p', {}, h('a', { class: 'btn', href: '/api/backup.zip' }, icon('download'), 'Download backup (database + photos)')),
    h('p', { class: 'muted' }, 'The backup is a zip with the database and every photo. Keep a copy somewhere other than this server. Everything also lives in the data folder / Docker volume.')),
    importCard(),
    restoreCard());
}

/* Import items from a CSV: choose a file, check the column choices, run a dry-run "Check", then Import. */
function importCard() {
  const card = h('div', { class: 'card' }, h('h2', {}, 'Import from CSV'));
  const intro = h('p', { class: 'muted' }, 'Bring in items from an old spreadsheet (save it as CSV first) or from Flipr\'s own CSV export. '
    + 'You choose what each column means, run a check, and only then import. Sold items and sales are not imported; rows already in Flipr (same title and serial) are skipped.');
  const fileInput = h('input', { type: 'file', accept: '.csv,text/csv,text/plain', hidden: true, onchange: (e) => { const f = e.target.files[0]; e.target.value = ''; if (f) start(f); } });
  const pickBtn = h('button', { onclick: () => fileInput.click() }, icon('upload'), 'Choose CSV file…');
  const work = h('div', {});
  card.append(intro, h('p', {}, pickBtn, fileInput), work);

  async function start(file) {
    work.replaceChildren(h('p', { class: 'muted' }, 'Reading the file…'));
    let pv;
    try {
      const fd = new FormData(); fd.append('file', file);
      const res = await fetch('/api/import/preview', { method: 'POST', body: fd });
      if (!res.ok) throw new Error(await errorText(res));
      pv = await res.json();
    } catch (err) { work.replaceChildren(); toast(err.message, true); return; }
    showMapping(file, pv);
  }

  function showMapping(file, pv) {
    const mapping = pv.suggested.slice();
    const sel = [];                                          // one <select> per column
    const result = h('div', { 'aria-live': 'polite' });
    const importBtn = h('button', { class: 'primary', disabled: true }, icon('download'), 'Import');
    const checkBtn = h('button', {}, 'Check');
    const defCat = h('select', { 'aria-label': 'Category for rows without one', onchange: () => invalidate() },
      h('option', { value: '' }, 'None (rows need a category column)'), pv.categories.map((c) => h('option', { value: c.id }, c.name)));
    const groups = ['Item', 'Field'].map((g) => h('optgroup', { label: g === 'Item' ? 'Item details' : 'Custom fields' },
      pv.targets.filter((t) => t.group === g).map((t) => h('option', { value: t.key }, t.label))));
    const rows = pv.headers.map((name, i) => {
      const s = h('select', { 'aria-label': `What column "${name}" is`, onchange: (e) => { mapping[i] = e.target.value; invalidate(); } },
        h('option', { value: '' }, "Don't import"), groups.map((g) => g.cloneNode(true)));
      s.value = mapping[i];
      sel.push(s);
      return h('tr', {}, h('td', {}, name || '(no name)'), h('td', { class: 'muted' }, pv.sample.map((r) => r[i]).filter(Boolean).slice(0, 2).join(' · ')), h('td', {}, s));
    });

    function invalidate() { importBtn.disabled = true; importBtn.replaceChildren(icon('download'), 'Import'); result.replaceChildren(); }

    async function send(dry) {
      const fd = new FormData();
      fd.append('file', file); fd.append('mapping', JSON.stringify(mapping));
      fd.append('default_category_id', defCat.value); fd.append('dry_run', dry ? '1' : '0');
      const res = await fetch('/api/import', { method: 'POST', body: fd });
      if (!res.ok) throw new Error(await errorText(res));
      return res.json();
    }
    checkBtn.onclick = async () => {
      checkBtn.disabled = true;
      try {
        const r = await send(true);
        result.replaceChildren();
        renderReport(r, result);
        importBtn.disabled = r.imported === 0;
        importBtn.replaceChildren(icon('download'), `Import ${r.items_added} item${r.items_added === 1 ? '' : 's'}`);
      } catch (err) { invalidate(); toast(err.message, true); }
      checkBtn.disabled = false;
    };
    importBtn.onclick = async () => {
      importBtn.disabled = true; checkBtn.disabled = true;
      try {
        const r = await send(false);
        S.meta = null;                                       // new dropdown choices may have been added
        work.replaceChildren(h('p', { class: 'good' }, `Imported ${r.items_added} item${r.items_added === 1 ? '' : 's'}. `, h('a', { href: '#/inventory' }, 'Open inventory')));
        renderReport(Object.assign({}, r, { dry_run: false }), work);
        toast(`Imported ${r.items_added} items`);
      } catch (err) { checkBtn.disabled = false; toast(err.message, true); }
    };

    work.replaceChildren(
      h('p', {}, `${pv.row_count} row${pv.row_count === 1 ? '' : 's'} found. Tell Flipr what each column is:`),
      h('table', {}, h('thead', {}, h('tr', {}, h('th', {}, 'Column in your file'), h('th', {}, 'Examples'), h('th', {}, 'Import as'))), h('tbody', {}, rows)),
      h('label', { class: 'f mt' }, 'Category for rows that have none', defCat),
      h('p', { class: 'muted' }, 'Dates: YYYY-MM-DD, or month first (3/4/2026 = March 4). Categories must already exist (Settings → Catalog). Values for fields a category does not show are left out.'),
      h('p', { class: 'row-actions' }, checkBtn, importBtn), result);
  }

  function renderReport(r, into) {
    const line = (text, cls) => h('li', { class: cls || '' }, text);
    const list = h('ul', {});
    list.append(line(`${r.dry_run ? 'Ready to import' : 'Imported'}: ${r.imported} of ${r.total} rows${r.items_added > r.imported ? `, as ${r.items_added} items (one per laptop)` : ''}`, r.imported ? 'good' : 'bad'));
    if (r.duplicate_count) list.append(line(`Already in Flipr, skipped: ${r.duplicate_count}`));
    if (r.skipped_sold) list.append(line(`Sold / shipped rows, skipped: ${r.skipped_sold}`));
    if (r.created_options) list.append(line(`New dropdown choices ${r.dry_run ? 'that will be' : ''} added: ${r.created_options}`));
    if (r.ignored_values) list.append(line(`Field values left out (the category does not show that field): ${r.ignored_values}`));
    const unknownStatus = Object.keys(r.unknown_statuses);
    if (unknownStatus.length) list.append(line(`Unrecognised status (${unknownStatus.join(', ')}) — those rows get the default status`));
    const unknownCats = Object.keys(r.unknown_categories);
    if (unknownCats.length) list.append(line(`Create these categories first, then check again: ${unknownCats.join(', ')}`, 'bad'));
    if (r.error_count) {
      list.append(line(`Rows with problems (not imported): ${r.error_count}`, 'bad'));
      const shown = r.errors.map((e) => h('li', {}, `Row ${e.row}: ${e.message}`));
      if (r.error_count > r.errors.length) shown.push(h('li', { class: 'muted' }, `…and ${r.error_count - r.errors.length} more`));
      list.append(h('ul', {}, shown));
    }
    into.append(list);
  }
  return card;
}

/* Restore: pick a backup zip, confirm, upload. The server keeps a safety copy of today's data first. */
function restoreCard() {
  const status = h('p', { class: 'muted', 'aria-live': 'polite' });
  const pickBtn = h('button', { class: 'danger' }, icon('upload'), 'Restore from backup…');
  const fileInput = h('input', { type: 'file', accept: '.zip,application/zip', hidden: true, onchange: async (e) => {
    const f = e.target.files[0];
    e.target.value = '';
    if (!f) return;
    const sure = await confirmModal(`This replaces ALL current items, sales, settings and photos with the contents of "${f.name}". `
      + 'A safety copy of today\'s data is saved first, but the app will show the restored data right away. Continue?',
      { title: 'Restore from backup?', confirmLabel: 'Restore', danger: true });
    if (!sure) return;
    pickBtn.disabled = true;
    status.textContent = 'Restoring… this can take a minute for a big backup.';
    try {
      const fd = new FormData();
      fd.append('file', f);
      const res = await fetch('/api/restore', { method: 'POST', body: fd });
      if (!res.ok) throw new Error(await errorText(res));
      const r = await res.json();
      S.meta = null;                                           // everything may have changed: reload it all
      toast(`Restored ${r.items} items, ${r.sales} sales, ${r.photos} photos` + (r.backup_app_version ? ` (backup from Flipr ${r.backup_app_version})` : ''));
      route();
    } catch (err) {
      status.textContent = '';
      pickBtn.disabled = false;
      toast(err.message, true);
    }
  } });
  pickBtn.onclick = () => fileInput.click();
  return h('div', { class: 'card' }, h('h2', {}, 'Restore'),
    h('p', { class: 'muted' }, 'Load a backup zip made with "Download backup". It replaces everything currently in the app. The last few "before restore" safety copies stay in the data folder under safety/.'),
    h('p', {}, pickBtn, fileInput), status);
}
