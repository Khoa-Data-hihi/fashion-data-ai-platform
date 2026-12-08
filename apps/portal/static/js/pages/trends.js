/* Page module: Trends (v0.2 layout). One certified metric over time (GET /api/metrics for the selectors, GET /api/trends
   for the series). Filters are synced to the hash: #/trends?domain=sales&metric=sales&grain=week&dim=sales_channel&start=&end=
   Headline, tiles and the summary table read the API's per-series summary (min, max, last, largest change). The page only
   picks the series with the highest maximum to name it; nothing is calculated here. */
(function () {
  'use strict';
  window.Pages = window.Pages || {};
  var DOMAINS = [['sales', 'Sales'], ['customer', 'Customers'], ['product', 'Products']];
  var GRAINS = [['day', 'Day', 'Daily'], ['week', 'Week', 'Weekly'], ['month', 'Month', 'Monthly']];
  var CHANNEL_NOTE = 'Store and online are read from a channel code that is assumed and not confirmed yet.';

  /* wide tables scroll inside their box: make the box reachable by keyboard */
  function focusable(wrap, label) { wrap.setAttribute('tabindex', '0'); wrap.setAttribute('role', 'region'); wrap.setAttribute('aria-label', label); return wrap; }
  function isoShift(iso, days) { var d = new Date(iso + 'T00:00:00Z'); d.setUTCDate(d.getUTCDate() + days); return d.toISOString().slice(0, 10); }
  /* default start: about 26 weeks back, moved to a Monday so the first bucket is whole */
  function mondayOf(iso) { return isoShift(iso, -((new Date(iso + 'T00:00:00Z').getUTCDay() + 6) % 7)); }
  function grainWord(g) { return (GRAINS.filter(function (x) { return x[0] === g; })[0] || ['', g, g])[1].toLowerCase(); }
  function lower(s) { return s ? s.charAt(0).toLowerCase() + s.slice(1) : s; }
  /* the API's own channel sentence when it sends one */
  function channelNote(meta) {
    return ((meta && meta.caveats) || []).filter(function (c) { return typeof c === 'string' && /channel/i.test(c); })[0] || CHANNEL_NOTE;
  }

  /* value formatting by metric kind (display only) */
  function fmtKey(m) {
    if (!m) return 'dec2';
    if (m.percent) return 'percent';
    if (m.unit === 'price index') return m.additivity === 'ratio' ? 'dec4' : 'dec1';
    if (m.additivity === 'ratio') return 'dec2';
    return 'int';
  }
  function fmtVal(UI, key, v) {
    if (v === null || v === undefined) return UI.fmt.nil;
    return key === 'percent' ? UI.fmt.percent(v) : key === 'dec4' ? UI.fmt.number(v, 4) : key === 'dec1' ? UI.fmt.number(v, 1) : key === 'dec2' ? UI.fmt.number(v, 2) : UI.fmt.number(v, 0);
  }
  function signedPct(UI, p) { return (p > 0 ? '+' : p < 0 ? '−' : '') + UI.fmt.number(Math.abs(p), 1) + '%'; }

  window.Pages['trends'] = {
    title: 'Trends',
    purpose: 'One certified metric over time, overall or split by one dimension.',
    filters: [],
    load: function (ctx, el) {
      var UI = ctx.UI, h = UI.h;
      return ctx.Api.get('/api/metrics').then(function (r) {
        if (!ctx.isCurrent()) return;
        var meta = r.meta || {};
        /* the data notes describe the series on screen: they arrive with /api/trends (render), not with the catalogue */
        ctx.setMeta(Object.assign({}, meta, { caveats: [] }));
        var cat = {};
        r.data.domains.forEach(function (d) { cat[d.domain] = d.metrics.filter(function (m) { return m.trend && m.trend.available && m.status === 'certified'; }); });
        var domains = DOMAINS.filter(function (d) { return (cat[d[0]] || []).length; });
        var through = meta.data_through || '2020-09-22';
        var p = ctx.params || {};
        var st = {
          domain: cat[p.domain] ? p.domain : domains[0][0], metric: p.metric || '', grain: p.grain || 'week', dim: p.dim || '',
          start: p.start || mondayOf(isoShift(through, -182)), end: p.end || through
        };
        function metrics() { return cat[st.domain] || []; }
        function curMetric() { return metrics().filter(function (m) { return m.id === st.metric; })[0]; }
        function dimLabelOf(m, id) { return (m.trend.dimensions.filter(function (x) { return x.id === id; })[0] || {}).label; }
        function normalise() {
          if (!curMetric()) st.metric = metrics()[0].id;
          var m = curMetric();
          if (m.trend.grains.indexOf(st.grain) < 0) st.grain = m.trend.grains.indexOf('week') >= 0 ? 'week' : m.trend.grains[0];
          var dm = m.trend.dimensions.filter(function (d) { return d.id === st.dim; })[0];
          if (!dm || dm.grains.indexOf(st.grain) < 0) st.dim = '';
        }
        var askedGrain = st.grain, askedMetric = st.metric;
        normalise();
        var corrected = (p.grain && askedGrain !== st.grain) || (p.metric && askedMetric !== st.metric) || (p.dim && p.dim !== st.dim);
        var notice = null;
        if (corrected) {
          var cm = curMetric(), dl = dimLabelOf(cm, st.dim);
          notice = UI.banner({ tone: 'info', title: 'Filters adjusted:', text: 'the link asked for a combination that is not offered (for example daily figures for a count of distinct customers). Showing ' + cm.label + ', ' + grainWord(st.grain) + (dl ? ', split by ' + lower(dl) : '') + '.' });
        }

        var formHost = h('div'), out = h('div', { class: 'page-body__content', 'aria-live': 'polite' }), seq = 0;

        function syncHash() {
          var q = new URLSearchParams();
          ['domain', 'metric', 'grain', 'dim', 'start', 'end'].forEach(function (k) { if (st[k]) q.set(k, st[k]); });
          history.replaceState(null, '', '#/trends?' + q.toString());
        }
        function field(label, control, cls) {
          return h('div', { class: 'filter-bar__field' + (cls ? ' ' + cls : '') }, h('label', { class: 'filter-bar__label', for: control.id, text: label }), control);
        }
        function select(name, label, options, value) {
          var sel = h('select', { id: 'tr-' + name, name: name, onchange: function () { st[name] = sel.value; if (name === 'domain') st.metric = ''; change(); } },
            options.map(function (o) { return h('option', { value: o.value, selected: String(value) === String(o.value), disabled: o.disabled ? true : null }, o.label); }));
          return field(label, sel);
        }
        function date(name, label) {
          var inp = h('input', { id: 'tr-' + name, name: name, type: 'date', value: st[name], min: '2018-09-20', max: through, onchange: function () { if (inp.value) { st[name] = inp.value; change(); } } });
          return field(label, inp);
        }
        function drawForm() {
          var m = curMetric(), nonAdd = m.additivity === 'non_additive';
          var grainOpts = GRAINS.map(function (g) {
            var ok = m.trend.grains.indexOf(g[0]) >= 0;
            return { value: g[0], label: g[1] + (ok ? '' : ' (not available)'), disabled: !ok };
          });
          var dimOpts = [{ value: '', label: 'No split' }].concat(m.trend.dimensions.map(function (d) {
            var ok = d.grains.indexOf(st.grain) >= 0;
            return { value: d.id, label: d.label + (ok ? '' : ' (not available at this grain)'), disabled: !ok };
          }));
          UI.replace(formHost, h('form', { class: 'pa-filters', role: 'search', 'aria-label': 'Trend filters', onsubmit: function (e) { e.preventDefault(); } },
            select('domain', 'Area', domains.map(function (d) { return { value: d[0], label: d[1] }; }), st.domain),
            select('metric', 'Metric', metrics().map(function (x) { return { value: x.id, label: x.label }; }), st.metric),
            select('grain', 'Grain', grainOpts, st.grain),
            select('dim', 'Split by', dimOpts, st.dim),
            date('start', 'From'), date('end', 'To')),
            m.trend.grains.indexOf('day') < 0 ? h('p', { class: 'pa-lead pa-under', id: 'tr-grain-note', text: 'Day is not available for ' + lower(m.label) + (nonAdd ? ': someone counted on two days is still one, so daily counts cannot be added up into weeks.' : ': there is no daily series for it.') }) : null);
        }
        function change() {
          if (notice) { notice.remove(); notice = null; }
          var active = document.activeElement && document.activeElement.id;
          normalise(); syncHash(); drawForm(); refresh();
          var again = active && formHost.querySelector('#' + active);
          if (again) again.focus();
        }

        function refresh() {
          var mine = ++seq, m = curMetric();
          UI.replace(out, UI.skeleton(3));
          if (st.start > st.end) { ctx.setHeadline(''); UI.replace(out, UI.empty('The start date is after the end date', 'Choose a "From" date on or before the "To" date.')); return; }
          ctx.Api.get('/api/trends', { metric: st.metric, grain: st.grain, start: st.start, end: st.end, domain: st.domain, dim: st.dim }).then(function (res) {
            if (mine !== seq || !ctx.isCurrent()) return;
            render(res, m);
          }, function (err) {
            if (mine !== seq || !ctx.isCurrent()) return;
            ctx.setHeadline('');
            UI.replace(out, UI.error(err, refresh));
          });
        }

        /* the series the headline and tiles describe: "(All)" without a split, else the one with the highest maximum */
        function leadSeries(summary) {
          var best = null;
          Object.keys(summary || {}).forEach(function (g) {
            var s = summary[g];
            if (!s.max) return;
            if (!best || s.max.value > summary[best].max.value) best = g;
          });
          return best;
        }

        function headline(UI, key, label, dimLabel, group, s, partial, nGroups) {
          var mx = s.max, mn = s.min;
          /* a low in a partial period is not a real low: then say the period is partial instead of quoting it */
          var low = !mn ? '' : partial[mn.period] ? '; ' + mn.period + ' is still partial, so its lower value is not a real drop'
            : ' and its lowest was ' + fmtVal(UI, key, mn.value) + ' in ' + mn.period;
          if (!dimLabel || nGroups < 2) return label + ' peaked at ' + fmtVal(UI, key, mx.value) + ' in ' + mx.period + low + '.';
          return 'Split by ' + lower(dimLabel) + ', ' + group + ' reached the highest ' + lower(label) + ', ' + fmtVal(UI, key, mx.value) + ' in ' + mx.period + low + '.';
        }

        function tiles(UI, key, s, group, split, partial) {
          var who = split ? group + ', ' : '';
          var g = grainWord(st.grain);
          function pv(x) { return x ? fmtVal(UI, key, x.value) : UI.fmt.nil; }
          var lc = s.largest_change;
          var list = [
            UI.kpiTile({ label: 'Highest ' + g, value: pv(s.max), period: s.max ? who + s.max.period : '' }),
            UI.kpiTile({ label: 'Lowest ' + g, value: pv(s.min), period: s.min ? who + s.min.period + (partial[s.min.period] ? ' (partial)' : '') : '' }),
            UI.kpiTile({ label: 'Latest ' + g, value: pv(s.last), period: s.last ? who + s.last.period + (partial[s.last.period] ? ' (partial)' : '') : '' })
          ];
          if (lc) {
            var tone = lc.pct_change > 0 ? 'good' : lc.pct_change < 0 ? 'bad' : 'neutral';
            list.push(UI.kpiTile({
              label: 'Largest change between two ' + g + 's', value: fmtVal(UI, key, lc.p2),
              delta: { text: (lc.change > 0 ? '▲ ' : lc.change < 0 ? '▼ ' : '▬ ') + signedPct(UI, lc.pct_change), tone: partial[lc.to] || partial[lc.from] ? 'neutral' : tone },
              compare: 'vs ' + fmtVal(UI, key, lc.p1) + ' in ' + lc.from,
              period: who + lc.to + (partial[lc.to] || partial[lc.from] ? ' (includes a partial period)' : '')
            }));
          }
          return h('div', { class: 'kpi-row' }, list);
        }

        function render(res, m) {
          var d = res.data, info = d.metric_info || {}, key = fmtKey(m), series = d.series || [], rmeta = res.meta || {};
          ctx.setMeta(rmeta);
          if (!series.length) { ctx.setHeadline(''); UI.replace(out, UI.empty('No data for this selection', 'Nothing in ' + d.range.start + ' to ' + d.range.end + ' at the ' + grainWord(st.grain) + ' grain. Widen the date range.')); return; }
          var periods = [], seen = {}, groups = [], partial = {};
          series.forEach(function (s) {
            if (!seen[s.period]) { seen[s.period] = 1; periods.push(s.period); }
            if (groups.indexOf(s.group) < 0) groups.push(s.group);
            if (s.partial_bucket) partial[s.period] = 1;
          });
          periods.sort();
          var label = info.label || m.label, unit = info.unit || m.unit;
          var startOf = {}; series.forEach(function (s) { startOf[s.period] = s.period_start; });
          var lines = groups.map(function (g) {
            var byP = {}; series.forEach(function (s) { if (s.group === g) byP[s.period] = s.value; });
            return { name: g === '(All)' ? label : g, values: periods.map(function (pp) { return byP[pp] === undefined ? null : byP[pp]; }) };
          });
          var markers = (d.annotations || []).map(function (a) {
            var hit = null; periods.forEach(function (pp) { if (startOf[pp] <= a.start) hit = pp; });
            return hit ? { x: hit, label: (a.label || 'Annotation') + ' (annotation, not from the data)' } : null;
          }).filter(Boolean);
          var dimLabel = dimLabelOf(m, st.dim);
          var split = !!dimLabel && groups.length > 1;
          var title = label + (dimLabel ? ' by ' + lower(dimLabel) : '');
          var lead = leadSeries(d.summary), s = lead ? d.summary[lead] : null;
          var leadName = lead === '(All)' ? 'All' : lead;
          ctx.setHeadline(s ? headline(UI, key, label, dimLabel, leadName, s, partial, groups.length) : '');

          var chans = st.dim === 'sales_channel' || st.dim === 'preferred_channel' || /^(online|store)_/.test(st.metric) || /omnichannel|online_only|store_only/.test(st.metric);
          var partialList = Object.keys(partial).sort();
          var notes = [];
          if (partialList.length) notes.push((partialList.length > 1 ? 'Partial periods: ' : 'Partial period: ') + partialList.join(', ') + ' (the data or your range ends inside ' + (partialList.length > 1 ? 'them' : 'it') + '; a drop there is not a real decline).');
          if (groups.length > 8) notes.push(groups.length + ' series are too many to label: use "Show data table" or pick a narrower split.');
          var card = UI.chartCard({
            title: title,
            takeaway: s && s.max ? (split ? leadName + ' is highest, at ' + fmtVal(UI, key, s.max.value) + ' in ' + s.max.period + '.' : 'Peak ' + fmtVal(UI, key, s.max.value) + ' in ' + s.max.period + '; latest ' + fmtVal(UI, key, (s.last || {}).value) + ' in ' + (s.last || {}).period + (partial[(s.last || {}).period] ? ' (partial).' : '.')) : null,
            sub: (GRAINS.filter(function (g) { return g[0] === st.grain; })[0] || ['', '', 'Grouped'])[2] + ' figures, ' + d.range.start + ' to ' + d.range.end + '. Unit: ' + unit + (unit === 'price index' ? ', not a currency' : '') + '.',
            note: notes.join(' ')
          });
          if (chans) card.card.insertBefore(h('div', { class: 'pa-chips' }, UI.caveatChip('', channelNote(rmeta))), card.card.children[1]);

          var cols = [
            { key: 'group', label: dimLabel || 'Series' },
            { key: 'min', label: 'Lowest', num: true, sortable: false }, { key: 'max', label: 'Highest', num: true, sortable: false },
            { key: 'last', label: 'Latest', num: true, sortable: false }, { key: 'chg', label: 'Largest change between two consecutive periods', sortable: false }
          ];
          var rows = Object.keys(d.summary || {}).map(function (g) {
            var sm = d.summary[g], lc = sm.largest_change;
            function pv(x) { return x ? fmtVal(UI, key, x.value) + ' (' + x.period + ')' : UI.fmt.nil; }
            return { group: g === '(All)' ? 'All' : g, min: pv(sm.min), max: pv(sm.max), last: pv(sm.last),
              chg: lc ? (lc.change > 0 ? '▲ ' : '▼ ') + lc.from + ' → ' + lc.to + ': ' + fmtVal(UI, key, lc.p1) + ' → ' + fmtVal(UI, key, lc.p2) + ' (' + signedPct(UI, lc.pct_change) + ')' + (partial[lc.to] || partial[lc.from] ? ', includes a partial period' : '') : UI.fmt.nil };
          });
          var tbl = UI.table({ caption: 'Summary per series, ' + d.range.start + ' to ' + d.range.end + ' ("latest" is the last period and may be partial)', columns: cols, rows: rows });
          tbl.classList.add('pa-nowrap');
          UI.replace(out,
            s ? tiles(UI, key, s, leadName, split, partial) : null,
            card.card,
            UI.details({ summary: 'Summary per series (' + rows.length + ')', open: rows.length > 1 }, focusable(tbl, 'Summary table, scrolls sideways')),
            UI.footnote({ period: d.range.start + ' to ' + d.range.end + ', ' + grainWord(st.grain) + ' grain', dataThrough: rmeta.data_through, priceIndex: unit === 'price index', sources: [label] }));
          ctx.Charts.line(card.body, lines, { x: periods, format: key, yLabel: label + (label.indexOf(unit) >= 0 ? '' : ' (' + unit + ')'), title: title, markers: markers, baseline: 'auto' });
        }

        UI.replace(el, formHost, notice, out);
        drawForm(); syncHash(); refresh();
      });
    }
  };
})();
