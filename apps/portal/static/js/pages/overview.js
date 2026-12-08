/* Page module: Overview (reference page for the v0.2 design, see docs/design/ui-guidelines.md section 12).
   Headline sentence, 4 KPI tiles, the 26-week sales line as the proof, channel mix + open alerts on the side,
   data notes collapsed. All numbers come from GET /api/overview: display strings are shown as given; the page only
   picks which change is largest (by the API's pct_change) to name it in the headline. No business maths here. */
(function () {
  'use strict';
  window.Pages = window.Pages || {};
  /* first row: the four volume results. online_share is a mix ratio that rests on an assumed channel mapping (BR05)
     and has no good/bad direction, so it moves to the side column next to the alerts it usually triggers (A9). */
  var MAIN = ['sales', 'units', 'visits', 'active_customers'];
  var SIDE = 'online_share';

  function codeOf(s) { var m = /\bBR\d{2}\b/.exec(s || ''); return m ? m[0] : ''; }
  function arrow(dir) { return dir === 'up' ? '▲' : dir === 'down' ? '▼' : '▬'; }
  function tone(k) { return k.id === SIDE || k.direction === 'flat' ? 'neutral' : (k.direction === 'up' ? 'good' : 'bad'); }
  function unsigned(display) { return String(display || '').replace(/^[+\-−]\s*/, ''); }
  function lower(s) { return s ? s.charAt(0).toLowerCase() + s.slice(1) : s; }
  function shortLabel(k) { return k.id === 'sales' ? 'Sales' : k.label; }

  /* "Sales fell 6.6% in week 2020-W38 compared with 2020-W37; the biggest move was units, down 6.7%." */
  function headline(kpis) {
    var sales = kpis.filter(function (k) { return k.id === 'sales'; })[0];
    if (!sales) return '';
    var verb = sales.direction === 'up' ? 'rose' : sales.direction === 'down' ? 'fell' : 'held flat at';
    var text = 'Sales ' + verb + ' ' + unsigned(sales.change_display) + ' in week ' + sales.period + ' compared with ' + sales.previous_period;
    var top = null;
    kpis.forEach(function (k) {
      if (k.pct_change === null || k.pct_change === undefined) return;
      if (!top || Math.abs(k.pct_change) > Math.abs(top.pct_change)) top = k;
    });
    if (top && top.id !== 'sales' && top.direction !== 'flat') {
      text += '; the biggest move was ' + lower(shortLabel(top)) + ', ' + (top.direction === 'up' ? 'up ' : 'down ') + unsigned(top.change_display);
    }
    return text + '.';
  }

  function kpiTile(UI, k, series, compact) {
    var code = codeOf(k.note);
    return UI.kpiTile({
      label: k.label, value: k.display,
      unit: k.unit === '%' || k.unit === 'price index' ? '' : k.unit,
      delta: { text: arrow(k.direction) + ' ' + (k.change_display || UI.fmt.nil), tone: tone(k) },
      compare: 'vs ' + k.previous_display + ' in ' + k.previous_period,
      period: 'Week ' + k.period + (k.unit === 'price index' ? ', price index' : ''),
      status: k.status, compact: compact,
      caveats: k.note ? [{ rule: code, text: k.note }] : [],
      spark: k.id === 'sales' && series.points.length ? { values: series.points.map(function (p) { return p.value; }), label: 'Sales, last ' + series.points.length + ' weeks (price index)', format: 'dec1' } : null
    });
  }

  function alertsCard(UI, alerts) {
    var h = UI.h, n = alerts.count, top = alerts.top || [];
    var takeaway = n === undefined ? 'Alert status is not available.' : n === 0 ? 'Nothing needs attention: no rule fired this week.'
      : n + (n === 1 ? ' alert needs' : ' alerts need') + ' a look.';
    var rules = (alerts.rules || []).length;
    return h('section', { class: 'chart-card alert-summary', 'aria-label': 'Open alerts' },
      h('h2', { class: 'chart-card__title', text: 'Open alerts' }),
      h('p', { class: 'chart-card__takeaway', text: takeaway }),
      top.length ? h('ul', { class: 'alert-summary__list' }, top.map(function (a) {
        var sev = String(a.severity || '');
        return h('li', { class: 'alert-summary__item' },
          h('span', { class: 'alert-summary__sev alert-summary__sev--' + (sev === 'critical' ? 'bad' : 'warning'), text: sev.charAt(0).toUpperCase() + sev.slice(1) }),
          h('span', { text: a.title }));
      })) : null,
      rules ? h('p', { class: 'chart-card__sub', text: rules + ' alert rules checked on the latest data.' }) : null,
      UI.action({ href: '#/alerts', text: n ? 'Review open alerts' : 'See the alert rules' }));
  }

  window.Pages['overview'] = {
    title: 'Overview',
    purpose: 'How the last complete week compares with the week before.',
    filters: [],
    load: function (ctx, el) {
      var UI = ctx.UI, h = UI.h;
      return ctx.Api.get('/api/overview').then(function (r) {
        if (!ctx.isCurrent()) return;
        var d = r.data || {}, meta = r.meta || {};
        var kpis = d.kpis || [], fresh = d.freshness || {}, ser = d.sales_series || { points: [] };
        ctx.setMeta(meta);
        var main = MAIN.map(function (id) { return kpis.filter(function (k) { return k.id === id; })[0]; }).filter(Boolean);
        /* any KPI the API adds later and that is not placed yet goes to the side column, never a fifth tile in the strip */
        var side = kpis.filter(function (k) { return main.indexOf(k) < 0; });
        ctx.setHeadline(headline(main));

        var pts = ser.points, first = pts[0] || {}, last = pts[pts.length - 1] || {};
        var sales = main.filter(function (k) { return k.id === 'sales'; })[0];
        var chart = UI.chartCard({
          title: 'Weekly sales, last ' + pts.length + ' complete weeks',
          takeaway: sales ? 'Week ' + sales.period + ' closed at ' + sales.display + ', against ' + sales.previous_display + ' the week before.' : null,
          sub: 'Price index, not a currency. ISO weeks ' + (first.period || '') + ' to ' + (last.period || '') + '.'
        });

        UI.replace(el,
          h('div', { class: 'kpi-row' }, main.map(function (k) { return kpiTile(UI, k, ser, false); })),
          h('div', { class: 'grid-main' }, chart.card,
            h('div', { class: 'side-stack' },
              side.map(function (k) { return kpiTile(UI, k, ser, true); }),
              alertsCard(UI, d.open_alerts || {}))),
          fresh.statement ? UI.details({ summary: 'How this comparison is built' }, h('p', { class: 'prose', text: fresh.statement })) : null,
          UI.footnote({ period: 'week ' + (fresh.last_complete_week || '') + ' vs ' + (fresh.previous_week || ''), dataThrough: meta.data_through, priceIndex: true,
            text: fresh.partial_week ? 'The current week ' + fresh.partial_week + ' is partial and not shown.' : '' }));
        ctx.Charts.line(chart.body, [{ name: 'Sales', values: pts.map(function (p) { return p.value; }) }],
          { x: pts.map(function (p) { return p.period; }), format: 'dec1', yLabel: 'Sales (price index)', title: 'Weekly sales (price index)', baseline: 'zero',
            /* only annotations the API itself returns; they are not part of the data */
            markers: (d.annotations || []).map(function (a) { return { x: a.period, label: a.label + ' (annotation, not from the data)' }; }) });
      });
    }
  };
})();
