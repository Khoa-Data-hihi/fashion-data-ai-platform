/* Page module: Customers (v0.2 layout). Segment panels (GET /api/customers/segments) and cohort retention
   (GET /api/customers/cohort). Every number is shown as the API gives it; segment rows are never added up (the
   "All customers" figures are the API's total row). The page only picks the segment with the most active customers
   and the one with the highest repeat rate to name them in the headline. */
(function () {
  'use strict';
  window.Pages = window.Pages || {};
  var DIM = { age_band: 'Age band', club_member_status: 'Club member status', fashion_news_frequency: 'Fashion news frequency', preferred_channel: 'Preferred channel' };
  var CHANNEL_NOTE = 'Store and online are read from a channel code that is assumed and not confirmed yet.';
  var SVGNS = 'http://www.w3.org/2000/svg';

  /* wide tables scroll inside their box: make the box reachable by keyboard */
  function focusable(wrap, label) { wrap.setAttribute('tabindex', '0'); wrap.setAttribute('role', 'region'); wrap.setAttribute('aria-label', label); return wrap; }
  /* data values such as "ACTIVE" or "Regularly" are shown in sentence case */
  function nice(v) { v = String(v === null || v === undefined ? '' : v).replace(/_/g, ' '); return v === v.toUpperCase() ? v.charAt(0) + v.slice(1).toLowerCase() : v.charAt(0).toUpperCase() + v.slice(1); }
  function lower(s) { return s ? s.charAt(0).toLowerCase() + s.slice(1) : s; }
  function channelNote(meta) {
    return ((meta && meta.caveats) || []).filter(function (c) { return typeof c === 'string' && /channel/i.test(c); })[0] || CHANNEL_NOTE;
  }
  /* independent section: skeleton, then render(response) or an error with Retry */
  function section(ctx, host, path, render) {
    var UI = ctx.UI;
    function run(fresh) {
      UI.replace(host, UI.skeleton(3));
      return ctx.Api.get(path, null, { fresh: fresh }).then(function (r) { if (ctx.isCurrent()) render(r); },
        function (err) { if (ctx.isCurrent()) UI.replace(host, UI.error(err, function () { run(true); })); });
    }
    return run(false);
  }
  function pickMax(rows, key) {
    var best = null;
    rows.forEach(function (r) { if (r[key] !== null && r[key] !== undefined && (!best || r[key] > best[key])) best = r; });
    return best;
  }

  /* ---------- segments ---------- */
  function renderSegments(ctx, host, res) {
    var UI = ctx.UI, h = UI.h, d = res.data, meta = res.meta || {};
    var mode = 'ltd', kpis = h('div'), panels = h('div', { class: 'pa-seg-panels' });
    var labels = { ltd: 'Life to date', month: 'Last complete month (' + d.periods.month + ')' };
    var mlabel = {};
    (d.metrics || []).forEach(function (m) { mlabel[m.id] = m.label; });
    function ml(id, fallback) { return mlabel[id] || fallback; }
    var buttons = ['ltd', 'month'].map(function (k) {
      return h('button', { type: 'button', 'data-period': k, onclick: function () { mode = k; draw(); } }, labels[k]);
    });
    function headline() {
      var age = d.dimensions.filter(function (x) { return x.id === 'age_band'; })[0] || d.dimensions[0];
      if (!age) return '';
      var rows = age[mode] || [], big = pickMax(rows, 'active_customers'), rep = pickMax(rows, 'repeat_rate');
      if (!big) return '';
      var when = mode === 'ltd' ? 'Life to date' : 'In ' + d.periods.month;
      var dn = lower(DIM[age.id] || 'segment');
      var text = when + ', the ' + nice(big.value) + ' ' + dn + ' had the most active customers (' + UI.fmt.number(big.active_customers) + ')';
      if (rep && rep !== big) text += ', while ' + nice(rep.value) + ' had the highest repeat rate (' + rep.display.repeat_rate + ')';
      else if (rep) text += ' and the highest repeat rate (' + rep.display.repeat_rate + ')';
      return text + '.';
    }
    function draw() {
      buttons.forEach(function (b) { b.setAttribute('aria-pressed', b.getAttribute('data-period') === mode ? 'true' : 'false'); });
      ctx.setHeadline(headline());
      var total = d.total[mode] || {}, disp = total.display || {}, cards = [], charts = [];
      var period = mode === 'ltd' ? 'Life to date, all customers' : 'Month ' + d.periods.month + ', all customers';
      UI.replace(kpis, h('div', { class: 'kpi-row' },
        UI.kpiTile({ label: ml('active_customers', 'Active customers'), value: UI.fmt.number(total.active_customers), period: period }),
        UI.kpiTile({ label: ml('repeat_rate', 'Repeat rate'), value: disp.repeat_rate, period: period }),
        UI.kpiTile({ label: ml('new_share', 'New customer share'), value: disp.new_share, period: period }),
        UI.kpiTile({ label: ml('omnichannel_share', 'Omnichannel share'), value: disp.omnichannel_share, period: period, caveats: [{ text: 'channel mapping assumed' }] })));
      d.dimensions.forEach(function (dim) {
        var rows = dim[mode] || [], name = DIM[dim.id] || nice(dim.id);
        var big = pickMax(rows, 'active_customers');
        var card = UI.chartCard({ title: 'By ' + name.toLowerCase(), takeaway: big ? 'Most active customers: ' + nice(big.value) + ' (' + UI.fmt.number(big.active_customers) + ').' : null,
          sub: 'Active customers, ' + labels[mode].toLowerCase() + '.' });
        card.card.setAttribute('data-dim', dim.id);
        if (dim.id === 'preferred_channel') card.card.insertBefore(h('div', { class: 'pa-chips' }, UI.caveatChip('', channelNote(meta))), card.body);
        cards.push(card.card);
        if (!rows.length) { UI.replace(card.body, UI.empty('No segments', 'No rows for ' + labels[mode].toLowerCase() + '.')); return; }
        function share(key) { return { key: key, label: ml(key, key), num: true, format: function (v, r) { return r.display[key]; } }; }
        card.card.appendChild(UI.details({ summary: 'Rates per segment' }, focusable(UI.table({
          caption: name + ': rates per segment (' + labels[mode].toLowerCase() + ')',
          columns: [{ key: 'value', label: 'Segment', format: function (v) { return nice(v); } },
            { key: 'active_customers', label: ml('active_customers', 'Active customers'), num: true, format: function (v) { return UI.fmt.number(v); } },
            share('repeat_rate'), share('new_share'), share('omnichannel_share')],
          rows: rows
        }), name + ' table')));
        charts.push([card.body, rows, name]);
      });
      UI.replace(panels, cards);
      charts.forEach(function (c) {
        ctx.Charts.bar(c[0], c[1].map(function (r) { return { label: nice(r.value), value: r.active_customers }; }),
          { format: 'int', unit: 'customers', sort: false, title: 'Active customers by ' + c[2].toLowerCase() + ', ' + labels[mode].toLowerCase(), categoryLabel: c[2] });
      });
    }
    UI.replace(host,
      h('div', { class: 'pa-seg', role: 'group', 'aria-label': 'Segment period' }, buttons),
      kpis, panels,
      UI.details({ summary: 'What the rates mean' },
        h('ul', { class: 'pa-list' },
          h('li', { text: 'Repeat rate: repeat customers as a share of the segment’s active customers.' }),
          h('li', { text: 'New customer share: new customers as a share of active customers. The data starts on 2018-09-20, so first purchases before 2019-03-01 are not counted as new.' }),
          h('li', { text: 'Omnichannel share: share of active customers who bought both in store and online.' }),
          h('li', { text: 'Segments are separate views of the same customers: the "all customers" figures come with the data, not from adding the rows.' }))));
    draw();
  }

  /* ---------- cohort heatmap ---------- */
  var hatchSeq = 0;
  function svgEl(tag, attrs) {
    var e = document.createElementNS(SVGNS, tag);
    Object.keys(attrs).forEach(function (k) { e.setAttribute(k, attrs[k]); });
    return e;
  }
  /* The chart library has no "partial" style: hatch partial cells and mark them in the data table.
     Re-applied whenever the library redraws (resize). */
  function decorate(host, partial, rowLabels, colLabels) {
    var svg = host.querySelector('svg');
    if (svg && !svg.querySelector('.pa-hatch')) {
      var id = 'pa-hatch-' + (++hatchSeq);
      var defs = svgEl('defs', {}), pat = svgEl('pattern', { id: id, patternUnits: 'userSpaceOnUse', width: '6', height: '6', patternTransform: 'rotate(45)' });
      pat.appendChild(svgEl('line', { x1: '0', y1: '0', x2: '0', y2: '6', class: 'pa-hatch-line' }));
      defs.appendChild(pat); svg.insertBefore(defs, svg.firstChild);
      Array.prototype.forEach.call(svg.querySelectorAll('rect.chart__mark'), function (rect) {
        var label = rect.getAttribute('aria-label') || '';
        var hit = partial.some(function (p) { return label.indexOf(rowLabels[p[0]] + ', ' + colLabels[p[1]] + ':') === 0; });
        if (!hit) return;
        var over = svgEl('rect', { class: 'pa-hatch', fill: 'url(#' + id + ')', 'aria-hidden': 'true' });
        ['x', 'y', 'width', 'height', 'rx'].forEach(function (k) { over.setAttribute(k, rect.getAttribute(k)); });
        rect.setAttribute('aria-label', label + ' (partial month)');
        rect.parentNode.insertBefore(over, rect.nextSibling);
      });
    }
    var trs = host.querySelectorAll('.chart__table tbody tr');
    partial.forEach(function (p) {
      var cell = trs[p[0]] && trs[p[0]].children[p[1] + 1];
      if (cell && cell.textContent.indexOf('partial') < 0) cell.textContent += ' (partial)';
    });
  }

  function renderCohort(ctx, host, res) {
    var UI = ctx.UI, h = UI.h, d = res.data;
    if (!d.cohorts || !d.cohorts.length) { UI.replace(host, UI.empty('No cohorts', 'There are no cohort rows yet.')); return; }
    var months = d.months, partial = [];
    var rowLabels = d.cohorts.map(function (c) { return c.cohort_month + ' (n=' + c.cohort_size + ')' + (c.is_partial ? ' partial' : ''); });
    var colLabels = months.map(function (m) { return 'M' + m; });
    var matrix = d.cohorts.map(function (c, i) {
      var by = {};
      c.cells.forEach(function (x) { by[x.months_since_first] = x; });
      return months.map(function (m, j) {
        var x = by[m]; if (!x) return null;
        if (x.is_partial || c.is_partial) partial.push([i, j]);
        return x.retention;
      });
    });
    /* M1 of the largest complete cohort, read from the API cells, for the takeaway */
    var big = null;
    d.cohorts.forEach(function (c) { if (!c.is_partial && (!big || c.cohort_size > big.cohort_size)) big = c; });
    var m1 = big ? big.cells.filter(function (x) { return x.months_since_first === 1 && !x.is_partial; })[0] : null;
    var card = UI.chartCard({ title: 'Do new customers come back?',
      takeaway: m1 ? 'In the largest cohort (' + big.cohort_month + ', ' + UI.fmt.number(big.cohort_size) + ' customers), ' + UI.fmt.percent(m1.retention, { dp: 0 }) + ' bought again in the month after their first purchase.' : null,
      sub: 'Rows: month of first purchase (n = customers). Columns: months since then (M0 = first month). Darker = more come back.' });
    var chartHost = h('div', { 'data-cohort': '1' });
    card.body.appendChild(chartHost);
    card.card.appendChild(h('p', { class: 'chart-card__note' }, h('span', { class: 'pa-legend-swatch', 'aria-hidden': 'true' }), 'Hatched = partial: that month is not finished at the data date, so do not read it as a drop. A dash = not reached yet.'));
    UI.replace(host, card.card,
      UI.details({ summary: 'How to read retention' },
        h('p', { class: 'prose', text: 'Retention = active customers in month k / cohort size, where the cohort is everyone whose first purchase was in that month. Read a row left to right to see how one group comes back; read a column to compare groups at the same age. M0 is 100% by definition.' })));
    ctx.Charts.heatmap(chartHost, matrix, { rows: rowLabels, cols: colLabels, format: function (v) { return UI.fmt.percent(v, { dp: 0 }); }, min: 0, max: 1, rowTitle: 'First purchase month', colTitle: 'Months since first purchase', title: 'Cohort retention' });
    decorate(chartHost, partial, rowLabels, colLabels);
    new MutationObserver(function () { decorate(chartHost, partial, rowLabels, colLabels); }).observe(chartHost, { childList: true, subtree: true });
  }

  window.Pages['customers'] = {
    title: 'Customers',
    purpose: 'Who is buying, how segments differ, and whether new customers come back.',
    filters: [],
    load: function (ctx, el) {
      var UI = ctx.UI, h = UI.h;
      var seg = h('div', { class: 'page-body__content' }), coh = h('div', { class: 'page-body__content' });
      /* both sections send data notes: show them together in the one panel */
      var first = null, notes = [];
      function addMeta(meta) {
        meta = meta || {};
        if (!first) first = meta;
        (meta.caveats || []).forEach(function (c) { if (notes.indexOf(c) < 0) notes.push(c); });
        ctx.setMeta(Object.assign({}, first, { caveats: notes.slice() }));
      }
      UI.replace(el, seg, coh,
        UI.footnote({ text: 'Metrics: active customers, repeat rate, new customer share, omnichannel share and monthly cohorts. Customers appear only as totals per group.' }));
      section(ctx, seg, '/api/customers/segments', function (r) { addMeta(r.meta); renderSegments(ctx, seg, r); });
      section(ctx, coh, '/api/customers/cohort', function (r) { addMeta(r.meta); renderCohort(ctx, coh, r); });
    }
  };
})();
