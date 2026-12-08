/* Page module: Platform (v0.2 layout). Health of the data platform: data tests, definition coverage, lineage, data
   manifest, query tools, search index, golden questions. Headline: build and test health.
   Data: GET /api/platform. Counts and dates are shown as given; the layout of the lineage graph is the only computation here. */
(function () {
  'use strict';
  window.Pages = window.Pages || {};
  var SVGNS = 'http://www.w3.org/2000/svg';

  function human(s) { s = String(s || '').replace(/_/g, ' '); return s.charAt(0).toUpperCase() + s.slice(1); }
  function svg(tag, attrs, parent) {
    var e = document.createElementNS(SVGNS, tag);
    Object.keys(attrs || {}).forEach(function (k) { e.setAttribute(k, attrs[k]); });
    if (parent) parent.appendChild(e);
    return e;
  }

  /* ---------- lineage graph ---------- */
  var COL_OF = function (n) {
    if (n.layer === 'source' || n.layer === 'seed') return 0;
    if (n.layer === 'silver') return 1;
    if (n.kind === 'mart') return 4;
    if (n.kind === 'intermediate') return 3;
    return 2;
  };
  var KIND_TEXT = { source: 'Source', seed: 'Seed', staging: 'Silver', fact: 'Gold fact', dim: 'Gold dimension', intermediate: 'Gold intermediate', mart: 'Mart' };
  var DOMAINS = ['sales', 'customer', 'product', 'reco', 'shared'];

  function drawLineage(ctx, host, lin) {
    var UI = ctx.UI, h = UI.h, N = {}, up = {}, down = {};
    lin.nodes.forEach(function (n) { N[n.id] = n; up[n.id] = []; down[n.id] = []; });
    lin.edges.forEach(function (e) { if (N[e.source] && N[e.target]) { up[e.target].push(e.source); down[e.source].push(e.target); } });
    var cols = [[], [], [], [], []];
    lin.nodes.forEach(function (n) { cols[COL_OF(n)].push(n); });
    cols.forEach(function (c) {
      c.sort(function (a, b) {
        var ka = (a.kind === 'fact' ? '0' : '1'), kb = (b.kind === 'fact' ? '0' : '1');
        var da = DOMAINS.indexOf(a.domain || 'shared'), db = DOMAINS.indexOf(b.domain || 'shared');
        return ka.localeCompare(kb) || da - db || a.label.localeCompare(b.label);
      });
    });
    var W = 172, H = 24, GAPY = 8, GAPX = 48, TOP = 34, LEFT = 4, rows = Math.max.apply(null, cols.map(function (c) { return c.length; }));
    var totalW = LEFT * 2 + cols.length * W + (cols.length - 1) * GAPX + 16, totalH = TOP + rows * (H + GAPY) + 8;
    var pos = {};
    cols.forEach(function (c, ci) { c.forEach(function (n, ri) { pos[n.id] = { x: LEFT + ci * (W + GAPX), y: TOP + ri * (H + GAPY) }; }); });

    var wrap = h('div', { class: 'pl-wrap' });
    var scroll = h('div', { class: 'pl-graph', tabindex: '0', role: 'region', 'aria-label': 'Lineage graph, scrollable' });
    var tip = h('div', { class: 'pl-tip', hidden: true, role: 'status' });
    var root = svg('svg', { width: totalW, height: totalH, viewBox: '0 0 ' + totalW + ' ' + totalH, role: 'group', 'aria-label': 'Data lineage from sources to marts. Each box is a dbt model, source or seed; arrows point to what is built from it. A table with the same information follows.' });
    cols.forEach(function (c, ci) {
      var kinds = {}; c.forEach(function (n) { kinds[KIND_TEXT[n.kind] || n.kind] = 1; });
      var t = svg('text', { x: LEFT + ci * (W + GAPX), y: 16, class: 'pl-col-title' }, root); t.textContent = Object.keys(kinds).join(' / ');
    });
    var edgeEls = [];
    lin.edges.forEach(function (e) {
      var a = pos[e.source], b = pos[e.target]; if (!a || !b) return;
      var same = COL_OF(N[e.source]) === COL_OF(N[e.target]), d;
      if (same) { var x = a.x + W; d = 'M' + x + ',' + (a.y + H / 2) + ' C' + (x + 30) + ',' + (a.y + H / 2) + ' ' + (x + 30) + ',' + (b.y + H / 2) + ' ' + x + ',' + (b.y + H / 2); }
      else { var x1 = a.x + W, x2 = b.x, mx = (x1 + x2) / 2; d = 'M' + x1 + ',' + (a.y + H / 2) + ' C' + mx + ',' + (a.y + H / 2) + ' ' + mx + ',' + (b.y + H / 2) + ' ' + x2 + ',' + (b.y + H / 2); }
      var p = svg('path', { d: d, class: 'pl-edge', 'data-s': e.source, 'data-t': e.target }, root); edgeEls.push(p);
    });
    var nodeEls = {};
    function focusNode(id, on) {
      var rel = {}; if (on) { rel[id] = 1; up[id].concat(down[id]).forEach(function (x) { rel[x] = 1; }); }
      edgeEls.forEach(function (p) { p.setAttribute('class', 'pl-edge' + (on && (p.getAttribute('data-s') === id || p.getAttribute('data-t') === id) ? ' pl-edge--on' : '')); });
      Object.keys(nodeEls).forEach(function (k) { nodeEls[k].setAttribute('class', 'pl-node' + (on && !rel[k] ? ' pl-node--dim' : '')); });
      if (!on) { tip.hidden = true; return; }
      var n = N[id], ps = pos[id];
      UI.replace(tip, h('strong', { text: n.label }), h('div', { text: (KIND_TEXT[n.kind] || n.kind) + ' · ' + (n.domain || 'shared across domains') + (n.materialized ? ' · ' + n.materialized : '') }),
        h('div', { class: 'pb-muted', text: up[id].length + ' upstream, ' + down[id].length + ' downstream' }));
      tip.hidden = false;
      tip.style.left = Math.max(0, Math.min(ps.x + W / 2 - 100 - scroll.scrollLeft, scroll.clientWidth - 220)) + 'px';
      tip.style.top = (ps.y + H + 6) + 'px';
    }
    lin.nodes.forEach(function (n) {
      var ps = pos[n.id], dom = n.domain || 'shared';
      var g = svg('g', { class: 'pl-node', tabindex: '0', role: 'img', 'aria-label': n.label + ': ' + (KIND_TEXT[n.kind] || n.kind) + ', ' + (n.domain ? n.domain + ' domain' : 'shared') + ', ' + up[n.id].length + ' upstream and ' + down[n.id].length + ' downstream' }, root);
      svg('rect', { x: ps.x, y: ps.y, width: W, height: H, rx: 4, class: 'pl-bg', fill: 'var(--color-surface-alt)', stroke: 'var(--color-border)' }, g);
      svg('rect', { x: ps.x, y: ps.y, width: 6, height: H, rx: 2, class: 'pl-fill--' + dom }, g);
      var t = svg('text', { x: ps.x + 12, y: ps.y + 16 }, g); t.textContent = n.label;
      g.addEventListener('mouseenter', function () { focusNode(n.id, true); }); g.addEventListener('mouseleave', function () { focusNode(n.id, false); });
      g.addEventListener('focus', function () { focusNode(n.id, true); }); g.addEventListener('blur', function () { focusNode(n.id, false); });
      g.addEventListener('keydown', function (e) { if (e.key === 'Escape') { focusNode(n.id, false); g.blur(); } });
      nodeEls[n.id] = g;
    });
    scroll.appendChild(root); wrap.appendChild(scroll); wrap.appendChild(tip);

    var legend = h('ul', { class: 'pl-legend', 'aria-label': 'Domain colours' }, DOMAINS.map(function (d) { return h('li', null, h('span', { class: 'pl-swatch pl-swatch--' + d }), d === 'shared' ? 'Shared (no domain)' : human(d)); }));
    var rowsT = lin.nodes.map(function (n) {
      return { name: n.label, layer: n.layer, kind: KIND_TEXT[n.kind] || n.kind, domain: n.domain || 'shared', materialized: n.materialized || '', up: up[n.id].map(function (i) { return N[i].label; }).join(', '), down: down[n.id].length };
    });
    var table = UI.table({
      caption: 'Lineage as a table: ' + lin.nodes.length + ' nodes and ' + lin.edges.length + ' edges',
      columns: [{ key: 'name', label: 'Node' }, { key: 'layer', label: 'Layer' }, { key: 'kind', label: 'Kind' }, { key: 'domain', label: 'Domain' }, { key: 'materialized', label: 'Materialised' },
        { key: 'up', label: 'Built from', sortable: false }, { key: 'down', label: 'Used by (count)', num: true }], rows: rowsT });
    var c = lin.counts || {};
    UI.replace(host,
      h('p', { class: 'pb-small pb-muted', text: 'Left to right: sources and seeds, silver staging, gold facts and dimensions, gold intermediate models, marts. Hover or tab to a box to highlight what it reads from and feeds. ' +
        Object.keys(c).map(function (k) { return c[k] + ' ' + k; }).join(', ') + '.' }),
      wrap, legend,
      h('details', { class: 'pb-details' }, h('summary', { text: 'Show the same graph as a table' }), table));
  }

  /* ---------- sections ---------- */
  function tile(UI, o) { return UI.kpiTile(o); }

  function healthTab(ctx, panel, d) {
    var UI = ctx.UI, h = UI.h, t = d.tests || {}, df = d.definitions || {}, ix = d.index || {}, gq = d.golden_questions || {};
    var failing = t.failing || [], tcount = (t.tests && t.tests.total) || 0;
    var okTests = (t.failing_count || 0) === 0, okDef = (df.gaps || 0) === 0, okIdx = !!ix.present;
    var overall = okTests && okDef && okIdx;
    var tbs = t.tests && t.tests.by_status ? t.tests.by_status : {};
    var parts = [];
    parts.push(h('div', { class: 'kpi-row' },
      tile(UI, { label: 'Data tests', value: UI.fmt.number(tcount), delta: { text: (okTests ? '✔ 0 failing' : '✖ ' + t.failing_count + ' failing'), tone: okTests ? 'good' : 'bad' }, period: 'Last build ' + (t.generated_at || '').slice(0, 10) }),
      tile(UI, { label: 'Definition coverage', value: UI.fmt.number(df.coverage_pct, 1) + '%', delta: { text: df.gaps ? '✖ ' + df.gaps + ' gaps' : '✔ no gaps', tone: df.gaps ? 'bad' : 'good' }, period: UI.fmt.number(df.columns_in_scope) + ' columns in ' + df.models_in_scope + ' models' }),
      tile(UI, { label: 'Golden questions', value: UI.fmt.number(gq.total), period: (gq.files || []).length + ' files of checked answers' }),
      tile(UI, { label: 'Query tools', value: UI.fmt.number((d.tools || []).length), delta: { text: ix.present ? '✔ search index built' : '✖ search index missing', tone: ix.present ? 'good' : 'bad' }, period: 'Read-only, aggregates only' })));
    if (!overall) parts.push(UI.banner({ tone: 'warning', title: 'Something needs attention.', text: 'Data tests: ' + (okTests ? 'no failures' : failing.length + ' failing') + '. Definitions: ' + (okDef ? 'no gaps' : df.gaps + ' gaps') + '. Search index: ' + (okIdx ? 'built' : 'missing') + '.' }));

    /* dbt tests */
    var stRows = Object.keys(tbs).map(function (k) { return { status: k, count: tbs[k] }; });
    var allBy = t.by_status || {};
    var tcard = UI.chartCard({ title: 'Data tests', takeaway: okTests ? 'Every test passed in the last build.' : t.failing_count + ' tests failed in the last build.', sub: 'Last build ' + (t.generated_at || 'unknown').replace('T', ' ').slice(0, 16) + (t.elapsed_seconds !== undefined ? ', ' + UI.fmt.number(t.elapsed_seconds, 1) + ' s' : '') + '.', titleLevel: 'h2' });
    tcard.body.appendChild(UI.table({ caption: 'Tests by status', sort: null, columns: [{ key: 'status', label: 'Status', sortable: false, render: function (r) { return h('span', { class: 'pb-tag ' + (r.status === 'pass' ? 'pb-tag--good' : 'pb-tag--bad'), text: (r.status === 'pass' ? '✔ ' : '✖ ') + r.status }); } }, { key: 'count', label: 'Tests', num: true, sortable: false, format: function (v) { return UI.fmt.number(v); } }], rows: stRows }));
    tcard.body.appendChild(h('p', { class: 'pb-small pb-muted', text: 'The build ran ' + Object.keys(allBy).map(function (k) { return allBy[k] + ' ' + k; }).join(' and ') + ' nodes (models and tests together).' }));
    if (failing.length) tcard.body.appendChild(h('div', null, h('p', { class: 'pb-h3', text: 'Failing tests' }), h('ul', { class: 'pb-small' }, failing.map(function (f) { return h('li', { text: typeof f === 'string' ? f : (f.name || f.unique_id || JSON.stringify(f)) }); }))));
    if ((t.warnings || []).length) tcard.body.appendChild(h('ul', { class: 'pb-small' }, t.warnings.map(function (w) { return h('li', { text: typeof w === 'string' ? w : JSON.stringify(w) }); })));
    /* definitions */
    var dcard = UI.chartCard({ title: 'Data-definition coverage', takeaway: UI.fmt.number(df.coverage_pct, 1) + '% of columns have a description, type and meaning' + (df.gaps ? '; ' + df.gaps + ' gaps remain.' : '; no gaps.'), sub: 'Every silver and gold column is checked.', titleLevel: 'h2' });
    dcard.body.appendChild(h('progress', { class: 'pl-bar', max: '100', value: String(Math.max(0, Math.min(100, Number(df.coverage_pct) || 0))), 'aria-label': 'Coverage ' + UI.fmt.number(df.coverage_pct, 1) + ' percent' }));
    dcard.body.appendChild(h('p', { class: 'pb-small', text: UI.fmt.number(df.checks) + ' checks over ' + UI.fmt.number(df.columns_in_scope) + ' columns in ' + df.models_in_scope + ' models; ' + df.gaps + ' gaps.' }));
    if ((df.first_gaps || []).length) dcard.body.appendChild(h('ul', { class: 'pb-small' }, df.first_gaps.map(function (g) { return h('li', { text: typeof g === 'string' ? g : JSON.stringify(g) }); })));
    parts.push(h('div', { class: 'grid-2' }, tcard.card, dcard.card));

    /* index + golden */
    var icard = UI.chartCard({ title: 'Search index', takeaway: ix.present ? 'Search over business definitions and products is available.' : null, sub: ix.present ? 'Built ' + String(ix.built_at).replace('T', ' ').slice(0, 16) + '.' : 'Not built.', titleLevel: 'h2' });
    if (ix.present) {
      icard.body.appendChild(h('p', { class: 'pb-small', text: 'Embeddings: ' + ix.embedding_backend + ' / ' + ix.embedding_model + '.' }));
      icard.body.appendChild(UI.table({ caption: 'Indexed corpora', sort: null, columns: [{ key: 'name', label: 'Corpus', sortable: false }, { key: 'count', label: 'Entries', num: true, sortable: false, format: function (v) { return UI.fmt.number(v); } }, { key: 'built_at', label: 'Built', sortable: false }],
        rows: Object.keys(ix.corpora || {}).map(function (k) { return { name: k, count: ix.corpora[k].count, built_at: ix.corpora[k].built_at }; }) }));
    } else icard.body.appendChild(UI.empty('The search index is not built', 'Search over business definitions and products is unavailable until it is built.'));
    var gcard = UI.chartCard({ title: 'Golden questions', takeaway: UI.fmt.number(gq.total) + ' question and answer pairs check that the numbers stay right.', titleLevel: 'h2' });
    gcard.body.appendChild(UI.table({ caption: 'Golden questions per file', sort: null, columns: [{ key: 'area', label: 'Area', sortable: false }, { key: 'questions', label: 'Questions', num: true, sortable: false }, { key: 'file', label: 'File', sortable: false, render: function (r) { return h('code', { class: 'pb-mono', text: r.file }); } }], rows: gq.files || [] }));
    parts.push(h('div', { class: 'grid-2' }, icard.card, gcard.card));
    UI.replace.apply(null, [panel].concat(parts)); panel.classList.add('pb-stack');
  }

  function manifestTab(ctx, panel, d) {
    var UI = ctx.UI, h = UI.h, m = d.data_manifest;
    if (!m) { UI.replace(panel, UI.empty('No data manifest', 'The manifest file is missing.')); return; }
    var dr = m.date_range || {}, rc = m.row_counts || {};
    UI.replace(panel,
      UI.banner({ tone: m.contains_real_hm_data ? 'info' : 'warning', title: m.contains_real_hm_data ? 'Real data.' : 'Synthetic sample only.',
        text: m.contains_real_hm_data ? 'This manifest describes real transaction data.' : 'This manifest describes generated data (' + (m.generator || 'generator') + '). There is no real-data snapshot yet, so nothing here says anything about real shoppers.' }),
      h('p', { class: 'pb-small', text: 'Date range ' + dr.min + ' to ' + dr.max + ' (frozen "today": ' + dr.as_of + '). Source: ' + m.source + '.' }),
      UI.table({ caption: 'Data files', sort: null, columns: [
        { key: 'file', label: 'File' }, { key: 'rows', label: 'Rows', num: true, format: function (v) { return UI.fmt.number(v); } },
        { key: 'bytes', label: 'Size (bytes)', num: true, format: function (v) { return UI.fmt.number(v); } },
        { key: 'hash_prefix', label: 'Hash (first 12 characters)', render: function (r) { return h('code', { class: 'pb-mono', text: r.hash_prefix }); } }], rows: m.files || [] }),
      h('p', { class: 'pb-small pb-muted', text: 'Row counts: ' + Object.keys(rc).map(function (k) { return UI.fmt.number(rc[k]) + ' ' + k; }).join(', ') + '. Hash prefixes identify the exact file version; the full hash is not shown.' }));
    panel.classList.add('pb-stack');
  }

  function toolsTab(ctx, panel, d) {
    var UI = ctx.UI, h = UI.h;
    UI.replace(panel, h('p', { class: 'pb-small pb-muted', text: 'The query tools behind the analysis workflows and the Question board. All are read-only and return aggregates only.' }),
      UI.table({ caption: (d.tools || []).length + ' tools', columns: [{ key: 'name', label: 'Tool', render: function (r) { return h('code', { class: 'pb-mono', text: r.name }); }, sortValue: function (r) { return r.name; } }, { key: 'description', label: 'What it does', sortable: false }], rows: d.tools || [] }));
    panel.classList.add('pb-stack');
  }

  window.Pages.platform = {
    title: 'Platform',
    purpose: 'Is the data platform healthy? Tests, definitions, lineage, data files and tools in one place.',
    filters: [],
    load: function (ctx, el) {
      var UI = ctx.UI, h = UI.h;
      el.classList.add('pb-stack');
      return ctx.Api.get('/api/platform').then(function (r) {
        if (!ctx.isCurrent()) return;
        var d = r.data, meta = r.meta || {}, t = d.tests || {}, df = d.definitions || {};
        ctx.setMeta(meta);
        var tcount = (t.tests && t.tests.total) || 0, when = (t.generated_at || '').slice(0, 10);
        ctx.setHeadline(((t.failing_count || 0) === 0 ? 'All ' + UI.fmt.number(tcount) + ' data tests passed in the last build' : t.failing_count + ' of ' + UI.fmt.number(tcount) + ' data tests failed in the last build') +
          (when ? ' on ' + when : '') + ', and definitions cover ' + UI.fmt.number(df.coverage_pct, 1) + '% of ' + UI.fmt.number(df.columns_in_scope) + ' columns' + (df.gaps ? ' with ' + df.gaps + ' gaps.' : ' with no gaps.'));
        UI.replace(el,
          UI.tabs({ label: 'Platform sections', tabs: [
            { id: 'health', label: 'Health', render: function (p) { healthTab(ctx, p, d); } },
            { id: 'lineage', label: 'Lineage', render: function (p) { if (!d.lineage || !d.lineage.nodes.length) UI.replace(p, UI.empty('No lineage', 'The build manifest is missing.')); else drawLineage(ctx, p, d.lineage); } },
            { id: 'data', label: 'Data files', render: function (p) { manifestTab(ctx, p, d); } },
            { id: 'tools', label: 'Tools (' + (d.tools || []).length + ')', render: function (p) { toolsTab(ctx, p, d); } }
          ] }),
          UI.footnote({ dataThrough: meta.data_through, text: 'Platform facts come from the last data build, the definition check, the data manifest and the search index files.' }));
      });
    }
  };
})();
