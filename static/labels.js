/* Labels: print QR code + asset tag labels for one or many items (#/labels/1,2,3).
   The QR code holds a link like https://your-flipr/#/tag/FL-000042; scanning it with a phone opens that item. */
'use strict';

/* Sizes. page = what the printer sees (the @page rule); perPage = labels on one sheet (1 = one label per page). */
const LABEL_SIZES = {
  sheet30: { name: 'Sheet of 30 labels (Avery 5160 / 2.625 x 1 in)', page: 'letter', perPage: 30 },
  plain8: { name: 'Plain paper, 8 per page (cut out, 4 x 2.5 in)', page: 'letter', perPage: 8 },
  thermal: { name: 'Label printer (2.25 x 1.25 in)', page: '2.25in 1.25in', perPage: 1 },
  wide: { name: 'Label printer (4 x 1 in)', page: '4in 1in', perPage: 1 },
  large: { name: 'Large label (4 x 6 in)', page: '4in 6in', perPage: 1 },
};
const labelOpts = { size: 'sheet30', copies: 1, skip: 0, title: true };   // remembered while the app stays open

/* Where the QR code points: the address set in Settings > General, or the address this page was opened from. */
const labelBase = () => ((S.meta.settings.public_url || location.origin).replace(/\/+$/, ''));
const labelLink = (unit) => `${labelBase()}/#/tag/${encodeURIComponent(unit.asset_tag)}`;

/* one label = one unit (its own tag); `item` supplies the title */
function labelNode(item, unit, opts) {
  return h('div', { class: 'label' },
    h('img', { class: 'qr', alt: `QR code for ${unit.asset_tag}`, src: '/api/qr.svg?text=' + encodeURIComponent(labelLink(unit)) }),
    h('div', { class: 'label-text' }, h('div', { class: 'label-tag' }, unit.asset_tag), opts.title ? h('div', { class: 'label-title' }, item.title) : null));
}

async function viewLabels(main, arg) {
  /* arg = item ids (all of the item's units) and/or u<unit id>, e.g. #/labels/5,u12 */
  const tokens = (arg || '').split(',').filter(Boolean);
  const all = tokens.length ? await api('GET', '/api/items') : [];
  const byId = new Map(all.map((i) => [i.id, i]));
  const items = [];                                        // [{ item, unit }] in the order asked for
  tokens.forEach((tok) => {
    const n = Number(tok.replace(/^u/, ''));
    if (!Number.isInteger(n) || n <= 0) return;
    if (tok.startsWith('u')) {
      const owner = all.find((i) => i.units.some((u) => u.id === n));
      if (owner) items.push({ item: owner, unit: owner.units.find((u) => u.id === n) });
    } else if (byId.has(n)) byId.get(n).units.forEach((unit) => items.push({ item: byId.get(n), unit }));
  });

  const sheet = h('div', { class: 'label-sheet' });
  const pageRule = h('style', { id: 'label-page-rule' });           // @page cannot be set from a class, so it lives in this one element
  const info = h('p', { class: 'muted', 'aria-live': 'polite' });

  function render() {
    const size = LABEL_SIZES[labelOpts.size];
    const per = size.perPage;
    pageRule.textContent = `@page { size: ${size.page}; margin: 0; }`;
    const labels = [];
    for (let s = 0; s < (per > 1 ? labelOpts.skip : 0); s++) labels.push(h('div', { class: 'label blank', 'aria-hidden': 'true' }));   // used-up spots on a part-used sheet
    items.forEach(({ item, unit }) => { for (let c = 0; c < labelOpts.copies; c++) labels.push(labelNode(item, unit, labelOpts)); });
    const pages = [];
    for (let i = 0; i < labels.length; i += per) pages.push(h('div', { class: 'label-page lp-' + labelOpts.size }, labels.slice(i, i + per)));
    sheet.replaceChildren(...pages);
    info.textContent = `${labels.length - (per > 1 ? labelOpts.skip : 0)} label${labels.length === 1 ? '' : 's'} on ${pages.length} page${pages.length === 1 ? '' : 's'}.`;
  }

  const num = (value, min, max, onchange) => h('input', { type: 'number', min: String(min), max: String(max), step: '1', value, onchange: (e) => {
    const n = Math.min(max, Math.max(min, Math.floor(Number(e.target.value)) || min));
    e.target.value = n; onchange(n); render();
  } });
  const skip = num(labelOpts.skip, 0, 29, (n) => { labelOpts.skip = n; });
  const sizeSel = h('select', { 'aria-label': 'Label size', onchange: (e) => {
    labelOpts.size = e.target.value; skip.disabled = LABEL_SIZES[labelOpts.size].perPage === 1; render();
  } }, Object.entries(LABEL_SIZES).map(([k, v]) => h('option', { value: k, selected: k === labelOpts.size }, v.name)));
  skip.disabled = LABEL_SIZES[labelOpts.size].perPage === 1;
  const sameOrigin = /^(localhost|127\.|\[::1\])/.test(location.hostname);

  const back = items.length && items.every((x) => x.item.id === items[0].item.id) ? `#/item/${items[0].item.id}` : '#/inventory';
  main.append(h('div', { class: 'no-print' },
    pageHeader('Print labels', { back }, h('button', { class: 'primary', disabled: !items.length, onclick: () => window.print() }, icon('printer'), 'Print')),
    !items.length ? emptyState('No items to print. Select items in the Inventory list, then choose Print labels.') : null,
    items.length && sameOrigin && !S.meta.settings.public_url
      ? notice(`These QR codes point to ${location.origin}, which other devices cannot reach. Set the address your phone uses in Settings → General first.`) : null,
    items.length ? h('div', { class: 'card' }, h('div', { class: 'grid end' },
      h('label', { class: 'f' }, 'Label size', sizeSel),
      h('label', { class: 'f' }, 'Copies of each', num(labelOpts.copies, 1, 100, (n) => { labelOpts.copies = n; })),
      h('label', { class: 'f' }, 'Skip used labels on the sheet', skip),
      h('label', { class: 'f check' }, h('input', { type: 'checkbox', checked: labelOpts.title, onchange: (e) => { labelOpts.title = e.target.checked; render(); } }), 'Show item title')),
      info,
      h('p', { class: 'muted' }, 'In the print dialog choose Margins: None and Scale: 100% so the labels line up. Print one test page on plain paper first.')) : null),
    sheet);
  document.head.append(pageRule);
  if (items.length) render();
}
