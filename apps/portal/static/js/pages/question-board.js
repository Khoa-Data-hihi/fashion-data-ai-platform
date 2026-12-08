/* Page module: Question board (v0.2 layout, see docs/design/ui-guidelines.md section 12).
   "Why did X change between two periods?" along a question tree: headline naming the largest driver, three tiles
   (base, comparison, change), the KPI split waterfall as the proof, one card per branch with its contribution chart and
   drill-down. Data: GET /api/questions/trees, GET /api/questions/run. Numbers are formatted, never computed; the page
   only picks the largest driver (by the API's explains_pct) to name it in the headline. */
(function () {
  'use strict';
  window.Pages = window.Pages || {};

  function human(s) { s = String(s || '').replace(/_/g, ' '); return s.charAt(0).toUpperCase() + s.slice(1); }
  function lower(s) { return s ? s.charAt(0).toLowerCase() + s.slice(1) : s; }
  /* backend sentences may still name the metric by id ("'online_share' is ratio"): show the label instead */
  function plain(text, info) {
    var t = String(text || '');
    if (info && info.id && info.label) t = t.split("'" + info.id + "'").join(info.label).split(info.id).join(lower(info.label));
    return t.replace(/\banalyze_rca\b/g, 'the change analysis').replace(/\bdaily mart\b/g, 'daily data');
  }

  /* number formatting by metric unit (display only) */
  function numFmt(UI, info, signed) {
    var unit = (info && info.unit) || '';
    return function (v) {
      if (v === null || v === undefined) return UI.fmt.nil;
      var s;
      if (unit === '%') s = UI.fmt.percent(Math.abs(v), { dp: 1 });
      else s = UI.fmt.number(Math.abs(v), Number.isInteger(v) ? 0 : 2);
      if (!signed) return (v < 0 ? '−' : '') + s;
      return (v > 0 ? '+' : v < 0 ? '−' : '') + s;
    };
  }
  function ppFmt(UI, plainSign) {
    return function (v) { if (plainSign) return UI.fmt.number(Math.abs(v) * 100, 2) + ' pp'; return (v > 0 ? '+' : v < 0 ? '−' : '') + UI.fmt.number(Math.abs(v) * 100, 2) + ' pp'; };
  }
  function pct(UI, v) { return UI.fmt.number(v, 1) + '%'; }

  var HOW_TO_READ = [
    ['What "explains 80%" means', 'A segment explains 80% of the change when its own movement is four fifths of the total movement between the two periods. It says where the change happened, not why it happened.'],
    ['More than 100%, or negative', 'If the top segment explains 150%, other segments moved the opposite way and offset it. The segments still add up to 100% of the change when the metric is additive; a negative share means that segment pushed against the change.'],
    ['Additive and non-additive metrics', 'Sales and units are additive: parts add up to the total, so the split is exact. Customer counts, shares and concentration are not additive (one customer can sit in two segments), so the numbers are read one segment at a time and may not add up.'],
    ['Mix versus rate', 'For a ratio such as online share, the change in a segment is split into a rate effect (its own ratio moved) and a mix effect (its weight in the total moved). The two add up exactly to the segment effect.'],
    ['Not causal', 'The board shows which segments moved. It does not prove the cause; check the context before acting.']
  ];

  /* "Sales (price index) fell 6.6% from 2020-W37 to 2020-W38; the largest driver was items per visit, which explains 83.7% of the change." */
  function headline(UI, d, info) {
    var t = d.total_change || {}, isPct = info.unit === '%';
    var dir = t.abs > 0 ? 'rose' : t.abs < 0 ? 'fell' : 'did not change';
    var size = isPct && t.change_points !== undefined && t.change_points !== null ? UI.fmt.number(Math.abs(t.change_points), 1) + ' percentage points'
      : t.pct !== null && t.pct !== undefined ? UI.fmt.number(Math.abs(t.pct), 1) + '%' : '';
    var text = (info.label || human(d.metric)) + ' ' + dir + (t.abs && size ? ' ' + size : '') + ' from ' + d.p1.period + ' to ' + d.p2.period;
    var k = d.kpi_split, top = null;
    if (k && k.applicable) {
      (k.drivers || []).forEach(function (x) { if (!top || Math.abs(x.explains_pct) > Math.abs(top.explains_pct)) top = x; });
      if (top) return text + '; the largest driver was ' + lower(human(top.driver)) + ', which explains ' + pct(UI, top.explains_pct) + ' of the change.';
    }
    var best = null;
    (d.branches || []).forEach(function (b) { if (b.top_drivers && b.top_drivers[0] && (!best || b.explains_pct > best.explains_pct)) best = b; });
    if (best) return text + '; the largest single segment was ' + best.top_drivers[0].value + ' (' + lower(human(best.dimension)) + '), which explains ' + pct(UI, best.explains_pct) + ' of the change.';
    return text + '.';
  }

  /* ---------- result rendering ---------- */
  function totalTiles(ctx, d, info) {
    var UI = ctx.UI, t = d.total_change, f = numFmt(UI, info, false), isPct = info.unit === '%';
    var unit = info.unit === '%' || info.unit === 'price index' ? '' : info.unit;
    var dl = isPct && t.change_points !== undefined && t.change_points !== null
      ? UI.fmt.delta(t.change_points, { kind: 'points', dp: 1 })
      : UI.fmt.delta(t.pct === null || t.pct === undefined ? null : t.pct, { kind: 'number', dp: 1 });
    var deltaText = isPct ? dl : { text: dl.text + (dl.text === UI.fmt.nil ? '' : '%'), tone: dl.tone };
    var priceIdx = info.unit === 'price index' ? ', price index' : '';
    return UI.h('div', { class: 'kpi-row' },
      UI.kpiTile({ label: 'Base period, ' + d.p1.period, value: f(t.p1), unit: unit, period: d.p1.period_start + ' to ' + d.p1.period_end + priceIdx }),
      UI.kpiTile({ label: 'Comparison period, ' + d.p2.period, value: f(t.p2), unit: unit, period: d.p2.period_start + ' to ' + d.p2.period_end + priceIdx }),
      UI.kpiTile({ label: 'Change', value: isPct ? ((t.change_points > 0 ? '+' : t.change_points < 0 ? '−' : '') + UI.fmt.number(Math.abs(t.change_points), 1)) : numFmt(UI, info, true)(t.abs), unit: isPct ? 'pp' : unit,
        delta: deltaText, compare: 'vs ' + d.p1.period, period: d.p1.period + ' to ' + d.p2.period + priceIdx, status: info.status }));
  }

  function kpiSplit(ctx, d, info) {
    var UI = ctx.UI, h = UI.h, k = d.kpi_split;
    var applicable = k && k.applicable;
    var card = UI.chartCard({
      title: 'What the total change is made of',
      takeaway: applicable ? 'Contributions add up to the total change.' : null,
      sub: info.label + ', ' + d.p1.period + ' to ' + d.p2.period + '.'
    });
    if (!applicable) {
      card.body.appendChild(UI.empty('No driver split for this metric', plain((k && k.reason) || 'This metric is not a product of simple drivers, so the question is answered by the segment branches below.', info)));
      return card.card;
    }
    var steps = k.drivers.map(function (x) { return { label: human(x.driver), value: x.contribution }; });
    var host = h('div', { 'data-role': 'waterfall' });
    card.body.appendChild(host);
    ctx.Charts.waterfall(host, { start: { label: d.p1.period, value: d.total_change.p1 }, steps: steps, end: { label: d.p2.period, value: d.total_change.p2 } },
      { format: info.unit === '%' ? function (v) { return UI.fmt.percent(v, { dp: 1 }); } : 'dec2', unit: info.unit, baseline: 'data',
        title: 'Contribution of each driver to the change in ' + info.label });
    card.body.appendChild(UI.details({ summary: 'Drivers as a table, and the method' },
      UI.table({
        caption: 'Drivers of the change (' + d.p1.period + ' to ' + d.p2.period + ')', rowHeader: true, sort: null,
        columns: [
          { key: 'driver', label: 'Driver', sortable: false, format: function (v) { return human(v); } },
          { key: 'p1', label: d.p1.period, num: true, sortable: false, format: function (v) { return UI.fmt.number(v, v < 1 ? 4 : Number.isInteger(v) ? 0 : 2); } },
          { key: 'p2', label: d.p2.period, num: true, sortable: false, format: function (v) { return UI.fmt.number(v, v < 1 ? 4 : Number.isInteger(v) ? 0 : 2); } },
          { key: 'pct_change', label: 'Change of the driver', num: true, sortable: false, format: function (v) { return (v > 0 ? '+' : v < 0 ? '−' : '') + UI.fmt.number(Math.abs(v), 1) + '%'; } },
          { key: 'contribution', label: 'Contribution', num: true, sortable: false, format: function (v) { return numFmt(UI, info, true)(v); } },
          { key: 'explains_pct', label: 'Explains', num: true, sortable: false, format: function (v) { return pct(UI, v); } }
        ], rows: k.drivers }),
      h('p', { class: 'pb-small pb-muted', text: 'Method: ' + k.method + '. The drivers multiply to the metric: ' + human(k.identity).replace(/_/g, ' ') + '.' })));
    return card.card;
  }

  /* side card: the largest segment in each branch, linking to the branch card */
  function branchSummary(UI, d) {
    var h = UI.h;
    var items = (d.branches || []).filter(function (b) { return b.top_drivers && b.top_drivers[0]; });
    if (!items.length) return null;
    return h('section', { class: 'chart-card', 'aria-labelledby': 'qb-side' },
      h('h2', { class: 'chart-card__title', id: 'qb-side', text: 'Largest segment per branch' }),
      h('p', { class: 'chart-card__sub', text: 'Share of the total change each segment explains. Branches overlap: do not add them.' }),
      h('ul', { class: 'qb-sum' }, items.map(function (b) {
        return h('li', null, h('a', { href: '#qb-b-' + b.dimension, onclick: function (e) { e.preventDefault(); var t = document.getElementById('qb-b-' + b.dimension); if (t) { t.scrollIntoView({ block: 'start' }); t.focus({ preventScroll: true }); } } }, human(b.dimension)),
          h('span', { class: 'qb-sum__val', text: b.top_drivers[0].value + ', ' + pct(UI, b.explains_pct) }));
      })));
  }

  function branchCard(ctx, d, b, info, drill) {
    var UI = ctx.UI, h = UI.h, mix = b.kind === 'mix_vs_rate';
    var title = human(b.dimension), top = b.top_drivers[0];
    var card = UI.chartCard({ title: title, titleLevel: 'h3',
      takeaway: top ? top.value + ' explains ' + pct(UI, b.explains_pct) + ' of the change; the top 3 explain ' + pct(UI, b.explains_top3_pct) + '.' : null,
      sub: (b.exact ? 'Parts add up to the change.' : 'Parts overlap: they do not add up.') + (mix ? ' Split into mix and rate effects.' : '') });
    card.card.id = 'qb-b-' + b.dimension;
    card.card.setAttribute('tabindex', '-1');
    if (b.explains_pct > 100 || b.explains_top3_pct > 100) card.body.appendChild(h('p', { class: 'pb-small pb-muted', text: 'Above 100% means segments moving the other way offset part of this one.' }));
    if (b.note) card.body.appendChild(h('p', { class: 'pb-small qb-note', text: plain(b.note, info) }));
    if (b.caveat) card.body.appendChild(h('p', { class: 'pb-small qb-note', text: plain(b.caveat, info) }));
    var chartHost = h('div'); card.body.appendChild(chartHost);
    var f = mix ? ppFmt(UI, true) : numFmt(UI, info, false);
    var items = b.top_drivers.map(function (x) { return { label: String(x.value), value: mix ? x.effect : x.change }; });
    ctx.Charts.contribution(chartHost, items, { format: f, title: title + ': top drivers of the change', unit: mix ? 'percentage points of ' + lower(info.label) : info.unit, categoryLabel: title, valueLabels: true });
    if (mix && b.rate_effect_total !== undefined) {
      card.body.appendChild(h('p', { class: 'pb-small' },
        'Rate effect ' + ppFmt(UI)(b.rate_effect_total) + ' + mix effect ' + ppFmt(UI)(b.mix_effect_total) + ' = change of ' + ppFmt(UI)(b.delta_ratio) + ' (exact).'));
    }
    var cols = mix ? [
      { key: 'value', label: title, sortable: false },
      { key: 'rate_effect', label: 'Rate effect', num: true, sortable: false, format: ppFmt(UI) },
      { key: 'mix_effect', label: 'Mix effect', num: true, sortable: false, format: ppFmt(UI) },
      { key: 'effect', label: 'Total effect', num: true, sortable: false, format: ppFmt(UI) },
      { key: 'explains_pct', label: 'Explains', num: true, sortable: false, format: function (v) { return pct(UI, v); } }
    ] : [
      { key: 'value', label: title, sortable: false },
      { key: 'p1', label: d.p1.period, num: true, sortable: false, format: numFmt(UI, info, false) },
      { key: 'p2', label: d.p2.period, num: true, sortable: false, format: numFmt(UI, info, false) },
      { key: 'change', label: 'Change', num: true, sortable: false, format: numFmt(UI, info, true) },
      { key: 'explains_pct', label: 'Explains', num: true, sortable: false, format: function (v) { return pct(UI, v); } }
    ];
    var more = [UI.table({ caption: title + ': top drivers', columns: cols, rows: b.top_drivers })];
    if (drill && drill.length) more.push(h('p', { class: 'pb-h3', text: 'Drill-down along this tree' }), drillList(UI, drill, info));
    card.body.appendChild(UI.details({ summary: drill && drill.length ? 'Exact values and drill-down' : 'Exact values' }, more));
    return card.card;
  }

  function drillList(UI, drill, info) {
    var h = UI.h;
    return h('ol', { class: 'qb-drill' }, drill.map(function (s) {
      var scope = Object.keys(s.scope || {}).map(function (k) { return human(k) + ' = ' + s.scope[k]; }).join(', ') || 'whole business';
      var li = h('li', null, h('strong', { text: 'Step ' + s.depth + ': ' + human(s.dimension) }), ' within ' + scope + '. ' + (s.summary ? plain(s.summary, info) + '. ' : ''),
        'Change in scope: ' + numFmt(UI, info, true)(s.scope_change) + '.');
      if (s.explains_total_pct !== undefined && s.explains_total_pct !== null) li.appendChild(document.createTextNode(' Share of the total change explained at this step: ' + pct(UI, s.explains_total_pct) + '.'));
      if (s.segments_offset) li.appendChild(h('span', { class: 'pb-tag pb-tag--warn', text: 'Segments offset each other' }));
      if (s.untied_residual !== undefined && s.untied_residual !== null && Math.abs(s.untied_residual) > 1e-6) {
        li.appendChild(h('span', { class: 'pb-tag pb-tag--warn', text: 'Untied residual ' + numFmt(UI, info, true)(s.untied_residual) + ': part of the change is not tied to any segment' }));
      }
      return li;
    }));
  }

  function renderResult(ctx, host, r) {
    var UI = ctx.UI, h = UI.h, d = r.data, info = d.metric_info || {}, meta = r.meta || {};
    ctx.setMeta(meta);
    ctx.setHeadline(headline(UI, d, info));
    var parts = [];
    parts.push(h('div', { class: 'qb-question' },
      h('h2', { class: 'pb-h2', text: d.tree.question }),
      h('p', { class: 'pb-small pb-muted', text: info.label + ', ' + d.p1.period + ' to ' + d.p2.period + ' (' + (d.period_type === 'month' ? 'months' : 'weeks') + ')' })));
    parts.push(totalTiles(ctx, d, info));
    var side = branchSummary(UI, d);
    parts.push(side ? h('div', { class: 'grid-main' }, kpiSplit(ctx, d, info), h('div', { class: 'side-stack' }, side)) : kpiSplit(ctx, d, info));
    if (d.branches.length) parts.push(h('h2', { class: 'pb-h2', text: 'Where the change happened, branch by branch' }));
    var d1 = {};
    (d.drilldown || []).forEach(function (s) { (d1[s.dimension] = d1[s.dimension] || []).push(s); });
    if (d.branches.length) parts.push(h('div', { class: 'grid-2' }, d.branches.map(function (b) { return branchCard(ctx, d, b, info, d1[b.dimension]); })));
    var sk = d.skipped_dimensions || [];
    if (sk.length) {
      parts.push(h('section', { class: 'chart-card', 'aria-labelledby': 'qb-skip' },
        h('h2', { class: 'chart-card__title', id: 'qb-skip', text: 'Dimensions not split (' + sk.length + ')' }),
        h('p', { class: 'chart-card__takeaway', text: 'These parts are non-additive: the segment values do not add up to the total, so a split would give wrong shares. They are skipped on purpose, not missing.' }),
        h('ul', { class: 'pb-small qb-skip' }, sk.map(function (s) { return h('li', null, h('strong', { text: human(s.dimension) + ': ' }), plain(s.reason, info)); }))));
    }
    if (!d.branches.length && !sk.length) parts.push(UI.empty('No segment branches', 'This question returned no branches.'));
    parts.push(UI.details({ summary: 'How to read this page' },
      h('dl', { class: 'sc-def' }, HOW_TO_READ.map(function (p) { return [h('dt', { text: p[0] }), h('dd', { text: p[1] })]; })),
      d.stopped_because ? h('p', { class: 'pb-small' }, h('strong', { text: 'Why the drill-down stopped: ' }), plain(d.stopped_because, info)) : null));
    parts.push(UI.footnote({ period: d.p1.period + ' vs ' + d.p2.period, dataThrough: meta.data_through, priceIndex: info.unit === 'price index' }));
    UI.replace.apply(null, [host].concat(parts));
  }

  window.Pages['question-board'] = {
    title: 'Question board',
    purpose: 'Why did a number change? Pick a question, compare two periods and see which segments moved.',
    filters: [],
    load: function (ctx, el) {
      var UI = ctx.UI, h = UI.h, P = ctx.params || {};
      el.classList.add('pb-stack');
      return ctx.Api.get('/api/questions/trees').then(function (tr) {
        if (!ctx.isCurrent()) return;
        ctx.setMeta(tr.meta);
        var trees = tr.data.trees;
        var sel = P.tree && trees.filter(function (t) { return t.id === P.tree && t.runnable; })[0];
        var chosen = (sel || trees.filter(function (t) { return t.id === 'why_sales_changed' && t.runnable; })[0] || trees.filter(function (t) { return t.runnable; })[0] || {}).id;
        var result = h('div', { class: 'pb-stack', 'aria-live': 'polite' });
        var err = h('p', { class: 'pb-err', role: 'alert' });
        var ptSel = h('select', { id: 'qb-pt' }, h('option', { value: 'week', selected: P.period_type !== 'month' }, 'Week'), h('option', { value: 'month', selected: P.period_type === 'month' }, 'Month'));
        var p1 = h('input', { id: 'qb-p1', type: 'text', value: P.p1 || '', placeholder: 'Second-to-last', autocomplete: 'off', maxlength: '8', 'aria-describedby': 'qb-help' });
        var p2 = h('input', { id: 'qb-p2', type: 'text', value: P.p2 || '', placeholder: 'Last complete', autocomplete: 'off', maxlength: '8', 'aria-describedby': 'qb-help' });

        var radios = trees.map(function (t) {
          var rid = UI.uid('qb-tree');
          var inp = h('input', { type: 'radio', name: 'qb-tree', id: rid, value: t.id, checked: t.id === chosen, disabled: !t.runnable });
          var box = h('label', { class: 'qb-tree' + (t.runnable ? '' : ' qb-tree--off'), for: rid }, inp,
            h('span', null,
              h('span', { class: 'qb-tree__q', text: t.question }), h('br'),
              h('span', { class: 'qb-tree__meta', text: t.branches.length + ' branches' + (t.runnable ? '' : '. Not available: ' + plain(t.reason)) })));
          inp.addEventListener('change', function () { Array.prototype.forEach.call(el.querySelectorAll('.qb-tree'), function (x) { x.classList.toggle('qb-tree--on', x.querySelector('input').checked); }); });
          if (inp.checked) box.classList.add('qb-tree--on');
          return box;
        });

        function currentTree() { var c = el.querySelector('input[name="qb-tree"]:checked'); return c ? c.value : chosen; }
        var runBtn = h('button', { type: 'button', class: 'btn', text: 'Run question' });
        var seq = 0;
        function run() {
          var re = /^(\d{4}-W\d{2}|\d{4}-\d{2})$/, bad = null;
          [p1, p2].forEach(function (i) { if (i.value && !re.test(i.value.trim())) bad = i; });
          if (bad) { err.textContent = 'Use a period label like 2020-W37 (weeks) or 2020-08 (months), or leave the field empty for the default.'; bad.focus(); return; }
          err.textContent = '';
          var mine = ++seq;
          UI.replace(result, UI.skeleton(4));
          var params = { tree: currentTree(), period_type: ptSel.value, p1: p1.value.trim(), p2: p2.value.trim() };
          history.replaceState(null, '', '#/question-board?' + new URLSearchParams(Object.fromEntries(Object.entries(params).filter(function (e) { return e[1]; }))).toString());
          ctx.Api.get('/api/questions/run', params).then(function (r) {
            if (!ctx.isCurrent() || mine !== seq) return;
            renderResult(ctx, result, r);
          }, function (e) {
            if (!ctx.isCurrent() || mine !== seq) return;
            UI.replace(result, UI.error(e, run));
          });
        }
        runBtn.addEventListener('click', run);
        [p1, p2].forEach(function (i) { i.addEventListener('keydown', function (e) { if (e.key === 'Enter') { e.preventDefault(); run(); } }); });

        UI.replace(el,
          h('section', { class: 'pb-panel qb-picker', 'aria-labelledby': 'qb-pick' },
            h('h2', { class: 'pb-h3', id: 'qb-pick', text: 'Question' }),
            h('fieldset', { class: 'qb-trees' }, h('legend', { class: 'sr-only', text: 'Question tree' }), radios),
            h('div', { class: 'pb-form' },
              h('div', { class: 'pb-field' }, h('label', { for: 'qb-pt', text: 'Period type' }), ptSel),
              h('div', { class: 'pb-field' }, h('label', { for: 'qb-p1', text: 'Base period' }), p1),
              h('div', { class: 'pb-field' }, h('label', { for: 'qb-p2', text: 'Comparison period' }), p2),
              runBtn),
            h('p', { class: 'pb-help', id: 'qb-help', text: 'Labels like 2020-W37 or 2020-08. Empty fields use the last two complete periods. The change is measured from the base to the comparison period.' }),
            err),
          result);
        run();
      });
    }
  };
})();
