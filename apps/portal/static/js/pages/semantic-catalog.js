/* Page module: Semantic catalog (v0.2 layout). Metrics, dimensions, business rules and glossary of the semantic layer,
   with lineage per metric. Headline: how many metrics are certified and how many rules still need confirmation.
   Data: GET /api/catalog, GET /api/status (certified count), GET /api/catalog/lineage/{domain}/{metric}.
   Definitions only: no numbers are computed here. */
(function () {
  'use strict';
  window.Pages = window.Pages || {};

  function human(s) { s = String(s || '').replace(/_/g, ' '); return s.charAt(0).toUpperCase() + s.slice(1); }
  /* definitions from the YAML still carry rule codes in brackets ("(BR05)"): the rule names are shown elsewhere */
  function noCodes(t) { return String(t || '').replace(/\s*\((?:BR\d{2}(?:,\s*)?)+\)/g, '').replace(/\bBR\d{2}\b/g, function (id) { return RULE_NAMES[id] ? 'the ' + RULE_NAMES[id].toLowerCase() + ' rule' : 'a business rule'; }); }
  var LABELS = {}, RULE_NAMES = {};
  function label(id) { return LABELS[id] || human(id); }

  var ADD_TEXT = {
    additive: 'Additive: parts add up to the total.',
    non_additive: 'Non-additive: never add values across rows (a customer can be in several rows).',
    ratio: 'Ratio: computed from a numerator and a denominator; never add or average rows.'
  };

  function ruleTag(UI, r) {
    var h = UI.h;
    if (r.confirmed === false) return h('span', { class: 'pb-tag pb-tag--bad', text: '⚠ Assumed, not confirmed' });
    if (r.status === 'proposed') return h('span', { class: 'pb-tag pb-tag--warn', text: 'Proposed' });
    return h('span', { class: 'pb-tag pb-tag--good', text: r.confirmed === true ? '✔ Approved and confirmed' : '✔ Approved' });
  }

  function lineageList(UI, lin) {
    var h = UI.h, gold = {}, silver = {}, comp = {};
    (lin.gold_models || []).forEach(function (g) { gold[g.name] = g; });
    (lin.silver_columns || []).forEach(function (s) { silver[s.column] = s; });
    (lin.components || []).forEach(function (c) { comp[c.mart_table + '.' + c.mart_column] = c; });
    var KIND = { metric: 'Metric', mart: 'Mart column', gold: 'Gold model', silver: 'Silver column', source: 'Source file' };
    return h('ol', { class: 'sc-lineage', 'aria-label': 'Lineage from the metric down to the source file' }, (lin.chain || []).map(function (line) {
      var sp = line.indexOf(' '), kind = line.slice(0, sp), name = line.slice(sp + 1), extra = '';
      if (kind === 'gold' && gold[name]) extra = (gold[name].materialized || '') + (gold[name].description ? ', ' + noCodes(gold[name].description) : '');
      if (kind === 'silver' && silver[name]) extra = silver[name].business_name + ': ' + noCodes(silver[name].definition);
      if (kind === 'mart' && comp[name]) extra = 'component: ' + label(comp[name].metric);
      return h('li', { 'data-kind': kind },
        h('span', { class: 'sc-lineage__kind' + (kind === 'metric' ? ' sc-lineage__kind--metric' : ''), text: KIND[kind] || kind }),
        h('span', { class: 'pb-mono', text: name }), extra ? h('span', { class: 'pb-small pb-muted', text: extra }) : null);
    }));
  }

  function metricDetail(ctx, panel, m, rules) {
    var UI = ctx.UI, h = UI.h;
    var used = rules.filter(function (r) { return (r.used_by || []).indexOf(m.id) >= 0; });
    var lineHost = h('div', null, UI.skeleton(2));
    UI.replace(panel,
      h('h2', { class: 'pb-h2', id: 'sc-detail-title', tabindex: '-1', text: m.label }),
      h('div', { class: 'pb-row' }, m.status === 'certified' ? h('span', { class: 'pb-tag pb-tag--good', text: '✔ Certified' }) : UI.draftBadge(),
        h('span', { class: 'pb-tag', text: human(m.additivity) }), h('span', { class: 'pb-muted pb-small', text: human(m.domain) + ' domain' })),
      h('dl', { class: 'sc-def' },
        h('dt', { text: 'Definition' }), h('dd', { text: noCodes(m.description) || 'No description.' }),
        h('dt', { text: 'Unit' }), h('dd', { text: m.unit + (m.unit === 'price index' ? ' (not a currency)' : '') }),
        h('dt', { text: 'Additivity' }), h('dd', { text: ADD_TEXT[m.additivity] || m.additivity }),
        m.numerator ? [h('dt', { text: 'Ratio of' }), h('dd', { text: label(m.numerator) + ' divided by ' + label(m.denominator).toLowerCase() })] : null,
        h('dt', { text: 'Owner' }), h('dd', { text: m.owner || 'none' }),
        h('dt', { text: 'Business rules used' }),
        h('dd', null, used.length ? h('ul', null, used.map(function (r) {
          return h('li', null, h('strong', { text: r.name + ' ' }), ruleTag(UI, r), r.confirmed === false ? h('span', { class: 'pb-small', text: ' ' + r.rule.replace(/sales_channel_id/g, 'Channel code') + ' This is an assumption.' }) : null);
        })) : 'None.')),
      UI.details({ summary: 'How it is computed: formula and source columns' },
        h('dl', { class: 'sc-def' },
          h('dt', { text: 'Formula' }), h('dd', null, h('code', { class: 'pb-mono', text: m.formula })),
          h('dt', { text: 'Depends on columns' }), h('dd', null, h('ul', null, (m.depends_on || []).map(function (c) { return h('li', null, h('code', { class: 'pb-mono', text: c })); }))))),
      h('h3', { class: 'pb-h3', text: 'Lineage: metric to source file' }), lineHost);
    ctx.Api.get('/api/catalog/lineage/' + encodeURIComponent(m.domain) + '/' + encodeURIComponent(m.id)).then(function (r) {
      if (!ctx.isCurrent()) return;
      UI.replace(lineHost, lineageList(UI, r.data));
    }, function (e) { UI.replace(lineHost, UI.error(e, null)); });
  }

  function metricsTab(ctx, panel, cat, preselect) {
    var UI = ctx.UI, h = UI.h, metrics = cat.metrics, shown = metrics, current = null;
    var q = h('input', { id: 'sc-q', type: 'search', placeholder: 'Search name, id or definition', autocomplete: 'off' });
    function uniq(k) { var o = {}; metrics.forEach(function (m) { o[m[k]] = 1; }); return Object.keys(o).sort(); }
    function sel(id, label, vals) { return h('div', { class: 'pb-field' }, h('label', { for: id, text: label }), h('select', { id: id }, h('option', { value: '' }, 'All'), vals.map(function (v) { return h('option', { value: v }, human(v)); }))); }
    var fDom = sel('sc-dom', 'Domain', uniq('domain')), fSt = sel('sc-st', 'Status', uniq('status')), fAd = sel('sc-ad', 'Additivity', uniq('additivity'));
    var count = h('p', { class: 'pb-help', role: 'status', 'aria-live': 'polite' });
    var list = h('ul', { class: 'sc-list', 'aria-label': 'Metrics' });
    var detail = h('section', { class: 'pb-panel', 'aria-labelledby': 'sc-detail-title' });

    function pick(m, focus) {
      current = m; metricDetail(ctx, detail, m, cat.rules);
      Array.prototype.forEach.call(list.querySelectorAll('.sc-item'), function (b) { b.setAttribute('aria-current', b.getAttribute('data-id') === m.domain + '.' + m.id ? 'true' : 'false'); });
      if (focus) { var t = detail.querySelector('#sc-detail-title'); if (t) { t.scrollIntoView({ block: 'start' }); t.focus({ preventScroll: true }); } }
    }
    function filter() {
      var s = q.value.trim().toLowerCase(), d = fDom.querySelector('select').value, st = fSt.querySelector('select').value, ad = fAd.querySelector('select').value;
      shown = metrics.filter(function (m) {
        return (!d || m.domain === d) && (!st || m.status === st) && (!ad || m.additivity === ad) &&
          (!s || (m.id + ' ' + m.label + ' ' + (m.description || '')).toLowerCase().indexOf(s) >= 0);
      });
      count.textContent = shown.length + ' of ' + metrics.length + ' metrics';
      UI.replace(list, shown.length ? shown.map(function (m) {
        return h('li', null, h('button', { type: 'button', class: 'sc-item', 'data-id': m.domain + '.' + m.id, 'aria-current': current && current.id === m.id && current.domain === m.domain ? 'true' : 'false', onclick: function () { pick(m, true); } },
          m.label, h('small', { text: human(m.domain) + ', ' + m.additivity.replace(/_/g, '-') + (m.status === 'certified' ? '' : ', draft') })));
      }) : h('li', null, UI.empty('No metric matches', 'Clear the search or a filter: ' + (s ? 'search "' + q.value.trim() + '"' : 'filters') + ' hide everything.')));
    }
    [q, fDom.querySelector('select'), fSt.querySelector('select'), fAd.querySelector('select')].forEach(function (c) { c.addEventListener('input', filter); });   /* not 'change': it fires on blur and would swallow the next click */
    function find(k) { return metrics.filter(function (m) { return m.domain + '.' + m.id === k || m.id === k; })[0]; }
    var start = (preselect && find(preselect)) || find('sales.sales') || metrics[0];
    UI.replace(panel,
      h('div', { class: 'pb-split' },
        h('div', { class: 'pb-stack' }, h('div', { class: 'pb-field' }, h('label', { for: 'sc-q', text: 'Search metrics' }), q), fDom, fSt, fAd, count, list),
        detail));
    filter();
    if (start) pick(start, false);
    var on = list.querySelector('[aria-current="true"]');
    if (on) requestAnimationFrame(function () { list.scrollTop = Math.max(0, on.offsetTop - list.offsetTop - 8); });
  }

  function dimsTab(ctx, panel, cat) {
    var UI = ctx.UI;
    UI.replace(panel, UI.table({
      caption: cat.dimensions.length + ' dimensions (ways to split a metric)',
      columns: [
        { key: 'label', label: 'Dimension' },
        { key: 'domain', label: 'Domain' },
        { key: 'values', label: 'Values', sortable: false, render: function (r) { var v = r.values || []; return v.slice(0, 6).join(', ') + (v.length > 6 ? ' and ' + (v.length - 6) + ' more' : '') || UI.fmt.nil; } },
        { key: 'description', label: 'Meaning', sortable: false, format: function (v) { return noCodes(v); } },
        { key: 'in_daily_mart', label: 'Daily data', render: function (r) { return r.in_daily_mart ? 'Yes' : 'No'; } },
        { key: 'depends_on', label: 'Column', sortable: false, render: function (r) { return UI.h('code', { class: 'pb-mono', text: (r.depends_on || []).join(', ') }); } }
      ], rows: cat.dimensions }));
  }

  function rulesTab(ctx, panel, cat) {
    var UI = ctx.UI, h = UI.h;
    var unconfirmed = cat.rules.filter(function (r) { return r.confirmed === false; });
    var parts = [];
    unconfirmed.forEach(function (r) {
      parts.push(h('div', { class: 'pb-panel pb-panel--warn' },
        h('p', { class: 'pb-h3', text: r.name + ': assumed, not confirmed' }),
        h('p', null, r.rule.replace(/sales_channel_id/g, 'Channel code') + ' ' + (r.why || '')),
        h('p', { class: 'pb-small' }, h('strong', { text: 'To confirm: ' }), r.confirm_with || 'n/a'),
        h('p', { class: 'pb-small' }, 'Metrics using it: ' + (r.used_by || []).map(label).join(', ') + '.')));
    });
    parts.push(UI.table({
      caption: cat.rules.length + ' business rules. Proposed rules are project choices waiting for approval.',
      columns: [
        { key: 'name', label: 'Rule', render: function (r) { return h('span', null, h('strong', { text: r.name }), h('span', { class: 'pb-small pb-muted', text: ' ' + r.id })); } },
        { key: 'rule', label: 'What it says', sortable: false, format: function (v) { return String(v || '').replace(/sales_channel_id/g, 'Channel code'); } },
        { key: 'status', label: 'State', render: function (r) { return ruleTag(UI, r); }, sortValue: function (r) { return r.confirmed === false ? '0' : r.status; } },
        { key: 'why', label: 'Why', sortable: false, format: noCodes },
        { key: 'used_by', label: 'Used by', sortable: false, render: function (r) { return (r.used_by || []).map(label).join(', '); } }
      ], rows: cat.rules }));
    UI.replace.apply(null, [panel].concat(parts));
    panel.classList.add('pb-stack');
  }

  function glossaryTab(ctx, panel, cat) {
    var UI = ctx.UI, h = UI.h, q = h('input', { id: 'sc-gq', type: 'search', placeholder: 'Search terms and definitions', autocomplete: 'off' });
    var out = h('dl', { class: 'sc-def' }), count = h('p', { class: 'pb-help', role: 'status', 'aria-live': 'polite' });
    function draw() {
      var s = q.value.trim().toLowerCase();
      var rows = cat.glossary.filter(function (g) { return !s || (g.term + ' ' + g.definition + ' ' + (g.synonyms || []).join(' ')).toLowerCase().indexOf(s) >= 0; });
      count.textContent = rows.length + ' of ' + cat.glossary.length + ' terms';
      UI.replace(out, rows.length ? rows.map(function (g) {
        return h('div', null, h('dt', { text: g.term + ((g.synonyms || []).length ? ' (also: ' + g.synonyms.join(', ') + ')' : '') }),
          h('dd', null, noCodes(g.definition), (g.rule_refs || []).length ? h('span', { class: 'pb-small pb-muted', text: ' Rules: ' + g.rule_refs.map(function (id) { return RULE_NAMES[id] || id; }).join(', ') + '.' }) : null,
            (g.metrics_using || []).length ? h('span', { class: 'pb-small pb-muted', text: ' Metrics: ' + g.metrics_using.map(label).join(', ') + '.' }) : null));
      }) : UI.empty('No term matches', 'Try a shorter search.'));
    }
    q.addEventListener('input', draw);
    UI.replace(panel, h('div', { class: 'pb-field' }, h('label', { for: 'sc-gq', text: 'Search the glossary' }), q), count, out); draw();
  }

  window.Pages['semantic-catalog'] = {
    title: 'Semantic catalog',
    purpose: 'What every metric means, how it is computed, which rules it depends on and where it comes from.',
    filters: [],
    load: function (ctx, el) {
      var UI = ctx.UI, h = UI.h;
      el.classList.add('pb-stack');
      var status = ctx.Api.get('/api/status').then(function (s) { return s.data || {}; }, function () { return {}; });
      return Promise.all([ctx.Api.get('/api/catalog'), status]).then(function (res) {
        if (!ctx.isCurrent()) return;
        var r = res[0], st = res[1].metrics || null, meta = r.meta || {};
        ctx.setMeta(meta);
        var cat = r.data, un = cat.rules.filter(function (x) { return x.confirmed === false; });
        var proposed = cat.rules.filter(function (x) { return x.status === 'proposed'; });
        cat.metrics.forEach(function (m) { LABELS[m.id] = m.label; });
        cat.rules.forEach(function (x) { RULE_NAMES[x.id] = x.name; });
        var certified = st ? st.certified : cat.metrics.filter(function (m) { return m.status === 'certified'; }).length;
        var draft = st ? st.draft : cat.metrics.length - certified;
        var open = un.length + proposed.length;
        ctx.setHeadline((draft ? certified + ' metrics are certified and ' + draft + ' are drafts' : 'All ' + certified + ' metrics are certified') + '; ' +
          (open ? open + (open === 1 ? ' business rule still needs' : ' business rules still need') + ' confirmation' + (un.length ? ' (' + un.map(function (x) { return x.name.toLowerCase(); }).join(', ') + ')' : '') + '.' : 'every business rule is confirmed.'));
        var tabs = UI.tabs({ label: 'Catalog sections', tabs: [
          { id: 'metrics', label: 'Metrics (' + cat.metrics.length + ')', render: function (p) { metricsTab(ctx, p, cat, ctx.params && ctx.params.metric); } },
          { id: 'dims', label: 'Dimensions (' + cat.dimensions.length + ')', render: function (p) { dimsTab(ctx, p, cat); } },
          { id: 'rules', label: 'Business rules (' + cat.rules.length + ')', render: function (p) { rulesTab(ctx, p, cat); } },
          { id: 'glossary', label: 'Glossary (' + cat.glossary.length + ')', render: function (p) { glossaryTab(ctx, p, cat); } }
        ] });
        UI.replace(el,
          h('div', { class: 'kpi-row' },
            UI.kpiTile({ label: 'Certified metrics', value: UI.fmt.number(certified), period: draft ? draft + ' draft' : 'No drafts' }),
            UI.kpiTile({ label: 'Rules to confirm', value: UI.fmt.number(open), delta: open ? { text: '⚠ ' + (un.length ? 'assumed, not confirmed' : 'proposed'), tone: 'bad' } : null, period: cat.rules.length + ' business rules' }),
            UI.kpiTile({ label: 'Dimensions', value: UI.fmt.number(cat.dimensions.length), period: 'Ways to split a metric' }),
            UI.kpiTile({ label: 'Glossary terms', value: UI.fmt.number(cat.glossary.length), period: 'Plain-word definitions' })),
          un.length ? h('section', { class: 'chart-card sc-alert', 'aria-label': 'Rules to confirm' },
            h('p', { class: 'chart-card__takeaway', text: un.map(function (x) { return x.name; }).join(', ') + ' is assumed, not confirmed. Numbers that split store and online sales must say so.' }),
            UI.action({ text: 'Review the business rules', onClick: function () { tabs.select(2, true); } })) : null,
          tabs,
          UI.footnote({ dataThrough: meta.data_through, text: 'Only certified metrics are used for numbers on this portal; draft metrics carry a badge.' }));
      });
    }
  };
})();
