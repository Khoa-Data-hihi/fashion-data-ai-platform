/* Page module: Alerts (v0.2 layout). Rule-based alerts with root-cause evidence, replayable as of any date in the data.
   Headline: how many alerts need attention and the most severe one; tiles by severity; one card per alert that ends
   with one action (open the matching question on the Question board).
   Data: GET /api/alerts?as_of=, GET /api/questions/trees (to link an alert to a matching question), GET /api/catalog
   (metric labels, to show labels instead of ids in backend sentences). No business maths here. */
(function () {
  'use strict';
  window.Pages = window.Pages || {};

  function human(s) { s = String(s || '').replace(/_/g, ' '); return s.charAt(0).toUpperCase() + s.slice(1); }

  var RULES = [
    ['A1', 'Data freshness', 'How old each data source is against the as-of date.'],
    ['A2', 'Build and test failures', 'Failures and warnings of the last data build.'],
    ['A5', 'Weekly drop', 'A key metric fell 30% or more week over week.'],
    ['A8', 'Daily anomaly', 'A daily sales or units total is at least 3 standard deviations from its trailing 28 days.'],
    ['A9', 'Channel-mix shift', 'Weekly online share moved more than 5 percentage points.'],
    ['A10', 'Recommendation quality', 'The recommender scored below the popularity baseline in the latest evaluation.']
  ];
  var SEV = { critical: ['✖', 'Critical'], warning: ['⚠', 'Warning'], info: ['ⓘ', 'Info'] };

  /* Backend sentences (cause, action) may still name tools, rule codes and metric ids. Until the API sends plain
     sentences, show them in words: metric ids become catalog labels, other ids lose their underscores. */
  function cleaner(labels) {
    return function (text) {
      return String(text || '')
        .replace(/\s*with analyze_rca\([^)]*\)/g, '')
        .replace(/with analyze_rca \(mix vs rate\)/g, 'into mix and rate effects on the Question board')
        .replace(/\banalyze_rca\b/g, 'Change analysis')
        .replace(/\s*\(BR\d{2}\)/g, '').replace(/\bBR\d{2}\s*/g, '')
        .replace(/->/g, 'to')
        .replace(/\b[a-z][a-z0-9]*(?:_[a-z0-9]+)+\b/g, function (id) { return labels[id] || id.replace(/_/g, ' '); });
    };
  }

  function ruleState(r) {
    if (!r) return { text: 'No data', cls: 'pb-tag--warn', why: 'No status was returned for this rule.' };
    var st = r.status, why = r.reason || r.message || r.error || '';
    if (st === 'ok') return r.alerts > 0 ? { text: '⚠ ' + r.alerts + ' alert' + (r.alerts === 1 ? '' : 's'), cls: 'pb-tag--warn', why: why } : { text: '✔ Quiet', cls: 'pb-tag--good', why: why || 'Checked; nothing crossed the threshold.' };
    var label = st === 'skipped' ? 'Skipped' : st === 'refused' ? 'Refused' : st === 'no_data' ? 'No data' : human(st);
    return { text: label, cls: 'pb-tag--warn', why: why || 'This rule did not give a verdict, so "no alert" does not mean "all fine".' };
  }

  function sevBadge(UI, s) {
    var d = SEV[s] || ['ⓘ', human(s)];
    return UI.h('span', { class: 'al-sev al-sev--' + (SEV[s] ? s : 'info') }, d[0] + ' ' + d[1]);
  }

  var KEY_LABELS = { prev: 'Previous period value', value: 'Value', change_pct: 'Change (%)', threshold_pct: 'Threshold (%)', prev_share_pct: 'Previous share (%)', share_pct: 'Share (%)', change_pp: 'Change (percentage points)', threshold_pp: 'Threshold (percentage points)', prev_period: 'Previous period', period: 'Period', age_days: 'Age (days)', row_count: 'Rows', latest_at: 'Latest data', as_of_date: 'As of' };

  function evValue(UI, v, clean) {
    if (v === null || v === undefined) return UI.fmt.nil;
    if (typeof v === 'number') return Number.isInteger(v) ? UI.fmt.number(v) : UI.fmt.number(v, Math.abs(v) < 1 ? 4 : 2);
    if (Array.isArray(v)) return v.map(function (x) { return clean(String(x)); }).join(', ');
    if (typeof v === 'object') return JSON.stringify(v);
    return clean(String(v));
  }

  /* the one action of a card: open the matching question tree for the same two periods */
  function boardAction(UI, a, trees, labels) {
    var e = a.evidence || {};
    if (!e.period || !e.prev_period) return null;
    var metric = e.metric, tree = (trees || []).filter(function (t) { return t.runnable && t.root_metric === metric; })[0];
    var fallback = false;
    if (!tree) { tree = (trees || []).filter(function (t) { return t.runnable && t.id === 'why_sales_changed'; })[0]; fallback = true; }
    if (!tree) return null;
    var type = /W/.test(e.period) ? 'week' : 'month';
    var q = new URLSearchParams({ tree: tree.id, period_type: type, p1: e.prev_period, p2: e.period });
    var link = UI.action({ href: '#/question-board?' + q.toString(), text: 'Investigate ' + e.prev_period + ' to ' + e.period + ' on the Question board' });
    link.setAttribute('data-role', 'board-link');
    return UI.h('div', { class: 'al-next' }, link,
      fallback ? UI.h('p', { class: 'pb-help', text: 'There is no question for ' + (labels[metric] || human(metric)).toLowerCase() + ', so this opens the sales question for the same periods.' }) : null);
  }

  function card(ctx, a, trees, labels, clean) {
    var UI = ctx.UI, h = UI.h, e = a.evidence || {};
    var rows = Object.keys(e).filter(function (k) { return k !== 'top_drivers'; }).map(function (k) { return { k: KEY_LABELS[k] || human(k), v: evValue(UI, e[k], clean) }; });
    var el = h('article', { class: 'al-card al-card--' + (SEV[a.severity] ? a.severity : 'info'), 'data-rule': a.rule },
      h('div', { class: 'pb-row' }, sevBadge(UI, a.severity), h('span', { class: 'pb-small pb-muted', text: 'Rule ' + a.rule })),
      h('h3', { class: 'al-title', text: clean(a.title) }));
    var drivers = (e.top_drivers || []).slice(0, 3);
    if (drivers.length) {
      var host = h('div', { 'data-role': 'drivers' });
      el.appendChild(h('div', null, h('p', { class: 'pb-h3', text: 'Where it happened: share of the change explained by the top ' + drivers.length + ' segments' }), host));
      ctx.Charts.bar(host, drivers.map(function (d) { return { label: human(d.dimension) + ': ' + d.value, value: d.explains_pct }; }),
        { title: 'Share of the change explained, ' + clean(a.title), unit: '% of the change', format: function (v) { return UI.fmt.number(v, 0) + '%'; }, sort: false, valueLabels: true, categoryLabel: 'Segment' });
    }
    el.appendChild(h('p', { class: 'al-action' }, h('strong', { text: 'Suggested action: ' }), clean(a.action) || 'None.'));
    el.appendChild(UI.details({ summary: 'Evidence and cause' },
      a.cause ? h('p', { class: 'pb-small', text: clean(a.cause) }) : null,
      UI.table({ caption: 'Evidence for this alert', sort: null, columns: [{ key: 'k', label: 'Field', sortable: false }, { key: 'v', label: 'Value', sortable: false }], rows: rows })));
    var next = boardAction(UI, a, trees, labels); if (next) el.appendChild(next);
    return el;
  }

  function a10Extra(UI, r) {
    var ev = r && r.evidence;
    if (!ev || !ev.length) return null;
    var h = UI.h;
    return UI.details({ summary: 'Recommendation check: ' + (r.segments_below_popularity || ev.length) + ' segments below the popularity baseline (' + (r.fired ? 'alert raised' : 'no alert: the overall score is not below') + ')' },
      h('p', { class: 'pb-small', text: 'Evaluation ' + r.evaluation_period + '. Overall MAP@12: blend ' + UI.fmt.number(r.blend_map_at_12, 4) + ', popularity ' + UI.fmt.number(r.popularity_map_at_12, 4) + '.' }),
      UI.table({ caption: 'Segments with the weakest lift', sort: null, columns: [
        { key: 'breakdown', label: 'Breakdown', sortable: false, format: human }, { key: 'segment', label: 'Segment', sortable: false, format: function (v) { return String(v).replace(/_/g, ' '); } },
        { key: 'customers', label: 'Customers', num: true, sortable: false }, { key: 'map_at_12', label: 'MAP@12', num: true, sortable: false, format: function (v) { return UI.fmt.number(v, 4); } },
        { key: 'lift_vs_popularity_map', label: 'Lift vs popularity', num: true, sortable: false, format: function (v) { return UI.fmt.number(v, 2); } }], rows: ev }));
  }

  function draw(ctx, out, r, trees, labels) {
    var UI = ctx.UI, h = UI.h, d = r.data, alerts = d.alerts || [], meta = r.meta || {}, clean = cleaner(labels);
    ctx.setMeta(meta);
    var action = alerts.filter(function (a) { return a.severity !== 'info'; });
    var info = alerts.filter(function (a) { return a.severity === 'info'; });
    var rank = { critical: 0, warning: 1 };
    action.sort(function (a, b) { return (rank[a.severity] - rank[b.severity]) || String(a.rule).localeCompare(b.rule, 'en', { numeric: true }); });
    var crit = action.filter(function (a) { return a.severity === 'critical'; }).length, warn = action.length - crit;
    var verdicts = RULES.filter(function (def) { var x = d.rules && d.rules[def[0]]; return x && x.status === 'ok'; }).length;
    ctx.setHeadline(action.length
      ? action.length + (action.length === 1 ? ' alert needs' : ' alerts need') + ' attention as of ' + d.as_of_date + '; the most severe is ' + action[0].severity + ': ' + clean(action[0].title) + '.'
      : 'No alert needs attention as of ' + d.as_of_date + '; ' + verdicts + ' of ' + RULES.length + ' rules were checked and stayed quiet.');
    var parts = [];
    parts.push(h('div', { class: 'kpi-row' },
      UI.kpiTile({ label: 'Need attention', value: UI.fmt.number(action.length), period: 'As of ' + d.as_of_date }),
      UI.kpiTile({ label: 'Critical', value: UI.fmt.number(crit), period: 'Act now' }),
      UI.kpiTile({ label: 'Warning', value: UI.fmt.number(warn), period: 'Check this week' }),
      UI.kpiTile({ label: 'Rules checked', value: verdicts + ' of ' + RULES.length, period: 'Look-back ' + d.lookback_weeks + ' complete weeks' })));
    parts.push(h('p', { class: 'pb-small pb-muted', 'data-role': 'asof-statement' },
      h('strong', { text: 'Alerts as of ' + d.as_of_date + '. ' }),
      'The same date always gives the same alerts. Data ends ' + d.data_as_of_date + '. In the segment charts, above 100% means other segments moved the opposite way; shares from different dimensions overlap and must not be added.'));
    if (!action.length) parts.push(UI.empty('No alerts need attention as of ' + d.as_of_date, 'Every rule below shows whether it was checked. A "Quiet" rule looked and found nothing.'));
    else parts.push(h('div', { class: 'al-cards' }, action.map(function (a) { return card(ctx, a, trees, labels, clean); })));
    parts.push(h('section', { 'aria-labelledby': 'al-rules-h' }, h('h2', { class: 'pb-h2', id: 'al-rules-h', text: 'What was checked' }),
      h('ul', { class: 'al-rules' }, RULES.map(function (def) {
        var raw = d.rules && d.rules[def[0]], s = ruleState(raw);
        var isA1 = def[0] === 'A1' && raw && raw.status === 'ok';
        return h('li', { class: 'al-rule', 'data-rule-status': def[0] }, h('span', { class: 'al-rule__code' }, def[1], h('span', { class: 'al-rule__id', text: ' ' + def[0] })),
          h('span', null, h('span', { class: 'pb-tag ' + (isA1 && raw.alerts ? 'pb-tag--info' : s.cls), text: isA1 && raw.alerts ? 'ⓘ ' + raw.alerts + ' notices' : s.text })),
          h('span', { class: 'pb-muted pb-small', text: def[2] }), raw && raw.status !== 'ok' && s.why ? h('span', { class: 'pb-small', text: clean(s.why) }) : null);
      }))));
    var x = a10Extra(UI, d.rules && d.rules.A10); if (x) parts.push(x);
    if (info.length) parts.push(UI.details({ summary: 'Information notices (' + info.length + '): no action needed' },
      h('div', { class: 'al-cards' }, info.map(function (a) { return card(ctx, a, trees, labels, clean); }))));
    parts.push(UI.footnote({ dataThrough: meta.data_through, priceIndex: true, text: 'Alerts come from fixed rules; segment shares come from the change analysis. Descriptive, not causal.' }));
    UI.replace.apply(null, [out].concat(parts));
  }

  window.Pages.alerts = {
    title: 'Alerts',
    purpose: 'What needs attention, where it happened and what to do next.',
    filters: [],
    load: function (ctx, el) {
      var UI = ctx.UI, h = UI.h;
      el.classList.add('pb-stack');
      var trees = ctx.Api.get('/api/questions/trees').then(function (r) { return r.data.trees; }, function () { return []; });
      var labels = ctx.Api.get('/api/catalog').then(function (r) {
        var o = {}; ((r.data && r.data.metrics) || []).forEach(function (m) { o[m.id] = m.label; }); return o;
      }, function () { return {}; });
      var wanted = (ctx.params && ctx.params.as_of) || '';
      var date = h('input', { type: 'date', id: 'al-date', value: wanted, 'aria-describedby': 'al-help' });
      var out = h('div', { class: 'pb-stack', 'aria-live': 'polite' });
      var err = h('p', { class: 'pb-err', role: 'alert' });
      var seq = 0;
      function run(asOf) {
        var mine = ++seq;
        err.textContent = ''; date.removeAttribute('aria-invalid');
        UI.replace(out, UI.skeleton(4));
        history.replaceState(null, '', '#/alerts' + (asOf ? '?as_of=' + encodeURIComponent(asOf) : ''));
        return Promise.all([ctx.Api.get('/api/alerts', { as_of: asOf }, { timeout: 60000 }), trees, labels]).then(function (res) {
          if (!ctx.isCurrent() || mine !== seq) return;
          draw(ctx, out, res[0], res[1], res[2]);
        }, function (e) {
          if (!ctx.isCurrent() || mine !== seq) return;
          if (e.status === 400) {              /* bad date: the API says which dates are valid */
            err.textContent = e.message + (e.hint ? ' ' + e.hint : '');
            date.setAttribute('aria-invalid', 'true'); UI.replace(out); date.focus();
          } else UI.replace(out, UI.error(e, function () { run(asOf); }));
        });
      }
      var apply = h('button', { type: 'submit', class: 'btn', text: 'Show alerts' });
      var latest = h('button', { type: 'button', class: 'btn btn--secondary', text: 'Latest', onclick: function () { date.value = ''; run(''); } });
      var form = h('form', { class: 'filter-bar al-form', 'aria-label': 'As-of date', novalidate: true, onsubmit: function (ev) {
        ev.preventDefault();
        if (date.validity && date.validity.badInput) { err.textContent = 'That is not a complete date. Use year, month and day.'; return; }
        run(date.value);
      } },
        h('div', { class: 'filter-bar__field' }, h('label', { class: 'filter-bar__label', for: 'al-date', text: 'As-of date' }), date), apply, latest,
        h('p', { class: 'pb-help al-form__help', id: 'al-help', text: 'Empty means the latest date in the data. Pick an earlier date, such as 2020-04-05, to replay what the rules said then.' }), err);
      UI.replace(el, form, out);
      return run(wanted);
    }
  };
})();
